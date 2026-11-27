import os, uuid, json, time
from datetime import datetime, timezone, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from contextlib import asynccontextmanager
from threading import Lock
from collections import OrderedDict
from psycopg_pool import ConnectionPool
from psycopg.types.json import Jsonb
from app.pricing import price, CompiledRules
from app.validation import validate_rules

DSN=os.getenv('DATABASE_URL','postgresql://pricing:pricing@localhost:5432/pricing')
pool = ConnectionPool(DSN, min_size=2, max_size=12, open=False)

@asynccontextmanager
async def lifespan(app):
    pool.open(wait=True)
    try:
        yield
    finally:
        pool.close()

app = FastAPI(title='Promotion and Pricing Engine', lifespan=lifespan)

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
@app.post('/quotes')
def quote(body:Cart):
    started=time.perf_counter()
    cart=[l.model_dump() for l in body.lines]; now=datetime.now(timezone.utc)
    with db() as c:
        v,blocked=c.execute(
            "SELECT (SELECT id FROM versions ORDER BY id DESC LIMIT 1), "
            "ARRAY(SELECT rule FROM claims WHERE customer=%s AND claimed_at>%s)",
            (body.customer,now-timedelta(days=30))).fetchone()
        rules=version_rules(c,v)
    snapshot=time.perf_counter()
    result=price(cart,rules,v,body.visits,blocked); q=str(uuid.uuid4())
    priced=time.perf_counter()
    context={'cart':cart,'visits':body.visits,'blocked':blocked,'customer':body.customer}
    # Serialize once for the audit record; reuse the same JSON for the response.
    encoded=json.dumps(result,ensure_ascii=False,separators=(',',':'))
    payload='{"id":'+json.dumps(q)+','+encoded[1:]
    serialized=time.perf_counter()
    with db() as c:
        c.execute('INSERT INTO quotes VALUES (%s,%s,%s,%s::jsonb)',(q,v,Jsonb(context),encoded))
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
    return {'id':q,**price(ctx['cart'],rules,v,ctx['visits'],ctx['blocked'])}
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
        result=price(ctx['cart'],rules,v,ctx['visits'],blocked)
        restricted={r['id'] for r in rules if r['type']=='once_30_days'}
        claimed=sorted(restricted & {a['rule'] for a in result['trace']['applied']})
        for rid in claimed: c.execute('INSERT INTO claims VALUES (%s,%s,%s) ON CONFLICT(customer,rule) DO UPDATE SET claimed_at=excluded.claimed_at',(customer,rid,now))
        result={'claimed':claimed,**result}
        c.execute('INSERT INTO orders VALUES (%s,%s)',(body.quote_id,Jsonb(result)))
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
