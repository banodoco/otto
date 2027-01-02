# Inputs — Pulse resolutions

[Plan](plan.md) · [Task cards](tasks.md) · [Source and proof map](sources.md)

## Planning evidence

**Scope decision:** On 31 December 2026 the owner requested research, a reviewed Otto project and a placement request on the Lead board. The requested outcome is a personal checklist at every Pulse level, including probable issues, interventions, dismissals, replies, evidence of completion, six- and twelve-hour checks, hourly triage and escalation after neglect. The command shape and fallback times are proposals. No assignment, launch or live schedule change was requested.

**Prior art:** Luna and Terra traced sources, history, role guidance and overlapping work against [Otto 9d573b3c](https://github.com/banodoco/otto/commit/9d573b3cc481f10e38be40152d50ba76a413cc0a). Three observations determine the scope.

1. [The Lead pilot](https://github.com/banodoco/otto/issues/174#issuecomment-8172816419) staged two answers but could not publish the checked STATUS. The [original plan](https://github.com/banodoco/otto/pull/1157) and [landed implementation](https://github.com/banodoco/otto/pull/1158) already separate delivery, response and verification. [The reader](../../../otto/pulse_reviews.py#L1339) includes reported and even contradicted fixed claims in `--reviews fixed`. It cannot serve as a list of proven recoveries.
2. On [the Lead board](https://github.com/banodoco/otto/issues/174#issuecomment-8262727410) the lane reported new landings and explicitly retired [one earlier block](https://github.com/banodoco/otto/issues/174#issuecomment-8192962331). [The later hourly STATUS](https://github.com/banodoco/otto/issues/174#issuecomment-8264417968) still reported other waits. [#1320](https://github.com/banodoco/otto/pull/1320) separates an answer from recovery and limits the reach of a mirror's closure. Use the shape of the incident in fixtures, without live data or inferred proof.
3. [Interventions](../../../docs/pulse.md#stalls-and-what-is-being-done-about-them) show latest attempts. Answered, retired or aged-out items can leave the read. [The managed view](../../../otto/pulse_review_cli.py#L829) folds before creating a receipt. [The writer](../../../otto/packs/boards/reviews.py#L200) compacts it and can report a history gap. A fourth, transient concern can escape an after-the-fact list. [The source map](sources.md) identifies exactly what to keep.

**Current cadence:** [Defaults](../../../guidance/settings.md#check-in-cadence) give orchestrators a 30–60 minute fallback and Release Leads an hourly one. Initiative Leads have a six-hour fallback and the Chairman a three-hour pass. Managers need their actual binding checked. Workers report milestones. Check actual overrides before recommending any changes. The six- and twelve-hour Lead Deep Dives answer a separate question from whether a specific fix worked.

**Approach:** Leaving things alone makes a holder reconcile ordinary Pulse, interventions, outstanding mail and review history each hour. A display-only filter loses that fourth item and the retirement reason. A separate tracker would repeat assignments and closure rules. Extend the existing reader and preserve only otherwise lost evidence on its checked path. This replaces the manual comparison. It adds no recurring second scan or acknowledgement form.

**Challenge:** Two independent Astra Max planning reads returned HOLD on the initial proposal. The planner checked their findings against the [Golden Path](../../technical-philosophy.md#4a-operational-accountability-the-golden-path-custody-verification--escalation), source and fixtures. These are planning decisions. Delivery still has to demonstrate them.

| Findings | Disposition in this draft |
| --- | --- |
| Architecture 1 and 2, coverage and loss before delivery | Accepted. RES-1 inventories the signal families and RES-3 tests loss of the fourth item, bounded carry and reconstruction by a clean reader. |
| Architecture 3 and workflow 3, positive evidence | Accepted. The [source map](sources.md) separates a supported wait from an actual dismissal. Keep the retirement, original reply and stage evidence before they disappear from open lists. |
| Architecture 4 and workflow 1, missing hourly checks | Accepted. RES-4 tests coverage against the expected slot, including no findings, no holder, silent local checks and remote uncertainty. Adoption requires a verified hourly route. |
| Architecture 5 and workflow 2 and 4, clocks and escalation | Accepted. Show gaps for late checks and count only eligible omissions. The holder acts through existing routes. No new age-triggered sender. |
| Architecture 6 and workflow 5, remove duplicate work | Accepted. One read feeds both views. Keep slot, handles and checked STATUS. No second workflow for operators or blanket access to subordinate history. |

**Written-plan review:** A fresh Astra Max reader held draft `e90c6eb7`. All six findings were accepted. The first four were blocking.

| Risk | Required demonstration |
| --- | --- |
| Early truncation | RES-1 and RES-2 count 41 eligible waits before the cap, hide the sibling and include a green owner ask with no mail. |
| Wrong holder credited | RES-4 distinguishes two assignments, a schedule change and simultaneous modes using the existing occurrence evidence. |
| An unchanged failure vanishes | RES-3 and RES-4 retain the first real result per checkpoint once. A clean supervisor sees the six-hour failure and twelve-hour recovery. |
| Reply drops a guarded duty | RES-2 groups by logical board and uses available dispatch evidence. Missing or rejected proof leaves the reply visible and the duty unsettled. |
| Double entry | Keep native receipts. Require a managed answer only for a delivered handle. RES-4 separates an ordinary explanation from that proof. |
| Extra alert | Reuse the [second-miss exception](../../../otto/pulse_reviews.py#L1294). RES-4 checks one identity at faster and hourly cadences. |

**Taste / UX check:** Planning judgment uses the `plan_judgment` purpose in [model routing](../../model-routing.yaml), with independent Astra Max readers requested by the owner here. At RES-2 have a fresh read-only `T` reader try the mixed list as a holder and supervisor. Require them to identify who acts, what was tried and which result is still unproven without a second list. Apply useful simplifications in that card. This is design feedback, outside the two delivery rounds.

**Proof and limits:** Use reproducible fixtures with fixed UTC and isolated providers. Compare full and compact output, independent supervisor reconstruction, response and delivery counts and a missing-evidence control. The [pilot limits](../../../docs/pulse.md#evidence-and-pilot-limits) matter. A shared login cannot attribute a send, the stock CLI has no enrolled publication verifier and a silent receipt can be local only. Report gaps explicitly. No live adoption claim follows from a fixture.

**Review rounds:** Under [standing approval #1215](https://github.com/banodoco/otto/pull/1215), register [one RS1 and one R](../../../scripts/review-stops.toml) separately before the project records. One independent `review` round each, with linked verdicts. RS1 protects the shared identity and evidence rules before reader and receipt changes diverge. R checks the joined result. Resolve blocking findings before proceeding. No reset or extra delivery round.

**Run start:** Authorized. The owner's ruling of 2 January 2027 ([`#174/8306008224`](https://github.com/banodoco/otto/issues/174#issuecomment-8306008224); lane copy [`#590/8306008697`](https://github.com/banodoco/otto/issues/590#issuecomment-8306008697)) places the pack in **runtime-and-allocation** ([#590](https://github.com/banodoco/otto/issues/590)) with `runtime-and-allocation-orchestrator` (`i-0a04cbb936d0732fe`) as accountable holder. **`RES-1` only** starts, from base `221c79e2` (`origin/main`, the merge of [#1450](https://github.com/banodoco/otto/pull/1450)) on branch `runtime-and-allocation/res-1`, route `N` (frozen fixtures; no production reader written), limits as the card row sets them and proof venue the focused `tests/` modules. `RES-2`–`RES-4` stay held until `RES-1`'s `RS1` review accepts **and** the explicit single-writer custody transfer for the six Pulse and reviews modules is recorded on [#590](https://github.com/banodoco/otto/issues/590) (custody today `reliability-20261229`, [#1243](https://github.com/banodoco/otto/issues/1243)). No host, schedule or spend change.

**Phase:** delivery

## Owner decisions

- [x] [actor: owner, blocks: project:pulse-resolutions, status: resolved] RES-D1 — Accept scope and choose placement after the Lead's recommendation. **Resolved** by the owner's ruling of 2 January 2027 ([`#174/8306008224`](https://github.com/banodoco/otto/issues/174#issuecomment-8306008224); lane copy [`#590/8306008697`](https://github.com/banodoco/otto/issues/590#issuecomment-8306008697)): the pack is placed in the **runtime-and-allocation** lane ([#590](https://github.com/banodoco/otto/issues/590)) with `runtime-and-allocation-orchestrator` as accountable holder — not the Reliability lane. `RES-1` starts; `RES-2`–`RES-4` stay held on the custody transfer. Current priorities and holders are preserved.
- [x] [actor: owner, blocks: task:pulse-resolutions/RES-4, status: resolved] RES-D2 — Recommend an hourly maximum between active continuing holders' Fast Pulse checks, keeping faster wakes, plus 6h and 12h prompts only where no applicable check exists. **Resolved** by the owner's ruling of 2 January 2027 ([`#174/8306008224`](https://github.com/banodoco/otto/issues/174#issuecomment-8306008224); lane copy [`#590/8306008697`](https://github.com/banodoco/otto/issues/590#issuecomment-8306008697)): the **hourly ceiling is accepted** for active continuing lanes, with `6h`/`12h` prompts only where no applicable check exists, built and proved offline first and kept explicitly marked where slower (Chairman 3h, Initiative Lead 6h, parked lanes). Affected bindings, capacity and operator are decided before adoption. The separate Deep Dives, personal views and bounded-worker milestones are unchanged.

## Source identities

The baseline above is for design. The development pin was [9571f721](https://github.com/banodoco/otto/commit/9571f7217f011969952488f5b1c22ddabdb35ac9). Before implementation compare the intended base, actual package and open work at each shared symbol.

- [Pulse recovery](../pulse-recovery/tasks.md) owns worker outcomes, durable managed duties, sender proof and review presentation in PRC-3 through PRC-6. [Fast Pulse](../pulse-read-performance/tasks.md) owns read cost and parity. Consume landed behavior first. Agree on a single writer before editing shared functions. Remove any work already supplied by either project.
- [Unified escalation](../pulse-escalation-and-reliability/tasks.md) owns the protocol and alert transport. Use the landed [loop fixtures](../../../tests/fixtures/golden_path/loop_closure/manifest.json) now. [Role schedules](../unified-role-schedules/tasks.md) owns clocks and delivery. A due time arms no timer here.
- [Actor agenda](../actor-agenda/plan.md) covers wider obligations and [Operational issues](../operational-issues/plan.md) proposes durable incidents. Neither is required to show a Pulse finding. Link existing issues where relevant. Keep neighboring project scopes and their review allowances intact.

## References

[Planning procedure](../../../guidance/workstreams/plan.md) · [Otto dev overlay](../../overlays/plan.md) · [Reporting contract](../../agent/shared/workstreams/check-in.md) · [Cadences and overrides](../../../guidance/settings.md#check-in-cadence) · [Adoption notes](../../../docs/pin-instructions.md)
