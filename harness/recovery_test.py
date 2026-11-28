"""Host-side Compose recovery checks. Run only against a development stack."""
import json
import os
import subprocess
import time
import urllib.request
import urllib.error
import uuid

A, B = 'http://localhost:8001', 'http://localhost:8002'


def request(api, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(api + path, data=data, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def compose(*args):
    command = ['docker', 'compose', '--progress', 'plain', *args]
    print('Running:', ' '.join(command), flush=True)
    try:
        subprocess.run(command, check=True, timeout=60, stdin=subprocess.DEVNULL,
                       env={**os.environ, 'COMPOSE_ANSI': 'never'})
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f'Compose command did not exit within 60 seconds: {args}') from exc


def ready(api):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if request(api, '/health')['status'] == 'healthy':
                return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(1)
    raise RuntimeError(f'{api} did not recover')


def main():
    ready(A)
    ready(B)
    customer = str(uuid.uuid4())
    rule = 'recovery-' + customer
    cart = {'customer': customer, 'lines': [{'sku': 'A', 'price': 1000, 'quantity': 1}]}
    # This publishes a new active ruleset; use an isolated test stack.
    request(A, '/rules/publish', {'rules': [{'id': rule, 'type': 'once_30_days', 'amount': 200}]})
    original = request(A, '/quotes', cart)
    pending = request(B, '/quotes', cart)
    assert original['final_total'] == pending['final_total'] == 800
    order = request(A, '/redeem', {'quote_id': original['id']})
    assert order['claimed'] == [rule]
    try:
        compose('stop', 'api1')
        assert request(B, '/quotes', cart)['final_total'] == 1000
        assert request(B, f"/quotes/{original['id']}/replay") == original
        print('PASS: surviving replica serves quotes and replay', flush=True)
    finally:
        compose('start', 'api1')
    ready(A)
    compose('restart', 'api1', 'api2')
    ready(A)
    ready(B)
    for api in (A, B):
        assert request(api, f"/quotes/{original['id']}/replay") == original
        assert request(api, '/redeem', {'quote_id': original['id']}) == order
    print('PASS: replay and idempotent redemption after API restarts', flush=True)
    compose('restart', 'postgres')
    ready(A)
    ready(B)
    for api in (A, B):
        assert request(api, f"/quotes/{original['id']}/replay") == original
        assert request(api, '/redeem', {'quote_id': original['id']}) == order
    result = request(B, '/redeem', {'quote_id': pending['id']})
    assert result['claimed'] == [] and result['final_total'] == 1000
    for api in (A, B):
        assert request(api, '/quotes', cart)['final_total'] == 1000
    print('PASS: database restart preserves quotes, orders and customer claims', flush=True)
    print('Recovery checks passed', flush=True)


if __name__ == '__main__':
    main()
