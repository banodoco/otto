# Tasks — Software development template

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. SW-1 sets the final card boundaries.

**Task ids:** SW-1 to SW-11, RS1 and R.

**Critical path:** SW-1 → RS1 → SW-2 → SW-5 → SW-8 → R → SW-9 → SW-10. SW-2 onwards also wait on organisation templates TM-5, declared workspace shapes R and the declared transitions engine slice.

**Test inventory:**
- Otto's transition, check, effect and contribution tests;
- release-lane delivery's delivery tests;
- astrid-dev's Plan 117, release and check tests named in the design.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| SW-1 Contract cut to what Otto dev and astrid-dev both use; excluded items listed | S | — | Read-only; astrid-dev and Otto dev as witnesses | Each item with both witnesses or a reason it stays local | [ ] |
| RS1 Review SW-1, one round | S | SW-1 | Read-only | Independent verdict and dispositions | [ ] |
| SW-2 Lifecycle commands and readiness as declared transitions | X | RS1 | Template declarations; built-in guards | new, ready, claim, close, review, complete, move on a fixture; refusals at their lines | [ ] |
| SW-3 Evidence readers behind a GitHub source; a record citing a run | X | SW-2 | Guards and effects | CI result, ancestry, tree match and ready-proof read from recorded fixtures | [ ] |
| SW-4 Decision-evidence gate type and review-round budget | X | SW-2 | One check type, declared per rule | Completion, gap-boundary and planning-evidence cases refused without evidence | [ ] |
| SW-5 Release model: Draft → Final, freeze, publication slot, carry and move, ledger freeze, branches, approval on exact head, numbering | X | SW-2, SW-3 | Template declarations and commands; release-lane delivery hand-on items | A fixture release reaches Final; a Final edit is refused; a moved project shows in and out | [ ] |
| SW-6 Auto-merge effect, forms and workflows | X | SW-3 | Contribution effect behind configuration and a disposable-venue proof | Eligible record-only change merges on the venue; ineligible ones refused; off by default | [ ] |
| SW-7 Guidance: missing workstreams, qualification depth, environment and paid-hardware discipline; vendor specifics out of core | S | SW-1 | `guidance/` and template guidance | Each workstream discoverable; no vendor text in core guidance | [ ] |
| SW-8 Otto dev adopts the template | X | SW-4, SW-5, SW-6, SW-7 | `dev/`; `dev/delivery.py` retired; package publication through the template | `otto check` and views unchanged apart from listed changes; a release dry run | [ ] |
| R Final review, one round, then the owner's release | S | SW-8 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| SW-9 astrid-dev adopts | X | R | Within astrid-dev's window; generic scripts retire | Parity in disposable copies; receipt listing the product binding with reasons; tested revert | [ ] |
| SW-10 Clean-room rehearsal | X | R | Fresh workspace, toy product, no astrid-dev file | Full cycle through a release to Final; every needed outside file recorded as a failure | [ ] |
| SW-11 The owner's next development workspace starts from the template | X | SW-10 | When the owner names it | Stands up with its product binding only; receipt | [ ] |
