# Evidence — sense-checks, 27 December 2026

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

This file records readings and dispositions. It **paraphrases** the sources it names: no line below is offered as a verbatim quotation of any review, and no private machine path is reproduced. Where an exact identifier matters it is given the way the reviewer recorded it — a commit, a pull request or a code literal.

Four readings are recorded, and they are **not** the same kind of thing:

1. **Prior architecture diagnosis (not reviews of this pack).** `AstraCoreVsTemplateReview` and `OpusLevelPlacementCheck` both judged an earlier architecture diagnosis against revisions that predate this pack. Both returned `HOLD`.
2. **This pack's own review.** `AstraProjectFitAndLandingCheck` (`plan_judgment`) returned `HOLD` on the initial `lead-work-supply-and-layer-hygiene` draft at `banodoco/otto@346af1c5`.
3. **This pack's independent landing verdict.** `AstraLeadWorkSupplyV3Accept` returned **`ACCEPT`** on the narrowed `dev/projects/lead-work-supply/` pack — recorded in [§ 3](#3-independent-landing-verdict--accept), together with the owner ruling that lands it.

## 1. Prior architecture diagnosis — not reviews of this pack

Neither read below reviewed `lead-work-supply` or its predecessor draft. Their baselines are earlier than this pack's `346af1c5`, and their subject was an architecture diagnosis of the Otto/Astrid/Relay programme, not this project. Their placement conclusions are carried into this pack's approach; they are **not** this pack's independent review, and no part of this pack should be read as restating them.

### `AstraCoreVsTemplateReview` — `HOLD`

