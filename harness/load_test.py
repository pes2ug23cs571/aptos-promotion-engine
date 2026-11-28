import asyncio, time, statistics, os
import httpx
from harness.invariant_checker import check

async def main():
    rate=float(os.getenv("OFFERED_RPS", "200"))
    if rate <= 0: raise ValueError("OFFERED_RPS must be positive")
    async with httpx.AsyncClient(timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100,keepalive_expiry=30)) as c:
        base=os.getenv('API1_URL','http://localhost:8001'); other=os.getenv('API2_URL','http://localhost:8002')
        stages={}
        rules=[{'id':f'r{i}','type':'fixed','sku':f'irrelevant{i}','amount':1} for i in range(499)]+[{'id':'offer','type':'once_30_days','amount':100}]
        r=await c.post(base+'/rules/publish',json={'rules':rules}); r.raise_for_status(); old=r.json()['version']
        new_rules=[*rules[:-1],{**rules[-1],'amount':200}]
        async def publish_midload():
            await asyncio.sleep(500/rate)
            r=await c.post(other+'/rules/publish',json={'rules':new_rules}); r.raise_for_status(); return r.json()['version']
        cart={'customer':f'load-{time.time_ns()}','lines':[{'sku':f'p{i}','price':1000,'quantity':1} for i in range(30)]}
        async def quote(i):
            t=start+i/rate; r=await c.post((base if i%2 else other)+'/quotes',json=cart); r.raise_for_status(); result=r.json(); check(result)
            for entry in r.headers.get("Server-Timing", "").split(", "):
                if ";dur=" in entry:
                    name,value=entry.split(";dur="); stages.setdefault(name,[]).append(float(value))
            return (time.perf_counter()-t)*1000,result
        start=time.perf_counter(); tasks=[]
        publication=asyncio.create_task(publish_midload())
        for i in range(1000):
            tasks.append(asyncio.create_task(quote(i)))
            await asyncio.sleep(max(0,start+(i+1)/rate-time.perf_counter()))
        rows=await asyncio.gather(*tasks); elapsed=time.perf_counter()-start; new=await publication; lat=sorted(x[0] for x in rows)
        print('offered rps',rate,'p95 ms',lat[949], 'achieved rps',len(rows)/elapsed)
        print('Latency includes scheduling delay; throughput includes drain time')
        for name,values in stages.items():
            print(name, 'p95 ms', sorted(values)[(95*len(values)+99)//100-1])
        references={}
        for _,q in rows:
            v=q['trace']['version']; assert v in (old,new)
            assert q['final_total']==30000-(100 if v==old else 200)
            assert q['trace']==references.setdefault(v,q['trace'])
        assert set(references)=={old,new}, 'Both versions must be observed'
        print('Mid-load publication checks passed')
        print('Performance target:', 'PASS' if lat[949]<50 and len(rows)/elapsed>=200 else 'NOT MET')
        async def redeem(i):
            r=await c.post((base if i%2 else other)+'/redeem',json={'quote_id':rows[i][1]['id']}); r.raise_for_status(); return r.json()
        # Keep all 200 requests concurrent; report transport failures explicitly.
        results=await asyncio.gather(*(redeem(i) for i in range(200)), return_exceptions=True)
        failures=[r for r in results if isinstance(r, Exception)]
        if failures:
            raise RuntimeError(f"Redemption: {len(failures)} transport/API failures; first: {failures[0]!r}")
        assert sum(bool(r['claimed']) for r in results)==1
        (await c.post(base+'/rules/publish',json={'rules':[]})).raise_for_status()
        for _,q in rows[:200]:
            r=await c.get(base+'/quotes/'+q['id']+'/replay'); r.raise_for_status(); assert r.json()==q
        print('Redemption and replay checks passed')
if __name__=='__main__': asyncio.run(main())
