# RS1 TM-1 review — tm1-rs1-reviewer-20261212a

Verdict: HOLD

One blocking finding concerns the two-witness requirement. A second, non-blocking finding corrects the evidence for keeping specialist content local.

## Candidate

| Field | Value |
|---|---|
| Repository | `banodoco/otto` |
| Base | `2e3ab530dd7a2bf9f913f301693c81983263ca10` |
| Head | `94eaecdaf036412ebfee45b3e68ef8ee4da74b13` |
| Reviewer | `tm1-rs1-reviewer-20261212a` |
| Receipt | `2e755fcd5f9686b36cbe594f14ec5712c667766fb62bb16b` |
| Round | RS1, 1 of 1 |
| Range | One added file, `dev/projects/organisation-templates/evidence/tm-1.md` |

The detached checkout and both external input heads matched their assigned commits. Review was read-only.

Evidence references below use these verified identities.

- **C** — candidate `evidence/tm-1.md` at the head above.
- **O** — Otto at the base above.
- **A** — astrid-dev at `f3f390c9cca53c32b9cc3390fbf3bb42be305c63`.
- **M** — Astrid Marketing at `d81275ff9def01aa452aaada0af783d49b2ea294`, restricted to `templates/` and `pipelines/`.

## Criteria judgement

The governing card is `dev/projects/organisation-templates/tasks.md:19–20` at the candidate head, read with `plan.md:20–56`, `inputs.md:38–50` and `dev/releases/organisations/briefs/templates.md:52–59,73`.

