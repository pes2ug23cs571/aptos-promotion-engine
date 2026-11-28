# P3 — Promotion and pricing engine

A FastAPI pricing service for a multi-branch retailer, with two API replicas and shared PostgreSQL. Money is represented in integer minor units. The implementation supports versioned promotions, deterministic best-price search, redemption, partial refunds and historical simulation.

## Run locally

Start Docker Desktop (or Docker Engine with Compose), open a terminal in this folder and run:

```sh
docker compose up --build -d
docker compose ps
```

Swagger: http://localhost:8001/docs and http://localhost:8002/docs. Both replicas expose `GET /health`. No local Python or PostgreSQL installation is required. Development credentials and ports are not production security settings.

## Example

Publish `POST /rules/publish`:

```json
{"rules":[{"id":"X","type":"bogo","buy_sku":"shirt","get_sku":"cap","x":2,"y":1},{"id":"Y","type":"percentage","sku":"shirt","percent":40}]}
```

Quote `POST /quotes`:

```json
{"customer":"demo-customer","lines":[{"sku":"shirt","price":2000,"quantity":2},{"sku":"cap","price":1000,"quantity":1}]}
```

Expected total: 3400 (Y saves 1600, X saves 1000). The response includes a quote ID, line allocations and rule trace. Publish another version, then replay the original quote to verify the original total and trace.

| Endpoint | Purpose |
|---|---|
| POST /rules/publish | Validate and atomically publish a new version |
| POST /quotes | Price and persist a quote without claiming offers |
| GET /quotes/{id}/replay | Recompute using stored version and eligibility context |
| POST /redeem | `{"quote_id":"..."}`; recheck eligibility and commit order |
| POST /returns | `{"quote_id":"...","line":0,"quantity":1}`; refund paid units |
| POST /rules/simulate | Draft rules and optional timezone-aware start/end; defaults to last seven days |

Rule types and fields: `percentage` (`percent`), `fixed` (`amount`), `bogo` (`x`, `y`, optional `buy_sku`, `get_sku`), `bundle` (`items`, `bundle_price`), `threshold` (`threshold`, `amount`), `nth_visit` (`nth`, `amount`), `once_30_days` (`amount`). Each rule needs a unique `id`; optional selectors `sku`, `category`, `group`, `priority`, `stackable`. Order offers default to non-stackable. The server counts completed orders in the UTC month plus the prospective visit; client `visits` is not authoritative for new quotes.

## Automated tests and harness

```sh
docker compose exec -T -e RUN_INTEGRATION=1 -e API1_URL=http://api1:8000 -e API2_URL=http://api2:8000 api1 python -m pytest -q
```

Latest reported local Docker run: 109 passed (19.13 s) at `218b26b`; controlled restart checks also passed. Latest benchmark source is `c0e7693`. Tests cover generated golden carts, adversarial overlap, allocation, validation, replay, concurrency, simulation, caching and seeded randomized/exhaustive small cases. The 40-cart pack is locally generated, not the undisclosed evaluator pack.

```sh
docker compose exec -T api1 python -m harness.generate_data
docker compose run --rm --no-deps -e OFFERED_RPS=202 -e API1_URL=http://api1:8000 -e API2_URL=http://api2:8000 api1 python -m harness.load_test_multi
```

The generator writes the fixture inside the container. The benchmark changes active rules and creates test orders: use a disposable database. `harness/invariant_checker.py` checks exact sums; `harness/mock_services.py` supplies synthetic customer context. No external service is required. `harness/load_test.py` is the single-process alternative. The multiprocess harness checks 1,000 quotes, publication during traffic, 200 concurrent redemptions and 200 replays. Its strict result requires offered and achieved rates >=200 and p95 <50 ms; the GitHub workflow fails if the PASS marker is absent.

Run the diverse benchmark on a disposable database:

```sh
docker compose run --rm --no-deps -e OFFERED_RPS=200 -e API1_URL=http://api1:8000 -e API2_URL=http://api2:8000 api1 python -m harness.load_test_diverse
```

With host Python installed, run `python -u -m harness.recovery_test` from the project root; this deliberately restarts services and publishes test rules.

## Performance and CI

See [performance evidence](docs/performance.md) for all 20 independent trials and raw logs. Latest baseline: 1/8 strict passes, best 209.58 RPS at 9.07 ms p95. Diverse workload: 0/4 strict passes, best 199.79 RPS at 27.65 ms. Both workloads passed their correctness assertions. Performance is not consistently compliant.

CI builds Compose, checks both replicas, runs integration tests, scans the image with Trivy and uploads a tested image artifact on push. Separate manual baseline and diverse performance workflows retain failed as well as successful trials. CI also runs controlled restart recovery. No production deployment is configured.

## Known limits and next week

- Exact candidate enumeration and branch-and-bound can be exponential, especially with many overlapping bundles or BOGO units. Cart size is limited to 30 lines and 30 units per line, but this does not bound search sufficiently for production. Add explicit complexity budgets and safe rejection, not silent greedy fallback.
- The pure pricing function performs no database I/O; the quote endpoint still waits for eligibility/version reads and durable quote insertion. Quoting does not consume offers but is not literally database read-only. Eligibility reads use one repeatable-read snapshot; redemption rechecks under a customer lock.
- Version and payload caches are bounded per replica; cold misses still scan rules and rebuild candidates. Add more selective compiled rule indexes and profile diverse carts, pool waits and persistence on controlled hardware.
- Simulation reconstructs UTC monthly visits and draft claims chronologically, seeds actual prior claims and visits, excludes undated orders and compares gross totals before refunds.
- Refunds serialize by order but lack request idempotency keys. Add authentication, authorization, trusted catalog prices, refund idempotency, retention, monitoring, backups and production secret management.
- Performance varies across runners; repeat longer benchmarks with diverse relevant rules before claiming a sustained SLA.

Stop services with `docker compose down`. **Only for disposable data**, `docker compose down -v` also deletes the database volume.

See [design notes](docs/design.md) and [requirements review](docs/requirements.md).