Basis: Otto `36889e8e` (incident baseline) and `83364d6e` (then-current main, four commits ahead, including [#992](https://github.com/banodoco/otto/pull/992) and [#993](https://github.com/banodoco/otto/pull/993)), `astrid-dev@e7bafba8`, and `personal-relay` at `ed8a63ef` plus substantial uncommitted changes. No files, GitHub state or deployment state were changed and no tests were run; three read-only scouts were deployed.

Principal findings, paraphrased:

- The draft's backlog statistic was wrong and its 80/20 causation attribution was not defensible; the real problem is the divergence between project status, recorded decisions, lane membership, actual authority and task progress.
- Neither the counted owner-only start gates nor the causation split survived scrutiny.
- The authority contradiction was overstated; the real need is an **opt-in, explicitly authorized programme delegation** covering eligible outcomes, placement, review-budget ceilings, reservations, expiry and exclusions — without equating a programme approval with authority over every future start.
- The planning pipeline is a deeper root cause, and changing `inputs.md` alone would break consumers: the authoring procedure, both effective starters, the lifecycle reader, the declared guards, the generated views and the consumer bindings must move together, with an unresolved later-phase credential decision unable to prevent authorized earlier work while an unauthorized early start still fails closed.
- Receipt verification: Core already supplies the ports; the defect was in the workspace adapter, and `#992`'s later reconciliation still compares a URL-shaped receipt against the same task-table data. A consumed review round must never be read as approval, and a historical `HOLD` must not authorize dependent work merely because its review row completed.
- P4's architectural decision (RS0-1 A) was already made; it should not be presented as an unmade binary choice.
- Moving software opinions out of the wheel is the wrong migration criterion: versioned, selected software-owned resources should land **inside the existing distribution first**, and be compared across Otto-dev, Astrid and a fresh software workspace plus a non-software negative witness before anything is retired.

### `OpusLevelPlacementCheck` — `HOLD`

Basis: `banodoco/otto` at `36889e8e` (incident baseline) and `83364d6e`, and `astrid-dev@e7bafba8` — **not** `personal-relay`; no tests were run. It accepted the three-level model as directionally right and corrected seven placements.

Principal corrections, paraphrased:

- **Decision rows are shared by all workspaces, not software-only.** `otto/views.py:901–919` requiring exactly one `## Owner decisions` heading is the true Core leak; `otto/software_lifecycle.py:164–179` is reached only through the `software.lifecycle` reader, so its behaviour is the problem, not its folder.
- **Core's permission lists are themselves a software org chart** and belong in the template/workspace; this amends a recorded `SP` decision.
- **Check-in, hand-over, owner-unavailable and basic pause/resume stay shared**, not software-only.
- **`STARVED` duplicates the existing `FEED`.** Keep the name `FEED`, show it to the Lead, and report the neutral fact that eligible work exists and nothing is being pulled.
- **The GitHub receipt verifier belongs in the template**, with *review finished* and *review accepted* recorded as separate facts, plus one "needs acceptance" readiness rule; rejecting `HOLD` outright would deadlock its own fix rows.
- **A template-only fix will not reach Otto or Astrid**, because both replace the same shared pages and neither selects the software template; promotion completes only when the local copy is deleted or reduced to real local differences.
- **The owner's specific setup is inside Core** (the `"peter"`/`"otto-owner"` literals in `dispatch_views.py`, `relay-cli` in `brief.py`, private boards in `chairman-meta-checkin.md`, `deploy.aws` in `launch.py`) and must move to workspace or host configuration.
- One ordered, approved list belongs in the existing `strategy.md`; no new record type and no second authority store.

## 2. This pack's review — `AstraProjectFitAndLandingCheck`

**Verdict:** `HOLD` on the initial draft `dev/projects/lead-work-supply-and-layer-hygiene/` at `banodoco/otto@346af1c5`. Ten blocking and two non-blocking findings. **All twelve are adopted.** It inspected the artifacts, the retained review responses, the live ruleset and the GitHub records read-only; it ran no tests and changed nothing.

**Recommended split — and this pack's reasoned departure from it.** The Lead work-supply problem is real, but the draft combined three independently useful outcomes with different owners, dependencies and urgency. The pack is **narrowed** to the genuinely new cross-cutting outcome and everything else is returned to its existing home — recorded under [plan.md — Existing work and decision](../plan.md#existing-work-and-decision) and [Interfaces and handoff](../plan.md#interfaces-and-handoff).

**A reasoned departure, recorded.** The review's original recommendation routed the neutral typed decision row (`LS-1`) into the **Organisation templates (`TM`)** work and the software-template decision scoping (`LS-2`) into the **Software development template (`SW`)** work. This pack **retains both inside `lead-work-supply`** — a **reasoned departure**, not an adopted split. Both packs are already **terminal on Otto's side**: `organisation-templates` reads **23/23** complete and `software-development-template` **21/23**, whose two open cards (`SW-9` astrid-dev adoption and `SW-11` the owner-named next workspace) are consumer/owner-side rather than Otto-side work. Re-opening finished packs would muddy their closure and their `T1` tags, and the row grammar together with the software scoping is one cross-reader contract that no single owner already holds.

| # | Finding (paraphrased) | Blocking | Disposition |
| --- | --- | --- | --- |
| 1 | The recorded independent reviews were not authentic: the evidence reconstructed exchanges that the retained reads had not produced, and embedded a machine path. | yes | **Adopted.** This file replaces them with accurately attributed summaries of the earlier reads, labels them prior architecture diagnosis and records this pack's own review separately; no machine path appears. The retained `LS-1`/`LS-2` scope is recorded above as a **reasoned departure** from the review's original `TM`/`SW` split. |
| 2 | The pack needs a **trusted manifest registration** in `scripts/review-stops.toml` **before** its records land; the guard reads the manifest from the merge's trusted first parent. | yes | **Adopted.** This pack declares no stops and edits no manifest; the registration is `LS-D2` and lands as a separate owner-approved pull request ahead of the records pull request, with `{ stops = [] }` the correct shape while queued and unallocated. |
| 3 | WIP prohibited routine new PR openings at the observed count; this is an operational instruction, not a required check. | yes | **Adopted (operational).** Land policy and records sequentially; obtain a specific owner exception or restore headroom first, and do not open draft PRs as storage. |
| 4 | `#992` is merged; its residual defect must not wait for `LS-2`, and there is no dependency on typed decision rows. | yes | **Adopted.** The residual independent receipt verifier is **not a card here**; it is a standalone urgent repair through `TD-5a` (`Dispatch → Transitions and dispatch`, [#175](https://github.com/banodoco/otto/issues/175)), covering both historical and live paths. |
| 5 | The proposed acceptance rule could deadlock a legitimate remediated `HOLD`. | yes | **Adopted.** *Review finished*, *resolved blocking findings / `ACCEPT`* and *publication authority* are kept apart — in `TD-5a`'s receipt contract and in this pack's `D5` invariant, preserving a valid exhausted-budget remediation. |
| 6 | `dev/strategy.md` is not an ordered approved backlog, and `FEED` is not authority. | yes | **Adopted into `LS-3`.** Define the minimal ordered strategy references and their accountable writer, join them to scope/lane/prerequisites/holds/custody/grants, and prove `FEED` with eligible work, `FEED` with no authorized candidate, `DRAIN`, unknown measurements and revoked authority; keep one strategy. |
| 7 | Decision scope is not delegation, and the draft reproduced the owner bottleneck (five unchecked rows became five owner asks). | yes | **Adopted.** Only the **two** genuine unresolved owner choices remain (`LS-D1`, `LS-D2`); every design/custody invariant moves into **Approach**, and `LS-2` proves an authorized early phase proceeds despite a later credential hold while unauthorized early work is refused. |
| 8 | `LS-1`/`LS-2` omitted the effective authoring and migration path and hardcoded `owner or lead`. | yes | **Adopted into `LS-1`/`LS-2`.** One neutral grammar with a **configurable actor reference**, a migration for existing rows, **both** effective starters, **both** generated views, matched ready/claim behaviour, explicit software selection, pinned-upgrade proof, and a missing-binding refusal. |
| 9 | `LS-5` combined unrelated work and misidentified both enrollment and file custody. | yes | **Adopted.** `LS-5` is removed as a card; the amendments are routed to their existing owners — `P3-5`, `P4-4`, `P5-5`, `MV`, `SP` (top-level enrollment gated behind a compatible pin greater than `v0.5.0`), the private board guidance (needs a named receiving card) and the `p1`/`multi-repo-delivery` reconciliation by their original holders. |
| 10 | The declared DAG did not enforce its own review or override gates, and `P5-5` was misread. | yes | **Adopted.** The chain is `LS-1 → LS-2 → LS-RS1 → LS-3 → LS-6 → LS-R` with blockers dispositioned before consumers advance; `P5-5` keeps per-target common-base/delta and pre-review **deletability**; consumer adoption stays separate; the receipt repair is not gated on this chain. |
| 11 | Tighten routes and proof boundaries. | no | **Adopted.** `LS-1` is `S` (new cross-reader semantics), `LS-6` is `N` for a predeclared oracle, and the witness requires identical **neutral** semantics, equal **software** behaviour between software witnesses, and the **absence** of inactive software behaviour in the non-software witness. |
| 12 | Reconcile the release references. | no | **Adopted.** The recommended home is **`Organisations → Templates`**, with [`dev/strategy.md:84`](../../../strategy.md) stated: two real consumers (`otto-dev` + `astrid-dev`) in their own release, a synthetic fixture **not** counted as the second, and `operational-control` a draft, downstream consumer only. `Architecture consolidation` is not the home — its `P1`–`P5` scope is specifically ordered. |

## 3. Independent landing verdict — `ACCEPT`

`AstraLeadWorkSupplyV3Accept`, an independent read of the narrowed `dev/projects/lead-work-supply/` pack (the four retained cards `LS-1`, `LS-2`, `LS-3`, `LS-6` plus the two review stops), returned **`ACCEPT`** with **zero remaining blockers**: every blocking finding from the earlier reads (#1–#4 and #6) is closed, and the narrowed pack is landable as two sequential pull requests. The owner then recorded the landing ruling on [banodoco/otto#174](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749) (27 December 2026): a narrow WIP exception for the 2-PR manifest-then-records landing plus one standalone `#992` receipt-verifier repair; the bounded 30-day `LS-D1` delegation (through 2027-01-26, `owner_only` retained for scope add/drop, permissions, credentials and security, irreversible deletion and publication); and the `LS-D2` allocation of this pack to **`Organisations → Templates`** ([#133](https://github.com/banodoco/otto/issues/133)) with the stops `LS-RS1` and `LS-R`, one round each. The manifest declaration lands as the policy pull request [#999](https://github.com/banodoco/otto/pull/999) ahead of this pack's records pull request; the run is **authorized** and `otto-lead` executes `LS-1 → LS-2 → LS-RS1 → LS-3 → LS-6 → LS-R`.

## Disposition

- **Nothing is claimed as landed by this record itself.** When it was written the pack was `queued`, unallocated and unowned; it is now **allocated and authorized** by the [owner ruling](https://github.com/banodoco/otto/issues/174#issuecomment-8129222749) — see [§ 3](#3-independent-landing-verdict--accept) — and this record alone authorizes no launch, no manifest change and no publication.
- **The narrowed pack keeps four cards' worth of genuinely new outcome** (`LS-1`, `LS-2`, `LS-3`, `LS-6`) plus the two review stops; the receipt verifier and the architecture hygiene are returned to their existing owners and appear here only as handoffs.
- **Two owner decisions only.** Everything else is a correctness constraint recorded in the approach, so the pack no longer manufactures an owner bottleneck.
- **Baselines are stated, not implied.** `AstraCoreVsTemplateReview` judged `36889e8e`/`83364d6e`/`e7bafba8` and `personal-relay` at `ed8a63ef`; `OpusLevelPlacementCheck` judged `banodoco/otto` at `36889e8e`/`83364d6e` and `astrid-dev@e7bafba8` **only** — **not** `personal-relay` — and recorded the owner-actor literal `"otto-owner"`. This pack's own review judged `346af1c5`.
