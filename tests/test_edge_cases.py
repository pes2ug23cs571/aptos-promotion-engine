
from app.pricing import price


def test_bogo_cheapest_free():
    cart = [
        {"sku": "shirt", "price": 2000, "quantity": 2},
        {"sku": "cap", "price": 500, "quantity": 1},
        {"sku": "cap", "price": 1500, "quantity": 1},
    ]

    rules = [
        {
            "id": "BOGO",
            "type": "bogo",
            "buy_sku": "shirt",
            "get_sku": "cap",
            "x": 2,
            "y": 1,
        }
    ]

    result = price(cart, rules)

    assert result["original_total"] == 6000
    assert result["discount"] == 500
    assert result["final_total"] == 5500


def test_bogo_insufficient_buy_quantity():
    cart = [
        {"sku": "shirt", "price": 2000, "quantity": 1},
        {"sku": "cap", "price": 1000, "quantity": 1},
    ]

    rules = [
        {
            "id": "BOGO",
            "type": "bogo",
            "buy_sku": "shirt",
            "get_sku": "cap",
            "x": 2,
            "y": 1,
        }
    ]

    result = price(cart, rules)

    assert result["discount"] == 0
    assert result["final_total"] == 3000


def test_bogo_insufficient_free_quantity():
    cart = [
        {"sku": "shirt", "price": 2000, "quantity": 2}
    ]

    rules = [
        {
            "id": "BOGO",
            "type": "bogo",
            "buy_sku": "shirt",
            "get_sku": "cap",
            "x": 2,
            "y": 1,
        }
    ]

    result = price(cart, rules)

    assert result["discount"] == 0
    assert result["final_total"] == 4000


def test_fixed_discount_cannot_exceed_price():
    cart = [
        {"sku": "shirt", "price": 500, "quantity": 1}
    ]

    rules = [
        {
            "id": "FIXED",
            "type": "fixed",
            "sku": "shirt",
            "amount": 1000,
        }
    ]

    result = price(cart, rules)

    assert result["discount"] == 500
    assert result["final_total"] == 0


def test_category_percentage_discount():
    cart = [
        {
            "sku": "shirt",
            "category": "clothing",
            "price": 2000,
            "quantity": 1,
        },
        {
            "sku": "cap",
            "category": "accessories",
            "price": 1000,
            "quantity": 1,
        },
    ]

    rules = [
        {
            "id": "CATEGORY",
            "type": "percentage",
            "category": "clothing",
            "percent": 25,
        }
    ]

    result = price(cart, rules)

    assert result["discount"] == 500
    assert result["final_total"] == 2500


def test_empty_cart():
    result = price([], [])

    assert result["original_total"] == 0
    assert result["discount"] == 0
    assert result["final_total"] == 0


def test_no_applicable_promotions():
    cart = [
        {"sku": "shirt", "price": 2000, "quantity": 1}
    ]

    rules = [
        {
            "id": "CAP",
            "type": "percentage",
            "sku": "cap",
            "percent": 50,
        }
    ]

    result = price(cart, rules)

    assert result["discount"] == 0
    assert result["final_total"] == 2000

def test_repeated_bogo_applications():
    cart = [
        {
            "sku": "shirt",
            "price": 2000,
            "quantity": 4,
        },
        {
            "sku": "cap",
            "price": 1000,
            "quantity": 2,
        },
    ]

    rules = [
        {
            "id": "BOGO",
            "type": "bogo",
            "buy_sku": "shirt",
            "get_sku": "cap",
            "x": 2,
            "y": 1,
        }
    ]

    result = price(cart, rules)

    assert result["original_total"] == 10000
    assert result["discount"] == 2000
    assert result["final_total"] == 8000