| Criterion | Judgement | Evidence |
|---|---|---|
| Shipped Foundation decision or Lead ruling | **Met** | C §2 records the shipped baseline. The [F-4 handoff](https://github.com/banodoco/otto/issues/57#issuecomment-7372376050), [owner handover](https://github.com/banodoco/otto/issues/57#issuecomment-7439524619) and [Foundation closeout](https://github.com/banodoco/otto/issues/57#issuecomment-7461715215) support the distinction between shipped behavior and outstanding terminology agreement. |
| Empty base | **Met** | C §§4–5 retain identity, exact source, entry point, stand-up guidance and optional vision structure. O `dev/vision.md:92–102`, `otto/starter/otto.toml`, `otto/starter/agent/stand-up.md` and `otto/templates.py:1074–1236` support the baseline. |
| Goal wording and compatibility | **Met** | C §3 preserves headings, metadata, anchors, `goal` identities and relation endpoints. The prose proposal is separate. Checked against O `templates/vision/{subject,gap}.md`, A `otto.toml:69–73,92–96,124–133`, `scripts/otto_dev.py:126–176` and `templates/gap.md:3–7`. |
| Manifest fields | **Met** | C §5 distinguishes shipped fields from proposed kind, command and check dependencies. O `otto/templates.py:228–323` supports the current schema. All five cited manifests had matching workstream anchors and ordered required source headings at O and A. |
| Pinning | **Met** | C §§4.4 and 8.1 distinguish source identity, release evidence and version labels. Checked against O `otto/config.py:961–975`, `otto/cli.py:549–620,998–1022`, `dev/otto.toml:7–8` and A `otto.toml:3–4`. |
| Allowed overrides | **Met** | C §§5.1 and 6 define permitted operations, protected targets, provenance and refusals. O `otto/skills/documents.py:392–499`, `otto/templates.py:564–574` and A `otto.toml:10–20,58–64` substantiate the existing mechanisms. |
| Upgrade preview and apply | **Met** | C §§8.2–8.4 cover inherited changes, override conflicts, exact preview identity, stale-input refusal, preservation, partial effects and recovery. O `otto/cli.py:622–862`, `otto/views.py:160–179` and `guidance/workstreams/workspace-setup.md:21–30` support the proposed boundary. |
| Trace inherited rules to sources | **Met** | C §7 supplies authoritative sources for all 15 rows. Spot-checks included O `dev/delivery.py:795–798`, A `scripts/otto_dev.py:6615–6673` and M `pipelines/{production,campaigns}.toml`. |
| Two real uses per inherited rule | **Not met** | C §7 row 5, line 256, lacks a second demonstrated use of the complete document/procedure/standing-task relationship. See RS1.1. |
| Negative example per inherited rule | **Met** | C §7, lines 252–266, supplies counterexamples for every row. The row 5 negative example is particularly relevant to its insufficient second witness. |
| Local content and exclusions | **Met, with correction noted** | C §§9.1 and 9.3 identify local responsibilities and excluded work. The speed-format rationale needs correction under RS1.2. O `dev/projects/complete-workspace-foundation/inputs.md:147` supports conditional retention. |
| Unresolved decisions and owners | **Met** | C §9.2 routes shared terminology and Foundation questions to `otto-lead`, consumer decisions to their owners and worker custody to the controllers. This follows O `dev/releases/organisations/briefs/templates.md:52–59,73,77–84`. |
| Paths and commits | **Met** | C §1 records all three immutable inputs. The cited repository-relative paths checked against the pinned trees resolved, and the inspected checkout files matched their Git blobs. |
| No overclaim | **Met** | C §§5.3, 7, 8.4 and 10 distinguish source observations, proposed mechanisms and future proof. The document claims no implemented catalogue, executed organisation-template upgrade, consumer adoption or independent review result. |

## Findings

### RS1.1 — Establish the second real use of the specialized-record rule

**Outcome:** Demonstrate two real workspace uses of the complete rule in C §7 row 5, or narrow the admitted rule to the behavior supported by both witnesses.

**Route:** S, same TM-1 author.

**Scope:** C §§5.3 and 7, particularly lines 191, 248 and 256. Evidence document only.

**Depends on:** TM-1 candidate and its existing immutable inputs.

**Focused proof:**

- A `plans/124-release-17-qualification/checks.md:3–5` identifies `QP-1` and its workstream. `tasks.md:9` contains that task. This witness satisfies the rule.
- M `templates/README.md:3,9–12` describes a template format. `templates/loop/rounds.md:3–5` supplies the example `LOOP-1`, while `templates/loop/tasks.md:13–15` contains an empty task table. O `dev/projects/organisation-templates/plan.md:49` explicitly records the missing Marketing workstream link.
- The Marketing evidence establishes the document shape and reference convention. It does not establish the complete binding asserted by row 5. The candidate itself recognizes this limitation in its negative example.
- A possible second witness already exists at O `dev/projects/change-aware-validation/costs.md:3–5`, `tasks.md:20` and `inputs.md:48,59`. Evaluate that actual supporting record, task and cited speed procedure against the proposed shared behavior. Preserve the distinction between a supporting record and an installed template.

The corrected ledger must demonstrate both uses at the same level of specificity and retain the missing-task and missing-procedure controls.

**Blocks:** Yes. The TM-1 focused proof explicitly requires two real uses of each inherited rule.

### RS1.2 — Correct the speed-format exclusivity claim

**Outcome:** Distinguish the shared costs-record format from Astrid's specialist speed template, selection and operating policy.

**Route:** S, same TM-1 author.

**Scope:** C §9.1, line 347, and corresponding §7 wording.

**Depends on:** TM-1 candidate. Can be addressed alongside RS1.1.

**Focused proof:** Compare A `templates/project/speed/template.toml:5–9` with O `dev/projects/change-aware-validation/costs.md:3–60`. Otto uses the standing-task field and all six declared headings in order, with actual measurement evidence and a matching `CI-6` task. O `dev/projects/change-aware-validation/inputs.md:48` expressly retains the supporting record with the standard pack.

Consequently, the statement that only astrid-dev demonstrates this specific format is inaccurate. Retaining the specialist template locally remains defensible under O `dev/projects/complete-workspace-foundation/inputs.md:147`. The second format witness alone does not establish a case for promoting the complete speed procedure.

**Blocks:** No. The local-content disposition remains supported independently of the inaccurate exclusivity rationale.

## Claims left

- The dispatcher must dispose of RS1.1 and record the disposition of RS1.2. This report consumes the sole RS1 round under `dev/projects/organisation-templates/inputs.md:34` and `tasks.md:20` at the candidate head.
- The terminology, starter-scaffold, Marketing-specific content and missing procedure evidence remain with the owners named in C §9.2. No ownership decision is supplied by this review.
- The author-routing discrepancy disclosed at C line 362 remains a controller custody question under O `dev/releases/organisations/references/astrid-execution.md`, Templates local dispatcher.
- Dispatcher checks on the actual task and merged project heads remain separate obligations under `dev/projects/organisation-templates/tasks.md:5`.
- Implementation, catalogue installation, upgrade execution, Marketing parity and adoption, publication and live-host proof remain outstanding under C §§8.4–10 and the subsequent project cards.

No checkout was changed. No implementation or adoption proof was executed.