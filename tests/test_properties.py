"""Reproducible randomized properties; no additional dependencies."""
import random
from itertools import product
from app.pricing import allocate, price


def test_random_exact_allocation():
    rng = random.Random(1301)
    for _ in range(1000):
        weights = [rng.randrange(10001) for _ in range(rng.randint(1, 30))]
        amount = rng.randint(0, sum(weights))
        shares = allocate(amount, weights)
        assert sum(shares) == amount
        assert all(0 <= s <= w for s, w in zip(shares, weights))
        assert shares == allocate(amount, weights)


def test_random_cart_invariants():
    rng = random.Random(1302)
    for _ in range(150):
        cart = [{'sku': f'p{i}', 'category': 'c', 'price': rng.randint(0, 2000), 'quantity': rng.randint(1, 2)} for i in range(3)]
        rules = [{'id': 'a', 'type': 'percentage', 'sku': 'p0', 'percent': rng.randint(1, 100), 'group': 'g'},
                 {'id': 'b', 'type': 'fixed', 'sku': 'p1', 'amount': rng.randint(1, 2500), 'group': 'g'},
                 {'id': 'c', 'type': 'bundle', 'items': ['p0', 'p2'], 'bundle_price': rng.randint(0, 3000)},
                 {'id': 'd', 'type': 'threshold', 'threshold': rng.randint(0, 3000), 'amount': rng.randint(1, 2500)}]
        result = price(cart, rules)
        assert result == price(cart, list(reversed(rules)))
        assert result['original_total'] == sum(l['price'] * l['quantity'] for l in cart)
        assert result['discount'] == sum(l['discount'] for l in result['lines'])
        assert result['final_total'] == sum(l['paid'] for l in result['lines'])
        assert result['original_total'] == result['discount'] + result['final_total']
        used = set()
        applied = result['trace']['applied']
        assert sum(a['saving'] for a in applied) == result['discount']
        for a in applied:
            assert not used.intersection(a['units'])
            used.update(a['units'])
        assert len({'a', 'b'}.intersection(a['rule'] for a in applied)) <= 1
        for line, original in zip(result['lines'], cart):
            assert len(line['unit_paid']) == original['quantity']
            assert all(0 <= p <= original['price'] for p in line['unit_paid'])
            assert sum(line['unit_paid']) == line['paid']
            assert line['original'] == line['paid'] + line['discount']


def test_random_optimizer_against_independent_oracle():
    rng = random.Random(1303)
    for _ in range(200):
        prices = [rng.randint(0, 1000) for _ in range(3)]
        cart = [{'sku': f'p{i}', 'price': p, 'quantity': 1} for i, p in enumerate(prices)]
        pct = rng.randint(1, 100)
        fixed = rng.randint(1, 1200)
        bundle = rng.randint(0, 2000)
        rules = [{'id': 'a', 'type': 'percentage', 'sku': 'p0', 'percent': pct},
                 {'id': 'b', 'type': 'fixed', 'sku': 'p1', 'amount': fixed},
                 {'id': 'c', 'type': 'bundle', 'items': ['p0', 'p1'], 'bundle_price': bundle}]
        # Independently enumerate the eight possible rule subsets.
        options = [({0}, prices[0]*pct//100), ({1}, min(prices[1], fixed)), ({0, 1}, max(0, prices[0]+prices[1]-bundle))]
        best = 0
        for flags in product((False, True), repeat=3):
            used, saving = set(), 0
            for flag, (units, value) in zip(flags, options):
                if not flag:
                    continue
                if used & units:
                    break
                used.update(units)
                saving += value
            else:
                best = max(best, saving)
        assert price(cart, rules)['final_total'] == sum(prices) - best
