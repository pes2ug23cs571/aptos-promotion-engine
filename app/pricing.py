"""Exact search over eligible promotion applications; money is integer cents."""

from itertools import combinations, product
import json


def allocate(amount, weights):
    total = sum(weights)

    if not 0 <= amount <= total:
        raise ValueError("invalid discount")

    if not total:
        return [0] * len(weights)
    if len(weights) == 1:
        return [amount]

    out = [amount * w // total for w in weights]

    order = sorted(
        range(len(weights)),
        key=lambda i: (amount * weights[i] % total, i),
        reverse=True
    )

    for i in order[:amount - sum(out)]:
        out[i] += 1

    return out


class CompiledRules(tuple):
    """Sorted immutable-version rule sequence (rule dictionaries are read-only by convention)."""
    def __new__(cls, rules):
        obj = super().__new__(cls, sorted(rules, key=lambda r: r["id"]))
        obj.needs_visits = any(r["type"] == "nth_visit" for r in obj)
        obj.cache_key = json.dumps(obj, sort_keys=True, separators=(",", ":"))
        return obj


def price(cart, rules, version=1, visits=0, blocked=()):
    if not isinstance(rules, CompiledRules):
        rules = CompiledRules(rules)

    # --------------------------------------------------
    # STEP 1: Expand cart lines into individual units
    # --------------------------------------------------

    units = []
    line_ids = []

    for line_index, line in enumerate(cart):
        for j in range(line["quantity"]):
            line_ids.append(line_index)
            units.append((
                line["sku"],
                line.get("category", ""),
                line["price"],
                f"{line['sku']}#{len(units) + 1}"
            ))

    prices = [u[2] for u in units]
    total = sum(prices)

    def discount_parts(rule, ids, amount, remaining):
        # Order discounts are apportioned to lines first, then units.
        if rule["type"] not in ("threshold", "nth_visit", "once_30_days"):
            return allocate(amount, [remaining[i] for i in ids])
        groups = {}
        for i in ids:
            groups.setdefault(line_ids[i], []).append(i)
        buckets = list(groups.values())
        shares = allocate(amount, [sum(remaining[i] for i in b) for b in buckets])
        by_unit = {}
        for bucket, share in zip(buckets, shares):
            by_unit.update(zip(bucket, allocate(share, [remaining[i] for i in bucket])))
        return [by_unit[i] for i in ids]

    # Build cart-unit indexes once instead of scanning units for every rule.
    by_sku, by_category, by_pair = {}, {}, {}
    for i, (sku, category, _, _) in enumerate(units):
        by_sku.setdefault(sku, []).append(i)
        by_category.setdefault(category, []).append(i)
        by_pair.setdefault((sku, category), []).append(i)
    all_ids = tuple(range(len(units)))
    blocked = set(blocked)
    candidates = []
    reasons = {}
    free_choices = {}
    free_units = {}

    # --------------------------------------------------
    # STEP 2: Generate eligible promotion candidates
    # --------------------------------------------------

    for r in rules:

        rid = r["id"]
        kind = r["type"]

        sku, category = r.get("sku"), r.get("category")
        if sku and category:
            eligible = tuple(by_pair.get((sku, category), ()))
        elif sku:
            eligible = tuple(by_sku.get(sku, ()))
        elif category:
            eligible = tuple(by_category.get(category, ()))
        else:
            eligible = all_ids

        # Customer limit validation
        if rid in blocked:
            reasons[rid] = "customer_limit"
            continue

        # Nth visit validation
        if kind == "nth_visit" and visits != r["nth"]:
            reasons[rid] = "visit_ineligible"
            continue

        # Order threshold validation
        if kind == "threshold" and total < r["threshold"]:
            reasons[rid] = "threshold_not_met"
            continue

        if kind in ("percentage", "fixed") and not eligible:
            reasons[rid] = "not_eligible"
            continue

        options = []

        # ----------------------------------------------
        # Promotion 1 and 2: Percentage and fixed discount
        # ----------------------------------------------

        if kind in ("percentage", "fixed"):

            for i in eligible:

                if kind == "percentage":
                    saving = prices[i] * r["percent"] // 100
                else:
                    saving = min(prices[i], r["amount"])

                options.append(((i,), saving))

        # ----------------------------------------------
        # Promotion 3: Buy X Get Y
        # Updated cheapest-free implementation
        # ----------------------------------------------

        elif kind == "bogo":
            buy = r.get("buy_sku")
            get = r.get("get_sku")
            x = r["x"]
            y = r["y"]

            if x <= 0 or y <= 0:
                raise ValueError("BOGO quantities must be positive")

            if buy or get:
                buy_pool = [
                    i for i in eligible
                    if not buy or units[i][0] == buy
                ]
                max_applications = len(buy_pool) // x

                # Generate combined applications with distinct free units.
                for count in range(1, max_applications + 1):
                    buy_count = count * x
                    free_count = count * y
                    for a in combinations(buy_pool, buy_count):
                        used = set(a)
                        get_pool = [
                            i for i in range(len(units))
                            if i not in used
                            and (not get or units[i][0] == get)
                        ]
                        if len(get_pool) < free_count:
                            continue
                        # A free unit must be cheapest among units still available
                        # when this application is selected. Keep alternatives for
                        # competing non-stackable promotions.
                        ordered = tuple(sorted(get_pool, key=lambda i: (prices[i], i)))
                        choices = (combinations(ordered, free_count) if not r.get("stackable", False)
                                   else [ordered[:free_count]])
                        for b in choices:
                            ids = tuple(sorted(a + b))
                            saving = sum(prices[i] for i in b)
                            options.append((ids, saving))
                            free_units.setdefault((rid, ids, saving), []).append((ordered, b))
                            if not r.get("stackable", False):
                                free_choices.setdefault((rid, ids, saving), []).append((ordered, b))
            else:
                for a in combinations(eligible, x + y):
                    cheapest = sorted(a, key=lambda i: (prices[i], i))[:y]
                    saving = sum(prices[i] for i in cheapest)
                    options.append((a, saving))
                    free_units.setdefault((rid, a, saving), []).append((tuple(cheapest), tuple(cheapest)))

        # ----------------------------------------------
        # Promotion 4: Bundle pricing
        # ----------------------------------------------

        elif kind == "bundle":

            pools = [
                tuple(
                    i for i, u in enumerate(units)
                    if u[0] == sku
                )
                for sku in r["items"]
            ]

            valid_bundles = set(
                tuple(sorted(a))
                for a in product(*pools)
                if len(set(a)) == len(a)
            )

            for a in valid_bundles:

                saving = max(
                    0,
                    sum(prices[i] for i in a)
                    - r["bundle_price"]
                )

                options.append((a, saving))

        # ----------------------------------------------
        # Promotions 5, 6 and 7:
        # Threshold, Nth visit and Once in 30 days
        # ----------------------------------------------

        elif kind in (
            "threshold",
            "nth_visit",
            "once_30_days"
        ):

            options = [
                (
                    tuple(range(len(units))),
                    min(total, r["amount"])
                )
            ]

        else:
            raise ValueError("unknown rule type")

        # Remove duplicate candidates and zero discounts.
        before = len(candidates)
        for ids, saving in sorted(set(options)):

            if saving:
                candidates.append((r, ids, saving))

        if len(candidates) == before:
            reasons[rid] = "not_eligible"

    def application(rule, ids, nominal, remaining, mask):
        if rule['type'] != 'bogo':
            actual = min(nominal, sum(remaining[i] for i in ids))
            return actual, discount_parts(rule, ids, actual, remaining)
        choices = free_units[(rule['id'], ids, nominal)]
        valid = [free for pool, free in choices
                 if rule.get('stackable', False) or
                 tuple(i for i in pool if not mask & (1 << i))[:len(free)] == free]
        if not valid:
            return 0, [0] * len(ids)
        free = min(valid, key=lambda f: (-sum(remaining[i] for i in f), f))
        parts = [remaining[i] if i in free else 0 for i in ids]
        return sum(parts), parts

    # --------------------------------------------------
    # STEP 3: Sort promotion candidates
    # --------------------------------------------------

    candidates.sort(
        key=lambda c: (
            -c[2],
            -c[0].get("priority", 0),
            c[0]["id"],
            c[1]
        )
    )

    # --------------------------------------------------
    # STEP 4: Calculate Branch and Bound upper bounds
    # --------------------------------------------------

    suffix = [0] * (len(candidates) + 1)

    for i in range(len(candidates) - 1, -1, -1):

        suffix[i] = (
            suffix[i + 1] + candidates[i][2]
        )

    best = -1
    best_key = None
    chosen = []

    # --------------------------------------------------
    # STEP 5: Iterative DFS / Backtracking
    # --------------------------------------------------

    # State:
    # position, saving, used-unit mask,
    # exclusivity groups, selected candidates,
    # remaining unit prices

    # Use the fast subset search when order cannot affect eligibility or savings.
    # Otherwise enumerate application orders, memoizing equivalent states.
    candidate_bits = [sum(1 << i for i in ids) for _, ids, _ in candidates]
    order_sensitive = bool(free_choices) or any(
        r.get("stackable", False) and any(j != k and candidate_bits[j] & candidate_bits[k]
                                         for k in range(len(candidates)))
        for j, (r, _, _) in enumerate(candidates))
    if order_sensitive:
        pending = [(0, 0, {}, (), tuple(prices))]
        seen = set()
        while pending:
            taken, mask, groups, selected, remaining = pending.pop()
            state = (taken, remaining)
            if state in seen:
                continue
            seen.add(state)
            saving = total - sum(remaining)
            key = tuple(sorted((-candidates[j][0].get("priority", 0), candidates[j][0]["id"], candidates[j][1]) for j in selected))
            if saving > best or (saving == best and (best_key is None or key < best_key)):
                best, best_key, chosen = saving, key, selected
            if saving == total:
                continue
            for j in reversed(range(len(candidates))):
                if taken & (1 << j):
                    continue
                r, ids, nominal = candidates[j]
                bits = candidate_bits[j]
                nonstack = not r.get("stackable", False)
                group = r.get("group")
                if nonstack and mask & bits:
                    continue
                if group in groups and groups[group] != r["id"]:
                    continue
                # Do not reuse a unit in multiple applications of the same rule.
                if any(candidates[k][0]["id"] == r["id"] and candidate_bits[k] & bits for k in selected):
                    continue
                choices = free_choices.get((r["id"], ids, nominal))
                if choices and not any(tuple(i for i in pool if not mask & (1 << i))[:len(free)] == free for pool, free in choices):
                    continue
                actual, parts = application(r, ids, nominal, remaining, mask)
                if not actual:
                    continue
                rem = list(remaining)
                for i, d in zip(ids, parts):
                    rem[i] -= d
                pending.append((taken | (1 << j), mask | bits if nonstack else mask,
                                {**groups, **({group: r["id"]} if group else {})},
                                selected + (j,), tuple(rem)))
    else:
        stack = [
            (0, 0, 0, {}, (), tuple(prices))
        ]

        while stack:

            (
                pos,
                saving,
                mask,
                groups,
                selected,
                remaining
            ) = stack.pop()

            # ----------------------------------------------
            # Branch and Bound pruning
            # ----------------------------------------------

            if min(total, saving + suffix[pos]) < best:
                continue

            # ----------------------------------------------
            # Base case: All candidates have been considered
            # ----------------------------------------------

            if pos == len(candidates):

                key = tuple(
                    sorted(
                        (
                            -candidates[j][0].get("priority", 0),
                            candidates[j][0]["id"],
                            candidates[j][1]
                        )
                        for j in selected
                    )
                )

                # Select maximum saving.
                # Resolve ties deterministically.
                if saving > best or (
                    saving == best
                    and (
                        best_key is None
                        or key < best_key
                    )
                ):

                    best = saving
                    best_key = key
                    chosen = selected

                continue

            r, ids, nominal = candidates[pos]

            group = r.get("group")

            # Bitmask representing the units used by this promotion.
            bits = sum(1 << i for i in ids)

            nonstack = not r.get("stackable", False)

            # ----------------------------------------------
            # Decision 1: Skip current promotion
            # ----------------------------------------------

            stack.append((
                pos + 1,
                saving,
                mask,
                groups,
                selected,
                remaining
            ))

            # ----------------------------------------------
            # Decision 2: Apply current promotion
            # ----------------------------------------------

            # Prevent overlapping non-stackable promotions.
            if nonstack and mask & bits:
                continue

            # Enforce exclusivity groups.
            if (
                group
                and group in groups
                and groups[group] != r["id"]
            ):
                continue

            # Prevent discounts exceeding remaining prices.
            actual, parts = application(r, ids, nominal, remaining, mask)

            if not actual:
                continue

            # Allocate the discount across selected units.

            rem = list(remaining)

            for i, d in zip(ids, parts):
                rem[i] -= d

            updated_groups = {
                **groups,
                **({group: r["id"]} if group else {})
            }

            updated_mask = (
                mask | bits if nonstack else mask
            )

            stack.append((
                pos + 1,
                saving + actual,
                updated_mask,
                updated_groups,
                selected + (pos,),
                tuple(rem)
            ))

    # --------------------------------------------------
    # STEP 6: Reconstruct optimal promotion selection
    # --------------------------------------------------

    remaining = prices[:]

    applied = []
    selected_rules = set()
    groups = {}

    mask = 0
    for j in chosen:

        r, ids, nominal = candidates[j]

        actual, parts = application(r, ids, nominal, remaining, mask)
        if not r.get("stackable", False):
            mask |= candidate_bits[j]

        for i, d in zip(ids, parts):
            remaining[i] -= d

        applied.append({
            "rule": r["id"],
            "units": [
                units[i][3] for i in ids
            ],
            "saving": actual
        })

        selected_rules.add(r["id"])

        if r.get("group"):
            groups[r["group"]] = r["id"]

    # --------------------------------------------------
    # STEP 7: Generate rejected promotion explanations
    # --------------------------------------------------

    rejected = []

    for r in rules:

        if r["id"] in selected_rules:
            continue

        group = r.get("group")

        if r["id"] in reasons:

            reason = reasons[r["id"]]

        elif group in groups:

            reason = "exclusive_with " + groups[group]

        else:

            reason = "worse_total"

        rejected.append({
            "rule": r["id"],
            "reason": reason
        })

    # --------------------------------------------------
    # STEP 8: Calculate individual line totals
    # --------------------------------------------------

    lines = []
    offset = 0

    for line in cart:

        n = line["quantity"]

        paid = sum(
            remaining[offset:offset + n]
        )

        original = n * line["price"]

        lines.append({
            "sku": line["sku"],
            "original": original,
            "discount": original - paid,
            "paid": paid,
            "unit_paid": remaining[offset:offset + n]
        })

        offset += n

    # --------------------------------------------------
    # STEP 9: Return final pricing result
    # --------------------------------------------------

    return {
        "original_total": total,
        "discount": best,
        "final_total": total - best,
        "lines": lines,
        "trace": {
            "version": version,
            "applied": applied,
            "rejected": rejected
        }
    }
