# Migrate the development template without losing a procedure

[Plan](plan.md) · [Design](design.md) · [Source identities](inputs.md#source-identities) · [Row-level inventory](evidence/inventory.csv)

## Measured baseline

Both development workspaces already select the software template. These are point-in-time results on 29 December 2026. Re-run them before each move. Historic estimates of 70 and 52 local procedures are obsolete.

| Installed, active and effective | Otto Dev | Astrid Dev |
| --- | ---: | ---: |
| Roles (standalone skills) | 12 (11) | 11 (10) |
| Workstreams (standalone skills) | 105 (40) | 103 (40) |
| Local workstreams, shared + role owned | 33 + 32 | 37 + 32 |
| Inherited workstreams + optional pack | 38 + 2 | 34 + 0 |
| Workstreams with a parent | 36 | 33 |
| References (standalone skills) | 45 (3) | 50 (2) |
| Role replacements / procedure replacements / overlays | 4 / 4 / 5 | 4 / 8 / 1 |

Run `otto --root dev guidance list --json` from Otto's root, then the equivalent `otto --root . guidance list --json` from Astrid's root. Use the installed engine at **each** declared commit from outside any shadowing source import. Keep records with both `active` and `effective`. Count each qualified ID once per workspace and join the overlay source by target ID from its TOML. The CSV has 162 Otto and 164 Astrid entries. Paths use the source's own root. Distinguish the workspace, its pinned Otto and any contributing pack. Only `proposed_area` is an editorial suggestion. The remaining columns record the current selection. The CSV omits inactive originals and non-guidance files by design. A `desloppify/` source is relative to `dev/.otto/packs/`. The placement follows each existing top-level workstream and carries its current children to the same area. These are candidate homes, with no change to live assignments.

## Proposed homes

Preserve existing parent subtrees on the first pass. Add cross-links where the reader is likely to look elsewhere. The counts cover existing procedures only. New anchors, extractions and merges need their own explicit reconciliation.

| Home | Otto | Astrid | Example decisions |
| --- | ---: | ---: | --- |
| Digest | 2 | 2 | Collect evidence and calibration observations. Add first-class filing, matching, clarification and a stop receipt to the starter. Keep a direct path to an existing record. |
| Ingest | 14 | 14 | Separate filing from triage. Keep Plan with Amend, Dated work, Battle test, Sense-check and Difficulty. Link challenge procedures from Review too. |
| Action | 34 | 34 | Group delivery, release and lane execution, iteration and integration. Preserve existing release children. Link Qualification from Review. |
| Review | 9 | 9 | Keep the team's actual review procedure, manager's orchestration, proposal checks, measurement, green checks and GPU validation distinct. |
| Improve | 16 | 16 | Procedures for retrospectives, testing new practices, authoring guidance and adapting packs. Link to evidence gathering under Digest. |
| Shared | 30 | 28 | Cross-cutting coordination, host tools, dispatch, handovers, flags and workspace setup. Keep the two optional Otto sweep contributions under their selected parent. |

**Before moving anything**, extend this evidence into a reviewed old → new manifest. Cover the publisher's full shipped inventory, selected records, inactive and replaced originals, generated skills, tests and everything reachable from them. Add physical destination or retained path, logical parent, role owner, active aliases, reference targets, migration action, justification and revert path. Diff each live checkout against this baseline and reconcile additions first. Account for every item exactly once as move, retain, upstream, replace or deliberately retire. A coincidentally equal total is insufficient.

## Treat all documents deliberately

- **Authoritative workstreams.** Organise shared software procedures once at their publisher. Use physical files under the matching local branches for workspace-authored specialist procedures, including role-owned ones. Preserve the role association explicitly on moves. A template with role-first organisation may retain specialist procedures beneath role charters. Cross-list rather than copying. Keep compatibility for `agent/shared/workstreams/` while moving genuinely cross-cutting local guidance to `agent/workstreams/`.
- **Direction and general policy.** Keep Otto's `vision.md` canonical and its `vision/` navigation linked. Respect Astrid's generated `vision/README.md`. Keep `strategy.md` a file. Preserve operating contracts, philosophy, glossaries, domain notes and settings in their authoritative homes. Point to the relevant rule from each branch. Move scattered decision guidance into one appropriate anchor and retire duplicate tables only with a row-by-row replacement.
- **Project and operational records.** Retain project, release, lane, decision, event, board, issue and raw evidence locations. Fix mutable links to moved documents. Do not rewrite archived evidence or historical handoffs. Provide compatibility targets and test old entry points. Record provenance and audience for sensitive inputs. Preserve triggers, stop conditions, budgets and recovery shortcuts.
- **Supporting material.** Preserve nested examples, references, templates, tools, scripts, diagrams and assets with their intended callers and executable bits. Check relative links, generated links, paths embedded in commands, test fixtures and dependent repositories. Separate strict author guidance from ordinary prose. Fail the migration for an unaccounted-for caller or a formerly passive document that becomes runnable.

## Adoption sequence

1. **Publisher.** Preserve exact pre-edit resources for each supported v1 digest, including the real Otto Hub `c31f5fa7…` witness. Keep starter paths and old local edits recoverable. A pin-only update must not re-seed the workspace. Test a new wheel, fresh software with and without vision, upgrades, skipped versions, defer and reversal. Introduce the Digest and Ingest procedures explicitly. Retain any prior triage path as a tested compatibility route to the selected guidance. Prove a new workspace without a Planner can use every route. Extract reusable Manager and Orchestrator procedures only after replacement masking works. Cover new and relocated procedures by identity.
2. **Otto Dev.** Use the accepted base directly. Reconcile local additions to Plan, Iterate, Release qualification, Improve and Hand over. Retain the four role and four procedure replacements unless intentionally superseded with proof. Preserve all nine selected Desloppify contributions and `deslop-policy`. Put reusable corrections upstream. Keep `agent/start.md` short and preserve bootstrap, session and assignment shortcuts. Move intake policy from the README only after the new entry points work. Run unchanged-pin and source-upgrade CI before moving the fallback, then both again against the actual candidate.
3. **Astrid Dev.** Its owner takes a separate PR at a compatible, landed Otto revision. Preserve four role and eight procedure replacements and the Hand over addition. Test the five children of the selected Plan, all eight local Manager procedures and independent shared Review. Prevent masked upstream companions from leaking into the active list. Reconcile the 21-row guidance map against the actual checkout. Preserve the six shell companions and manager brief for `codex-in-claude-cloud`, and `release/sources.md`. Coordinate changes to `scripts/agent_documents.py`, `scripts/rule_homes.py`, `scripts/otto_dev.py`, `scripts/agent_tests.py`, `scripts/ember_runner.py`, `.github/workflows/docs.yml` and `otto.toml`, plus dependent mutable links such as the Astrid friction scout. Use Otto's renderer as input to the existing vision generator. Assign one writer per target. Recognise only the exact managed markers in the copy scanner. Check that real copied policy is still caught. Run sync twice and test a deep-only source edit. No Otto PR writes Astrid.
4. **Recovery.** Save the trusted prior package, pin, selections, bindings, paths, local edits, skills and generated state. Rehearse on disposable roots. Refuse uncertain writes before changing live state. On failure restore those exact inputs and regenerate owned outputs, then compare by identity and exercise a real assignment shortcut. Preserve live decisions and task events. A stale base or concurrent local edit requires a fresh comparison.

## Acceptance matrix

- **Three new shapes.** Default software with populated anchor pairs, an unrelated single recursive idea-to-post tree, and a flat workspace with independent leaves. Include grouped roles and a standalone leaf skill. No software vocabulary leaks. New projects and hub selections remain compatible.
- **Six real consumers.** Otto Dev, Astrid Dev, 2nd-Renaissance-Man, Astrid Marketing, Otto Hub and Mycelial Hub. Record old and candidate pins, working reads, role and skill inventory, generation stability and rollback for each. The latter four keep existing choices, including custom philosophy, studio stages and replacement-only inheritance. No opt-in through discovery alone.
- **Behaviour.** Use identical prompts before and after. Record the first correct action, wrong turns, opened documents, evidence location, preserved holds and whether a second reader can resume. Include a duplicate voice note, an ambiguous destination, unrelated requests in one batch, a simple answer, a plan amendment, a paused assigned task, a final review hold, and a recurrence needing a tested change. Require no lost role shortcut, misfiled evidence, invented authority or unaccounted item. Verify a fresh reader reaches the correct procedure without scanning an unrelated subtree. Record the observed cost and revise confusing routes before closure.
