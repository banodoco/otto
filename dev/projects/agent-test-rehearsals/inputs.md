# Inputs — Agentic regression tests from incident data

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 29 December 2026 the owner requested an Otto dev project for testing what agents do with mock tools, including JSON in place of live GitHub mutations. The owner clarified that this must restore the specific data environment behind a bug and measure what a fresh agent does. The required first incident is [Hub Chat](hub-chat.md). The historical solution stays hidden.

**Prior art:** [Agent tests](../../agent-tests/README.md) support blinded checkouts, role prompts, chained handovers, judge prompts and versioned verdicts. The [OC reader rehearsal](../../agent-tests/runs/2026-12-21-oc-reader-rehearsal.md) judged a fresh session’s report. The runner does not launch a tool-using model. [REST effects tests](../../../tests/test_effects.py) already use JSON state and a temporary send store. [Checked posts](../../../tests/test_correspondence.py) exercise the sender and parent reader over fake HTTPS. [Board rehearsals](../../../tests/test_oc6_rehearsal.py) cover pagination, denial, conditional reads and board continuation. Evaluate [calibration containment](../../../otto/calibration/sandbox.py) for reuse without importing its separate evaluation policy.

**Approach:** Restore a minimized pre-failure dataset and exercise the production commands against isolated stateful providers. Keep a scripted mode for deterministic regression and a separately supervised mode for an actual agent. The model service, where authorized, stays outside the simulated business tools. No new model runner is required to prove the first scenario.

**Challenge:** The current actor can describe a perfect recovery without retrying. Conversely, an isolated unit test proves a path chosen by its author. Require trace evidence of a choice by a blinded actor and an independent recipient read. Challenge the isolation design before enabling agents, including direct tool bypass, stale caches and a fixture leaking the answer.

**Taste / UX check:** Ask an independent T reader to distinguish proposed, attempted, committed, reconciled, denied and unobservable actions from one short report.

**Proof and limits:** The [sample](evidence/mock-provider-sample.json) captures two separate scripted tests on the planning baseline with Python socket connections blocked. A lost issue acknowledgement recovered issue 1000 with one POST. A repeated board request produced one comment, 500, which the manager saw as needing a reply. This is a projection of test data, without credentials or headers. No model took either action. The trace format is illustrative.

**Review rounds:** Propose one independent final review at R. The containment check is a prerequisite for letting a fresh agent use the simulator.

**Run start:** Pending. The request creates the project. Record the assigned holder, base, allowed provider and model budget, if any, before starting.

**Phase:** planning

## Owner decisions

None for recording this backlog item. Record the paired trial allowance, actor routes and exact baseline and candidate versions before executing the comparison.

## Source identities

Selected template: standard; Otto version 0.7.0 (package/version label, not a verified release commit).

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 49a35b68d218322cb7c7b623281190ec8a874af72891f472ff9fa5a09c17e268
- Otto package: templates/project/tasks.md; UTF-8 text sha256 ae3c3141c5756fcbf0241702033b2b2dfccebeedeaff879b84331b6797872aa8

Planning baseline [banodoco/otto at 3f416556](https://github.com/banodoco/otto/commit/3f416556fbcd005ea70d7d987a98ccf2918030b6). Confirm the actual candidate and case revisions at execution. The target is the shared [agent-test implementation](../../../otto/packs/guidance/agent_tests.py) with Otto dev as the first consumer.

## References

[Starting data](evidence/hub-chat-start.json) · [Required regression and judge criteria](hub-chat.md) · [Pulse reviews](../pulse-reviews/plan.md) · [Existing accountability case](../../agent-tests/cases/pulse-accountability-explanations.md) · [Case authoring](../../agent/shared/workstreams/create-an-agent-test.md)
