"""Two-process open-loop benchmark; run with python -m harness.load_test_multi."""
import asyncio
import math
import multiprocessing as mp
import os
import time
from concurrent.futures import ProcessPoolExecutor

import httpx
from harness.invariant_checker import check


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def worker(parity, rate, start, cart, base, other):
    async def run():
        async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=50, max_keepalive_connections=50)) as client:
            async def quote(i):
                intended = start + i / rate
                began = time.perf_counter()
                response = await client.post((base if i % 2 else other) + '/quotes', json=cart)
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
    rules = [{'id': f'r{i}', 'type': 'fixed', 'sku': f'irrelevant{i}', 'amount': 1} for i in range(499)] + [{'id': 'offer', 'type': 'once_30_days', 'amount': 100}]
    cart = {'customer': f'load-{time.time_ns()}', 'lines': [{'sku': f'p{i}', 'price': 1000, 'quantity': 1} for i in range(30)]}
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=100, max_keepalive_connections=100)) as client:
        response = await client.post(base+'/rules/publish', json={'rules': rules})
        response.raise_for_status()
        old = response.json()['version']
        async def publish(start):
            await asyncio.sleep(max(0, start+500/rate-time.perf_counter()))
            response = await client.post(other+'/rules/publish', json={'rules': [*rules[:-1], {**rules[-1], 'amount': 200}]})
            response.raise_for_status()
            return response.json()['version']
        with ProcessPoolExecutor(max_workers=2, mp_context=mp.get_context('spawn')) as pool:
            # Allow worker startup before the common intended arrival time.
            start = time.perf_counter()+3
            loop = asyncio.get_running_loop()
            jobs = [loop.run_in_executor(pool, worker, i, rate, start, cart, base, other) for i in range(2)]
            first, second, new = await asyncio.gather(*jobs, publish(start))
        rows = sorted(first+second)
        assert [row[0] for row in rows] == list(range(1000))
        elapsed = max(row[2] for row in rows)-start
        latency = p95([row[1] for row in rows])
        achieved = len(rows)/elapsed
        print('offered rps', rate, 'p95 ms', latency, 'achieved rps', achieved)
        print('Two processes; latency includes scheduling delay; throughput includes drain time')
        stages = {}
        references = {}
        for _, _, _, q, timings in rows:
            for name, value in timings.items():
                stages.setdefault(name, []).append(value)
            v = q['trace']['version']
            assert v in (old, new)
            assert q['final_total'] == 30000-(100 if v == old else 200)
            assert q['trace'] == references.setdefault(v, q['trace'])
        for name, values in stages.items():
            print(name, 'p95 ms', p95(values))
        assert set(references) == {old, new}, 'Both versions must be observed'
        print('Mid-load publication checks passed')
        async def redeem(i):
            response = await client.post((base if i%2 else other)+'/redeem', json={'quote_id': rows[i][3]['id']})
            response.raise_for_status()
            return response.json()
        results = await asyncio.gather(*(redeem(i) for i in range(200)), return_exceptions=True)
        failures = [r for r in results if isinstance(r, Exception)]
        if failures:
            raise RuntimeError(f'Redemption: {len(failures)} failures; first: {failures[0]!r}')
        assert sum(bool(r['claimed']) for r in results) == 1
        (await client.post(base+'/rules/publish', json={'rules': []})).raise_for_status()
        for _, _, _, q, _ in rows[:200]:
            response = await client.get(base+'/quotes/'+q['id']+'/replay')
            response.raise_for_status()
            assert response.json() == q
        print('Redemption and replay checks passed')
        print('Performance target:', 'PASS' if rate >= 200 and achieved >= 200 and latency < 50 else 'NOT MET')


if __name__ == '__main__':
    asyncio.run(main())
