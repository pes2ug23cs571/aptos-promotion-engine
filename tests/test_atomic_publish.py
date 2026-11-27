
import os
import uuid
import asyncio

import httpx
import pytest

API1 = os.getenv("API1_URL", "http://localhost:8001")
API2 = os.getenv("API2_URL", "http://localhost:8002")

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="Requires Docker Compose services"
)


def rules(percent):
    return [
        {
            "id": "PROMO_A",
            "type": "percentage",
            "sku": "A",
            "percent": percent
        },
        {
            "id": "PROMO_B",
            "type": "percentage",
            "sku": "B",
            "percent": percent
        }
    ]


def cart():
    return {
        "customer": str(uuid.uuid4()),
        "visits": 1,
        "lines": [
            {"sku": "A", "price": 1000, "quantity": 1},
            {"sku": "B", "price": 1000, "quantity": 1}
        ]
    }


async def publish(client, api, percent):
    response = await client.post(
        f"{api}/rules/publish",
        json={"rules": rules(percent)}
    )
    response.raise_for_status()
    return response.json()["version"]


async def quote(client, api, body):
    response = await client.post(
        f"{api}/quotes", json=body
    )
    response.raise_for_status()
    return response.json()


def test_atomic_publish_and_historical_replay():

    async def run():
        limits = httpx.Limits(
            max_connections=32,
            max_keepalive_connections=32
        )

        async with httpx.AsyncClient(
            timeout=60, limits=limits
        ) as client:

            body = cart()

            old_version = await publish(client, API1, 20)

            first = await quote(client, API1, body)
            assert first["final_total"] == 1600

            started = asyncio.Event()

            async def worker(index):
                api = API1 if index % 2 == 0 else API2
                results = []

                for iteration in range(10):
                    if iteration == 0:
                        started.set()

                    result = await quote(client, api, body)
                    results.append(result)

                return results

            workers = [
                asyncio.create_task(worker(i))
                for i in range(20)
            ]

            await started.wait()

            new_version = await publish(client, API2, 40)

            batches = await asyncio.gather(*workers)
            results = [
                result
                for batch in batches
                for result in batch
            ]

            expected = {
                old_version: 1600,
                new_version: 1200
            }

            for result in results:
                version = result["trace"]["version"]
                assert version in expected
                assert result["final_total"] == expected[version]

                expected_paid = expected[version] // 2

                assert all(
                    line["paid"] == expected_paid
                    for line in result["lines"]
                )

            for api in (API1, API2):
                latest = await quote(client, api, body)

                assert latest["trace"]["version"] == new_version
                assert latest["final_total"] == 1200

            async def replay(index, original):
                api = API1 if index % 2 == 0 else API2

                response = await client.get(
                    f"{api}/quotes/{original['id']}/replay"
                )
                response.raise_for_status()

                assert response.json() == original

            await asyncio.gather(*[
                replay(i, result)
                for i, result in enumerate(results)
            ])

            await replay(0, first)

    asyncio.run(run())


def test_1000_deterministic_quotes():

    async def run():
        limits = httpx.Limits(max_connections=32)

        async with httpx.AsyncClient(
            timeout=60, limits=limits
        ) as client:

            version = await publish(client, API1, 25)
            body = cart()

            reference = await quote(client, API1, body)
            reference.pop("id")

            async def check(index):
                api = API1 if index % 2 == 0 else API2

                result = await quote(client, api, body)
                result.pop("id")

                assert result == reference
                assert result["trace"]["version"] == version
                assert result["final_total"] == 1500

            for start in range(0, 1000, 32):
                await asyncio.gather(*[
                    check(i)
                    for i in range(
                        start, min(start + 32, 1000)
                    )
                ])

    asyncio.run(run())


def test_concurrent_rule_publication():

    async def run():
        async with httpx.AsyncClient(timeout=60) as client:

            versions = await asyncio.gather(*[
                publish(
                    client,
                    API1 if i % 2 == 0 else API2,
                    i + 1
                )
                for i in range(10)
            ])

            assert len(set(versions)) == 10

            latest_version = max(versions)
            latest_percent = versions.index(latest_version) + 1

            expected_total = 2000 - latest_percent * 20

            for api in (API1, API2):
                result = await quote(client, api, cart())

                assert result["trace"]["version"] == latest_version
                assert result["final_total"] == expected_total

    asyncio.run(run())
