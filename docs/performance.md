# Performance evidence

GitHub Actions performance benchmark #3, commit `bbe267e`. Two independent jobs per offered rate; 1,000 quotes per job, 30 lines, 500 rules (499 irrelevant and one applicable), two replicas, publication during traffic. End-to-end latency includes scheduling and response validation; throughput includes drain time.

| Offered RPS | Trial | Achieved RPS | p95 ms | Result |
|---:|---:|---:|---:|---|
| 200 | 1 | 177.80 | 1078.62 | NOT MET |
| 200 | 2 | 199.42 | 10.01 | NOT MET |
| 202 | 1 | 201.21 | 12.41 | PASS |
| 202 | 2 | 200.25 | 138.93 | NOT MET |
| 205 | 1 | 204.87 | 170.29 | NOT MET |
| 205 | 2 | 204.11 | 29.49 | PASS |
| 210 | 1 | 209.18 | 33.49 | PASS |
| 210 | 2 | 201.84 | 517.75 | NOT MET |

All eight logs report successful publication, redemption and replay checks. Three of eight meet both strict performance conditions. Best qualifying latency: 12.41 ms at 201.21 completed RPS. Highest qualifying throughput: 209.18 RPS at 33.49 ms. The target is demonstrated, not consistently met. The workload is cache-friendly and does not establish worst-case overlapping-rule performance. Runner variability and database/client timing differences are observed; their precise causes are not established. Next: longer runs with diverse carts and relevant rules, controlled resources, and profiling of connection waits and persistence. Raw logs are in `benchmark-evidence/`.

## Latest baseline — workflow #5, `218b26b`

| Offered RPS | Trial | Achieved RPS | p95 ms | Result |
|---:|---:|---:|---:|---|
| 200 | 1 | 199.37 | 41.48 | NOT MET |
| 200 | 2 | 158.76 | 1579.76 | NOT MET |
| 202 | 1 | 200.82 | 175.28 | NOT MET |
| 202 | 2 | 201.79 | 128.45 | NOT MET |
| 205 | 1 | 204.15 | 172.21 | NOT MET |
| 205 | 2 | 153.57 | 1862.89 | NOT MET |
| 210 | 1 | 209.58 | 9.07 | PASS |
| 210 | 2 | 161.19 | 1714.26 | NOT MET |

## Diverse — workflow #1, `c0e7693`

| Offered RPS | Trial | Achieved RPS | p95 ms | Result |
|---:|---:|---:|---:|---|
| 200 | 1 | 198.79 | 185.94 | NOT MET |
| 200 | 2 | 199.79 | 27.65 | NOT MET |
| 205 | 1 | 191.81 | 808.01 | NOT MET |
| 205 | 2 | 162.01 | 1381.36 | NOT MET |

Latest baseline: all eight correctness checks passed, one strict performance pass. Diverse: all four correctness checks passed, zero strict passes. Diverse workload uses 24 bundle rules (three applicable per cart), 476 irrelevant rules, 1,000 unique customers and carts, 30 lines, two replicas and 200 replays. Local diverse run: 100.36 RPS, 4919.94 ms p95, pricing 26.558 ms, snapshot 277.559 ms, persist 275.176 ms; correctness passed.

Proposed fixes (not verified): isolate load generation on dedicated resources, measure pool acquisition separately from SQL and commit, profile JSONB audit writes and WAL waits, evaluate compact durable audit storage and selective rule indexes. Keep atomic snapshots, durable responses and claim transactions intact. Compare repeated longer runs on fixed hardware; do not disable durability to improve scores. Pricing computation is I/O-free but the HTTP quote path still waits for PostgreSQL. Stage p95 values are not additive.
