
import os
import uuid

import httpx
import pytest


API1 = os.getenv("API1_URL", "http://localhost:8001")
API2 = os.getenv("API2_URL", "http://localhost:8002")

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1",
    reason="Requires running Docker Compose services",
)


def publish(rules):
    response = httpx.post(
        f"{API1}/rules/publish",
        json={"rules": rules},
        timeout=15,
    )
    response.raise_for_status()
    return response.json()["version"]


def quote(api, cart):
    response = httpx.post(
        f"{api}/quotes",
        json=cart,
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


def without_id(result):
    return {
        key: value
        for key, value in result.items()
        if key != "id"
    }


def test_both_replicas_healthy():
    for api in [API1, API2]:
        response = httpx.get(
            f"{api}/health",
            timeout=10,
        )
        assert response.status_code == 200


def test_pricing_consistency_and_replay():
    cart = {
        "customer": str(uuid.uuid4()),
        "visits": 1,
        "lines": [
            {
                "sku": "shirt",
                "price": 2000,
                "quantity": 2,
            },
            {
                "sku": "cap",
                "price": 1000,
                "quantity": 1,
            },
        ],
    }

    version_old = publish([
        {
            "id": "X",
            "type": "bogo",
            "buy_sku": "shirt",
            "get_sku": "cap",
            "x": 2,
            "y": 1,
        },
        {
            "id": "Y",
            "type": "percentage",
            "sku": "shirt",
            "percent": 40,
        },
    ])

    first = quote(API1, cart)
    second = quote(API2, cart)

    assert first["original_total"] == 5000
    assert first["discount"] == 1600
    assert first["final_total"] == 3400
    assert first["trace"]["version"] == version_old

    assert {
        item["rule"]
        for item in first["trace"]["applied"]
    } == {"Y"}

    assert {
        "rule": "X",
        "reason": "worse_total",
    } in first["trace"]["rejected"]

    assert sum(
        line["paid"] for line in first["lines"]
    ) == first["final_total"]

    assert first["id"] != second["id"]
    assert without_id(first) == without_id(second)

    version_new = publish([
        {
            "id": "Y",
            "type": "percentage",
            "sku": "shirt",
            "percent": 10,
        }
    ])

    assert version_new > version_old

    new_quote = quote(API2, cart)

    assert new_quote["original_total"] == 5000
    assert new_quote["discount"] == 400
    assert new_quote["final_total"] == 4600
    assert new_quote["trace"]["version"] == version_new

    for api in [API1, API2]:
        response = httpx.get(
            f"{api}/quotes/{first['id']}/replay",
            timeout=15,
        )

        response.raise_for_status()
        replay = response.json()

        assert replay == first
        assert replay["final_total"] == 3400
        assert replay["trace"]["version"] == version_old
