# Inputs — Unified Cost Accounting and Reconciliation

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**20 December 2026 scope update.** The owner requested an Accountant reporting to the Chairman, investigations into deviations and scheduled reviews as a principal example for interoperable packs. [CA-9](accountant.md) specifies the role and evidence. The [collector and validation limits](tools/README.md) belong to this project pending pack integration. No production schedule, new host access or activation was approved.

**Correction to O5 #2 below.** The observed Modal model API charges have separate input, cached input and output token lines. Use the actual resource and endpoint billing basis. Only allocate GPU capacity when there is a capacity bill. Do not price the same work a second time as GPU hours. D3 still governs credit pools and allocation policy.

**Scope decision:** Pending owner approval (D1–D8). A standalone backlog project or next-release lane (`cost-accounting`) inside `banodoco/otto`, cleanly separated from `managed-workers` / `fleet-operations` (#422)'s 7-project graph and split into 3 decoupled phases so the local value (~80%) ships without waiting on AWS infra-repo ownership (D4).

**Prior art:** `otto/usage.py` (HB-5), `otto/hosts/session_index.py` (SR-1), `dev/releases/managed-workers/issues.md` (section *Accounting after a run*), `@oh-my-pi/omp-stats@17.4.0`, `astrid-dev/scripts/glm_runner.py`, and `personal-relay/relay/daemon.py`'s 10-minute sweep.

**Approach:** An authoritative local `~/.otto/accounting/` leaf store (with an encrypted off-machine backup) plus a single append-only `pricing.yaml` supporting `per_token`, `capacity_endpoint` (Modal GPU-hours) and `host_interval` (EC2/EBS), plus automated local ingest triggers, plus simple write-only edit-in-place verified-private GitHub Accounting Issues, plus a decoupled Phase 3 EC2 3-ring capture. `org-rollup` is computed locally in one pass so every project shares one credit-pool snapshot by construction.

**Challenge:**

- **Rounds 1–4 — `astra` (AWS Bedrock GPT-6.3-Astra, route `plan_judgment`):** Iterated from 13 blocking findings (R1) to 10 residual gaps (R2) to 2 surgical items (R3) to **`ACCEPT` (R4)** on v4, validating the Otto record structure, the 7-project fleet separation, the HB-5 v1 freeze, origin-lineage dedupe, the isolated non-`workspace/*` S3 prefix, direct-Lambda enforcement, the post-removal EC2 clock, disjoint token units, invoice overlap, private-repo API verification, and the post-review cutover.
- **Round 5 — `opus-taste` (AWS Bedrock Claude Opus 5.5, route `T`):** Returned `HOLD` with 5 `[BLOCKING]` operational-robustness findings and 9 `[PREFERENCE]` improvements grounded in this session's own JSONL and `~/.omp/agent/models.yml`. All 5 blocking findings plus the high-value preferences were resolved in v5:
  - O5 #1 (Blocking — Bedrock Astra/Opus, Mantle, grok, Kimi, Qwen, Asari and Flash-1017 all log `$0`): corrected C1 and required a seeded `pricing.yaml` covering all `model-routing.yaml` routes, an `otto check` route-pricing lint, a `models.yml` sync helper and a `basis` label (`CA-1a`, `CA-5`).
  - O5 #2 (Blocking — Modal DeepSeek endpoints are GPU-second capacity billed, not per-token): added the `capacity_endpoint` basis in `pricing.yaml`, allocating GPU-hours by token share with an explicit `idle_capacity_usd`, plus the D3 credit-pool/basis decision (`CA-1a`, `CA-5`).
  - O5 #3 (Blocking — reading `org-rollup` back from GitHub makes mixed snapshots the normal state): moved `org-rollup` locally onto `~/.otto/accounting/` (one snapshot by construction) and simplified `CA-6` to a write-only edit-in-place issue body keyed by `effective_report_sha256`, removing predecessor chains, fork detection, comment rollover and the GitHub App ceremony.
  - O5 #4 (Blocking — Phase 1 blocked on the AWS contract and the unanswered D4; 3 live bugs waiting for Phase 2): pulled the 3 one-line bugs into immediate hotfix pull requests, split Phase 1 into local-only (`CA-1a` then `RS1` then `CA-2`/`CA-3`/`CA-5`, with `CA-5` depending on `CA-2` not `CA-3`), and moved AWS into Phase 3 (`CA-4a` then `RS2` then `CA-4b` then `R2`) gated on D4.
  - O5 #5 (Blocking — no automatic local reconciliation trigger): assigned the Relay 10-minute sweep (`ingest-local`), a lane wake-exit ingest, a closeout plus daily `reconcile`, and the `last_ingested_at` report header (`CA-7`, carried in Phase 1 by `CA-5`).
  - Preferences adopted: a single append-only `pricing.yaml` with `effective_from` (#7), a 1-week breaker `observe` mode (#8), the existing `gh` token plus `publisher_host` (#9), sharper owner decisions (#10), an encrypted off-machine ledger backup (#11), a pinned OMP 17.4.0 shape guard (#12), concise `tasks.md` cells backed by `chunks/` (#13), and the `models.yml` plaintext `apiKey` hygiene note (#14).
- **Round 6 — `opus-taste` re-check on v5:** Returned **`ACCEPT`**. All 5 Round 5 blocking findings were judged resolved, and 8 sharp operational refinements were folded into v5.1: per-phase decision gates; a Phase 1 automated-local-trigger slice (Relay sweep, lane wake exit, daily/closeout) with a single `flock` on `~/.otto/accounting/` plus `invocation_id` dedupe and a concurrent-trigger test; an `unpriced: <reason>` escape with a CI-safe route-pricing lint; starting the breaker `observe` week only after `CA-5` seeds rates, logging `unpriced_share` alongside `would_have_paused`; a Phase 2 private-repo backup encrypted to an off-Mac `age`/GPG key with a clean-machine restore test; a `{project -> repo_id, issue_number}` mapping in `~/.otto/accounting/issue-map.json`; and concise `tasks.md` cells.

**Spend ceiling (Phase 2/3).** The spend ceiling is enforced by **atomic pre-dispatch spend reservations** — before dispatch, the engine reserves `max job cost × concurrency × retries` against the declared ceiling in one atomic write, releasing the unused difference on completion and **refusing a dispatch** whose reservation would exceed the ceiling — with a **hard `expires_at`** on every reservation so a crashed dispatcher reclaims budget when it lapses. Delayed AWS Budgets (or any post-hoc bill read) alone is explicitly **not** the ceiling: it fires after spend and cannot refuse a dispatch. The reservation ledger is local, so the check is offline-first and adds no live billing call.

**Proof and limits:** Deterministic fixtures and mock transports cover Phases 1–3 with zero live billing APIs and zero live GitHub writes, including a concurrency fixture that proves two racing dispatches cannot both pass one ceiling, and a lapsed-reservation fixture that proves a crashed dispatcher's budget is reclaimed at `expires_at`. The live EC2 infra deploy and smoke test are gated on D4 and `R2`.

**Review rounds:** Recommended: **2 stops for Local (Phases 1–2)** — `RS1` (1 round after `CA-1a`) and `R1` (1 round after `CA-8`, gating the Otto release cutover); **2 stops for AWS (Phase 3)** — `RS2` (1 round after `CA-4a`) and `R2` (1 round after `CA-4b`). Default accepted unless the owner opts out.

**Taste / UX check:** `opus-taste` (route `T`) on this plan (returned `ACCEPT`) and on `CA-8` CLI/GitHub formatting before `R1`. Default accepted unless the owner opts out.

**Run start:** Per-phase greenlight — Phase 1 on D1, D3, D5a, D6; Phase 2 on D2, D8; Phase 3 on D4, D7. Phases 1–2 do NOT wait on D4.

Three verified live bugs ship immediately as standalone hotfix pull requests outside this project, without waiting on any decision: `run-otto-lanes.py:589-590` (a `None` lane module silently disables the `$3/hr` circuit breaker, so it must fail loudly or pause the lane); `otto/runtime/lead_digest.py:549` (a missing cost is silently coerced to `$0.00` by `float(cost.get("total") or 0.0)`, so an explicit `unknown` must be preserved); and `personal-relay/relay/fleet.py:483-490` (it checks `confirm` locally but omits it on the wire while the Lambda `index.py:18,42` requires it, so `terminate` is refused today — pass `confirm` on the wire with a contract test). Bonus security hygiene outside accounting scope: `~/.omp/agent/models.yml` currently stores plaintext `apiKey` values for `aws` and `aws-mantle`; never copy `models.yml` into S3 or issues, and migrate those two keys to `!command` references like the other providers.

## Owner decisions

Defaults are pre-chosen for process choices — the isolated `otto:accounting` non-board protocol, `public_summary = "none"`, the 1-week breaker `observe` mode, and review stops `RS1`/`R1`/`RS2`/`R2` plus `opus-taste` on `CA-8` — and hold unless the owner opts out.

- [ ] D1 — Scope separation: confirm `cost-accounting` stays a standalone backlog project or next-release lane outside `managed-workers` / `fleet-operations` (#422)'s 7-project graph, leaving `FQ-3a` (`otto/run_report.py`) untouched, rather than approving an explicit atomic transfer into that graph.
- [ ] D2 — Private Accounting Issue target (Phase 2 gate): confirm the owner-approved private repository for the write-only edit-in-place GitHub Accounting Issue, the `otto:accounting` label protocol, and `public_summary = "none"`.
- [ ] D3 — Credit pools and cost bases: confirm which credit pools exist (balances and bases) and how `per_token`, `capacity_endpoint` and `host_interval` basis amounts combine before filtering.
- [ ] D4 — Maintained IaC repository (Phase 3 gate): designate the maintained infrastructure-as-code repository that receives the Phase 3 EC2 patches. Phases 1–2 do NOT wait on this.
- [ ] D5a — Live breaker spend basis and missing-reader policy: confirm repricing live spend from `pricing.yaml` (so Bedrock/Mantle are no longer `$0`) and fail-safe `pause-lane` if the reader dependency is missing (`loud-unknown` plus an alert on an unpriced child). The threshold D5b will be set from real data after the 1-week `observe` period.
- [ ] D6 — Interactive local sessions (`cwd` fallback): confirm how ad-hoc interactive OMP sessions outside a lane map to `project`, using a prefix table over repo roots such as `~/core-orchestrator/astrid-dev` to `astrid-dev`, `~/Documents/Otto-Development/...` to `otto`, and `/tmp` to `unattributed/scratch`, with `task = "ad-hoc"`.
- [ ] D7 — Unreconciled stopped EC2 host on `terminate` (Phase 3): refuse manual `terminate` of an unreconciled `stopped` host unless `--allow-unreconciled` is passed, recording an explicit `unreconciled_disk_deleted` gap. Recommended: yes.
- [ ] D8 — Encrypted off-machine backup target and key: mirror the ledger plus `issue-map.json` after each reconcile, encrypted to an off-Mac `age`/GPG key stored in a password manager, into the Phase 2 private accounting GitHub repo (recommended immediately) and optionally migrating to the private S3 prefix `accounting-private/ledger-backup/` once Phase 3 lands.

## Source identities

- `banodoco/otto`: `/Users/peteromalley/Documents/Otto-Development/dispatch-1213/otto` (`dev/otto.toml` pins `v0.5.0` at `31249c4d46c88c55825c4fba2be005d4b02bbcd2`).
- `personal-relay`: `/Users/peteromalley/Documents/personal-relay` (stdlib-only).
- `live-infra-snapshot` (a read-only snapshot, NOT deploy source): `/Users/peteromalley/Documents/otto-aws-fleet-plan/live-infra-snapshot/`.
- `omp`: `@oh-my-pi/pi-coding-agent@17.4.0`, `@oh-my-pi/omp-stats@17.4.0`.
- `banodoco/astrid-dev`: `/Users/peteromalley/core-orchestrator/astrid-dev` (public).
- `peteromallet/2nd-Renaissance-Man`: `/Users/peteromalley/Documents/2nd-Renaissance-Man` (private).
- `banodoco/astrid-marketing`: private workspace (pins `v0.3.0`).

## References

- `dev/releases/managed-workers/issues.md` (section *Accounting after a run*).
- `otto/otto/{usage,config,records,templates,boards,github_budget}.py`.
- `otto/otto/hosts/session_index.py`, `otto/otto/runtime/{lanes,lead_digest,routing}.py`.
- `otto/deploy/aws/driver/{model,ledger,transport,ec2_cli,ec2_task_driver,ec2_fleet_transport}.py`.
- `personal-relay/relay/{lanes,fleet,sessions,daemon}.py`, `dispatch-1213/run-otto-lanes.py`.
- `~/.omp/agent/{models.yml,model-routing.yaml}`.
