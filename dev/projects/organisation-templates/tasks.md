# Tasks — Organisation templates

[Plan](plan.md) · [Inputs](inputs.md)

TM-1 settles the card boundaries. Before each `GO`, pin the sources, check dependencies against the actual interfaces and reserve the permitted paths. TM-1 may write only `evidence/tm-1.md`. The dispatcher checks the contract against its criteria and runs pinned and source `otto check` on the merged project head.

**Task ids:** TM-1 to TM-5, TM-7, TM-8, RS1 and R.

**Deferred by the [release order](../../releases/README.md#release-order).** TM-6 covers installing and upgrading templates from an outside repository at a pinned commit and refusing unpinned sources. It remains outside this queue and R.

**Critical path:** TM-1 → RS1 → TM-2 → TM-3 → {TM-4, TM-5} → TM-7 → R → T1 → TM-8. Implementation waits for D1 and declared workspace shapes R. TM-3 requires DS-2 on main. TM-7 also requires DS-9.

**Test inventory:**
- Otto's template, starter, skills-document and view tests;
- Astrid Marketing's tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| TM-1 Template model, empty base, inheritance and upgrade contract | S | — | Read-only study of the loader, starter, Foundation guidance, Otto dev, astrid-dev and Marketing | Record the shipped Foundation decision or Lead ruling, goal wording, manifest fields, pinning, allowed overrides and upgrade preview. Trace each inherited rule to its source, show two real uses and a negative example, and identify what stays local | [x] [MERGED](https://github.com/banodoco/otto/issues/134#issuecomment-7638160488) 94eaecd |
| RS1 Review TM-1, one round | S | TM-1 | Read-only | Independent verdict and dispositions | [x] [HOLD 1/1](https://github.com/banodoco/otto/issues/134#issuecomment-7641648092) rounds used: 1 of 1 |
| RS1.1 **Establish the second real use of the specialized-record rule, or narrow it.** Demonstrate two real workspace uses of the complete rule in TM-1 §7 row 5 at the same specificity, or narrow the admitted rule to the behavior supported by both witnesses. | S | RS1 | `dev/projects/organisation-templates/evidence/tm-1.md` §§5.3 and 7 (lines 191, 248, 256 at the candidate); evidence document only | Second witness established in the corrected evidence (astrid-dev QP-1 qualification record and Otto change-aware-validation CI-6 costs record, `costs.md:3-5`, `tasks.md:20`, `inputs.md:48,59`), supporting-record vs installed-template distinction preserved, missing-task and missing-procedure controls retained | [x] [MERGED](https://github.com/banodoco/otto/issues/134#issuecomment-7642213391) ddc833d |
| RS1.2 **Correct the speed-format exclusivity claim.** Distinguish the shared costs-record format from the specialist speed template, its selection and its operating policy. | S | RS1 | `dev/projects/organisation-templates/evidence/tm-1.md` §9.1 (line 347) and §7 wording | Field-by-field comparison in the corrected evidence (astrid-dev `templates/project/speed/template.toml:5-9` vs Otto `costs.md:3-60`: standing-task field, six headings in order, matching CI-6); conditional-retention basis retained (`complete-workspace-foundation/inputs.md:147`) | [x] [MERGED](https://github.com/banodoco/otto/issues/134#issuecomment-7642213391) ddc833d |
| TM-2 Organisation template catalogue and `otto new --template`; empty default; fix the unread template copy | X | RS1 | `otto/cli.py`, `otto/templates.py`, starter | Empty default; each catalogue entry installs and passes `otto check` | [ ] |
| TM-3 Record templates for any kind, manifests naming kind, documents, workstream, commands and checks | X | TM-2 | Template loader; declared kinds | A piece, gap and release template load and are checked; a missing workstream or command is refused at its line | [ ] |
| TM-4 Inheritance by pin, declared overrides and `otto upgrade` | X | TM-3 | Config, templates, CLI | Preview lists every change. Applying the upgrade preserves explicit overrides across two versions without copying inherited content | [ ] |
| TM-5 Generated guidance links, `extends`, structural workstream discovery and a shared sense-check workstream | X | TM-3 | `otto/skills/documents.py`, `otto/views.py`, guidance | Reverse links and generated role lists resolve to the authoritative rule through an `extends` chain. A stale copy cannot restore a spent round or superseded instruction. No special case for `guidance` | [ ] |
| TM-7 Build the marketing template and stage adoption | X | TM-4, TM-5 | After DS-9, declarations and guidance on a disposable copy | Compare Marketing checks and views on the candidate and demonstrate rollback. Only the Marketing owner may switch the live pin after T1 and supply the adoption receipt | [ ] |
| R Final review, one round, then the owner's release | S | TM-7 | Read-only on the candidate | Record the verdict and candidate identity. The Lead tracks the separate T1 publication receipt | [ ] rounds used: 0 of 1 |
| TM-8 Rehearsal: a fresh marketing workspace runs one production and survives an upgrade | X | R | After T1, no file from Astrid Marketing | Production recorded; upgrade keeps overrides; every needed outside file recorded as a failure | [ ] |
