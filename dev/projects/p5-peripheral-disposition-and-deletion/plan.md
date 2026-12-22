# Peripheral disposition and deletion

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p5-peripheral-disposition-and-deletion; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p5-peripheral-disposition-and-deletion

**Goal:** Delete the unpulled peripheral mass, retire the compat shims, upstream the shared guidance, and prove the whole release against every consumer plus a brand-new non-dev art org.

**Status:** queued

**Owner:** TBD (manager, under the lane orchestrator)

**Estimate:** TBD

**Waiting on:** P4 `R` landing SHA on main; `RS0-3` and `RS0-5b` ruled (owner, 22 December 2026) — move the peripherals out, and decide each shared guidance target individually

## Outcome and scope

**Included:**

- Execute `RS0-3`: dispose of `otto/calibration/` — retiring the duplicate replay harness (which harness dies vs survives is named below) — and move `deploy/aws/` behind the P4 provider port. `integrations/issue-channel/` is **not** in this fork: it stays in-repo in `banodoco/otto` — the former Lead-level card `P1-0`, which would have retired it, is waived/superseded (owner, 22 December 2026).
- Name the replay harness openly: Astrid's 3,271-LOC `worker_replay` retires through an `astrid-dev` **adoption handoff** (Dossier A §A2); Otto's `otto/calibration/` replay harness is the one that leaves the wheel with the package.
- **Deletion & aggressive cruft sweep (`P5-3`).** Audit and delete the **uncalled fan-in-0 leaves** Dossier C §C3 lists — for example `otto/milestones.py`, `otto/policies.py`, `otto/github_budget.py` — unless a consumer claims one, in which case it is homed, not deleted; delete **dead aliases** (the compat shims and permanent aliases are `P5-4`'s, not this card's); delete the byte-identical 241 KB duplicate fixture (`tests/fixtures/task_dispatch/contract.json` ≡ `dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json`) and archive/cap the >100 KB tracked evidence blobs (`declared-transitions/evidence/` at 6.95 MB) with a mechanical CI blob-size cap check; sweep the **silent `dodge` excepts** Dossier E §E3 counts, converting silent `pass`/`return None` swallows on I/O, JSON, proxy and git/gh paths into explicit errors or refusals; and eliminate the remaining non-atomic `.write_text` `record_commit` sites outside P2's scope — keeping `P2-2`'s own scope tight, this card takes only the sites P2 does not own. The sweep reconciles **every** counted `dodge` catch and remaining non-atomic write against the **post-`P5-2` tree**, excluding sites P5-2 retires, P2 owns, or a capability has transferred; fixes stay inside the **existing** error and commit seams (any semantic change is routed back to the capability that owns it, never smuggled in); and the proof injects failures to show an explicit diagnostic, no false success, and intact prior records. Each deletion names its callers (zero, or each one homed) and its proof; **no owner review is required** — invariant 6 reserves the "no predecessor" owner note for *additions*.
- Upstream the **shared development guidance overrides** (`RS0-5b`): for each of the 13 `guidance.replacements` targets narrow-facts §2 confirms across `astrid-dev` and `otto/dev`, adopt one upstream body (`astrid-dev`'s, `otto/dev`'s, or a Lead-drafted common base + workspace delta) and prove **pre-`R` parity as deletability**: the pinned `astrid-dev` and `otto/dev` checkouts each work unchanged or refuse cleanly (invariant 8), and a **throwaway** branch with the superseded override deleted passes effective-guidance parity. The named consumer **adoption receipts** (or dated deferrals) are collected at release cut — a consumer is **never** required to adopt before P5 lands on main.
- Run the full **consumer acceptance matrix** and the **10-minute new art-org proof**: a brand-new non-dev org stood up from declaration alone, with **zero workspace Python**. Pre-`R`, each matrix row is proven **deletable** (pinned checkout unchanged/refusal + throwaway deletion parity); the named consumer **adoption receipts** (or dated deferrals) are collected at release cut.

**Not included:** any change to the read, write, CLI or runtime seams — P5 deletes and repoints, it does not redesign. A deletion that needs a new seam is sent back to the owning project.

## Existing work and decision

