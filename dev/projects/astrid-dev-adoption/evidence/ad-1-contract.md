# AD-1 — Inventory and proposed adoption contract

[Project](../plan.md) · [Inputs](../inputs.md) · [Task card](../tasks.md) · [Focused proof](ad-1-proof.md) · [Actor/judge baseline](ad-1-baseline.md)

**Author:** otto-adoption-AD1-author, ChatGPT Pro; session `6b10aecd-8fe4-83eb-9a29-fa5edb5346de`.

**Status:** AD-1 evidence for manager proof and the existing RS1. These are conditional adoption dispositions, not executed changes or an accepted implementation contract. No review was commissioned.

## Authority and exact sources

The [lane brief](../../../releases/workspace-delivery/briefs/workspace-delivery.md), its [Otto bindings](../../../releases/workspace-delivery/references/astrid-execution.md), the AD-1 card and [GO AD-1](https://github.com/banodoco/otto/issues/72#issuecomment-7361940165) govern this work. The start message narrows execution: no Astrid command, actor/judge rerun, live work or paid/costly work. The manager proves the candidate in its own Otto checkout. [Manager clarification](https://github.com/banodoco/otto/issues/72#issuecomment-7362567653) fixes the final receipt fields.

| Identity | Exact value |
| --- | --- |
| astrid-dev main read | `ca595a399688a834c97cbd755d135dcea7ced882` |
| astrid-dev tree | `1a216b0106bf6d6605a7a621e77d5749cedfbcf1` |
| Otto authority/main/project base | `67502ac087263b859605f64278458abacc9cab20` |
| Author branch | `task/astrid-dev-adoption/AD-1`, created from that base |
| Pinned worker procedure | astrid-dev `7d7fea983e689240a2d9abc9c1770a98e358024f`, `agent/roles/worker/chatgpt-task.md` |
| Actual Dev Otto pin | `v0.3.0`, `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| Git inventory SHA-256 | `11302dbcdce0f3a27bb0dd98d0c609bd967d9946dcebc034d365bb9d1249aa4b` |

The connector reported Otto `push=true`, read the pinned Astrid procedure and created the previously absent author branch at the required base. Both local source checkouts were clean before inventory. The current [Dev configuration](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/otto.toml) and the fetched Otto `refs/tags/v0.3.0` agree on `2c444949…`. This read verifies the observed tag mapping, not a future immutable publication or installed artifact. The older `v0.2.0` planning observations remain historical.

## Complete path inventory

[ad-1-inventory.tsv](ad-1-inventory.tsv) contains **every one of the 5,892 tracked paths**, its exact Git mode/type/object SHA, disposition, reason ID, owning work, adoption boundary and a concrete reason. [ad-1-classification.json](ad-1-classification.json) records the explicit path decisions and retained-family rules. Exact path entries take precedence; otherwise exactly one named family must match. There is no catch-all that silently accepts an unknown root.

This larger universe deliberately includes unchanged authored records, fixtures and raw historical evidence. It proves that a retained file was considered; it does not put those files into an implementation PR. The proposed totals are **24 delete, 186 replace, 5,682 keep-as-local**. Many retained paths are historical reports and product assets, so these numbers are not an engineering-effort estimate.

| Source area | Tracked paths | Treatment |
| --- | ---: | --- |
| `agent/` | 60 | 53 Markdown documents plus 7 executable/reference files; every path individually classified |
| `scripts/` | 238 | 43 production and 58 test files at its top level, 128 fixtures, plus qualification helpers/configuration |
| `.github/` | 16 | Five workflows and eleven forms/entry templates |
| `templates/` | 16 | Common packs, optional specializations, delivery forms and the active submit-policy reader |
| `agent-tests/` | 71 | 51 cases, existing run sheets and runner/evidence guidance |
| `docs/` | 138 | Live API/contribution documentation, immutable ledger and handovers |
| `env/` | 15 | One common setup seam; product environments/runners retained |
| `vision/` | 35 | Common templates/summary; authored Astrid vision remains local |
| `pipelines/` | 2 | Preserve domain relationships while adopting shared composition |
| `plans/` | 4,648 | Canonical packs, current state, assets and historical proof retained in place |
| `releases/` | 648 | Release/lane/packet/qualification identity and product history retained |
| Root files | 5 | Configuration, front doors, strategy and local ignore policy |

These are static file counts, not unittest discovery, executed test counts or verdicts. The exact reproducible command and verification are in [focused proof](ad-1-proof.md).

### Meaning of the dispositions

- **delete:** remove the generic authored local copy only after the accepted released component supplies the behavior, all callers/links/coverage are migrated, and original assertions have equivalent proof. No redirect, stub or alternate local implementation remains.
- **replace:** a mixed source loses the generic implementation or prose but retains explicit Astrid policy, data, settings or a small product adapter. This is a function/decision boundary, not permission to delete the whole file.
- **keep-as-local:** preserve product policy, authored state, raw evidence, executable host tools outside the accepted mechanism, or an external project's unshipped interface. The reason names the boundary. Conditional claim/speed/sweep entries stay here unless their owning accepted component actually ships an approved replacement.

All three dispositions preserve every existing behavioral assertion. Port tests by exact ID and intent; do not delete them because their former wrapper disappears. A changed fixture or assertion still needs the proper ruling. Existing packs are not regenerated from new templates, and there is no `plans/` to `projects/` rename in this contract.

### Reference and anchor reach

[ad-1-reference-audit.tsv](ad-1-reference-audit.tsv) is a reproducible **lexical locator**, not a semantic replacement map. Its recorded pattern finds retiring run-contract paths, common template roots and selected compatibility module names on **4,404 lines in 1,349 files**:

| Class | Files | Matching lines | Required handling |
| --- | ---: | ---: | --- |
| Live source or regression fixture | 146 | 408 | Map the decision/API and actual consumer before moving it |
| Authored project/release state | 295 | 565 | Owner-reviewed link repair; preserve task/progress/review/custody semantics |
| Historical evidence | 908 | 3,431 | Preserve raw results and verdicts; where a structural link needs repair, cite the source originally observed |

The locator includes strings in code and quotations and can miss other relative spellings. F-1's decision-to-home and anchor map, installed source discovery and the later complete Markdown/link checks remain necessary. A zero match for this pattern alone is not the AD-2 zero-live-reference proof.

The active policy readers deserve particular care: [submit-formats.json](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/templates/submit-formats.json) has `source` anchors and `source_text` pins; `otto.toml` requires some retiring template paths; `scripts/views.py` generates authority blocks from the local run contract; `scripts/rule_homes.py` accepts that old tree shape. Move those readers with their source decisions. Historical actor output is not an editable policy source.

## Replacement boundaries and retained residue

The per-path reasons in the manifest are authoritative for this proposal. The following groups explain the important joins.

| Surface | Owning replacement | Local boundary to preserve |
| --- | --- | --- |
| Role discovery, skill build/install, operating layer, startup | F-2/F-3/F-6 → AD-2 | Actual workspace identity, local laws/settings, host capabilities, Chrome lease and product routing |
| Standard/loop/vision templates and generated summary | F-4 → AD-2 | Authored projects/vision, priority decisions and App feed compatibility; speed/sweep remain conditional |
| Release/lane structure, readiness, carry and qualification | RD-2 through RD-5 → AD-4 | Numeric/product release conventions, exact Final payload, source Lead authority, existing boards and branches |
| Eligibility, verified author, issue/review intake, thin workflow callers | CA-2 through CA-6 → AD-3 | Actual repo/branch/policy and required checks; claim/refresh are separately optional |
| Impact selection, shard receipts and conservative routing | CI-2 through CI-5; CI-4 owns Dev adoption | Cheap full checks, real-tree dependencies, App consumer proof and existing skip semantics |
| Transition callbacks and remaining command families | DT-5/DT-7/DT-8, outside this lane | Landed Plan 117 command, role, proof, receipt and review assertions remain until their own migration |
| Board exact-session delivery/wake wiring | Plan 119 future owner | Existing roster, cursor, recipient, host and handover seams; no new watcher or scheduler here |

### Python and executable boundaries

The manifest individually classifies all **43 production scripts**. Generic thin facades proposed for retirement include `agent_documents.py`, `skill_builder.py`, `skill_installer.py`, `lifecycle.py`, `pack_shape.py`, `vision_subject.py` and `relationships.py`; their imports and tests must first use accepted installed interfaces. Common contribution scripts `auto_merge.py`, `auto_merge_author.py`, `issue_intake.py` and `review_intake.py` retire at AD-3 after equivalence proof.

Mixed scripts require reserved functions: `astrid_dev.py`, `otto_dev.py`, `checks.py`, `records.py`, `views.py`, `workspace.py`, `check_docs.py`, `check_project_planning.py`, `check_completion.py`, `run_prepare.py`, `project_delivery.py`, `gap_relationships.py`, `release_carry.py`, `release_status.py` and `contribution_api.py`. In particular:

- `otto_dev.py` has record/check/view adapters **and** the landed Plan 117 transition/evidence implementation. AD-2/AD-4 do not own wholesale removal. `test_dev_transitions.py` remains the original behavioral guard, with DT-5/7/8 owning later callback migration.
- `contribution_api.py` serves bots, boards, release helpers and Plan 117. Porting the bots does not make the file unused. Rebind every consumer before retiring a transport wrapper.
- `agent_tests.py` still duplicates common runner mechanics. The adoption manager owns the Dev-side migration to the existing shipped Otto runner; F-5 supplies the inherited-runner proof/seam, while CI-4 owns selector adoption. Use the existing shipped runner through a coordinated adoption seam; preserve its stronger input/provenance guarantees, all case IDs/expectations, upstream handovers and historical sheets. Cancellation of Plan 114 does not itself assign a new runner rewrite.
- `checks.py` already uses Otto's registry type. Retain local rules and one registration; extraction must preserve catalog-error suppression, actual `always`/PR triggers and existing skip meaning.

Explicit local residue includes `release_record.py`, `release_gate.py`, `release_branches.py`, `release_issues.py`, `export_public_vision.py`, product qualification/environment tooling, `check_gap_boundaries.py`, `project_contract.py`, `project_query.py`, `golden.py`, `model_usage.py`, `sweep_check.py` and its mapping, the legacy-reference audit, and current board roster/health tools. Their manifest reasons distinguish product policy, proof, migration audit and unshipped external work. No residue may retain a duplicate common implementation once an accepted component actually supplies it.

The Codex cloud runner, hold loop/daemon, mailbox reader and artifact fetcher are executable host adapters. Foundation/delivery do not promise a new model executor or scheduler. Keep them with their actual limitations unless a separately accepted equivalent exists. `agent/shared/run-contract/inbox.py` may need a reference-home relocation when the owning document is removed; its behavior is not silently discarded.

### The five workflows

| Workflow | Proposed boundary |
| --- | --- |
| `auto-merge.yml` | Thin immutable CA caller; preserve trusted-main policy, current permission/head reread, owned-request reconciliation, required checks and no direct ordinary merge |
| `review-intake.yml` | Shared low-permission CA intake; no candidate checkout, approval or merge |
| `issue-intake.yml` | Shared additive label-only intake; retain declared local vocabulary and real IDs |
| `claim-project.yml` | Keep default-off unless optional claim capability ships and Astrid's owner approves replacement; preserve the `Documentation integrity` upstream workflow contract |
| `docs.yml` | Split ownership by job/step: CI validation, foundation setup, optional CA generated refresh, local App consumer and public-feed publication |

`docs.yml`'s `documentation`, `refresh-generated`, `vision-consumer-contract` and `publish-vision` jobs are not interchangeable. Preserve refresh's declared-target/dirty-tree agreement, git-config integrity, separated token and source-race controls if extraction is accepted. Keep publication dependent on actual validation and the App parser. The consumer currently resolves App `main`, so later parity receipts need the actual App SHA and lockfile, not merely a Dev SHA. These boundaries come from the [exact workflow](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/.github/workflows/docs.yml).

## Overlaps, ownership and current state

| Work | Verified state and receiver | AD-1 disposition |
| --- | --- | --- |
| Plan 117 | Code `03c0903fb3b892e47d83d04a2fc92f0dc934dc4a`; completion `c9daf49b970c798d92780b94c091154113bd24e9`; historical manager `r17-p117-manager`, board #2498 closed | Completed prerequisite, not a waiting task. Preserve the landed assertions and known limits; no Plan 117 task is reopened |
| Plan 114 | Owner cancelled 2 December; cancellation record PR #2653 was awaiting owner merge in the closing receipt | The exact snapshot still says active and mentions the old rename window. The user/GO cancellation governs. Keep landed work; no DD-5/DD-8 wait, rename or reused window |
| Plan 119 | `queued`, `Owner: Unassigned`, Run start Pending at the pinned source | No active implementation owner/reservation can be inferred. Route dispatch/ownership to Astrid's owner; retain BD-4 seams until assigned and qualified |
| Declared transitions | Otto project queued, owner POM, manager not assigned, no run | DT-5 owns task-close trial; DT-7 published consumer pin; DT-8 remaining commands including manager-launch/plan-claim. Outside AD closure |
| Old behavioral defects | Astrid #2474 and Release 16 Lead's #2664 | Preserve and route the failures; no case/brief fixes or changed oracle are authorized by AD-1 |

The [workspaces closing receipt](https://github.com/banodoco/astrid-dev/issues/2357#issuecomment-7361446674) names the successor Otto lane and says it takes no reservation on the old lane's surfaces. It does not erase the contracts that landed. Plan 117's R1.6/R1.7 concurrency work was declined for scope; its R1.10 behavior failures remain claims left; R1.11 live proof covered plan-claim only; a crash between posting and local recording still needs recovery ([Otto #71](https://github.com/banodoco/otto/issues/71)). Its completion PR #2681 also records that `plan complete` cannot close legacy rows written before its canonical closure format, and preserves that history rather than rewriting it. AD-4's existing preservation/continuation assessment should include one representative historical closure, recording whether the current command supports it or refuses and needs manual reconciliation; do not fabricate or rewrite old evidence.

[Plan 119 BD-4](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/plans/119-board-message-delivery/tasks.md) overlaps `otto.toml`, `env/otto-setup.sh`, `scripts/otto_dev.py`, `scripts/boards.py`, startup/hand-over/check-in/Codex host documents and reader/runner wiring. Its old Plan 114 wait is stale. Preserve the bindings; do not move polling/wake into a check or transition engine.

[Declared transitions](../../declared-transitions/tasks.md) has no compulsory RD dependency. RD may accept a specific reusable facility on its own evidence; AD-5 does not demand deletion of callbacks assigned to DT merely to satisfy an overbroad interpretation of no generic Python.

## Baseline and acceptance checks

[The baseline record](ad-1-baseline.md) and [56-row register](ad-1-agent-baseline.tsv) preserve actual historical evidence: Plan 117's final 38-case table records **9 pass / 26 fail / 3 not run**; thirteen other current cases have Round 8 evidence; the separate prepare-release sheet supplies five additional failures, including a contradictory result for `check-in-restart`. Nothing here calls the current 51-case suite green. Reruns remain **actor-run authority pending**.

| Acceptance promise | Existing evidence/check seam | Still required before adoption claims success |
| --- | --- | --- |
| Reach inherited authority from a fresh start | Existing startup, pending-go, restart, handoff and review cases; skill/document tests | Installed source/role selector and actual actor/judge cases under authorized venue, preserving expectations |
| No copied inherited rule | `rule_homes.py` checks layout, link-only protocol bullets and route-review phrases | **Proposed F-2/AD-2 gate:** explicit replacement/provenance plus deliberate reintroduced-copy refusal; current check is not sufficient |
| Only a released package is adopted | Current pin; Plan117-specific tag verification in `otto_dev.py`; `env/otto-setup.sh` checks commit format only | **Proposed F-3/AD-2 gate:** general tag-to-commit/artifact identity and untagged/branch/mismatched-pin refusal; no guessed CLI/test name |
| Release/lane readiness survives | `test_lane_briefs.py`, `test_run_check_start.py`, `test_release_carry.py`, `test_release_status.py`, `test_otto_delivery_pipelines.py` | RD installed entrypoint parity, missing-parent/conflicting-active-lane refusals, backlog/history/continuation success |
| Live state transfers in place | RD preservation contract and existing local records | RD-7 actual method first, then AD-4 current custody snapshot, bounded diff, semantic preservation and second-run no-op |
| Safe contribution replacement | Five regression files; 123 statically defined methods, not an executed census | Exact old/new ID/assertion map, accepted target/type guards, authorized scratch-PR proof; live permission claims separate |
| Selection retains all required proof | Current docs workflow and test/fixture sources | CI-1 executed census; full/shard/selected parity, missing receipt refusal, full fallback and current App identity |

Ported assertion groups are identified per path in the manifest. No proposed check name is presented as an existing runnable selector. AD-2/3/4/5 must use actual commands from their accepted package and task dispatch; AD-1 does not invent an importer, runner, duplicate registry or scheduler.

## PR boundaries, order, windows and estimates

One adoption PR per producer project remains the intended external boundary; a manager may split engineering cards internally before dispatch while integrating one reviewable producer adoption. Each pin change is a separately identifiable commit. No PR is opened by AD-1.

| Boundary | Contents | Readiness/order | Proposed landing window; planning estimate |
| --- | --- | --- | --- |
| Foundation / AD-2 | Released foundation pin, inherited guidance/operating layer, common setup/templates/runner seam, exact links/covers/readers and local overlays | AD RS1; foundation R; immutable package containing it. Can proceed beside AD-3/4 on disjoint reservations | First owner-approved Dev maintenance interval outside live release qualification; **3–6 engineering days**, so split into cards of at most 3 days before dispatch |
| Contribution / AD-3 | Thin pinned callers, local declarations/forms, removal of proved bot copies and mapped regression wiring | AD RS1; CA R and CA-6 handoff; released containing package. Claim/refresh remain conditional | Independent owner-approved automation/required-check window with manual fallback; **2–3 days**, excluding unapproved live proof |
| Delivery / AD-4 | Inherited structure/procedures/guards, current preservation manifest and bounded migration, no-op receipt | AD RS1; delivery release-ready R; M2; RD-7 actual accepted transfer method | Explicit current-custody handoff interval agreed with active Leads/managers; **3–5 days**, split before dispatch if over 3 |
| Validation / CI-4 | Producer-owned selector adoption and stable gate wiring | CI-2, CI RS1, M1; use landed Plan117, no Plan114 wait | CI manager's separately approved gate window, coordinated with AD and refresh changes; estimate belongs to CI-1 |
| Final / AD-5 | M2 or later immutable pin, actual CI-4 adoption join, residue and integrated evidence | AD-2/3/4 merged plus CI-4 and M2 | After prior PRs, in the next owner-approved integrated-proof interval; **1–2 days**, behavior repair/authority delay not included |

These are scoping estimates, not measured promises or new task rows. In particular, AD-2's mixed source/anchor changes and AD-4's custody proof exceed a safe single-card assumption. The manager should split them before dispatch; AD-1 edits no `tasks.md`.

**D1 remains pending.** At the recorded source, [Release 16](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/releases/16.md) schedules its freeze for **3 December 2026, 09:00 Europe/Berlin (08:00 UTC)**. [Release 17](https://github.com/banodoco/astrid-dev/blob/ca595a399688a834c97cbd755d135dcea7ced882/releases/17.md) gives Release 16 capacity first and records its hosted-run hold from that freeze until R16 announcement. The proposed default is a maintenance interval after R16 is announced, with the current R17 Lead confirming that adoption will not disturb its qualification. This is a recommendation, not an invented blanket prohibition on all Dev work. Re-read the current release records at dispatch. If no such interval exists before the next freeze, the owner chooses a later one; do not borrow Plan 114's cancelled Friday rename approval.

No shared file has a blanket reservation. Agree concrete functions in `otto_dev.py`, `checks.py`, `views.py`, `otto.toml`, the setup script and `docs.yml`. AD-2/3/4 may develop in parallel; coordinate pin commits and overlapping reader changes through the manager and prove each actual merged head. A clean textual merge is not acceptance proof.

AD-4 rehearses on a disposable clone of the **current** populated Dev state, preserving canonical paths by default. Capture actual active writers, unpushed work, review consumption, boards/cursors and branch heads just before apply. The AD-1 snapshot cannot authorize future live custody. A real Lead/manager resume after transfer and second-run no-op are future proofs, not performed here.

## Generic starter candidates handed to F-1/F-4

These are source-backed capabilities for the existing F-4 admission decision, not a demand for a new framework. Use one template/setup path. Default availability does not activate automation or grant spending/publication authority.

| Candidate | Actual Astrid source | Shared boundary / local exclusion |
| --- | --- | --- |
| Structured vision | `vision/templates/subject.md`, `aspiration.md`, pillars/principles | Statement, explanation, aspirations and gap links; default on with an off control, preserving authored content |
| Evidence-based gap | `templates/gap.md`, `vision/gaps/`, gap workstream | Primary/supporting goal links and independent closure; project completion does not close a gap |
| Generated vision summary | `vision/README.md`, views/vision tests | Inherited deterministic summary and stale check; exclude the public website feed |
| Standard project pack | `templates/project/{plan,inputs,tasks}.md` | One outcome, decisions/sources, bounded cards and finite RS/R; creation-only upgrades |
| Loop project | live-loop workstream and existing Otto loop | Reuse existing rounds/stop/evidence mechanism; product fixtures stay local |
| Qualification composition | `templates/project/qualification/` | RD coverage/claims/verdict composition through F-4; served tuple and platform bar stay local |
| Release/lane/task composition | `templates/release/`, shared pipeline | RD owns hierarchy and continuing-lane/preservation rules; no second importer or queue |
| Contribution intake/forms | `.github` forms, product-PR templates, contributor front doors | CA supplies shared form mechanism; local labels/destinations/product fields remain configurable |
| Roles and parent workstreams | `agent/roles`, `agent/shared/workstreams` | One inherited inventory, explicit replacements, generated role sections and source identity |
| Coordination references | decisions ledger, run template, flags/check-in/handover | Common protocol plus anchored local settings; no copied authority or new process host |
| Catalog and strategy links | `plans/index.md`, `priority.md`, `strategy.md` | Generated navigation from canonical records; preserve authored priority/version decisions |
| Domain-map pattern | `agent/shared/domains.md` | A small empty navigation pattern may be reusable; populated Astrid repository map stays local |
| Behavioral evidence scaffold | agent-test README/cases/run template | Existing runner and fresh-actor/separate-judge records; no automatic model execution |
| Speed / sweep | their manifests, costs/items and workstreams | Conditional optional templates only after justified second use and exact proof; local fallback is explicit |

## Required inventory handoffs

All four producer lists were posted on the required shared board, addressed to their managers. They specify actual consumers, preserved guarantees, missing enforcement, external ownership and the authority limits.

| Manager | Required handoff receipt | Main consumer requirement |
| --- | --- | --- |
| otto-foundation-manager | [#56 / 7362998755](https://github.com/banodoco/otto/issues/56#issuecomment-7362998755) | Installed identity, operating-layer decision/anchor migration, one setup/template path, starter candidates and honest baseline/gate gaps |
| otto-delivery-manager | [#56 / 7362999119](https://github.com/banodoco/otto/issues/56#issuecomment-7362999119) | Preserve current canonical records, Plan117 assertions and product policy; RD-7 method before AD-4; real custody/no-op |
| otto-contribution-manager | [#56 / 7362999538](https://github.com/banodoco/otto/issues/56#issuecomment-7362999538) | Exact regression/trust/caller map, optional claim/refresh, job-level docs-workflow boundary and separate live claims |
| otto-validation-manager | [#56 / 7363000026](https://github.com/banodoco/otto/issues/56#issuecomment-7363000026) | Current executed census and all source identities, stable full fallback/receipts, baseline status limitations; CI-4 is the single selector adoption |

These are append-only corrected routing receipts, with UUID message IDs and the author's actual session, restating the original lists at #7362631112, #7362640231, #7362648498 and #7362656976. The validation correction also resolves its originally short preparation-sheet refs; the full identities and currency are now in the baseline. Earlier comments were not edited.

[Foundation's confirmation](https://github.com/banodoco/otto/issues/56#issuecomment-7362727801) and [delivery's agreement](https://github.com/banodoco/otto/issues/56#issuecomment-7362775722) record agreement on the four behavioral interface obligations for their joint RS1 candidate: canonical identity/context, one F-3 preview/apply/ownership path, creation-only F-4 templates with RD composition, and full procedures/all five projects with separate F-5/RD-7 proof. Delivery reports incorporation of AD-1's consumer requirements. Rollback must describe actual partial application; no all-or-nothing transaction is promised. Exact formats, active-state mapping and implementation authority remain at the two declared RS1 gates.

Posting proves delivery to the board, not blanket producer acceptance. The adoption manager/orchestrator receives unsupported requirements and coordinates the existing RS1 gates. The final board receipt links the exact pushed candidate and the adoption project's own D1/dispatch requirements. No foreign project record is edited and no additional project is started.
