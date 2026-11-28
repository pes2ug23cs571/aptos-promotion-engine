import os, uuid, json, time
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, JSONResponse
from psycopg import OperationalError
from psycopg_pool import PoolTimeout
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager
from threading import Lock
from collections import OrderedDict
from psycopg_pool import ConnectionPool, AsyncConnectionPool
from starlette.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from app.pricing import price, CompiledRules
from app.pricing_legacy import price as legacy_price
from app.pricing_v2 import price as v2_price

def optimizer(ctx):
    return {2: v2_price, 3: price}.get(ctx.get("optimizer"), legacy_price)

from app.validation import validate_rules
from app.quote_cache import _encoded, quote_key, encode_quote
from app.simulation import simulate

DSN=os.getenv('DATABASE_URL','postgresql://pricing:pricing@localhost:5432/pricing')
pool = ConnectionPool(DSN, min_size=2, max_size=8, open=False, check=ConnectionPool.check_connection, timeout=5)
quote_pool = AsyncConnectionPool(DSN, min_size=2, max_size=12, open=False, check=AsyncConnectionPool.check_connection, timeout=5)

@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)
    await quote_pool.open(wait=True)
    try:
        # Serialize the additive migration across both replicas.
        with pool.connection() as c:
            c.execute("SELECT pg_advisory_xact_lock(12)")
            c.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS redeemed_at TIMESTAMPTZ")
            c.execute("CREATE INDEX IF NOT EXISTS orders_redeemed_at_idx ON orders(redeemed_at)")
            c.execute("CREATE INDEX IF NOT EXISTS quotes_customer_idx ON quotes ((context->>'customer'))")
        yield
    finally:
        await quote_pool.close()
        pool.close()

app = FastAPI(title='Promotion and Pricing Engine', lifespan=lifespan)

@app.exception_handler(OperationalError)
@app.exception_handler(PoolTimeout)
async def database_unavailable(request, exc):
    # Do not retry writes with an uncertain commit outcome.
    return JSONResponse(status_code=503, content={'detail': 'Database temporarily unavailable'})


def db():
    return pool.connection()

# Versions are immutable; the latest version ID is always read from PostgreSQL.
cache = OrderedDict()
cache_lock = Lock()

def version_rules(c, version):
    with cache_lock:
        if version in cache:
            cache.move_to_end(version)
            return cache[version]
        rules = CompiledRules(c.execute('SELECT rules FROM versions WHERE id=%s', (version,)).fetchone()[0])
        cache[version] = rules
        if len(cache) > 32:
            cache.popitem(last=False)
        return rules
class Line(BaseModel):
    sku:str=Field(min_length=1)
    category:str=''
    price:int=Field(ge=0,strict=True)
    quantity:int=Field(gt=0,le=30,strict=True)
class Cart(BaseModel):
    customer:str=Field(default='guest',min_length=1)
    visits:int=Field(default=0,ge=0)
    lines:list[Line]=Field(min_length=1,max_length=30)
class Publish(BaseModel):
    rules:list[dict]
class Redeem(BaseModel):
    quote_id:str
class Return(BaseModel):
    quote_id:str
    line:int=Field(ge=0)
    quantity:int=Field(gt=0)
@app.get('/health')
def health():
    with db() as c: c.execute('SELECT 1')
    return {'status':'healthy'}
@app.post('/rules/publish')
def publish(body:Publish):
    try:
        validate_rules(body.rules)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with db() as c:
        c.execute('SELECT pg_advisory_xact_lock(1)')
        v=c.execute('INSERT INTO versions(rules) VALUES (%s) RETURNING id',(Jsonb(body.rules),)).fetchone()[0]
    return {'version':v}
def month_start(now):
    return now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)

VISIT_SQL = "SELECT count(*) + 1 FROM orders o JOIN quotes q ON q.id=o.quote_id WHERE q.context->>'customer'=%s AND o.redeemed_at >= %s AND o.redeemed_at <= %s"

async def async_rules(c, version):
    with cache_lock:
        if version in cache:
            cache.move_to_end(version)
            return cache[version]
    row = await (await c.execute('SELECT rules FROM versions WHERE id=%s',(version,))).fetchone()
    rules = CompiledRules(row[0])
    with cache_lock:
        cache[version] = rules
        if len(cache)>32: cache.popitem(last=False)
    return rules

@app.post('/quotes')
async def quote(body:Cart):
    started=time.perf_counter()
    cart=[l.model_dump() for l in body.lines]; now=datetime.now(timezone.utc)
    async with quote_pool.connection() as c:
        await c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        v,blocked=await (await c.execute(
            "SELECT (SELECT id FROM versions ORDER BY id DESC LIMIT 1), "
            "ARRAY(SELECT rule FROM claims WHERE customer=%s AND claimed_at>%s)",
            (body.customer,now-timedelta(days=30)))).fetchone()
        rules=await async_rules(c,v)
        # Visit count cannot affect pricing unless this immutable version has an nth-visit rule.
        visits=0
        if rules.needs_visits:
            visits=(await (await c.execute(VISIT_SQL,(body.customer,month_start(now),now))).fetchone())[0]
    snapshot=time.perf_counter()
    key=quote_key(cart,rules,v,visits,blocked)
    encoded=_encoded.peek(key)
    if encoded is None:
        encoded=await run_in_threadpool(encode_quote,cart,rules,v,visits,blocked)
    q=str(uuid.uuid4())
    priced=time.perf_counter()
    context={'cart':cart,'visits':visits,'blocked':blocked,'customer':body.customer,'optimizer':3,'server_visits':True}
    payload='{"id":'+json.dumps(q)+','+encoded[1:]
    serialized=time.perf_counter()
    async with quote_pool.connection() as c:
        await c.execute('INSERT INTO quotes VALUES (%s,%s,%s,%s::jsonb)',(q,v,Jsonb(context),encoded))
    persisted=time.perf_counter()
    timing=', '.join(f'{name};dur={(end-begin)*1000:.3f}' for name,begin,end in (
        ('snapshot',started,snapshot),('pricing',snapshot,priced),
        ('serialize',priced,serialized),('persist',serialized,persisted)))
    return Response(payload,media_type='application/json',headers={'Server-Timing':timing})

