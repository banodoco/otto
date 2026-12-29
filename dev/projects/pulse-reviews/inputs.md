# Inputs — Pulse reviews and verified follow-through

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 29 December 2026 the owner requested an Otto dev project covering tool-driven answers, validation, responsibility and escalation, including a recreation of the actual Otto Hub Chat stall. Prefer existing board comments for routine reviews. Keep optional systemic concerns discoverable after a local fix.

**Prior art:** [Pulse concerns](../../../otto/pulse_concerns.py) already validate bounded explanations. The [check-in parser](../../../otto/packs/boards/checkin.py) compares semantic changes. The [planner](../../../otto/packs/boards/comms.py) identifies one slot and checks prior gate facts. The [writer](../../../otto/cli/__init__.py) handles silence, reconciliation and confirmed sends. The [assignment model](../../../otto/core/workspace.py) includes optional reporting relationships. Use existing review and [Chairman](../../../guidance/workstreams/chairman-meta-checkin.md) procedures.

**Approach:** Use managed delivery receipts for what reached an assignment, one checked board batch for the judgment and independent evidence for the result. A board-only scheme cannot record silent completions. Opening an issue for every answer would duplicate ownership. Prefer interventions on exceptions over universal sign-off.

**Challenge:** The independent planning review identified four failures even with compliant agents. A change can disappear on a quiet pass, a self-report can look like a start, a merge can erase an outstanding instruction and quoted review text can change an older reader’s state. The [task proofs](tasks.md) address all four. Planning review consumed no delivery round.

**Taste / UX check:** PV-T assigns Astra Max a read-only design task. The result should let the reader find the next actor, reason, evidence and escalation in a compact view, expand a justified wait and distinguish changed from unchanged results. Show one row per outcome across overlapping releases.

**Proof and limits:** The original post-merge read at `231e7d68` showed three ready cards and unread starts. Both lane check-ins used seconds where the check-in parser expected minute precision. Normalizing the timestamp still left a busy lane with unrelated gates. The reviewed baseline suppressed a hypothetical unknown response line on unchanged counts. These are regression inputs, not evidence that the planned feature exists.

**Review rounds:** Two independent Astra Max rounds, within the owner’s requested allowance of one or two on 29 December 2026. RS1 assesses the finished build before the trial. R assesses the final candidate and observed behavior before wider use. Each gets one round. The earlier PV-T design task consumes neither.

**Run start:** The owner appointed Codex on 29 December 2026 to run the project, complete reviews and fixes, ship to main and activate on the Otto Lead. Use Luna for normal work, Terra for extra hard work, Sol for super hard work and Astra Max for design and the two independent reviews. Leave fleet defaults unchanged. After the reviewed rollout, observe the Lead passively every three hours for one day.

## Build and verification

