# Declared record shapes — second independent sense check

| Reviewed source | Exact commit |
| --- | --- |
| Otto design, request and dispositions | `9aca80b58920ae498d87977dc3390fb48acfccc9` |
| Otto main baseline | `84fa9828fe0eaa00b9e6d4792fffac311449f3ac` |
| First proposal and independent report | `79f1125c80dcf630673a6628edf30ac7e597acf3` and `2c0494ec4e41a631a8648f819b42d9e291d4c124` |
| Otto v0.3.0, the package pin used for consumer experiments | `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| Otto AD-1 inventory, accepted RS1 revision | `a8af9d2edd399693c37a663db7c0c36203630157` |
| astrid-dev | `fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7` |
| Astrid Marketing, issue snapshot and later revision | `125af29ae75d335d768ecdf91366eb780da785fa` and `d81275ff9def01aa452aaada0af783d49b2ea294` |

| Reviewer | Model | Work |
| --- | --- | --- |
| Lead | Codex Astra | Independent source checks, experiments and verdict |
| Marketing subagent | `gpt-6-luna` | Both Marketing revisions, adapter, checks and generated views |
| astrid-dev subagent | `gpt-6-luna` | Plan, lane, release and task readers, graph and historical data |
| Otto subagent | `gpt-6-luna` | Package interfaces, adoption, release boundaries and project ownership |

**Verdict — HOLD.** Give Otto a declarative way to bind authored fields to its existing graph, read scoped tables and render common lists. Header bindings earned their place when the owner set the goal of removing workspace Python for common shape. Five bindings reproduced all 22 Marketing edges at both revisions. The design still lacks a way to identify some tables it promises to read, preserve Dev’s frozen issue graph, and render the lists it promises to reproduce. Those differences change which code can safely be deleted. POM decides scope and adoption. [Design](../design.md) · [Accepted dispositions](../dispositions.md) · [Vision and progress test](https://github.com/banodoco/otto/blob/7c4660ad6ca54cb1ed66eb6436fa7fde08b0c830/dev/vision.md#how-we-recognise-progress)

| Route in the request | Outcome against the two-consumer goal |
| --- | --- |
| (a) Public Python helpers | Share parsing, diagnostics and lookup. Both workspaces still implement which fields are links, which rows to check and which lists to generate. Use the helpers underneath declarations and for residual local policy. |
| (b) Small keyed reader and post IDs | Gives transitions and milestones an addressable row. It leaves header bindings, post rules and rendering in adapters. It is a sound part of S3. |
| (c) Header bindings and reverse-link views only | Removes Marketing’s edge adapter and gives Dev a use for the same binding. Neither a row-scoped Posts check nor the “Posts here” summary follows from a reverse edge. |
| Smallest route supported by the evidence | Add opt-in bindings on existing kinds, a located table reader with optional keys, and bounded projections of records, rows and incoming links. Reuse the existing graph, checks and view writers. Prove one complete Marketing path and the distinct Dev inputs below before fixing the vocabulary. Keep authority, release reconciliation and transition guards with their owners. |

### 1. Bind relationships to authored occurrences — blocking

Design lines 62–96 leave the role of `Channels` implicit and give every reference three possible spellings. Marketing accepts lowercase slugs, a comma list and explicit empty values. Its five bindings have fixed roles. In scratch, projecting `Record.fields` and field locations reproduced **4 in-series, 7 on-channel, 2 in-campaign and 9 defaults-to** edges, matching direction, role, path and line. Adding a second `Series` left that projection unchanged while the adapter refused line 6. Indenting `Channels` by two spaces made the generic reader lose both targets while Marketing retained them at line 7. Otto keeps only the first non-Status header. [Marketing binding and grammar][mheaders] · [Otto header reader][oheaders]

**Impact.** A clean graph snapshot conceals both dropped links and lost diagnostics. Moving these facts into standard relationship tables would require changing the authored sources Dev is meant to adopt in place. **Smallest fix.** Have S2 bind declared fields to located occurrences before reducing them to a map. Preserve raw strings for existing callers. Declare the permitted spelling, arity and empty values per binding. Infer a sole permitted relation role or name a fixed role, and allow authored roles where needed. Only an explicit relation binding should emit an edge. A row’s `within` check can use a reference without creating another edge. Feed the existing graph and retain its role, cardinality, duplicate and pipeline checks. [Marketing relation declarations][mrelations] · [Otto graph checks][ograph] · [Pipeline evaluation][opipeline]

### 2. Give Dev’s adapter-owned kinds a path to the same declaration — blocking

Design lines 59–69 and 129–131 show compact `[kinds.*]` fields and a generic reader. Dev uses `[[record_kinds]]`, separate ID policies and adapter readers. Otto currently rejects combining the two configuration forms and skips adapter kinds when loading generic record contents. All **119** Dev project records in the adapter batch had empty field maps. All 119 corresponding source headers did contain a `Vision gaps` or `Vision role` occurrence. Dev also checks the exclusive choice of gaps or a recognised enabler, one primary on the first gap, and the canonical target file even when the gap ID looks right. [Otto config normalization][oconfig] · [Record loading][oload] · [Dev declarations][dconfig] · [Dev gap grammar][dgaps] · [Project record and edge construction][dprojects]

**Impact.** An implementation can work for Marketing while silently seeing no Dev fields, duplicating project identities, or accepting a wrong-file link. **Smallest fix.** Normalize shape declarations by stable kind name for both configuration forms. Specify how an adapter-owned record can supply its source to the shared reader without changing its identity or emitting a second record. Resolve a relative Markdown target against the canonical source and expected kind. Keep Dev’s enabler and ordered-primary rules as named local policy until equivalent checks pass. Plant a wrong filename with the right gap ID and an invalid enabler. [Existing Dev regression tests][dgaptests]

### 3. Model both Posts layouts and distinguish changed rules from parity — blocking

Design lines 67–91 and 139–145 omit the discriminator for the two exact headers. Membership in the `creative-journey` series requires the leading `Deliverable` column and an allowed deliverable on every row. An ordinary piece requires the shorter header. Making the column optional admits invalid packages. The current checks also forbid an approver on a draft, reject `TBD` as an approver, and require a raw or Markdown HTTP(S) link only for a posted row. Positive `states` requirements and an unconditional `url` do not express those cases. [Posts reader][mposts] · [Row checks][mchecks] · [Package and ordinary fixtures][mtests]

On v0.3.0 I planted `2026-02-31`, regenerated Marketing’s views and ran `otto check` successfully. A draft with an approver and an approved row with approver `TBD` both failed. A posted Markdown URL passed. Adding just an ID column failed the old header check. On the issue snapshot, updating the local reader and backfilling seven rows across four pieces restored the check and the calendar bytes. [Date and URL syntax][mpatterns] · [Ordinary template][mtemplate] · [Package template][mpackage]

**Impact.** The proposed comparison demands a refusal the baseline never made and misses refusals it makes today. **Smallest fix.** Before retiring the reader, supply a worked declaration for each layout selected by the existing series or an equivalent explicit template selection. Specify per-state empty, required and URL behavior with placeholders. Keep invalid calendar dates as an owner-approved tightening with its own expected result. If IDs land first, update both templates, the local parser, key checks and fixtures together. Keep same-channel, same-date deliverables independently selectable. Keep approval of version, copy, account and destination in Marketing’s evidence and DT’s pre-send guard. Plant an edit to approved copy with the same post ID and require fresh exact-item approval before a send. [Publication procedure][mconsent] · [Disposition 6](../dispositions.md) · [DT’s send contract](../../../projects/declared-transitions/plan.md#outcome-and-scope)

### 4. A table needs a document and a selection rule before it can have a key — blocking

Design lines 67–69, 89–93 and 149–156 describe a named H2 in a record. Dev’s project record is `plan.md`, and its workflow rows live in the sibling `tasks.md`. Plan 107’s task table starts at line 13 before any H2. Plan 123 has the exact workflow header twice, at lines 7 and 22. Otto’s existing general row effect searches the whole file for a matching header and key. With identical headers under `Posts` and `Archive`, a scratch update to an archive-only key changed the archive. With the same key in both sections the effect refused the update. [Plan 107][dhp] · [Plan 123][d123] · [Task reader][otasks] · [Row effect][oeffect]

I enumerated the 119 numbered packs at the Dev pin. Using the workflow’s exact six-column header gave these results. “Nonterminal” includes queued, active and paused plans. A file with zero matches can contain work in another layout.

| Scope | Files | Files with matching rows | Matched rows | Files with repeated nonempty keys |
| --- | ---: | ---: | ---: | ---: |
| Active | 28 | 28 | 718 | 0 |
| Queued | 55 | 30 | 436 | 0 |
| Paused | 6 | 6 | 112 | 0 |
| Done or cancelled | 30 | 25 | 675 | 6 |

All 1,266 matched nonterminal rows were well formed and keyed. Fifteen of those owners had multiple matching tables. Using v0.3.0’s broader report reader on the same 89 files instead gave seven files with repeated IDs, thirteen with unkeyed rows and six with no rows. Plan 04 has a linked task index under another header. [Dev’s actual selector][dselect] · [Plan 04’s task index][d04]

**Impact.** A selector can report perfect key uniqueness by omitting work. A differently scoped writer can change the wrong section. **Smallest fix.** Declare the owner-relative document, exact ordered header and selection scope, including whole-document matching for Dev. Count matched and omitted tables before opting in. Use the same scoped selector in reads and effects, with an optional explicit-column or leading-token key. Default a key to the logical table. Require record-wide uniqueness only for an opted-in family whose callers use it. Fail an ambiguous lookup with both locations. Preserve unkeyed rows for read-only counts.

### 5. Resolve a qualified row separately from deciding readiness — blocking

Design line 93 promises a record, table and key, yet both examples omit the table. Dev stores the project in the `66-h3-composable-core` folder under the canonical identity `project:66`. Otto’s existing record references permit colons and slashes inside IDs. At Plan 107 HP-1 I resolved Plan 66 CC-13b and CC-14, Plan 70 CC-7d and Plan 67 CS-13. The first two are ticked, CC-7d is open, and CS-13 has a carry disposition. The existing guard refused HP-1 at CC-7d. It carries the plan across a comma inside one semicolon group and rejects a bare ID found in both the local and carried plan. It also distinguishes whole plans, local rows and external prerequisites. [HP-1][dhp] · [Existing dependency rules][ddepends] · [Plan 66’s two completed rows][d66] · [Open target][d70] · [Carry disposition][d67] · [Otto record identity][oids]

**Impact.** Four successful lookups could incorrectly display “unblocked.” A future second keyed table could change the meaning of an existing reference. **Smallest fix.** Model a row address as owner `RecordRef`, declared table and key. A typed dependency column may fix the target table once. Resolve against actual records, preserve numeric IDs, and require qualification on collisions. Keep prose continuation and closure in the Dev compatibility or policy layer. Test HP-1, local/inherited ambiguity, renamed or duplicate keys, and the separately promised milestone prerequisite before widening the grammar. Give MC the readiness rules for its milestones. [Disposition 4](../dispositions.md) · [MC contract](../../../projects/milestones-calendar/plan.md#outcome-and-scope)

### 6. A keyed release ledger cannot replace the frozen-issue graph — blocking

Design lines 93–96, 113 and 154 propose dropping the adapter while preserving `listed-in`. On the Dev pin, the graph contained **131 issue records and 131 issue → release edges** with role `frozen`. Release 14 supplied 94, release 16 supplied 37. Release 15’s 123 draft ledger rows supplied zero. For example, `issue:579` points to `release:16` from line 153. The reader derives an issue number from the matching label and repository URL, validates the ledger stamp, deduplicates the issue identity and retains provenance on each membership. The issue pipeline starts from the issue record. [Frozen projection][dissues] · [Ledger syntax and ordering][dledger] · [Draft ledger][ddraft] · [Frozen example][dfrozen] · [Issue pipeline][dipipeline]

**Impact.** A nested row can identify an entry inside a release. It supplies neither the independent graph endpoint nor the frozen-only membership promised here. Reversing an edge or accepting draft rows changes traversal and what counts as release evidence. **Smallest fix.** Keep the small issue-record and edge projection local, reading the table through S3 where compatible. Compare records, direction, role, exact source and draft exclusion before retiring any part. Include the same issue in two frozen releases in a fixture. If retiring that projection is required, price a narrow declaration that materializes the existing `issue` kind and frozen membership. It would be an additional capability beyond §3.

### 7. Preserve when checks run and which frozen evidence remains readable — blocking

Design lines 117–119 and 151–158 exempt history by current state. Dev’s task integrity check runs in PR context on **changed** task files of active or queued plans. It detects rows orphaned by an intervening note, which a contiguous table reader can miss. Dev also compares a Final status snapshot to its prior bytes, checks a Draft-to-Final change, and refuses to refresh a Final page from later plans. Frozen ledgers still feed live graph queries. Otto already distinguishes a base-aware pack check from a standalone snapshot. [Dev integrity check][dintegrity] · [Trigger registration][dtrigger] · [Finalization and refresh rules][dfinal] · [Otto pack checks][opackhistory]

**Impact.** Skipping everything marked terminal could let a status edit bypass a rule or remove historical targets. Revalidating every old file on every run would impose new rules on unchanged plans. **Smallest fix.** Grandfather pre-adoption content using a known base or explicit adoption inventory. Enumerate/read historical targets, preserve existing integrity and freeze checks, and specify triggers for new checks. Compare an unchanged legacy file, an edited live file with an orphan row, a transition to terminal with a defect, a changed Final snapshot, and a live reference to frozen data. Release owners decide finalization.

### 8. “List”, “backlinks” and “calendar” do not specify the promised output — blocking

In Design lines 100–104, 142, 154 and 158, the same view names cover several different operations. Marketing’s channel page emits one row per linked piece, including a piece with no matching posts. Its last cell filters that piece’s Posts by channel and joins dated, deliverable-labelled summaries. The calendar keeps two deliverables on the same day, sorts TBD last, and links back relative to the calendar. The campaign block includes pieces and projects. Both Marketing snapshots have four ordinary pieces and zero project packs. Comparing every checked-in view still misses the Creative Journey layout and the project half of the campaign list. [Marketing renderers][mviews] · [Same-date regression fixture][mtests]

Dev’s catalog sorts terminal projects after the others, then by authored priority and folder. Its status snapshot joins release membership, plan headers, lane briefs and branch landing, counts **rows** including duplicates and descriptive entries, and renders reconciliation prompts. Its “Moved in and out” section is generated from carry decisions. It has two possible tables and may say “None.” It is missing from the proposed output comparisons even though layer 2 includes it. [Catalog ordering][dcatalog] · [Row-count regression fixture][dcounttest] · [Status report][dstatus] · [Carry renderer][dcarry] · [Actual generated region][dmoved]

**Impact.** A whole adapter could still be required to generate the most-used pages. Treating a generated movement table as authoritative could also create a second home for a release decision. **Smallest fix.** At DM-1 show the declarations and expected bytes for a grouped channel page, both calendar layouts and a campaign with a piece and a pack. Include empty cases, tied dates, escaped titles, marker ownership and relative links. Limit reusable projections to the operations those fixtures actually need. Let the Dev release owner keep its joins, reconciliation and frozen rendering while consuming common fields and rows. Compare the catalog, Draft snapshot, Final preservation and carry blocks through their existing front doors. Any Marketing renderer that still requires Python is outstanding work against the promised adoption criterion.

### 9. Shadow comparison needs separate producers and an atomic cutover — blocking

Design lines 140–145 and 151–158 say to declare both implementations alongside each other, delete jobs, then bump the pin. Otto appends adapter relationships to generic results. Feeding both Marketing producers to the real graph refused the first duplicate `in-series` edge. View registration rejects a duplicate name, and generation writes each view in sequence. Marketing’s CI installs the immutable tag in `otto.toml` and verifies its commit. A candidate-only declaration cannot be a merged intermediate step on the old pin. [Record loading][oload] · [Graph validation][ograph] · [View registration][ovreg] · [View writes][ovwrite] · [Marketing CI][mci]

**Impact.** Letting the old producer satisfy the candidate check gives a false pass. Co-registering producers can instead make a valid workspace fail before any comparison. **Smallest fix.** In disposable copies of the same authored tree, run the pinned implementation and the installable candidate independently. Disable the replaced registrations on the candidate. Compare record IDs, the full multiset of located edges, diagnostic case and location, view bytes and regions, stale-output detection and a second no-op generation. Retain expected differences such as real-date validation separately. Rehearse Marketing and representative Dev fixtures on the candidate before R/tag, then repeat on the immutable release. Marketing’s existing Creative Journey tests call and patch the adapter directly. Drive their same cases through the installed candidate with that provider disabled. Cut pin, declarations and corresponding removals together in each consumer PR, with a tested revert to the old pin, config and adapter. Rebaseline Dev on its **actual post-AD-4 head** and exercise the affected Dev commands as well as `otto check`. [DM’s main-branch acceptance](../../../projects/declarative-workspace-modelling/plan.md#completion) · [AD-4’s handoff](../../../projects/astrid-dev-adoption/plan.md#sequence-and-readiness)

### 10. Keep the vocabulary and the three projects bounded — non-blocking for the direction

Design lines 81, 104–106, 127–135 and 174–195 fix a list from all Marketing plus only one Dev slice and make all S1–S6 prerequisites of the release. A semicolon splitter already misses valid Dev input. The existing lane reader accepts `running in Release 17. …` as `running`, and the real Release 16 dependable brief uses that spelling. History is a migration/validation rule, row counts are a projection, and a leading key is an existing reader option. None needs to become a general field type. [Lane reader][dlane] · [Lane brief][dlaneexample]

**Impact.** The shared contract can acquire Dev prose conventions or make optional template work hold up both consumers. **Smallest fix.** At DM-1 map each retained feature to a source, a consumer and a deletion or preserved guarantee. Price the Otto implementation and both migrations. Keep required fields, small enums, witnessed date/URL checks and same-owner membership. Reuse lifecycle values where declared and make the active subset a Now option. Keep Markdown-path/ID lookup tied to declared target kinds, commented legacy values local until normalization is proved, and counts separate from unique-key lookup. Apply the two-workspace growth test to proposed mechanisms too. A Dev-only prose convention can stay with its reader. One RS1 can review these contracts and the fixtures. Give the final review an explicit round limit. The read-only DM-1 inventory can start at its own recorded run start.

Declarative workspace modelling is the right owner for S2’s field/edge binding, S3’s row address and S5’s basic projection. MC can consume S3/S5 and retain dates, dependency readiness and the unified calendar. DT can consume S2/S3 and retain authority, conditional writes, recovery and exact-item sends. Foundation owns the template interface. Its accepted scope covers standard/loop and excludes arbitrary Marketing formats. Making `README.md` a project main file reaches discovery as well as template validation. Today pack discovery requires `plan.md` and Now looks for `inputs.md` on projects. Defer S6 unless the template owner accepts a separately proved need. Keep the piece kind, folder collision check and existing pipeline membership until there is an identity-preserving migration. Expanded Now can list active pieces without assuming they each have a decision document. DM’s release belongs **after M2**. DM-4 and DM-5 both depend on the qualified package. Marketing is a sensible first trial. Dev can adopt in its own window after AD-4 without waiting for a Marketing merge. AD-1 classified all 119 inventoried task files as `keep-as-local`. Preserve RD-7’s installed transfer and second-run no-op. Exercise the eventual opt-in on Otto dev and an installed starter while preserving existing defaults. [Foundation scope](../../../projects/complete-workspace-foundation/plan.md) · [Pack discovery][opackdiscovery] · [Now reader][onow] · [DM adoption tasks](../../../projects/declarative-workspace-modelling/tasks.md) · [Accepted AD-1 inventory](https://github.com/banodoco/otto/blob/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence/ad-1-inventory.tsv#L603) · [Release milestones](../../../releases/workspace-delivery.md#package-milestones)

### 11. Correct the baseline used to measure code removal — non-blocking

Design lines 45–53 and 155 count `_records` as an imported Otto private helper, `check_completion.py` as a task-row reader, and 122 Dev plans. Marketing defines `_records` locally. Its two private imports here are `_live_lines` and `_block_regions`. Dev’s completion code reads a PR assessment and gap dispositions. The pinned tree has 119 numbered plans and 119 sibling task files. [Marketing imports and helper][mimports] · [Dev completion assessment][dcompletion] · [Dev project discovery][dprojects]

**Impact.** Line removal could be credited to S3 for code that checks evidence or renders a domain judgment. **Smallest fix.** Inventory call sites and their outputs on the actual adoption heads. Count deleted consumer code, new Otto code and remaining policy separately, and use behavior through ordinary commands as the acceptance test.

**Verification.** Astra ran the field projection on both Marketing revisions and the full record/edge and task scans on the pinned Dev tree. In disposable files Astra ran the duplicate and indented header cases, the row-effect scope and duplicate-provider experiments, Marketing’s normal check with the impossible date, and the post-ID backfill. The five existing Creative Journey tests and fourteen selected Dev release-status, issue-graph and gap tests passed on v0.3.0. These are baseline and feasibility results. S1–S6 are proposed work at the reviewed commit. [4 December helper recommendation](https://github.com/banodoco/otto/issues/107#issuecomment-7425796720)

[mheaders]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L33-L125
[oheaders]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/records.py#L126-L145
[mrelations]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/otto.toml#L44-L79
[ograph]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/relationships.py#L290-L322
[opipeline]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/conformance.py#L97-L132
[oconfig]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/config.py#L547-L563
[oload]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/records.py#L319-L337
[dconfig]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/otto.toml#L41-L93
[dgaps]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/project_contract.py#L29-L74
[dprojects]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/otto_dev.py#L176-L230
[dgaptests]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/test_project_delivery.py#L179-L202
[mposts]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L128-L159
[mchecks]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L173-L197
[mtests]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/tests/test_creative_journey_posts.py#L36-L103
[mpatterns]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L55-L63
[mtemplate]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/templates/piece/README.md#L42-L48
[mpackage]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/templates/creative-journey/README.md#L33-L38
[mconsent]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/agent/roles/producer/review-content.md#L23-L26
[dhp]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/107-h3-passes/tasks.md#L9-L16
[d123]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/123-openshell-everywhere/tasks.md#L7-L23
[otasks]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/templates.py#L438-L509
[oeffect]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/effects.py#L174-L209
[dselect]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/otto_dev.py#L427-L435
[d04]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/04-concurrent-edits/tasks.md#L5-L13
[ddepends]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/otto_dev.py#L1068-L1169
[d66]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/66-h3-composable-core/tasks.md#L59-L60
[d70]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/70-h3-continuation-bridges-inserts/tasks.md#L25
[d67]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/plans/67-h3-community-steering/tasks.md#L47
[oids]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/ids.py#L50-L106
[dissues]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/otto_dev.py#L245-L284
[dledger]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/records.py#L130-L195
[ddraft]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/releases/15.md#L150-L158
[dfrozen]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/releases/16.md#L146-L154
[dipipeline]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/pipelines/issue.toml#L4-L17
[dintegrity]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/checks.py#L227-L297
[dtrigger]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/checks.py#L864-L869
[dfinal]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/release_status.py#L198-L242
[opackhistory]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/templates.py#L834-L881
[mviews]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L289-L369
[dcatalog]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/records.py#L631-L658
[dcounttest]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/test_release_status.py#L74-L96
[dstatus]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/release_status.py#L108-L166
[dcarry]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/release_carry.py#L249-L267
[dmoved]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/releases/16.md#L79-L92
[ovreg]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/views.py#L461-L478
[ovwrite]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/views.py#L169-L186
[mci]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/.github/workflows/otto-check.yml#L25-L54
[dlane]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/records.py#L425-L438
[dlaneexample]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/releases/16/briefs/dependable.md#L3-L7
[opackdiscovery]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/config.py#L868-L881
[onow]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/otto/views.py#L397-L416
[mimports]: https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py#L24-L77
[dcompletion]: https://github.com/banodoco/astrid-dev/blob/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7/scripts/check_completion.py#L33-L66

**Verdict — HOLD**