def load(c,q):
    row=c.execute('SELECT q.version,q.context,q.result FROM quotes q WHERE q.id=%s',(q,)).fetchone()
    if not row: raise HTTPException(404,'quote not found')
    return (*row, version_rules(c,row[0]))
@app.get('/quotes/{q}/replay')
def replay(q:str):
    with db() as c: v,ctx,old,rules=load(c,q)
    return {'id':q,**optimizer(ctx)(ctx['cart'],rules,v,ctx['visits'],ctx['blocked'])}
@app.post('/redeem')
def redeem(body:Redeem):
    with db() as c:
        v,ctx,old,rules=load(c,body.quote_id); customer=ctx['customer']
        c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(customer,))
        # Measure the eligibility window after acquiring the customer lock.
        now=datetime.now(timezone.utc)
        existing=c.execute('SELECT result FROM orders WHERE quote_id=%s',(body.quote_id,)).fetchone()
        if existing: return existing[0]
        blocked=[r[0] for r in c.execute('SELECT rule FROM claims WHERE customer=%s AND claimed_at>%s',(customer,now-timedelta(days=30)))]
        visits=c.execute(VISIT_SQL,(customer,month_start(now),now)).fetchone()[0] if ctx.get('server_visits') else ctx['visits']
        result=optimizer(ctx)(ctx['cart'],rules,v,visits,blocked)
        restricted={r['id'] for r in rules if r['type']=='once_30_days'}
        claimed=sorted(restricted & {a['rule'] for a in result['trace']['applied']})
        for rid in claimed: c.execute('INSERT INTO claims VALUES (%s,%s,%s) ON CONFLICT(customer,rule) DO UPDATE SET claimed_at=excluded.claimed_at',(customer,rid,now))
        result={'claimed':claimed,**result}
        c.execute('INSERT INTO orders(quote_id,result,redeemed_at) VALUES (%s,%s,%s)',(body.quote_id,Jsonb(result),now))
    return result
@app.post('/returns', responses={404: {'description': 'Order not found'}, 409: {'description': 'Too many returned units'}})
def refund(body:Return):
    with db() as c:
        row=c.execute('SELECT result FROM orders WHERE quote_id=%s FOR UPDATE',(body.quote_id,)).fetchone()
        if not row: raise HTTPException(404,'order not found')
        lines=row[0]['lines']
        if body.line>=len(lines): raise HTTPException(422,'invalid line')
        paid=lines[body.line]['unit_paid']; previous=c.execute('SELECT COALESCE(sum(quantity),0) FROM refunds WHERE quote_id=%s AND line=%s',(body.quote_id,body.line)).fetchone()[0]
        if previous+body.quantity>len(paid): raise HTTPException(409,'too many returned units')
        amount=sum(paid[previous:previous+body.quantity]); c.execute('INSERT INTO refunds VALUES (%s,%s,%s,%s)',(body.quote_id,body.line,body.quantity,amount))
    return {'refund':amount}


class SimulationRequest(Publish):
    start: datetime | None = None
    end: datetime | None = None


@app.post('/rules/simulate')
def simulate_rules(body: SimulationRequest):
    try:
        validate_rules(body.rules)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    end = body.end or datetime.now(timezone.utc)
    start = body.start or end - timedelta(days=7)
    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
        raise HTTPException(422, 'Require timezone-aware start < end')
    with db() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        rows = c.execute('SELECT o.quote_id,o.redeemed_at,q.context,o.result FROM orders o JOIN quotes q ON q.id=o.quote_id WHERE o.redeemed_at >= %s AND o.redeemed_at < %s', (start,end)).fetchall()
        prior = c.execute("SELECT q.context->>'customer', r.rule, max(o.redeemed_at) FROM orders o JOIN quotes q ON q.id=o.quote_id CROSS JOIN LATERAL jsonb_array_elements_text(COALESCE(o.result->'claimed','[]'::jsonb)) AS r(rule) WHERE o.redeemed_at >= %s AND o.redeemed_at < %s GROUP BY 1,2", (start-timedelta(days=30),start)).fetchall()
        prior_visits = c.execute("SELECT q.context->>'customer', EXTRACT(YEAR FROM o.redeemed_at AT TIME ZONE 'UTC')::int, EXTRACT(MONTH FROM o.redeemed_at AT TIME ZONE 'UTC')::int, count(*) FROM orders o JOIN quotes q ON q.id=o.quote_id WHERE o.redeemed_at >= %s AND o.redeemed_at < %s GROUP BY 1,2,3", (month_start(start.astimezone(timezone.utc)),start)).fetchall()
        unknown = c.execute('SELECT count(*) FROM orders WHERE redeemed_at IS NULL').fetchone()[0]
    return {'start':start.isoformat(), 'end':end.isoformat(), 'undated_orders_excluded':unknown,
            'draft_version':0, **simulate(rows,body.rules,prior,prior_visits)}
