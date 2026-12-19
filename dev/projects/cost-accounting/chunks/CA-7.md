# CA-7 — Automated local triggers, duplicate-parser removal, and release-candidate staging

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `N`. Depends on `CA-3` and `CA-6`. Consumed by `CA-8` and `CA-4b`.

## Deliverables

- `personal-relay/relay/{lanes,daemon}.py`, `personal-relay/otto_tools/{lead_digest,progress}.py`, `dispatch-1213/run-otto-lanes.py`, `otto/runtime/lead_digest.py`.
- Staged consumer guides for `astrid-dev`, `2nd-Renaissance-Man` and `astrid-marketing`.
- `tests/accounting/test_triggers.py`, `tests/test_runtime_extract.py`.

## Triggers

- Relay's 10-minute sweep (`daemon.py:14-17`) runs `otto accounting ingest-local`; a lane wake exit runs a final ingest; project/release closeout plus a daily job run `otto accounting reconcile`.
- Reuse the single `flock` and `invocation_id` dedupe from `CA-5`, and add the concurrent-trigger case so several lanes exiting together cannot double-count.
- Every report header shows `last_ingested_at`, `basis` and `omp_version`.
- The Relay broad monitor excludes `otto:accounting`, and Otto dispatchers ignore it, so an accounting issue wakes nothing and suppresses no real work.

## Duplicate-parser removal

Three copies of `parse_session_usage` exist and all are blind to nested subagents and advisors:

1. `otto/runtime/lanes.py`
2. `personal-relay/relay/lanes.py`
3. `dispatch-1213/run-otto-lanes.py:250-302`

Remove copies 2 and 3 and route them to the single reader from `CA-2`; grep must then confirm a single `parse_session_usage` definition (re-checked at dispatch). Wire `otto/runtime/lead_digest.py` and `personal-relay/otto_tools/{lead_digest,progress}.py` to the local `org-rollup` from `CA-5`.

## Release-candidate staging

- Stage the Otto release candidate and an old/new reader proof for `astrid-dev` (`otto.toml` pin plus `[guidance.replacements]`, `[paths]`, `[adapters]`, `[checks]`, `[views]`), `2nd-Renaissance-Man` (governing issue #1, private) and `astrid-marketing` (private, pins `v0.3.0`).
- Activation of the `[accounting]` workspace pins happens only after `R1` returns `ACCEPT`; this card stages the candidate and the proof, it does not publish a tag.

## Negative tests

- Grep confirms a single `parse_session_usage` definition after removal.
- Automated sweep, wake-exit and closeout trigger tests update `last_ingested_at`.
- A Relay monitor replay with forged `otto:accounting` labels proves zero wakes and zero suppression.
- Old/new reader tests pass across all 3 consumer workspaces.
- `otto check` passes on pinned and source Otto with the lint present but skipped where its config is absent.

## Proof

Grep confirms a single `parse_session_usage`; automated sweep/exit/closeout trigger tests update `last_ingested_at`; a Relay monitor replay with forged labels proves zero wakes and zero suppression; old/new reader tests pass across all 3 consumers; `otto check` passes on pinned and source Otto.
