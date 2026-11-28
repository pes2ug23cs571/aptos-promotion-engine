import os
import uuid
from datetime import datetime, timezone, timedelta
import httpx
import pytest
from app.simulation import simulate

AT = datetime(2026, 11, 27, tzinfo=timezone.utc)
CTX = {'customer':'c','visits':0,'cart':[{'sku':'A','price':1000,'quantity':1}]}
RULE = {'id':'draft','type':'once_30_days','amount':200}


def test_simulation_chronological_limits():
    rows = [('b',AT+timedelta(days=1),CTX,{'final_total':1000}),('a',AT,CTX,{'final_total':1000})]
    result = simulate(rows,[RULE])
    assert [o['draft_total'] for o in result['orders']] == [800,1000]
    assert result['difference'] == -200
    assert result == simulate(list(reversed(rows)),[RULE])


def test_simulation_prior_claim_and_expiry():
    rows = [('a',AT,CTX,{'final_total':1000}),('b',AT+timedelta(days=1),CTX,{'final_total':1000})]
    result = simulate(rows,[RULE],[('c','draft',AT-timedelta(days=29))])
    assert [o['draft_total'] for o in result['orders']] == [1000,800]


@pytest.mark.skipif(os.getenv('RUN_INTEGRATION') != '1',reason='Requires Compose')
def test_simulation_read_only():
    a=os.getenv('API1_URL','http://localhost:8001'); b=os.getenv('API2_URL','http://localhost:8002')
    def post(base,path,body):
        r=httpx.post(base+path,json=body,timeout=30); r.raise_for_status(); return r.json()
    start=datetime.now(timezone.utc)
    version=post(a,'/rules/publish',{'rules':[]})['version']
    customer=str(uuid.uuid4()); cart={'customer':customer,'lines':CTX['cart']}
    q=post(a,'/quotes',cart)
    post(b,'/redeem',{'quote_id':q['id']})
    request={'rules':[RULE],'start':start.isoformat(),'end':datetime.now(timezone.utc).isoformat()}
    first=post(a,'/rules/simulate',request)
    assert first == post(b,'/rules/simulate',request)
    row=next(o for o in first['orders'] if o['quote_id']==q['id'])
    assert row['actual_total']==1000 and row['draft_total']==800
    assert post(a,'/quotes',cart)['trace']['version']==version
    post(a,'/rules/publish',{'rules':[RULE]})
    new=post(b,'/quotes',cart)
    assert post(a,'/redeem',{'quote_id':new['id']})['claimed']==['draft']


def test_simulation_reconstructs_visits_and_resets_at_utc_month_boundary():
    rule = {'id':'second','type':'nth_visit','nth':2,'amount':200}
    at = datetime(2026,11,30,23,59,tzinfo=timezone.utc)
    rows = [('a',at,CTX,{'final_total':1000}),
            ('b',at+timedelta(minutes=1),CTX,{'final_total':1000}),
            ('c',at+timedelta(minutes=2),CTX,{'final_total':1000})]
    result = simulate(rows,[rule],prior_visits=[('c',2026,11,1)])
    assert [o['draft_total'] for o in result['orders']] == [800,1000,800]


@pytest.mark.skipif(os.getenv('RUN_INTEGRATION') != '1',reason='Requires Compose')
def test_simulation_counts_orders_before_window_even_without_live_visit_rules():
    a=os.getenv('API1_URL','http://localhost:8001')
    def post(path,body):
        r=httpx.post(a+path,json=body,timeout=30); r.raise_for_status(); return r.json()
    post('/rules/publish',{'rules':[]})
    cart={'customer':str(uuid.uuid4()),'lines':CTX['cart']}
    post('/redeem',{'quote_id':post('/quotes',cart)['id']})
    start=datetime.now(timezone.utc)
    q=post('/quotes',cart)
    post('/redeem',{'quote_id':q['id']})
    end=datetime.now(timezone.utc)
    if (start.year,start.month)!=(end.year,end.month):
        pytest.skip('UTC month changed during test')
    result=post('/rules/simulate',{'rules':[{'id':'second','type':'nth_visit','nth':2,'amount':200}], 'start':start.isoformat(),'end':end.isoformat()})
    row=next(o for o in result['orders'] if o['quote_id']==q['id'])
    assert row['draft_total']==800
