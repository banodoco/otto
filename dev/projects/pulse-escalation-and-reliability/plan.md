# Unified pulse escalation and reliability

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-escalation-and-reliability; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Unified pulse escalation and reliability

**Goal:**
- **Make operational accountability real, in one program.** The owner approved the Golden Path as a target amendment ([`dev/technical-philosophy.md` §4A](../../technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation), 30 December 2026) and closed the first slice in [`otto#1253`](https://github.com/banodoco/otto/pull/1253). This pack is the **minimal program that finishes it end to end** — seven ordered increments (`PER-1`, `PER-2`, `PER-3`, `PER-4a`, `PER-4b`, `PER-5`, `PER-6`) with two review stops (`RS1` on the contract, `R` on the integrated candidate) that turn §4A's seven invariants (`OA-1`…`OA-7`) from a stated architecture into enforced seams, alongside the unified standing-permission and notification protocol it depends on.
- **Seven increments and two review stops, no second contract.** Each increment changes custody, authority, effects, closure, escalation or supervision — exactly the surfaces §4A governs — and each proves its own falsifier rather than adding ceremony: one reconciled resolution/authority contract and its frozen shared examples; a durable, reconcilable alert path; honest pulse claims; a broker that dedupes only a verified same run and attempt; a permit that renews only unchanged and inside its ceiling; a narrow Chairman repin actuator; and an independent reliability backstop that is proven on two consecutive real tasks.
- **One clock, one proof form, one independent witness.** `OA-4` fixes commitments to their original due time (no rolling deadline); `OA-5` makes every external effect durable and reconcilable; `OA-6` requires proof and a cleared condition for closure, never prose or a holder's own word; `OA-7` states that no subsystem is its own sole witness — which is why the dispatcher proof and the reliability pass are a separate card, and why the seven invariants are accepted **only as a joined set at `PER-6`**.
- **Debt is retired, not baselined.** Each increment subtracts before it adds: the `personal-relay` convergence loop is deleted, not left idle; a permit renewal is bounded by its own ceiling and synchronized revocation; the broker folds only checks whose run and attempt lineage it can verify, and keeps an ambiguous or unproven observation red.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — **seven ordered increments** (`PER-1`…`PER-6`, with `PER-4` split into the independently owned `PER-4a` and `PER-4b`) plus **two review stops** (`RS1` on the contract, `R` on the integrated candidate) and **one uncounted planning gate**. These are planning estimates from the §4A amendment, not measured elapsed work; size `PER-1` first. No card is startable without a lane brief and the owner's rulings on `PER-D1`–`PER-D3` in [inputs.md](inputs.md#owner-decisions).

**Waiting on:** this is a **follow-up program and blocks nothing already running.** The §4A amendment is a **target** — "a rule binds a surface when the seam that enforces it lands; until then no change may widen a named gap" — so every increment here narrows a gap the amendment names and changes no frozen baseline. Before any card starts: the uncounted pre-greenlight `plan_judgment` read of this pack (briefed in [inputs.md](inputs.md#owner-decisions) and run as [Sense-check a proposal](../../../guidance/workstreams/sense-check.md)) must return `ACCEPT` on the exact head SHA; the owner must rule `PER-D1`–`PER-D3`; and the `scripts/review-stops.toml` registration that declares this pack's two delivery stops must have landed **ahead of these records** (the guard reads a declared pack's records at the trusted base, so a pack whose records first appear in a pull request cannot be read there) — it has, in [`otto#1261`](https://github.com/banodoco/otto/pull/1261). Registration grants no run or spend, and the planning gate is not one of the declared stops.

## Outcome and scope

The §4A Golden Path has one governing rule — *"unify identity, authority and evidence, not observation, custody, execution or verification; no stage implies the next"* — and seven falsifiable invariants. It is approved as architecture, but the seams that enforce it are not all landed. This program is the smallest set of changes that lands them, split into increments that can each be proved on their own.

### The seven increments and the two review stops

Each increment is one pull request and one card. They are ordered where a later one consumes an earlier one's seam, and independent where they share none.

1. **`PER-1` — Reconcile the Golden Path contract once, and freeze the shared examples.** Consume [`#1253`](https://github.com/banodoco/otto/pull/1253) (§4A), [`#1258`](https://github.com/banodoco/otto/pull/1258) (the resolution protocol and its authority rules) and [`otto-hub#33`](https://github.com/peteromallet/otto-hub/issues/33), reconcile what each installs so one home states each rule, and freeze the **shared evidence and authority examples** every later card cites. The Fix Manager's `stage:` remediation vocabulary (`investigating`, `attempting`, `validated`, `handed-back`, `escalated`) stays **in the check-in guidance** — not in `otto/core/lifecycle.py`, which carries the *project* status vocabulary and is untouched. No second lifecycle, no second permission ledger, no second notification protocol; `PER-1` claims no invariant.

2. **`RS1` — one read-only contract review.** The independent route `review` stop on `PER-1`'s frozen contract, before any card consumes it.

3. **`PER-2` — A durable, reconcilable alert path.** Make `personal-relay` alerting durable: a **durable alert outbox**, **bot alerts**, and an S3 backup of `schedules.json`, so a crash or a lost reply cannot lose, duplicate or forget an effect (`OA-5`). Verify durable delivery, the fallback, lost-reply reconciliation and schedule restore — then **delete the convergence loop** rather than leaving it idle, and deliver **real SNS/Discord alerts** in place of the loop's self-reported success. The relay's boundary is owned by [`p4-headless-runtime-and-relay-boundary`](../p4-headless-runtime-and-relay-boundary/plan.md).

4. **`PER-3` — Honest pulse claims.** Make `otto pulse` report custody and time truthfully: an explicit **`claimant:`**, a **locked original `deadline:`** so a re-post cannot make overdue work read on time (the anti-rolling-deadline rule, `OA-4`), a **narrow `host_healthy`**, and **verification that the existing packed `otto-hub` `DEEP` board type and its Hub#4 binding still hold** — the installed codec already supplies `DEEP`, so this increment **declares no second `DEEP` type**. Reuse the recovery custody and original-deadline evidence [`pulse-recovery`](../pulse-recovery/plan.md) already freezes, and carry its **stale-`resolved:` negative case**: after a confirmed transfer, a former holder's `resolved:` is evidence, not closure. `host_healthy` is a **narrow host observation** — reachable and running — and never task recovery. A claim that cannot name its holder or its original due time reads `UNKNOWN`, never a convenient default.

5. **`PER-4a` — A broker that dedupes only true duplicates.** In [`otto#1151`](https://github.com/banodoco/otto/issues/1151), change `deploy/aws/github_lead_broker/index.mjs` — the Lambda, not the [`otto/broker.py`](../../../otto/broker.py) compatibility alias — so a check is deduped only when its **run and attempt lineage is verified**, and **never** when a distinct workflow merely shares a name or when a red is inherited from an earlier attempt. An **ambiguous or unproven** observation is retained as red. The owner approval for this path is recorded before the change — the gate is the AWS IAM and deployment boundary, not `.github/CODEOWNERS`. The one supersession this permits is the **owner-approved verified rerun rule** frozen in [Frozen `PER-4a` rule](#frozen-per-4a-rule-verified-same-run-strictly-newer-attempt-supersession) below.

6. **`PER-4b` — Bounded unchanged-permit renewal.** The permit lifecycle as its own increment with its own owner, consuming the consumer handoff at [`p4-headless-runtime-and-relay-boundary/plan.md:28`](../p4-headless-runtime-and-relay-boundary/plan.md): a renewal only while `brief_sha256` is **unchanged**, under an **active grant** and inside a **fixed ceiling**, with **revocation synchronized** across holders and a **stale holder refused** rather than served.

7. **`PER-5` — A narrow Chairman repin actuator and canonical pause.** Give the Chairman one **narrow `host-repin` actuator** inside `deploy/aws/host-ops/handler.py` — whose caller surface is fixed to `{action, host_id?}` and whose sizes, commands, thresholds and force flags live in the module — acting only on an **approved immutable pin** and an **authorized host**, and make **paused-lane schedule suppression canonical** so pause, retry and resume read from **one schedule source**.

8. **`PER-6` — An independent reliability backstop, joining what landed.** Consume [`#1257`](https://github.com/banodoco/otto/pull/1257) and ship the reliability backstop **role and workstream** (`otto:workstreams/reliability-audit`, on [Mr. Backstop](../../../guidance/roles/mr-backstop.md)) — every active lane checked independently of Pulse, the six-step remediation chain verified — and record the **dispatcher verification proof** over the **actual adopted revisions** of `PER-1`–`PER-5`. The proof requires **two consecutive distinct real tasks on the same dispatcher revision and binding**, with the streak resetting after a failure or a material change; machine evidence covers assignment, authorized launch, worker process, result, independent verification and released reservation. **No qualifying live evidence reads `unproven`, never success.** This is where `OA-1`–`OA-7` are accepted **as a joined set**.

9. **`R` — one read-only review of the integrated candidate,** after `PER-6`.

### Frozen `PER-4a` rule: verified same-run, strictly-newer-attempt supersession

The owner approved exactly one way a red Actions check may be dropped from the green-checks gate: a **verified rerun** of the same workflow run. The rule is written once here, `tasks.md` cites it, and `deploy/aws/github_lead_broker/index.mjs` (`currentJobs`, `verifiedJobs`) and `test_lead_broker.mjs` implement and prove it verbatim; a change to any of the three changes all of them.

A check is superseded **only when every one of these holds**, and otherwise is **kept as it was observed** (a red stays red, an unproven green reads `unverified`):

1. **One suite, one run.** The check belongs to a `github-actions` check suite of this commit in which the *same job name* appears more than once, and every check in that suite names the **same** Actions run in the **same** repository through `details_url` (`…/actions/runs/<run>/job/<job>`, the job id equal to the check id) and carries the canonical check-run API `url`. A job link is a locator; only its numeric run id is used.
2. **The run is the suite's.** Reading that run returns the same id, a positive `workflow_id` and `run_attempt`, the commit's `head_sha`, **this suite's** `check_suite_id`, and a run that is `completed` with a green conclusion.
3. **The job history is whole and consistent.** Every job of the run (`filter=all`) is `completed`, has the run's id and the commit's `head_sha`, and a positive `run_attempt` **no greater than the run's**; no two jobs share a name **within one attempt**; the observed checks and the listed jobs match one-to-one by id, check-run URL, name, status and conclusion. A run past its first attempt also reads the `filter=latest` listing, which must agree with the history for every job it names.
4. **Strictly newer, same run, current attempt.** A job is replaced only by the latest job of the **same name** that has a **different job id**, belongs to the run's **own current attempt** (`run_attempt` equal to the run's) and a `run_attempt` **strictly greater** than the job it replaces. The same job id is the *same* job: an **inherited** job (the identical id carried into the latest attempt) is kept as observed, red included; a red from the newer attempt, or two different jobs of one name in one attempt, still block.
5. **Distinct is distinct.** Two suites, two workflows or two runs that merely share a job or check name never supersede one another, nor does a third-party (non-Actions) check by time, app or name; a run-less failing suite is never hidden behind another workflow's success.
6. **Identical observations count once; conflicting ones never do.** The same check id observed twice with the same fields is one check; the same id with a different conclusion keeps the red.
7. **Missing or ambiguous lineage fails closed.** Any absent, unreadable (`403`/`422`) or mismatched lineage field, a moved SHA, a different suite or run, or an unreadable Actions listing **keeps every check red and widens no token**: the Lambda reads lineage with its existing installation token, only with `GET`, and only after a name collision.

### What is deliberately not built

- **No second authority, no second commit path.** Nothing here adds a parallel grant, a shadow writer or a ceremony that no invariant needs; §4A's `architecture_taste` gate rejects exactly those.
- **No second lifecycle.** The project status vocabulary stays in `otto/core/lifecycle.py`; the Fix Manager's `stage:` progress stays in the check-in guidance. Neither is copied into the other.
- **No widening of a named gap.** Until an increment's seam lands, no change in this program may widen a gap the §4A amendment names; each card narrows one.
- **No subsystem as its own witness.** The dispatcher proof and the reliability pass (`PER-6`) are deliberately separate from the dispatchers they judge.
- **No rolling deadline, ever.** `PER-3` locks the original `deadline:`; a later edit may not silently restore a missed one.
- **No folded green.** `PER-4a` folds a red only against the **same run's strictly newer, current-attempt** job, under the [frozen rule](#frozen-per-4a-rule-verified-same-run-strictly-newer-attempt-supersession); a distinct suite, workflow or run, an **inherited** job and an unproven observation all stay exactly as they were observed.

## Existing work and decision

The program reuses what is already there and changes nothing it does not have to:

- **The Golden Path is stated and its first slice closed.** §4A fixes the governing rule and seven falsifiable invariants (`OA-1`…`OA-7`), and [`otto#1253`](https://github.com/banodoco/otto/pull/1253) already landed the §4A statement and the resolution protocol; [`otto#1258`](https://github.com/banodoco/otto/pull/1258) settles custody after transfer. `PER-1` reconciles what they install rather than restating them.
- **The project lifecycle has one home.** `otto/core/lifecycle.py` owns the six project statuses and states no card progress; the Fix Manager's `stage:` vocabulary `PER-1` touches belongs to the check-in guidance. Neither gains a second copy — the invariant §4A's `architecture_taste` gate enforces.
- **The alerting path exists but is not durable.** `personal-relay` carries a convergence loop whose success is self-reported; `OA-5` requires every external effect to be durable and reconcilable, so `PER-2` replaces the loop rather than living beside it.
- **The broker's dedupe is real but too broad.** [`otto#1151`](https://github.com/banodoco/otto/issues/1151) is the concrete case for a verified same-run/attempt dedupe that never collapses distinct workflows or an inherited red, on the Lambda whose suite currently accepts name-and-time matching.
- **The permit lifecycle has a separate consumer handoff.** [`p4-headless-runtime-and-relay-boundary/plan.md:28`](../p4-headless-runtime-and-relay-boundary/plan.md) runs the runner/permit cut in two parts, which is why renewal is `PER-4b` and not a clause of `PER-4a`.
- **The reliability witness is stated, not shipped.** `OA-7` says no subsystem is its own sole witness; `PER-6` consumes [`#1257`](https://github.com/banodoco/otto/pull/1257) and joins the revisions that actually landed.

**Decision and why this is the smallest sound approach.** Land the seams §4A names, reconcile the contracts before writing against them, and subtract before adding. The alternatives were weighed and rejected in [inputs.md](inputs.md#planning-evidence): a **second permission ledger** or notification protocol would create two authorities for one decision (`OA-3`); **keeping the convergence loop behind a flag** would leave a self-reporting path beside the durable outbox; a **dispatcher proof counted from configuration** would let a configured-but-silent scheduler read as proven; and **one combined broker card** would let a dedupe boundary and a permit lifecycle share one diff and one owner.

## Sequence and readiness

The program is one ordered chain, with the later increments independent once their seam exists:

```text
PER-1 (S) Reconcile the Golden Path contract once, freeze the examples
  └── RS1 (review) the contract, before anything consumes it
        ├── PER-2  (X) Durable alert path
        ├── PER-3  (N) Honest pulse claims
        ├── PER-4a (S) Broker check dedupe on the real Lambda
        ├── PER-4b (S) Bounded permit renewal, its own owner
        └── PER-5  (N) Narrow Chairman repin actuator and canonical pause
              └── PER-6 (X) Reliability backstop and joined proof
                    └── R (review) the integrated candidate

plan_judgment (uncounted planning gate, no row) — before any card starts
```

`PER-1` reconciles the contracts and freezes the seams the later cards write against, so it lands first and `RS1` reads it before anything consumes it. `PER-2`–`PER-5` then touch disjoint surfaces — the relay, the pulse, the broker's dedupe, the broker's permit and the Chairman's host path — and may run in parallel under their own owners; `PER-4a` and `PER-4b` are deliberately two owners. `PER-6` runs on an **execution** route over the **actual adopted revisions**, and its review route (`R`) is separate from execution. **The uncounted `plan_judgment` read runs before any card starts**; it is a planning gate with no row. Task details are in [tasks.md](tasks.md); recording this plan authorizes nothing.

**Draft — do not start.** Every card and test path above is a plan, not a standing reservation; `PER-1` does not start, no seam lands and no session launches until the `plan_judgment` read returns `ACCEPT`, the owner rules `PER-D1`–`PER-D3`, and a lane brief carries the project.

## Interfaces and handoff

**Consumes** (re-verified in the installed pin before each `GO`):

- [`dev/technical-philosophy.md` §4A](../../technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation) — the seven invariants (`OA-1`…`OA-7`) and the governing rule each card answers.
- [`otto#1253`](https://github.com/banodoco/otto/pull/1253) and [`otto#1258`](https://github.com/banodoco/otto/pull/1258) — the §4A statement, the resolution protocol and its authority rules, reconciled by `PER-1`.
- [`guidance/operating-contract.md`](../../../guidance/operating-contract.md) — authority, permission and exact proof.
- [`guidance/workstreams/check-in.md`](../../../guidance/workstreams/check-in.md) — what a role does about a stall, the four reporting labels, and the one home of the Fix Manager's `stage:` vocabulary.
- [`otto#1257`](https://github.com/banodoco/otto/pull/1257) — the reliability backstop role and `otto:workstreams/reliability-audit`, consumed by `PER-6`.
- [`p4-headless-runtime-and-relay-boundary`](../p4-headless-runtime-and-relay-boundary/plan.md) — the relay boundary and the runner/permit cut consumed by `PER-2` and `PER-4b`.
- [`pulse-recovery`](../pulse-recovery/plan.md) — the recovery custody and original-deadline evidence `PER-3` reuses.

**Produces:**

- One **reconciled** resolution/authority contract and the **frozen shared evidence and authority examples**.
- A **durable alert outbox**, real SNS/Discord delivery with a fallback, and an S3-backed `schedules.json`.
- An honest pulse: `claimant:`, a locked `deadline:`, a narrow `host_healthy`, and verification that the existing packed `DEEP` board type and its Hub#4 binding hold.
- A broker **verified same-run/attempt dedupe** and **bounded unchanged-permit renewal** with synchronized revocation.
- A narrow **`host-repin`** actuator and **canonical paused-lane suppression**.
- The **reliability backstop** role/workstream and the **two-consecutive-real-task dispatcher proof**, joined over the adopted revisions.

## Completion

1. **Reconciled contract (`PER-1`, `RS1`).** One home states each rule; the Fix Manager's `stage:` vocabulary is declared in the check-in guidance and `otto/core/lifecycle.py` still names only the six project statuses; the shared evidence and authority examples replay; and `RS1` returns `ACCEPT` on the contract before anything consumes it.
2. **Durable alerting (`PER-2`).** An alert survives a crash and reconciles a lost reply; the fallback fires; SNS/Discord delivery is real and observed; `schedules.json` is restored from Git; and the convergence loop is **deleted**, with no self-reported success left standing (`OA-5`).
3. **Honest pulse (`PER-3`).** A claim names its `claimant:` or reads `UNKNOWN`; the original `deadline:` is locked, so a re-post cannot restore a missed one and a stale holder's `resolved:` cannot settle a transferred loop; `host_healthy` is a narrow host observation; and the existing packed `DEEP` board type resolves against its Hub#4 binding, with no second declaration (`OA-4`).
4. **Broker dedupe (`PER-4a`).** A verified same-run/attempt check dedupes only itself: a red is superseded only by the same run's strictly newer, current-attempt job under the [frozen rule](#frozen-per-4a-rule-verified-same-run-strictly-newer-attempt-supersession) — a distinct same-name workflow and an inherited red are never collapsed, and an unproven or ambiguous lineage stays red (`OA-3`, `OA-6`).
5. **Permit renewal (`PER-4b`).** An unchanged brief renews only under an active grant and inside its own ceiling; revocation is synchronized; a stale holder is refused.
6. **Chairman actuator and pause (`PER-5`).** `host-repin` changes only an approved immutable pin on an authorized host; a paused lane is canonically suppressed from one schedule source, so neither a pause nor a stall is misread.
7. **Reliability backstop (`PER-6`).** Every active lane is checked independently of Pulse; the six-step chain is verified; and the dispatcher is proven only by **two consecutive distinct real tasks on one revision and binding**, with machine evidence of assignment, launch, worker process, result, verification and released reservation — otherwise the outcome is **`unproven`** (`OA-7`). **The seven invariants are accepted here as a joined set, and nowhere earlier.**
8. **Integrated review (`R`).** One independent `ACCEPT` or `HOLD` on the joined candidate.

**Limits of that proof.** Proof runs over bounded windows, and the boundary is one of **ownership, not of deployment**: nothing here publishes a package or moves a pin this pack does not own, and no card writes a consumer's files without that consumer's owner. Where the proof is a real effect, the card reaches the real surface under that surface's own authorization on a reversible rollout — real SNS/Discord delivery and schedule restore for `PER-2`, the `/deploy/aws/**` owner approval for `PER-4a`, `PER-4b` and `PER-5`, and two real tasks for `PER-6`. If that authorization is withheld, the honest outcome is `unproven`, not success.
