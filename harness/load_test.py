import asyncio, time, statistics, os
import httpx
from harness.invariant_checker import check

async def main():
    async with httpx.AsyncClient(timeout=60,limits=httpx.Limits(max_connections=100,max_keepalive_connections=100,keepalive_expiry=30)) as c:
        base=os.getenv('API1_URL','http://localhost:8001'); other=os.getenv('API2_URL','http://localhost:8002')
        stages={}
        rules=[{'id':f'r{i}','type':'fixed','sku':f'irrelevant{i}','amount':1} for i in range(499)]+[{'id':'offer','type':'once_30_days','amount':100}]
        (await c.post(base+'/rules/publish',json={'rules':rules})).raise_for_status()
        cart={'customer':f'load-{time.time_ns()}','lines':[{'sku':f'p{i}','price':1000,'quantity':1} for i in range(30)]}
        async def quote(i):
            t=time.perf_counter(); r=await c.post((base if i%2 else other)+'/quotes',json=cart); r.raise_for_status(); result=r.json(); check(result)
            for entry in r.headers.get("Server-Timing", "").split(", "):
                if ";dur=" in entry:
                    name,value=entry.split(";dur="); stages.setdefault(name,[]).append(float(value))
            return (time.perf_counter()-t)*1000,result
        start=time.perf_counter(); tasks=[]
        for i in range(1000):
            tasks.append(asyncio.create_task(quote(i)))
            await asyncio.sleep(max(0,start+(i+1)/200-time.perf_counter()))
        rows=await asyncio.gather(*tasks); lat=sorted(x[0] for x in rows)
        print('p95 ms',lat[949], 'achieved rps',len(rows)/(time.perf_counter()-start))
        for name,values in stages.items():
            print(name, 'p95 ms', sorted(values)[(95*len(values)+99)//100-1])
        assert all(x[1]['trace']==rows[0][1]['trace'] for x in rows)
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
