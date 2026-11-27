import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import psycopg
import pytest

API1 = os.getenv('API1_URL', 'http://localhost:8001')
API2 = os.getenv('API2_URL', 'http://localhost:8002')
DSN = os.getenv('DATABASE_URL', 'postgresql://pricing:pricing@localhost:5432/pricing')
pytestmark = pytest.mark.skipif(os.getenv('RUN_INTEGRATION') != '1', reason='Requires Compose')


def post(api, path, body):
    response = httpx.post(api + path, json=body, timeout=60)
    response.raise_for_status()
    return response.json()


def setup_customer():
    customer = str(uuid.uuid4())
    rule = 'once-' + str(uuid.uuid4())
    post(API1, '/rules/publish', {'rules': [{'id': rule, 'type': 'once_30_days', 'amount': 200}]})
    return customer, rule


def quote(api, customer):
    return post(api, '/quotes', {'customer': customer, 'lines': [{'sku': 'A', 'price': 1000, 'quantity': 1}]})


def redeem(api, qid):
    return post(api, '/redeem', {'quote_id': qid})


def test_200_distinct_quotes_one_claim():
    customer, rule = setup_customer()
    apis = [API1, API2] * 100
    with ThreadPoolExecutor(max_workers=32) as pool:
        quotes = list(pool.map(lambda api: quote(api, customer), apis))
    ids = [q['id'] for q in quotes]
    assert len(set(ids)) == 200
    assert all(q['final_total'] == 800 for q in quotes)
    with psycopg.connect(DSN) as conn:
        assert conn.execute('SELECT count(*) FROM claims WHERE customer=%s', (customer,)).fetchone()[0] == 0
    # Submit all 200 requests; bounded workers avoid exhausting DB connections.
    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(pool.map(lambda pair: redeem(*pair), zip(apis, ids)))
    winners = [r for r in results if r['claimed'] == [rule]]
    losers = [r for r in results if not r['claimed']]
    assert len(winners) == 1 and winners[0]['final_total'] == 800
    assert len(losers) == 199
    assert all(r['final_total'] == 1000 and {'rule': rule, 'reason': 'customer_limit'} in r['trace']['rejected'] for r in losers)
    with psycopg.connect(DSN) as conn:
        assert conn.execute('SELECT count(*) FROM claims WHERE customer=%s AND rule=%s', (customer, rule)).fetchone()[0] == 1


def test_redeem_same_quote_idempotent():
    customer, rule = setup_customer()
    qid = quote(API1, customer)['id']
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda api: redeem(api, qid), [API1, API2] * 4))
    assert results[0]['claimed'] == [rule]
    assert all(r == results[0] for r in results)
    with psycopg.connect(DSN) as conn:
        assert conn.execute('SELECT count(*) FROM orders WHERE quote_id=%s', (qid,)).fetchone()[0] == 1


def test_customer_limit_expiry():
    customer, rule = setup_customer()
    assert redeem(API1, quote(API1, customer)['id'])['claimed'] == [rule]
    assert quote(API2, customer)['final_total'] == 1000
    with psycopg.connect(DSN) as conn:
        conn.execute('UPDATE claims SET claimed_at=%s WHERE customer=%s AND rule=%s', (datetime.now(timezone.utc)-timedelta(days=31), customer, rule))
    q = quote(API2, customer)
    assert q['final_total'] == 800
    assert redeem(API2, q['id'])['claimed'] == [rule]
