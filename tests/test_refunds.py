import os
import uuid
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from app.pricing import price

RULE = {"id":"order", "type":"threshold", "threshold":0, "amount":1}
CART = [{"sku":"A","price":100,"quantity":2},{"sku":"B","price":100,"quantity":1}]

def test_line_first_rounding():
    result = price(CART, [RULE])
    assert [x["discount"] for x in result["lines"]] == [1,0]
    assert result["lines"][0]["unit_paid"] == [100,99]
    assert result["final_total"] == 299

API1 = os.getenv("API1_URL", "http://localhost:8001")
API2 = os.getenv("API2_URL", "http://localhost:8002")
integration = pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="Requires Compose")

def post(api, path, body):
    return httpx.post(api+path, json=body, timeout=30)

def order():
    post(API1,"/rules/publish",{"rules":[RULE]}).raise_for_status()
    q = post(API1,"/quotes",{"customer":str(uuid.uuid4()),"lines":CART})
    q.raise_for_status()
    qid=q.json()["id"]
    post(API2,"/redeem",{"quote_id":qid}).raise_for_status()
    return qid

@integration
def test_partial_returns():
    qid=order()
    body={"quote_id":qid,"line":0,"quantity":1}
    a=post(API1,"/returns",body); b=post(API2,"/returns",body)
    assert a.status_code == b.status_code == 200
    assert [a.json()["refund"],b.json()["refund"]] == [100,99]
    assert post(API1,"/returns",body).status_code == 409
    c=post(API2,"/returns",{**body,"line":1})
    assert c.status_code == 200 and c.json()["refund"] == 100

@integration
def test_concurrent_returns():
    qid=order()
    body={"quote_id":qid,"line":0,"quantity":1}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda i: post(API1 if i%2 else API2,"/returns",body),range(8)))
    assert sorted(r.status_code for r in results)==[200,200]+[409]*6
    assert sum(r.json()["refund"] for r in results if r.status_code==200)==199
