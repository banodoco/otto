# Tasks — Milestones and unified calendar

[Plan](plan.md) · [Inputs](inputs.md)

**Critical path:** MC-1 → RS1 → MC-2 → MC-3 → MC-4 → MC-6 → R → MC-7 → MA-2 → MA-3 → MA-4. MC-5 and MA-1 join at MC-6; all implementation cards are provisional until MC-1 and owner run start.

**Test inventory:** At MC-1 inventory existing record, resolver, config, view, template, check registry, CLI, wheel/setup and adoption tests; name exact selectors. Marketing uses its existing Otto check and focused tests of local projection/approval mapping, plus deterministic calendar regeneration. Do not replace existing checks.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| MC-1 Contract and inventory | X | — | Read-only architecture audit; worked generic and Marketing examples; exact model, owners, reference/projection contract, state and date semantics; independent critique | Accepted minimal contract and concrete negative cases; exact file/test inventory and bounded estimates | [ ] |
| RS1 Contract review | X | MC-1 | Independent review of identity, dependency semantics, projection and authority boundary; owner decision on review count | Dispositions and accepted schema; no duplicate source or implicit approval | [ ] |
| MC-2 Records and validation | N | RS1 | Common optional reader/config using existing resolver; source diagnostics; duplicate/unknown/date/type/state/ref/cycle/evidence checks | Valid mixed owners plus invalid and absent-section fixtures | [ ] |
| MC-3 Readiness and gates | N | MC-2 | Pure state/condition calculation; explicit as-of date, dependency and terminal rules | Frozen-date tests for ready/waiting/blocked/cancelled/overdue and authority separation | [ ] |
| MC-4 Unified views and queries | N | MC-3 | Shared query, filters, deterministic calendar/delivery views; existing check/view/CLI seams | Multi-project aggregation, sorting/filtering, undated entries and regeneration no-op | [ ] |
| MC-5 Templates and guidance | N | RS1 | Common optional project milestone shape, installed guidance/startup references; coordinate shared files with MC-2/4 | Fresh agent finds inherited guidance; old projects unchanged, new optional records validate | [ ] |
| MA-1 Marketing mapping design | N | RS1 | Inventory existing Posts and direction rules, consumer projection and calendar replacement; no consumer writes | Worked X/Instagram rows, per-channel gates and invalid approval cases; no duplicate state | [ ] |
| MC-6 Integrated installed proof | X | MC-4, MC-5, MA-1 | Core tests, root/nested clean wheel, populated upgrade; generic release and disposable Marketing-shaped fixture | Exact installed candidate, all completion controls, existing no-milestone workspaces unchanged | [ ] |
| R Independent integrated review | X | MC-6 | Review exact integrated core and consumer mapping proof | Accepted verdict or blocking fixes before release | [ ] |
| MC-7 Package release handoff | N | R | Prepare exact verified package and release receipt; actual tag only on separate owner approval | Verified immutable tag/source identity and recovery pin | [ ] |
| MA-2 Adopt in existing Marketing workspace | N | MC-7, MA-1 | Pin approved version; adopt existing Tires campaign and first piece, update piece template and guidance; preserve old data; no guessed delivery dates as commitments | Exact before/after record and Posts parity; optional undated milestones or owner-agreed dates | [ ] |
| MA-3 Unified Marketing views | N | MA-2 | Wire common calendar/projection and delivery view; remove superseded posts-only renderer, keep existing post checks | Each post appears once, existing status and links preserved, actual approval evidence remains local | [ ] |
| MA-4 Consumer acceptance and promotion | X | MA-3 | Exact consumer CI and focused approval/changed-content controls; ordinary PR review; promotion only with approval | Actual pin, green checks, no-op regeneration, rollback evidence, no live publication; record closure | [ ] |

No run or publication is authorized by these rows. Route tags are recommendations; independent review uses the actual high-judgment role resolved at dispatch. If MC-1 determines existing validation or templates already provide a needed seam, reuse it and narrow the card.
