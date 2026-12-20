# CA-5 — Offline financial engine, seeded rates, Modal capacity, local rollup, Phase 1 triggers

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `X`. Depends on `CA-2` only (not `CA-3`), so the financial engine, the seeded `pricing.yaml` and the local `org-rollup` ship immediately. Consumed by `CA-6`, `CA-7` and `CA-4b`.

## Deliverables

- `otto/accounting/pricing.py`, `otto/accounting/report.py`, `otto/accounting/rollup.py`, `otto/accounting/triggers.py`.
- `otto/cli.py` verbs: `report`, `import-invoice`, `org-rollup`, `sync-models-yml`.
- A seeded `pricing.yaml` template and the `otto check` route-pricing lint.
- `personal-relay/relay/daemon.py` trigger wiring; `tests/accounting/test_pricing_report.py`, `tests/accounting/test_triggers.py`.

## Pricing engine

- Reads the single append-only `~/.otto/pricing.yaml` (hash equals version) and resolves each model to a rate by `effective_from`.
- `per_token`: input, output, `cache_read`, `cache_write` and `reasoning` are disjoint units; output includes reasoning tokens and is not double-counted.
- `capacity_endpoint`: only documented shared endpoint GPU-hours are allocated across projects by token share within each billing window, and idle warm-container spend is reported explicitly as `idle_capacity_usd`.
- `host_interval`: EC2/EBS is charged by host interval, once per boot.
- Prints `basis: omp_writetime` or `basis: otto_repriced` per row so a repriced row is distinguishable from an OMP-supplied one.

## Seeded rates and the route-pricing lint

- Rates are seeded for every model reachable from `model-routing.yaml`'s routes (`N`, `X`, `S`, `T`, `review`, `plan_judgment`, `advisor`, `triage`): all `aws` Bedrock, all `aws-mantle`, `grok`, `Kimi`, `Qwen`, `Asari`, `DeepSeek-V4.1-Flash-1017` and the `gcp` models.
- The `otto check` route-pricing lint is CI-safe (Round 6 refinement 3): it runs only when both `~/.omp/agent/model-routing.yaml` and `~/.otto/pricing.yaml` exist, and warns and skips in CI or on a contributor machine, so adding a route never turns `otto check` red.
- An `unpriced: <reason>` entry is the explicit escape and is never reported as `$0`.

## Invoices and credit pools

Use [the collector contract](../tools/README.md) as input evidence. Retain the account alias, date, time zone, currency, charge dimensions, snapshot revision and collection time. Distinguish provisional exports from settled invoices. Keep native currency through reconciliation and attach a dated exchange rate to any separate USD view. Classify token resources by token class, dedicated compute by its own receipt and shared capacity by a recorded allocation rule. A provider name alone never selects the cost basis.

- `import-invoice` accepts provider exports; two invoices that overlap in time but have distinct IDs dedupe cleanly, and a late invoice supersedes the matching estimate.
- Credit pools are allocated deterministically across projects before any filtering, in one pass, so the sum of project amounts equals the pool.
- Reported amounts separate `estimated_usd`, `billed_usd`, `credit_applied_usd` and net cash; a missing amount stays `unknown`, never `$0.00`.

## Local `org-rollup`

- Computed in one pass from `~/.otto/accounting/`, guaranteeing every project shares one credit-pool allocation snapshot by construction (no predecessor chains, no `forked_ledger_conflict`, no comment rollover, no GitHub readback).
- `sync-models-yml` optionally syncs `models.yml` `cost:` blocks from `pricing.yaml` and prints `basis: omp_writetime` or `basis: otto_repriced`.

## Phase 1 local triggers (Round 6 refinement 2)

- Relay's 10-minute sweep (`personal-relay/relay/daemon.py:14-17`) runs an idempotent `otto accounting ingest-local`.
- A lane wake exit runs a final ingest.
- Project/release closeout plus a daily job run `otto accounting reconcile`; reconcile skips GitHub publishing until `CA-6` lands.
- Every report header prints `last_ingested_at`, `basis` and `omp_version`.
- One `flock` on `~/.otto/accounting/` serialises ingest and reconcile, and ledger rows dedupe on `invocation_id`, so a check-then-append race cannot double-count (Round 6 refinement 5).

## Negative tests

- Every routed model prices non-zero; no route reports a silent `$0`.
- `capacity_endpoint` allocates GPU-hours by token share and reports `idle_capacity_usd`.
- Overlapping distinct-ID invoices dedupe; a late bill supersedes its estimate; a missing amount stays `unknown`.
- Credit pools allocate deterministically before filtering and the projects sum to the pool.
- `org-rollup` produces one consistent snapshot across projects.
- The route-pricing lint warns and skips when either config file is absent (CI/contributor), and fails only when both exist.
- Concurrent trigger fixture: the sweep, a wake exit and the daily job run together; one `flock` serialises them and `invocation_id` dedupe keeps the ledger single-counted.
- Zero network and zero board writes occur.

## Proof

Fixtures prove all routed models price non-zero, `capacity_endpoint` allocates GPU-hours plus `idle_capacity_usd`, overlapping invoices dedupe, credit pools allocate deterministically before filtering, late bills supersede estimates, `org-rollup` shares one snapshot, concurrent triggers take one `flock` and dedupe on `invocation_id`, and zero network or board writes occur.
