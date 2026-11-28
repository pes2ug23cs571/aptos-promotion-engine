# P3 requirements review

Evidence is based on source commit `c0e7693`, reported Docker tests (109 passed at `218b26b`), controlled restart checks and independent performance benchmarks. This is not an independent evaluator certification.

| Requirement | Evidence / qualification |
|---|---|
| Seven rule types, exclusivity, unit use, priorities, trace | app/pricing.py; test_pricing, test_edge_cases, test_optimizer_v2, test_validation |
| 40 golden carts, eight greedy counterexamples | harness/generate_data.py; test_pricing.py; locally generated, official pack unavailable |
| 1,000 deterministic quotes | test_atomic_publish.py and load harness |
| Atomic publish, replay 200 old quotes | test_atomic_publish.py, test_integration.py, benchmark logs |
| Exact spread and partial refunds | test_properties.py, test_refunds.py, test_pricing.py |
| 200 concurrent redemptions across replicas | test_redemption.py and benchmark logs |
| p95 <50 ms at 200 RPS | Earlier 3/8, latest baseline 1/8, diverse 0/4; not consistently achieved; see performance.md |
| Pricing without database blocking | Pure optimizer has no I/O; quote endpoint still depends on DB reads/writes, so literal endpoint-level interpretation is not met |
| Read-only quote / redemption state | Quote does not consume claims, but persists an audit record; redemption rechecks and commits under customer lock |
| Draft simulation | app/simulation.py, test_simulation.py; reconstructed monthly visits; gross totals and undated orders are limitations |
| Property-based exact-sum tests | test_properties.py; seeded randomized checks and exhaustive small cases |
| Docker, README, design, harness | Compose and source present; candidate must personalize design notes and verify final archive |

No claim is made that all evaluator invariants or completion levels have been certified. See README and design notes for known limits.

Process limitations: the observed Git history contains an overnight gap exceeding two hours; do not claim compliance with the commit cadence. Candidate must review and rewrite design reasoning, confirm receipt-based deadline, and test the final extracted archive.
