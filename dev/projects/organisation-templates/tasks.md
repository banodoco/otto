# Tasks — Organisation templates

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. TM-1 sets the final card boundaries.

**Task ids:** TM-1 to TM-12, RS1 and R.

**Critical path:** TM-1 → RS1 → TM-2 → TM-3 → TM-6 → TM-10 → R → TM-11 → TM-12. TM-3 onwards also wait on declared workspace shapes R and the declared transitions engine slice.

**Test inventory:**
- Otto's template, transition, check, effect and contribution tests;
- release-lane delivery's delivery tests;
- astrid-dev's Plan 117, release and check tests named in the design.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| TM-1 Empty base, catalogue mechanism and rehearsal fixture, agreed with the Foundation template owner | S | — | Read-only inventory of what `otto new` writes and what every workspace inherits; a toy-product fixture | Recorded decision on what "empty" keeps; fixture defined | [ ] |
| RS1 Review TM-1, one round | S | TM-1 | Read-only | Independent verdict and dispositions | [ ] |
| TM-2 Template catalogue: `otto new --template`, override by declaration | X | RS1 | `otto/cli.py`, `otto/templates.py`, starter | Empty default unchanged; each template installs and passes `otto check` | [ ] |
| TM-3 Lifecycle commands and readiness as declared transitions | X | TM-2 | Software development template; built-in guards | new, ready, claim, close, review, complete, move on a fixture; refusals at their lines | [ ] |
| TM-4 Evidence readers behind a GitHub source; a record citing a run | X | TM-3 | Guards and effects | CI result, ancestry, tree match and ready-proof read from recorded fixtures | [ ] |
| TM-5 Decision-evidence gate type and review-round budget | X | TM-3 | One check type, declared per rule | Completion, gap-boundary and planning-evidence cases refused without evidence | [ ] |
| TM-6 Release model: Draft → Final, freeze, publication slot, carry and move, ledger freeze, branches, approval on exact head, numbering | X | TM-3, TM-4 | Template declarations and commands; release-lane delivery hand-on items | A fixture release reaches Final; a Final edit is refused; a moved project shows in and out | [ ] |
| TM-7 Auto-merge effect, forms and workflows | X | TM-4 | Contribution effect behind configuration and a disposable-venue proof | Eligible record-only change merges on the venue; ineligible ones refused; off by default | [ ] |
| TM-8 Guidance: missing workstreams, qualification depth, environment and paid-hardware discipline; vendor specifics to references | S | TM-1 | `guidance/` and template guidance | Each workstream discoverable; no vendor text in core guidance | [ ] |
| TM-9 Marketing template from Astrid Marketing after DS-9 | X | TM-2 | Declarations and guidance only; waits for declared workspace shapes DS-9 | A fresh marketing workspace reproduces Marketing's checks and views | [ ] |
| TM-10 Otto dev adopts the software development template | X | TM-6, TM-7, TM-8 | `dev/`; `dev/delivery.py` retired; package publication through the template | `otto check` and views unchanged apart from listed changes; a release dry run | [ ] |
| R Final review, one round, then the owner's release | S | TM-9, TM-10 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| TM-11 astrid-dev adopts | X | R | Within astrid-dev's window; generic scripts retire | Parity in disposable copies; receipt listing the product binding with reasons; tested revert | [ ] |
| TM-12 Clean-room rehearsals, software and marketing | X | R | Fresh workspaces with toy content; no astrid-dev or Marketing files | Full cycle through a release to Final; one marketing production; every needed outside file recorded as a failure | [ ] |
