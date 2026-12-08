# Tasks — Software development template

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. SW-1 sets the final card boundaries.

**Task ids:** SW-1 to SW-11, RS1 and R.

**Critical path:** SW-1 → RS1 → SW-2 → SW-5 → SW-8 → R → SW-9 → SW-10. SW-2 onwards also wait on organisation templates TM-4 and TM-5, declared workspace shapes R and the declared transitions engine slice.

**Test inventory:**
- Otto's transition, check, effect and contribution tests;
- release-lane delivery's delivery tests;
- astrid-dev's Plan 117, release and check tests named in the design.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| SW-1 Contract cut to what Otto dev and astrid-dev both use; excluded items listed; boundary with declared transitions recorded | S | — | Read-only; astrid-dev and Otto dev as witnesses; the sense check's finding 1 as the starting cut | Each item with both witnesses or a reason it stays local; the release defined by commitment, not numbering | [ ] |
| RS1 Review SW-1, one round | S | SW-1 | Read-only | Independent verdict and dispositions | [ ] |
| SW-2 Lifecycle commands and readiness as declared transitions | X | RS1 | Template declarations; built-in guards | new, ready, claim, close, review, complete and move on a fixture; a recorded no-review reason accepted; refusals at their lines | [ ] |
| SW-3 Selectable evidence readers; local or hosted proof receipt by venue; a record citing a run | X | SW-2 | Guards and effects | Ancestry, tree match, ready-proof and CI result from recorded fixtures; a local MERGED receipt accepted where the venue is local | [ ] |
| SW-4 Shared decision-evidence checks through the pull-request base and body interface; review-round budget | X | SW-2 | Registered checks; judgement predicates stay local | Completion, gap-boundary and planning-evidence cases refused without evidence in both witnesses | [ ] |
| SW-5 Release model by commitment, allocation, cut, bar, decision, publication receipt and carried work; Final record check | X | SW-2, SW-3 | Template declarations and commands; selects release-lane delivery's packaged guards | A fixture release reaches Final; editing or deleting a Final record is refused; a carried item shows in and out | [ ] |
| SW-6 Auto-merge effect behind contribution automation's trusted inspection; self-claim and generated refresh routes; forms and workflows | X | SW-3 | Scoped caller; disposable venue | Eligible request merges through required checks; a changed head and a foreign request leave others untouched; off by default | [ ] |
| SW-7 Guidance: remaining engineering workstreams reusing existing procedures; qualification depth; vendor specifics out of core. Also the Lead and lane procedures this release runs on from the bootstrap (dividing a release into lanes with the owner, the Lead's check-ins and gates, running a lane from its brief with an hourly parallelism pass) and fuller release and lane templates, placed where TM-1 says | S | RS1 | `guidance/` and template guidance; release-lane delivery's delivery home after M2; carried from RD-7 (owner, 6 December 2026): retiring the workspace-delivery bootstrap `dev/releases/workspace-delivery/references/astrid-execution.md` and switching its live callers in `dev/agent/start.md`, the lane brief and `dev/releases/workspace-delivery.md` | Each workstream discoverable; no vendor text in core guidance; the organisations release's bootstrap retired with nothing it bound left unported or unexplained; the workspace-delivery bootstrap (carried from RD-7) retired only after equivalent inherited guidance and a proven handoff, per release-lane delivery's adoption contract, with its live callers switched | [ ] |
| SW-8 Otto dev adopts the template | X | SW-4, SW-5, SW-6, SW-7 | `dev/`; `dev/delivery.py` retired; package publication through the template | `otto check` and views unchanged apart from listed changes; at R, Otto publishes through the template with tag, artifact and installed identity recorded; carried from RD-7 (owner, 6 December 2026): a disposition for each local rule `dev/delivery.py` holds, listed in the [RD-7 receipt](../release-lane-delivery/evidence/rd7-transfer-receipt.md#stopped-operations-the-review-did-not-cover) (M1/M2/closure gates, publication and candidate-version checks, carry checks, the `delivery-qualification` view) | [ ] |
| R Final review, one round, then the owner's release | S | SW-8 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| SW-9 astrid-dev adopts | X | R | In astrid-dev's own release, including AD-4's release and lane workflow (moved here 8 Dec 2026), shadow then switch; commands, in-flight Plan 38 work and agent tests preserved | An ordinary and a carried task rehearsed against the released pin, with a refusal and a tested revert; receipt listing the product binding with reasons | [ ] |
| SW-10 Combined clean-room rehearsal on the released template and a supported host adapter | X | R | Fresh actor, shipped front door only, toy product; waits for agent hosts and boards HB-3 | Project through merged-head proof, approval, publication and carry; addressed wake and handoff; stale proof refused; interrupted session recovered; next agent recovers state; independent receiver | [ ] |
| SW-11 The owner's next development workspace starts from the template | X | SW-10 | When the owner names it | Stands up with its product binding only; receipt | [ ] |
