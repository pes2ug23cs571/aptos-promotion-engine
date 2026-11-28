"""Diverse two-process benchmark with independently calculated optimal totals."""
import asyncio
import math
import multiprocessing as mp
import os
import time
from concurrent.futures import ProcessPoolExecutor

import httpx
from harness.invariant_checker import check


def make_rules(saving):
    rules = []
    for g in range(8):
        for name, items, discount in [('largest', 'ab', 900), ('left', 'ac', saving), ('right', 'bd', saving)]:
            rules.append({'id': f'{name}-{g}', 'type': 'bundle',
                          'items': [f'{g}-{s}' for s in items],
                          'bundle_price': 2000-discount})
    rules.extend({'id': f'irrelevant-{i}', 'type': 'fixed', 'sku': f'absent-{i}', 'amount': 1}
                 for i in range(476))
    return rules


def make_cart(i, run_id):
    g = i % 8
    lines = [{'sku': f'{g}-{s}', 'price': 1000, 'quantity': 1} for s in 'abcd']
    lines.extend({'sku': f'filler-{j}', 'price': 1000+i+j, 'quantity': 1} for j in range(26))
    return {'customer': f'diverse-{run_id}-{i}', 'lines': lines}


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def worker(parity, rate, start, run_id, base, other):
    async def run():
        async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=50, max_keepalive_connections=50)) as client:
            async def quote(i):
                intended = start + i / rate
                began = time.perf_counter()
                response = await client.post((base if i % 2 else other) + '/quotes', json=make_cart(i, run_id))
                received = time.perf_counter()
                response.raise_for_status()
                result = response.json()
                check(result)
                ended = time.perf_counter()
                stages = {'client_schedule': (began-intended)*1000,
                          'client_http': (received-began)*1000,
                          'client_parse_check': (ended-received)*1000}
                for entry in response.headers.get('Server-Timing', '').split(', '):
                    if ';dur=' in entry:
                        name, value = entry.split(';dur=')
                        stages[name] = float(value)
                return i, (ended-intended)*1000, ended, result, stages
            tasks = []
            for i in range(parity, 1000, 2):
                await asyncio.sleep(max(0, start+i/rate-time.perf_counter()))
                tasks.append(asyncio.create_task(quote(i)))
            return await asyncio.gather(*tasks)
    return asyncio.run(run())


async def main():
    rate = float(os.getenv('OFFERED_RPS', '200'))
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError('OFFERED_RPS must be finite and positive')
    base = os.getenv('API1_URL', 'http://localhost:8001')
    other = os.getenv('API2_URL', 'http://localhost:8002')
    rules = make_rules(600)
    run_id = str(time.time_ns())
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=100, max_keepalive_connections=100)) as client:
        response = await client.post(base+'/rules/publish', json={'rules': rules})
        response.raise_for_status()
        old = response.json()['version']
        async def publish(start):
            await asyncio.sleep(max(0, start+500/rate-time.perf_counter()))
            response = await client.post(other+'/rules/publish', json={'rules': make_rules(700)})
            response.raise_for_status()
            return response.json()['version']
        with ProcessPoolExecutor(max_workers=2, mp_context=mp.get_context('spawn')) as pool:
            # Allow worker startup before the common intended arrival time.
            start = time.perf_counter()+3
            loop = asyncio.get_running_loop()
            jobs = [loop.run_in_executor(pool, worker, i, rate, start, run_id, base, other) for i in range(2)]
            first, second, new = await asyncio.gather(*jobs, publish(start))
        rows = sorted(first+second)
        assert [row[0] for row in rows] == list(range(1000))
        elapsed = max(row[2] for row in rows)-start
        latency = p95([row[1] for row in rows])
        achieved = len(rows)/elapsed
        print('offered rps', rate, 'p95 ms', latency, 'achieved rps', achieved)
        print('Two processes; latency includes scheduling delay; throughput includes drain time')
        stages = {}
        versions = set()
        for i, _, _, q, timings in rows:
            for name, value in timings.items():
                stages.setdefault(name, []).append(value)
            v = q['trace']['version']
            assert v in (old, new)
            versions.add(v)
            original = sum(line['price'] for line in make_cart(i, run_id)['lines'])
            assert q['final_total'] == original - (1200 if v == old else 1400)
            assert {a['rule'] for a in q['trace']['applied']} == {f'left-{i%8}', f'right-{i%8}'}
        for name, values in stages.items():
            print(name, 'p95 ms', p95(values))
        assert versions == {old, new}, 'Both versions must be observed'
        print('Mid-load publication and independent optimum checks passed')
        (await client.post(base+'/rules/publish', json={'rules': []})).raise_for_status()
        for i, _, _, q, _ in rows[:200]:
            response = await client.get((base if i%2 else other)+'/quotes/'+q['id']+'/replay')
            response.raise_for_status()
            assert response.json() == q
        print('Historical replay checks passed')
        print('Performance target:', 'PASS' if rate >= 200 and achieved >= 200 and latency < 50 else 'NOT MET')


if __name__ == '__main__':
    asyncio.run(main())
