# Checking navigation and project structure

[Plan](plan.md) · [Project templates](project-templates.md) · [Change-aware checks](../change-aware-validation/plan.md#interfaces-and-handoff) · [Acceptance cards](tasks.md)

**What happens when someone renames a heading?** A change to the heading in Extract should tell the author which study template, unchanged role page and active skill still depend on it. Show the cause once with the source location, affected callers, expected target and a repair. An author should be able to reproduce the finding locally using the same installed workspace selection.

## Two kinds of finding

| Result | Examples | What to do |
| --- | --- | --- |
| Error | Missing internal file, heading or qualified citation, invalid participating type, unresolved required procedure, role, placement or active section, ambiguous identity or ancestry cycle | Fail `otto check`. Name the source, line or field, target and provider. Repair the reference or selection. |
| Error | Missing required project file or task, lost covered procedure, stale or damaged enabled region, stale skill, incompatible upgrade with dependants | Fail the relevant check or upgrade preflight. Explain how to regenerate or reconcile. Refuse destructive overwrites. |
| Advice | A previously browsable branch loses its last visible route, adjacent choices become indistinguishable, a linked evidence collection loses its entry, or a maintained local starter diverges | Show evidence and a suggested action. Allow deliberate choices without editing a waiver file. |
| Advice | A rendered menu becomes difficult to scan, or a procedure has many independent decisions | Suggest grouping or splitting after a reader trial. Never infer a procedural parent, delete a page or impose a depth limit. |

Keep errors in the [existing registry](../../../otto/checks.py). Its returned messages currently fail the run. Provide one separate read-only report, provisionally `otto guidance audit`, over the same resolved inputs, available in text and machine-readable form. It can include project navigation for hosts with projects. Advice alone exits successfully. A failed scan is reported as incomplete. Never use an advisory result to satisfy a required check.

Count actual visible choices after deduplication, masking and selection. Trial a software hint on first crossing 12 choices and material growth after that. Compare fresh readers' first correct choice, wrong turns and ability to stop before retaining it. No universal thresholds. Group a busy Action by genuine decisions such as starting work, implementing, integrating and releasing. A page's length alone is weak evidence. Leave judgements about confusing prose to author review.

Ordinary two-way links, bare folders, unpublished children, a hand-written Start, intentionally disabled summaries and unlinked raw evidence are valid. Check declared or previously exposed routes. Do not label every loose file an orphan. Honour scoped exclusions and privacy. No network crawler, background model call or new monitoring service.

## Trigger rules

| Event | Always do | Additional work |
| --- | --- | --- |
| Local author check | Run the ordinary structural checks against the working workspace, including uncommitted changes. | Offer the full advisory report on request. Do not require a Git baseline for reading the current tree. |
| PR opens or changes | Run ordinary workspace checks and validate incoming links even from untouched callers. Compare to the trusted base where history matters. | In one updated summary show only new or materially worsened advice, grouped by cause. Include an exact local reproduction. |
| Guide, caller, role, section, rule or generated source changes | Resolve old and new targets, including both endpoints of a move, affected ancestors, reverse users and selected replacements. | Compare the affected generated blocks, public skills, case coverage and entry routes. For frozen or approved records use the approved snapshot and check current navigation separately. A source-only edit must invalidate a stale target. |
| Record or project template changes | Check required shape, headings, task bindings, active template procedures and incoming references. | For changed starters, render examples, check every affected existing project and detect lost selectors against the base. |
| Pack, pin, reader, workflow or configuration changes, or impact is unknown | Run full applicable proof with verified inputs. | Preview added, removed and changed providers, local edits, contexts, generated outputs and affected projects. Exercise upgrade, removal and rollback. |
| Merge to main, first adoption or migration | Run the full applicable control. Keep current CI identities. | At adoption save a full baseline, regenerate twice, try actual reader routes and compare [before and after](migration.md#project-and-template-migration). |

**How to decide.** Start with a complete cheap scan. Reuse the [impact planner](../../../otto/impact.py), registered view sources, [existing project CI](../../../otto/project_ci.py), cases and declared template uses for expensive work. Union mixed changes and traverse dependencies from both snapshots. Preserve existing required gates. Only narrow work where the existing policy permits it. Do not make advisory output a test selector. A missing or untrusted base means full proof and no claim about new warnings. Refuse any required history comparison that cannot be established.

**Wire the actual trigger.** Today the [dev workspace workflow](../../../.github/workflows/dev-workspace.yml) runs a pinned check and a [source upgrade rehearsal](../../../scripts/ci_dev_workspace.py). Retain both. On PRs supply a verified base and event or body to the history-aware check in a checkout with the relevant Git history. Test the actual invocation. Plain `otto check` alone cannot prove that a nonstandard project selector was removed. Use the same rule in receiving CI with each owner's path and pin. On main keep the full snapshot checks. The [existing shadow comparison and trusted routing backlog](../change-aware-validation/tasks.md#representative-proof-matrix) stays separate.

## Regression cases

1. Reproduce the [rename experiment](evidence/layout-probe.md) with unchanged IDs and stale callers. Break a `pack:` heading on an unpublished participating page and a template's `#procedure` on a selected replacement. Keep a valid original citation beside it. Check relative, same-page, `otto:`, `workspace:` and `pack:` links with fragments, including generated output. Ignore fenced examples. Verify old and new endpoints after repair.
2. Change a nested description without touching the parent. Fail its stale enabled block even under a changed-target policy. Rebuild only owned content. Start remains unchanged for a grandchild edit. Remove a whole opted-in block deliberately and leave the underlying destinations discoverable. Corrupt half a marker pair and fail.
3. Remove a previously covered ID and then empty the relocated guide. Both must fail coverage even when filenames or roots change. A workspace genuinely without guidance or projects must pass. Preserve duplicate basenames with distinct identities and detect conflicting active ones.
4. Introduce a new warning beside existing ones. Verify one grouped, non-blocking PR result, an unchanged rerun, no noise on unrelated edits, resolution on repair, and no private source text. Break a required link alongside it and require red CI. Prove an unavailable baseline cannot hide a removed selector.
5. Measure a deep branch, a wide Action and a large project inventory. Record counts, time, repeated reads and the documents a fresh reader has to open. Compare full and affected results on the same pair. A selector change cannot excuse its own missing coverage. Use these measurements to decide where optimisation is worthwhile.
