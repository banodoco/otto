# CA-1a — Local accounting schemas, frozen HB-5 v1, and seeded `pricing.yaml`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `S`. This contract is split into two cards: **`CA-1a.0`** (schema-only, depends on nothing) and **`CA-1a`** (wires the schemas into the leased consumers, depends on `CA-1a.0`). Both are reviewed at `RS1` before `CA-2`.

## Deliverables

### `CA-1a.0` — schema-only, zero leased surface

- `otto/accounting/schema.py` — the v2 leaf usage record, the canonical `invocation_id`, the three-basis pricing schema, and the credit-pool schema.
- A seeded `pricing.yaml` template and `tests/accounting/test_schema.py`.

`CA-1a.0` touches **only** `otto/accounting/schema.py`, its `pricing.yaml` template and `tests/accounting/test_schema.py` — it must **not** edit `otto/config.py`, `otto/usage.py` or `otto/hosts/session_index.py`, so it can land without contending for a leased file.

### `CA-1a` — wire the schemas into the leased consumers (depends on `CA-1a.0`)

- `otto/usage.py` — HB-5 v2 evolution beside the frozen v1 verifier, importing the v2 schema from `CA-1a.0`.
- `otto/config.py` — the closed `[accounting]` block, importing the v2 schema from `CA-1a.0`.
- `otto/hosts/session_index.py` — mixed v1/v2 consumption with no change to v1 semantics.
- `tests/test_usage.py`, `tests/test_session_index.py`.

## Frozen HB-5 v1

The existing store is Schema-1 private append-only JSONL (`otto usage record` / `otto usage summary --store PATH`). Its byte-for-byte contract must not change:

- `REQUIRED_FIELDS = ("invocation_id", "run", "actor", "host_binding", "observed_at", "route", "role", "task", "basis")`.
- `OPTIONAL_FIELDS = ("reasoning_effort", "evidence", "tokens", "provider", "model", "override")` plus `supersedes`.
- `TOKEN_KEYS = ("input", "output", "total")`.
- The stored row adds `schema` and `event_id = sha256(canonical JSON)`; identical retries dedupe on `event_id` and a correction uses `supersedes`.
- `summarize()` still reports public-safe totals by `route`/`role`/`task`/`basis` only, redacting `provider`, `model` and `override`.

## v2 leaf usage

v2 is additive and schema-versioned. It adds the fields v1 omits and that the fleet reader needs:

- Token detail: `cache_read`, `cache_write`, `reasoning` (disjoint from `input`), keeping v1's `input`/`output`/`total` unchanged.
- Identity and placement: `root_session_id`, `agent_type`, `project`, `workspace`, `lane`.
- A canonical `invocation_id` derived from the immutable origin-lineage identity so a copy, a fork or a retry of the same attempt collapses to one row.

## Origin-lineage identity

- The unit of identity is the assistant message's `(entry_id, timestamp)` pair within its root session, not the file path (a branched session deep-copies parent lines with identical `(entry_id, timestamp)`).
- Dedupe uses a per-file `UNIQUE(session_file, entry_id)` plus a cross-file check that skips a row when the same `(entry_id, timestamp)` already exists in another file of the same root session (the `omp-stats` rule, key `fork_dedupe_v1`).
- A collision whose `(entry_id, timestamp)` matches but whose content differs (divergent) is quarantined and reported loudly rather than silently summed.

## `pricing.yaml`

One append-only file, hash-equals-version, with `effective_from` entries:

- Bases: `per_token` (disjoint cache/reasoning units), `capacity_endpoint` (self-hosted Modal GPU-hours allocated across projects by token share within each billing window, with explicit `idle_capacity_usd`), and `host_interval` (EC2/EBS).
- `unpriced: <reason>` is a first-class entry so a deliberately unpriced model is explicit and never silently `$0`.
- The lint rejects any edit that changes an entry with a past `effective_from`; a rate change is a new entry.
- Seeding covers every model reachable from `model-routing.yaml` (all `aws` Bedrock, all `aws-mantle`, `grok`, `Kimi`, `Qwen`, `Asari`, `DeepSeek-V4.1-Flash-1017`, and the `gcp` models), fixing the `$0` blind spot confirmed on this session's JSONL.

## `[accounting]` config

- A closed block in `otto/config.py`: unknown keys are refused, and a missing required value fails closed rather than defaulting.
- Holders for the enabled bases, the credit pools, `public_summary`, the breaker mode and the backup target; the values decided in D1–D8 are recorded in [inputs.md](../inputs.md#owner-decisions).

## Negative tests

- A pre-change, hashed HB-5 v1 fixture re-verifies byte-identically beside v2 records.
- An unknown key in `[accounting]` is refused; a missing required value fails closed.
- A `pricing.yaml` edit that changes a past `effective_from` entry is rejected.
- A v1 record cannot be read as v2 and a v2 record cannot be read as v1.
- An `unpriced: <reason>` entry never produces a silent `$0`.

## Proof

A pre-change hashed HB-5 v1 fixture verifies byte-identically alongside v2; cross-version corrections, `session_index.py` consumption, `pricing.yaml` past-edit rejection and fail-closed `[accounting]` checks pass.
