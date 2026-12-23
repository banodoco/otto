# Unified Cost Accounting and Reconciliation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-cost-accounting; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Extend an organisation with packs](../../releases/extensions.md) (draft) → [Cost accounting](../../releases/extensions/briefs/accounting.md) (draft)
<!-- block:delivery-links:end -->

**Project:** Unified Cost Accounting and Reconciliation

**Goal:** Build one offline-first, deduplicated LLM plus capacity-endpoint plus EC2 compute cost accounting, free-credit attribution, automated local/EC2 teardown reconciliation, and edit-in-place private GitHub Accounting Issue subsystem in Otto, reusable by astrid-dev, 2nd-Renaissance-Man, astrid-marketing, and personal-relay.

**Status:** queued

**Owner:** @peteromallet

**Estimate:** 11–14 days across 3 decoupled phases (Phase 1 local-only ~4–5 days delivers ~80% of value with zero AWS/D4 blocker; Phase 2 automated triggers, edit-in-place GitHub view and backup ~2–3 days; Phase 3 EC2 3-ring capture and host clock ~4–5 days gated on D4).

**Waiting on:** Per-phase owner decisions — Phase 1 on D1, D3, D5a, D6; Phase 2 on D2, D8; Phase 3 on D4, D7. Phases 1–2 do NOT wait on D4. Decisions are recorded in [inputs.md](inputs.md#owner-decisions).

**Proposed destination:** [Extensions · Cost accounting](../../releases/extensions/briefs/accounting.md) (draft). D1 still decides placement. Local accounting can start on its own approvals. The Hub rehearsal needs both accounting and pack reviews.

## Outcome and scope

The [Accountant and Chairman check-in](accountant.md) are an opt-in competence pack. Every dispatch should answer what the whole task cost, including children, reviews, retries and GPU work. An independent provider comparison should explain where those totals diverge from the bill across all participating projects. The [collector](tools/README.md) is available for that comparison. CA-9 owns the reporting workflow and [PK-17](../interoperable-packs/tasks.md) proves pack composition and removal.

Deliver an authoritative, offline-first cost accounting and reconciliation subsystem in `banodoco/otto` (`otto/accounting/`, the `otto accounting` CLI, and an HB-5 v2 evolution) split into three independently valuable phases. GitHub issues are a write-only, edit-in-place private visibility view — never the raw event store and never read back for `org-rollup`.

Included, Phase 1 — Local-Only Core (unblocked today, ~80% of daily value):

- **Origin-lineage deduplicated LLM capture.** Walk root plus nested subagent/advisor JSONLs, ignore `TaskToolDetails.usage`, preserve immutable origin-lineage identity across copies/forks/retries, quarantine divergent collisions, pin OMP 17.4.0 JSONL shape checks (refusing an unknown schema loudly), and unify `otto/runtime/lanes.py` behind a one-week `observe`-only breaker rollout (`would_have_paused`).
- **Real local launcher attribution.** Stamp per-attempt `attribution.json` sidecars at `omp_controller.py`, `run-otto-lanes.py:699-702`, and `relay/lanes.py:978` (working with `--no-extensions`), plus a `cwd` to `workspace/project` fallback for interactive sessions.
- **Complete offline financial and credit-pool engine.** One append-only `pricing.yaml` with `effective_from` entries (lint rejects edits to past entries; the file hash is the version), seeded with rates for every model reachable from `model-routing.yaml` (fixing the `$0` Bedrock/Mantle/grok/Kimi/Qwen/Asari/Flash-1017 blind spots), plus an `otto check` route-pricing lint and an optional `models.yml` rate-sync helper. Supports three cost bases: `per_token` (disjoint cache/reasoning units), `capacity_endpoint` (self-hosted Modal GPU-hours allocated across projects by token share within each billing window, with explicit `idle_capacity_usd`), and `host_interval` (EC2/EBS). Credit pools are allocated deterministically across projects before filtering, and reported amounts separate `estimated_usd`, `billed_usd`, `credit_applied_usd` and net cash.

Included, Phase 2 — Automated Local Triggers, Edit-in-Place Private GitHub View, and Ledger Backup:

- **Automated triggers (no manual ritual).** Relay's 10-minute sweep (`daemon.py:14-17`) runs an idempotent `otto accounting ingest-local`; lane wake exits run a final ingest; project/release closeout plus a daily cron run `otto accounting reconcile`. Every report header prints `last_ingested_at`, `basis` and `omp_version`.
- **Simple write-only, edit-in-place private GitHub Accounting Issue.** One issue per project (or per release) in the owner-approved private repo, replacing the single structured `ACCOUNTING` block in the issue body keyed by `effective_report_sha256` (0 writes if unchanged; full history stays in `~/.otto/accounting/` plus GitHub's native edit history; uses the existing authenticated `gh` token and `publisher_host` until a second publisher exists). A fresh authenticated GitHub API verification of pinned `repo_id` and `private == true` runs immediately before every write (fail closed on a flip, redirect or `UNKNOWN`); `public_summary = "none"` by default; Otto dispatchers and Relay broad monitors ignore `otto:accounting` issues; closed work issues stay closed.
- **Encrypted off-machine ledger backup.** After each reconcile, mirror `~/.otto/accounting/` encrypted to an off-Mac `age`/GPG recipient (private key in a password manager) into the private accounting repo, optionally migrating to the private S3 prefix once Phase 3 lands.
- **Release-gated cross-workspace cutover.** Stage the Otto release candidate and old/new reader proof across `astrid-dev`, `2nd-Renaissance-Man` and `astrid-marketing`; tag the Otto release and activate the `[accounting]` workspace pins only after `R1` returns `ACCEPT`.

Included, Phase 3 — AWS EC2 3-Ring Capture, Isolated S3 Prefix, and Host-Boot Clock (gated cleanly on D4):

- Versioned `aws_contract.md` reviewed at `RS2`: least-privilege IAM for an isolated private S3 prefix outside `workspace/*` (`accounting-private/`), job-bound write-once chunks, usage-only projection (zero prompts/secrets), versioned `JobDocument` v2 with bounded flush/read, controller v2 drain/refusal/override, and v1 rollback.
- `omp-setup.sh` session capture for OMP plus `omp-vertex` plus both ephemeral Codex JSON streams (preserving final-reply semantics), a 30-second split-UTF-8-safe uploader, `try/finally` manifest flush, pre-cap best-effort drain leaving the hard `poweroff` timers untouched, `otto accounting ingest-s3`, a durable post-removal host-boot/EBS clock (`host_clock.py`, once-per-boot charging), pre-submit `job_id` bindings across `ec2_cli.py`, `ec2_task_driver.py` and `relay/fleet.py`, teardown reconciliation preserving emergency stop and foreign-host protection, and a joined end-to-end replay.

Deferred and excluded:

- The three verified one-line live bugs (`run-otto-lanes.py:589-590`, `lead_digest.py:549`, `relay/fleet.py:483-490`) ship immediately as standalone hotfix pull requests outside this project.
- No live AWS billing calls or permissions in Otto core, workers, fleet control, shutdown or CI. The separately run private collector exports snapshots for offline import. It grants no access to the fleet.
- No modification to `managed-workers` / `fleet-operations` (#422)'s 7-project graph or to `FQ-3a` (`otto/run_report.py`) unless the owner chooses an atomic transfer in D1.
- No broadening of EC2 reaping to foreign/unowned hosts.
- No GitHub readback for `org-rollup` (the local `~/.otto/accounting/` store is the sole rollup source of truth).
- No dedicated GitHub App or multi-host credential-revocation ceremony until a second publisher host actually exists.

## Existing work and decision

Reused rather than rebuilt: `otto/usage.py` (HB-5 frozen v1 plus a versioned v2), `otto/hosts/session_index.py` (SR-1 mixed v1/v2), `otto/deploy/aws/driver/` (AW-3 identity and its billing-call denylist), `otto/boards.py` and `otto/github_budget.py`, `dev/releases/managed-workers/issues.md` (section *Accounting after a run*), and `personal-relay/relay/daemon.py`'s 10-minute sweep.

Boundary with `fleet-operations` (#422) and `FQ-3a`: this project lives outside the 7-project `scripts/fleet_tasks.py` validator as a standalone backlog project or next-release lane. `CA-5` owns `otto/accounting/report.py`; `FQ-3a` keeps `otto/run_report.py` with clean API delegation unless D1 authorizes an atomic transfer.

Rejected alternatives, with the reason recorded:

1. GitHub issues as the raw turn store (rejected: public repositories, rate and size caps, offline workers, closed-issue policy).
2. Reading `org-rollup` back from GitHub project issues (rejected after the Opus 5.5 review: it forces permanent mixed credit-pool snapshots, predecessor chains, fork conflicts and rollover machinery for a single-publisher Mac).
3. Bundling the AWS IaC (`CA-4`) into Phase 1 (rejected after the Opus 5.5 review: it stalls 80% of local value behind the unanswered infra-repo ownership decision D4).

The full findings, challenge rounds and the owner's choices are in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

Pre-project, today: three one-line hotfix pull requests (`run-otto-lanes.py:589-590`, `lead_digest.py:549`, `relay/fleet.py:483-490`).

- **Phase 1 — Local-Only Core (~4–5 days):** `CA-1a` then `RS1` (one round, route `review`) then `CA-2` and `CA-3` and `CA-5`; `CA-5` depends on `CA-2` (not `CA-3`, so the financial engine, the seeded `pricing.yaml` and the local `org-rollup` ship immediately). `CA-5` also carries the Phase 1 automated-trigger slice (Relay sweep to `ingest-local`, lane wake-exit ingest, and daily/closeout `reconcile` that skips GitHub publishing until `CA-6` lands), because the local triggers depend only on `CA-2` and `CA-5`. The one-week `observe` breaker clock starts after `CA-5` seeds the rates.
- **Phase 2 — Automated Local Triggers, Edit-in-Place GitHub View and Cutover (~2–3 days):** `CA-6` (depends on `CA-5`), then `CA-7` (depends on `CA-2`, `CA-3`, `CA-6`), then `CA-8` (route `T`, depends on `CA-7`). In parallel, `CA-9` depends on `CA-3` and `CA-5`. Both CA-8 and CA-9 feed `R1` (one round, route `review` plus `opus-taste` on `CA-8`), then the post-`R1` Otto release tag and `[accounting]` workspace pin activation.
- **Phase 3 — AWS EC2 3-Ring Capture and Host Clock (~4–5 days, gated on D4):** `CA-4a` (depends on `CA-1a` and D4), then `RS2` (one round, route `review`), then `CA-4b` (depends on `RS2`, `CA-2`, `CA-5`, `CA-7`), then `R2` (one round, route `review`, gating the owner-authorized live infra deploy).

Gates: Phase 1 starts on D1, D3, D5a and D6; Phase 2 on D2 and D8; Phase 3 on D4 and D7. Phases 1–2 do not wait on D4. Budget and environment limits: all proof runs on deterministic fixtures and mock transports with zero live billing APIs and zero live GitHub writes; a live EC2 deploy is additionally gated on `R2`. Task detail is in [tasks.md](tasks.md); card contracts are in [chunks/](chunks/CA-1a.md). Recording this plan does not authorize implementation.

**Spend ceiling = atomic pre-dispatch reservations, not a delayed budget read (Phase 2/3).** The Phase 2 (trigger) and Phase 3 (EC2) spend ceiling is enforced by an **atomic pre-dispatch spend reservation**: before a job is dispatched, the accounting engine reserves `max job cost × concurrency × retries` (the worst case the dispatch could incur) against the declared ceiling in one atomic write, so two concurrent dispatches can never both pass a ceiling check that only one of them should; a job that finishes under its reservation releases the difference, and a job whose reservation would exceed the ceiling is **refused before dispatch**, not reconciled after the bill. Every reservation carries a **hard `expires_at`** and is reclaimed when it lapses, so a crashed dispatcher cannot hold budget forever. This is **not** delayed AWS Budgets (or any post-hoc bill read) alone: a budget that only fires after spend has happened cannot refuse a dispatch, and the operating contract makes a plan, an inferred status or a relayed approval no authority to spend. The reservation ledger is the local `~/.otto/accounting/` store, so the ceiling check is offline-first and needs no live billing API.

## Interfaces and handoff

Consumes: local OMP 17.4.0 JSONL session trees (`~/.omp/agent/sessions/<cwd-slug>/<ISO>_<uuid>.jsonl` plus the sibling subagent and `__advisor` JSONLs); the single append-only `~/.otto/pricing.yaml` (`effective_from` plus `per_token` / `capacity_endpoint` / `host_interval` plus credit pools); optional Modal GPU-hour and provider invoice exports; the post-`R1` `otto.toml` `[accounting]` block and `model-routing.yaml`; and, in Phase 3, the isolated private S3 chunks under `accounting-private/` plus host-boot/EBS receipts and a future `RT-4` adapter.

Produces: frozen-v1/v2 `~/.otto/accounting/{usage,compute,invoices}.jsonl` plus an encrypted off-machine backup; the CLI verbs `otto accounting ingest-local`, `session-usage`, `report`, `import-invoice`, `org-rollup`, `reconcile` and `sync-models-yml` (Phases 1–2) plus `ingest-s3` (Phase 3); edit-in-place verified-private GitHub Accounting Issues; and accurate root-plus-subagent lane spend with the one-week `observe`-mode breaker rollout.

Compatibility limits: the HB-5 v1 verifier stays frozen byte-for-byte and v2 is additive; the GitHub publisher binds to the pinned `repo_id` and to `private == true`; and the rollup binds to the local store, so a rename of a report key is a breaking change for every consumer workspace. Detailed schemas, negative-test matrices and IAM/controller contracts live in `dev/projects/cost-accounting/chunks/<card>.md` so `tasks.md` stays crisp.

## Completion

Project checks use deterministic fixtures and mock transports. Include the [two-project reconciliation test](accountant.md#reconciliation-acceptance-test) at R1. The separate collector comparison is recorded in [tools](tools/README.md#verification).

1. **Phase 1 proof:** A mixed pre-change HB-5 v1 plus v2 fixture (root plus 3 subagents plus 1 advisor plus a reverse-ordered fork plus an unrelated-host collision plus a retry plus `TaskToolDetails.usage` plus the OMP 17.4.0 shape guard) proves zero double-counting and a byte-frozen v1; the `pricing.yaml` lint passes on every `model-routing.yaml` route (Bedrock Astra/Opus, Mantle, Gemini and DeepSeek all priced, zero `$0` blind spots); `capacity_endpoint` allocates Modal GPU-hours by token share with an explicit `idle_capacity_usd`; overlapping distinct-ID invoices dedupe cleanly; credit pools allocate deterministically before filtering; the local `org-rollup` produces one consistent snapshot; and the `lanes.py` breaker runs accurately in `observe` mode.
2. **Phase 2 proof:** The automated triggers keep `last_ingested_at` fresh; mock GitHub tests prove the `repo_id` plus `private == true` pre-write check refuses flips, redirects and unknowns; the default public output emits 0 comments; edit-in-place body updates emit 0 writes on an unchanged `effective_report_sha256`; closed work issues stay closed; Otto dispatchers and Relay monitors ignore `otto:accounting` (including forged labels); the encrypted backup restores on a clean machine; and old/new reader checks pass across `astrid-dev`, `2nd-Renaissance-Man` and `astrid-marketing` before the `R1` release cutover.
3. **Phase 3 proof (post-D4):** Simulated S3/SSM/direct-Lambda tests prove the isolated non-`workspace/*` prefix (50 user outputs untouched; forged IDs, overwrites and stale manifests rejected), split UTF-8 lines, concurrent 30-second and final flushes, duplicate pulls, missing final receipts, OMP/Vertex/both-Codex final-reply and missing-usage handling, pre-cap drain preserving the hard poweroff, direct Lambda and client teardown without blocking emergency stop or reaping foreign hosts, a post-removal host/volume clock across restart, idle, stopped-EBS and delayed-termination (once per boot), joined lost-reply/bypass end-to-end replay into `report`, and zero billing IAM calls.

Limits of that proof: it is fixture-and-mock evidence for the accounting behaviour only. It does not prove live EC2 infrastructure, which stays gated on D4 and `R2`, and it does not authorize a release tag, a workspace pin bump or any consumer change, which stay gated on `R1`.