[Implementation #1158](https://github.com/banodoco/otto/pull/1158) delivered Otto 0.8.0 to main for the Lead pilot. The owner asked for both assessments and fixes before activating the Lead. R therefore examined historical board traffic and a controlled check-in before the first live write. Organic uptake remains a separate observation.

- **RS1** held [2a46591e](https://github.com/banodoco/otto/commit/2a46591e) for custody, preflight, actual source proof, valid waits and repeat suppression. [f8c81f23](https://github.com/banodoco/otto/commit/f8c81f2338bc871346fcd7b007180c71a7bdea0a) added those safeguards. A controlled repeat posted once across three passes.
- **R** held that revision because logging and self-assignment still counted as progress. [aee7f8c6](https://github.com/banodoco/otto/commit/aee7f8c6447e0a5aff316f016ecf80162f89b704) addresses the closure criteria. The pilot checks the inspected Git blob of `otto/packs/boards/boards.py` from [#1154](https://github.com/banodoco/otto/pull/1154). Both header fields use canonical decimal validation. A change to this file needs fresh inspection. Eight controls covering no-op edits and misreported content failed to establish progress. The original source verified as an implementation start. Neither a merge nor delivery follows from this result.
- **Local checks** passed for 799 focused cases. Consumer replay passed 14 and skipped three external cases. A locally installed wheel reported 0.8.0. See the [operator guide](https://github.com/banodoco/otto/blob/aee7f8c6447e0a5aff316f016ecf80162f89b704/docs/pulse.md#managed-review-in-the-normal-check-in).
- **Read-only comparison** covered seven [Lead STATUS posts](https://github.com/banodoco/otto/issues/174#issuecomment-8171460302) and five [lane STATUS posts](https://github.com/banodoco/otto/issues/590#issuecomment-8171618284) including idle slots and two posts for the same lane slot. No managed receipts existed. A disposable sender replayed the 13,577-byte Lead body with nine earlier messages, preserved all 14 recipients and the original evidence, and captured one response in one simulated send. A shared bot and a missing Chairman binding limit cross-host conclusions. Unavailable evidence stays unknown.

Stop the managed path with `OTTO_PULSE_REVIEWS=off` if a check-in changes an existing obligation, invents delivery or duplicates an effect. Preserve the receipts. No new wakes, automatic messages or deployment to other roles are part of this trial. The two HOLD verdicts remain in the task history. Record remediation on each associated fix card.

**Trial handoff.** At 02:56 UTC on 29 December 2026 [a request was posted on #174](https://github.com/banodoco/otto/issues/174#issuecomment-8172322427) for standard GitHub review of #1158 and adoption after merge. All 28 checks passed on aee7f8c6. Only the assigned holder may run the managed pass. The local checkout refused an unbound host. A request or ordinary Pulse read alone cannot establish adoption.

## Live trial

The [Lead App approval](https://github.com/banodoco/otto/pull/1158#pullrequestreview-6539508077) covered `34a92497`, including #1160 and #1161. All 28 checks passed. The [merge to main](https://github.com/banodoco/otto/commit/fd264b5b8bf6f8a97c66b906e2acaf0429883df5) at 03:12:29 UTC on 29 December 2026 has the same tree as the tested integration through #1162. That tree passed 950 tests plus 19 work supply cases. A clean checkout reported version 0.8.0. Its read-only Lead view showed two open items, the verified implementation start and an explicit gap in the reporting path to the Chairman.

The [Lead decision on #590](https://github.com/banodoco/otto/issues/590#issuecomment-8172677271) at 03:12:51 UTC authorized a fresh compatibility recording for #1154 after #1161 and #1158 touched the same evidence. The Lead specified a 04:00 UTC expectation. That action shows continued work. Attribution to a managed pass requires separate evidence.

The [first Lead STATUS](https://github.com/banodoco/otto/issues/174#issuecomment-8172816419) at 03:19 UTC acknowledged the handoff and reported running the managed pass on the merged commit. The Lead staged a fix retiring a stale lane loop and a follow-up for missing project ownership due at 12:00 UTC. The checked sender refused publication because the host lacked `OTTO_BOARD_POSTER` and `OTTO_BOARD_SEND_STORE`. The [existing host configuration repair](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8169515672) covers both. One ordinary STATUS is visible without a managed review section. This establishes reported use. Independent readback of a published response remains open.

Eight passive checks are scheduled from 06:12 UTC on 29 December through 03:12 UTC on 30 December. Check the current claim and assignment, delivery and slot, normal STATUS, coverage, answers and independent evidence. Missing local receipts or a shared bot alone cannot establish neglect. Do not send coaching messages, create follow-up issues or wake a role during observation.

**Phase:** bounded Lead observation

## Owner decisions

The owner commissioned this as a directly managed project. Do not silently add it to an existing lane. The adoption message goes to the Otto Lead on #174. Read #590 for comparison. Only the current holders publish their own check-ins. If binding or evidence is incomplete, preserve the normal workflow. The dev checkout alone lacked a complete reporting graph and Deep Dive log at the planning baseline.

## Source identities

Selected template: standard; Otto version 0.7.0 (package/version label, not a verified release commit).

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 49a35b68d218322cb7c7b623281190ec8a874af72891f472ff9fa5a09c17e268
- Otto package: templates/project/tasks.md; UTF-8 text sha256 ae3c3141c5756fcbf0241702033b2b2dfccebeedeaff879b84331b6797872aa8

Planning baseline [banodoco/otto at 3f416556](https://github.com/banodoco/otto/commit/3f416556fbcd005ea70d7d987a98ccf2918030b6). Confirm the candidate SHA, effective installed package, current receipt readers and role bindings at launch. Separate source, installed and operational proof.

## References

[Hub Chat incident and sources](../agent-test-rehearsals/hub-chat.md) · [Run the existing workflow](../../../guidance/workstreams/check-in.md) · [Agent rehearsal project](../agent-test-rehearsals/plan.md)
