# Recursive workstreams

**Project:** Recursive workstreams

**Goal:** Add a procedure at any depth with one Markdown file and let readers discover it from its immediate parent.

**Status:** queued

**Owner:** Unassigned

**Estimate:** 8–13 person-days including three migrations and review.

**Waiting on:** Implementation start and accountable session assignment.

[Inputs](inputs.md) · [Tasks](tasks.md)

## Outcome and scope

A role and a workstream follow the same convention. A document can have a sibling directory with its stem. Place a normal workstream inside it to create a child. Paths below are relative to the configured guidance root.

| File | Automatically lists |
| --- | --- |
| `roles/artist.md` | Creating wireframes |
| `roles/artist/wireframes.md` | Choosing a tool |
| `roles/artist/wireframes/choose-tool.md` | Setting up Three.js |
| `roles/artist/wireframes/choose-tool/threejs.md` | Nothing until a child exists |

Every procedure belongs to Artist. From Three.js, follow linked breadcrumbs back through Choosing a tool and Creating wireframes to Artist. Search by role still finds Three.js directly. Keep distinct shared guidance and binding rules accessible.

## Existing work and decision

Reuse [TM-5](../organisation-templates/tasks.md), the selected document inventory and its parent and child identities. Resolve folder relationships and explicit parents once. Keep specialization via `extends` independent. See [planning evidence](inputs.md#planning-evidence) for compatibility rules. Keep execution order in authored instructions. Do not infer permissions or turn references into executable skills. Adopt the convention across all existing guidance in Second Renaissance Man, Astrid Marketing and Astrid Dev. See the [migration plan](migration.md).

A leaf needs only a file. Create its matching directory on first use. Inside guidance trees, an underscore-prefixed directory such as `_examples/` or `_scripts/` holds supporting material. Never descend into it to infer workstreams. Links and intentional resource packaging still work. Apply the same rule to role-owned and shared workstreams.

## Sequence and readiness

After start, pin the current base and begin [RW-1](tasks.md). Establish discovery before changing the readers. Compare legacy output before and after the change. The project is independent of release scheduling. Prepare the release after review, then migrate each consumer independently on a compatible immutable pin.

## Interfaces and handoff

Render one **Workstreams** section automatically when children exist. An optional `## Workstreams` heading places it. Preserve introductions, unrelated headings, examples and code. List each immediate child once with a link and short description. Omit an empty generated section while retaining authored content. Keep old markers and headings readable without duplicating lists.

CLI guidance and generated skills must work without editing the parent. For GitHub, extend the existing opt-in view generator to workstream pages. Refresh and commit generated regions for repository readers. Raw GitHub Markdown cannot discover new files on its own.

## Completion

On a disposable Artist workspace, add Three.js, then a sibling, move one and remove both. Verify the exact lists, ancestry and search results after each change. Compare CLI, skills and refreshed Markdown, including relative links. A second refresh produces no diff. Record the candidate, commands, results, regression evidence and review disposition in [tasks](tasks.md). Repeat on clean checkouts of the three adopted revisions. Completion requires all three migrations landed and verified, with rollback evidence. Record any pending release or merge as outstanding.
