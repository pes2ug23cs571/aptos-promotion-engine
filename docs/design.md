# P3 — Promotion Engine Design Document

The assessment requires the design document to reflect the candidate's own reasoning. Review these implementation-grounded notes, revise them in your own words and remove this draft notice before submitting.

## Assumptions and components

Integer minor units; stable rule IDs across versions; UTC calendar months; a visit is a completed order plus the prospective order. Threshold eligibility uses the original cart total. Cart prices are supplied by the caller in this prototype. Quotes do not reserve offers; redemption may change the price if eligibility changes.

```text
             Clients / load harness
                  /          \
          FastAPI :8001    FastAPI :8002
          pools + caches   pools + caches
          pure optimizer   pure optimizer
                  \          /
                 PostgreSQL 16
         versions / quotes / claims / orders / refunds
```

Both replicas use one authoritative database. Immutable rule versions are cached locally (32 versions); deterministic encoded payloads are cached locally (256 entries) using version, cart, visit count, blocked rules and rule content. Current version and eligibility are read from PostgreSQL, not inferred from cache.

## Data model and consistency

`versions(id, rules)` stores immutable JSON rule sets. `quotes(id, version, context, result)` stores cart, eligibility and optimizer revision. `claims(customer, rule, claimed_at)` has a composite primary key. `orders(quote_id, result, redeemed_at)` uses quote ID as its primary key. `refunds(quote_id, line, quantity, amount)` records returned units. Foreign keys link quotes to versions and orders/refunds to their parent records.

Publication takes a transaction advisory lock and inserts one complete version; readers see a committed version, never a partially published set. Replay uses stored inputs and the corresponding optimizer revision. Quote eligibility is advisory, not a reservation; reads share a repeatable-read snapshot, released before pricing. Redemption takes a transaction-scoped customer lock, checks current claims and visits, reprices using the quote version, and commits claims and order together. Repeating a redemption returns the existing order. Abandoned quotes consume no claim. Refunds lock the order row before checking remaining units and inserting the refund.

## Best-price search and exact money

Expand lines into units; index by SKU/category; generate eligible promotion applications. Use bitmasks for non-stackable unit conflicts, exclusivity constraints and branch-and-bound with an optimistic remaining-saving bound. Compare valid outcomes by total saving and deterministic priority/rule ordering. Greedy can miss two compatible smaller promotions that beat one large promotion. BOGO free units receive the direct discount; historical optimizer revisions remain available for replay. Order discounts are allocated proportionally to lines and then units using integer largest remainder, with ties favoring later indices. Store paid unit values for refunds.

The pure optimizer has no I/O. Pools, immutable-version caching, bounded payload caching and an optimized HTTP runtime reduce overhead. Quote persistence and eligibility reads remain synchronous dependencies of the HTTP response. Exact search is exponential in the worst case; cold misses still enumerate candidates. Latest repeated-cart workload passed both thresholds in one of eight trials; diverse workload passed zero of four. See performance.md.

## Failure handling and scope

Database transaction failures roll back claims/orders/refunds; a quote is returned only after persistence. A lost redemption response can be retried by quote ID. Refund retries are not idempotent. A database outage prevents quoting and redemption; no fail-open eligibility. Connection pools validate connections on checkout and bound acquisition waits to five seconds; operational errors return 503 without automatic write retries. Controlled restart tests passed. Historical simulation uses a read-only repeatable-read transaction, reconstructs monthly visits and chronological draft claims, and excludes undated orders and refunds. Production authentication, catalog validation, distributed database failover, retention and search budgets are out of scope. Next priorities: diverse longer benchmarks, explicit search limits, selective rule indexes, refund idempotency and operational security.
