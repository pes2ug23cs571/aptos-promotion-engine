import os, uuid
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest

@pytest.mark.skipif(os.getenv('RUN_INTEGRATION')!='1',reason='Requires Compose')
def test_monthly_visits_server_owned_and_concurrent():
    a=os.getenv('API1_URL','http://localhost:8001'); b=os.getenv('API2_URL','http://localhost:8002')
    def post(api,path,body):
        r=httpx.post(api+path,json=body,timeout=60); r.raise_for_status(); return r.json()
    post(a,'/rules/publish',{'rules':[{'id':'second','type':'nth_visit','nth':2,'amount':200}]})
    cart={'customer':str(uuid.uuid4()),'visits':2,'lines':[{'sku':'a','price':1000,'quantity':1}]}
    first=post(a,'/quotes',cart); assert first['final_total']==1000
    post(b,'/redeem',{'quote_id':first['id']})
    qs=[post(api,'/quotes',cart) for api in (a,b)]
    assert all(q['final_total']==800 for q in qs)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda pair:post(pair[0],'/redeem',{'quote_id':pair[1]['id']}),zip((a,b),qs)))
    assert sorted(r['final_total'] for r in results)==[800,1000]
    r=httpx.get(b+'/quotes/'+qs[0]['id']+'/replay',timeout=30); r.raise_for_status(); assert r.json()==qs[0]