The peripherals are measured, not guessed: Dossier C §C2/C3 gives weight-versus-pull and the fan-in-0 leaves; Dossier A §A6 gives the private reaches that must be zero on the migrated heads. The smallest sound approach is **delete the unclaimed, home the claimed, retire the shims**: every deletion names its callers (zero, or each one homed) and its proof, and **no owner review is needed to delete dead code** — the "no predecessor" owner-reviewed note applies only to additions (invariant 6).

## Sequence and readiness

Shortest path: disposition ledger → execute RS0-3 → delete unclaimed leaves → aggressive cruft sweep (duplicate fixture, blob caps, silent `dodge` excepts) → retire shims → upstream guidance → full consumer matrix → zero-debt DAG scan → art-org proof → `RS5` + `RT2` → `R`. Details in [tasks.md](tasks.md). The deletion ledger is the gate: no deletion lands with an unresolved caller. Every card `P5-1 … P5-6` is on the critical path and folds into `P5-6` before the reviews. Pre-`R`, every consumer claim is proven as **deletability only** (pinned unchanged/refusal + throwaway deletion parity); consumer **adoption receipts** arrive at release cut, never before P5 lands on main. The art-org proof is the release's north-star test.

## Interfaces and handoff

**Consumes:** all earlier seams — the read model (P1), the commit seam (P2), the pack contract (P3), the runtime/relay ports (P4).

**Produces:** the deletion ledger; a Core with no unpulled peripheral held against a caller's will; the shared guidance homed upstream; the release's end-state proof. This is the last project; its completion is the release's qualification.

## Completion

1. The deletion ledger is complete and verified: every deletion names its callers (zero, or each homed) and its evidence, and every claimed leaf is homed. The ledger draws on-demand `desloppify` `dupes`/`single_use`/`orphaned` scan results for the touched units as read-only input, verified against ports and entrypoints before any deletion. The **aggressive cruft sweep (`P5-3`)** closes on the same ledger: the byte-identical 241 KB fixture is gone, the >100 KB evidence blobs are archived or capped with a green CI blob-size check, every silent `dodge` on an I/O, JSON, proxy or git/gh path is an explicit error or refusal, and no non-atomic record-commit write survives outside P2's scope. The one surviving canonical copy of the duplicated fixture is `tests/fixtures/task_dispatch/contract.json` — `dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json` is archived and every reader is verified against the canonical file; archiving an evidence blob requires a **hash-verified restore test** before the original is deleted; and the >100 KB CI cap is scoped to `dev/projects/**/evidence/**` and tested on **both sides** of the threshold.
2. Zero non-trivial SCCs and **zero private reaches on the migrated heads**; the proof is a **fresh zero-debt Strata-DAG scan across the entire repo** (not the P1 ledger alone) plus the P1 private-reach ledger showing no open row.
3. The shared development guidance is upstream per `RS0-5b` — one body per target across all 13; both workspaces' **effective-guidance parity is proven pre-`R` as deletability** (pinned checkout unchanged/refusal + throwaway override deletion) and neither carries a duplicate override, with the named `astrid-dev`/`otto/dev` **adoption receipts** collected at release cut.
4. Pre-`R`, every consumer row is proven **deletable** — its **pinned** checkout works unchanged or refuses cleanly, and a **throwaway** branch with the superseded code deleted passes parity; no consumer repository is required to adopt before P5 lands on main. At release cut, each named consumer's **adoption receipt** (or a dated deferral that **defers** the claim rather than counting as parity) is collected for `otto/dev`, `astrid-dev`, `astrid-marketing` v0.5 & v0.3, `2nd-RM`, `personal-relay`.
5. A brand-new non-dev art org stands up in **10 minutes with 0 workspace Python**: fresh checkout, public docs only, a fresh agent session that has not read the lane, a **hand-written `otto.toml`** (no starter required); `otto check` fails on an orphan piece; the show-catalogue view renders; the `submit → critique → exhibit` transition plans and applies; `otto --help` shows 0 runtime/board/dispatch verbs; `*.py == 0`; wall clock ≤ 10 min.
6. **Limit:** P5 proves the end state and the deletions; it cannot prove behaviour a consumer never exercised, which is recorded as an open claim, not a pass.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
