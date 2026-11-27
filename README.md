# Promotion and pricing engine — P3 development baseline

## Run in VS Code on Windows
Install Docker Desktop and start it. Extract this folder, open it using File > Open Folder, then Terminal > New Terminal. Run `docker compose up --build -d`, then `docker compose ps`. Open http://localhost:8001/docs and http://localhost:8002/docs. Check GET /health. No local PostgreSQL or Python installation is needed for Docker execution.

Publish via POST /rules/publish:
```json
{"rules":[{"id":"Y","type":"percentage","sku":"shirt","percent":40}]}
```
Quote via POST /quotes:
```json
{"customer":"c1","visits":1,"lines":[{"sku":"shirt","price":2000,"quantity":2},{"sku":"cap","price":1000,"quantity":1}]}
```
Expected final_total: 3400. Copy the quote ID into GET /quotes/{q}/replay or POST /redeem (`{"quote_id":"..."}`). Returns use POST /returns with quote_id, zero-based line index and quantity. Money is integer cents. Rule fields: percentage: percent; fixed: amount; bogo: x,y and optional buy_sku/get_sku; bundle: items (SKU list), bundle_price; threshold: threshold,amount; nth_visit: nth,amount; once_30_days: amount. Optional sku, category, group, priority, stackable. Order offers default non-stackable; explicitly set stackable true to combine with item offers.

## Tests
`docker compose exec api1 python -m pytest -q`
For the harness, on Windows with Python installed: `python -m venv venv`, `.\venv\Scripts\Activate.ps1`, `python -m pip install -r requirements.txt`, `python -m harness.load_test`. This changes active rules and creates test orders: use only a disposable development database. `docker compose down` stops services; `docker compose down -v` deletes all stored data.

## Evidence and limitations
45 pure Python tests passed in the generation environment. Docker/PostgreSQL integration and load harness were not executed there (Docker unavailable). No latency result is claimed. This is a development baseline, not a verified complete submission. Exact search is exponential, candidate generation can explode, rule indexing and database connection pooling are absent, and quote requests access the database. Rule validation is incomplete; only trusted test inputs should be used. The 40 generated cases are illustrative variations, not the official pack; the eight shirt examples follow the supplied example but do not independently prove failure of every greedy heuristic. Mid-load publishing, simulation, property-based tests and comprehensive integration tests remain to implement. Customer visits are supplied by the client rather than independently tracked. Cross-SKU BOGO and stacking semantics need further validation; order discount application order is fixed and may not optimize every possible stacking interpretation. No authentication, production secrets, or payment integration. Guest IDs share eligibility; use unique customer IDs for testing. Quotes persist audit records but do not claim offers. Refund retries are not idempotent. No external services are required; mock customer context is provided.

## Next week
Add strict rule schemas, trusted customer visit history, compiled rule index and bounded exact optimization, connection pooling, concurrent publication tests, independent exhaustive oracle tests, simulation and profiling. Replace local credentials for production. Revise design notes in your own words and verify all assessment criteria before submission.
