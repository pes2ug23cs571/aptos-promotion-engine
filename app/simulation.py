"""Counterfactual pricing of completed orders, without live state changes."""
from datetime import timedelta, timezone
from app.pricing import price, CompiledRules


def simulate(rows, rules, prior_claims=(), prior_visits=()):
    rules = CompiledRules(rules)
    restricted = {r['id'] for r in rules if r['type'] == 'once_30_days'}
    claims = {(customer, rid): at for customer, rid, at in prior_claims}
    visits_by_month = {(customer, year, month): count
                       for customer, year, month, count in prior_visits}
    details = []
    for qid, at, ctx, actual in sorted(rows, key=lambda row: (row[1], row[0])):
        customer = ctx['customer']
        blocked = [rid for rid in restricted if (customer, rid) in claims
                   and claims[customer, rid] > at - timedelta(days=30)]
        utc = at.astimezone(timezone.utc)
        key = (customer, utc.year, utc.month)
        visits = visits_by_month.get(key, 0) + 1
        visits_by_month[key] = visits
        draft = price(ctx['cart'], rules, version=0, visits=visits, blocked=blocked)
        for rid in restricted & {a['rule'] for a in draft['trace']['applied']}:
            claims[customer, rid] = at
        details.append({'quote_id': qid, 'redeemed_at': at.isoformat(),
                        'actual_total': actual['final_total'], 'draft_total': draft['final_total'],
                        'difference': draft['final_total'] - actual['final_total'],
                        'trace': draft['trace']})
    actual_total = sum(d['actual_total'] for d in details)
    draft_total = sum(d['draft_total'] for d in details)
    return {'order_count': len(details), 'actual_total': actual_total,
            'draft_total': draft_total, 'difference': draft_total - actual_total,
            'orders': details}
