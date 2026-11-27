"""Validate promotion definitions before publishing a version."""


def validate_rules(rules):
    seen = set()
    for index, rule in enumerate(rules):
        def fail(message):
            raise ValueError(f"Rule {index + 1}: {message}")

        def string(key):
            value = rule.get(key)
            if not isinstance(value, str) or not value.strip():
                fail(f"{key} must be a non-empty string")
            return value

        def integer(key, minimum=0, maximum=None):
            value = rule.get(key)
            if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
                fail(f"invalid {key}")

        rid = string('id')
        if rid in seen:
            fail('duplicate rule ID')
        seen.add(rid)
        kind = string('type')
        for key in ('sku', 'category', 'group', 'buy_sku', 'get_sku'):
            if key in rule:
                string(key)
        if 'priority' in rule and type(rule['priority']) is not int:
            fail('priority must be an integer')
        if 'stackable' in rule and type(rule['stackable']) is not bool:
            fail('stackable must be a boolean')
        if kind == 'percentage':
            integer('percent', 0, 100)
        elif kind in ('fixed', 'once_30_days'):
            integer('amount')
        elif kind == 'threshold':
            integer('threshold')
            integer('amount')
        elif kind == 'nth_visit':
            integer('nth', 1)
            integer('amount')
        elif kind == 'bogo':
            integer('x', 1)
            integer('y', 1)
        elif kind == 'bundle':
            items = rule.get('items')
            if not isinstance(items, list) or not items or any(not isinstance(s, str) or not s.strip() for s in items):
                fail('items must be a non-empty list of SKU strings')
            integer('bundle_price')
        else:
            fail('unknown promotion type')
