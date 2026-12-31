# WOP-1 baseline

[Contract](../../contract.md) · [Migration](../../migration.md) · [Tasks](../../tasks.md) · [Earlier inventory](../inventory.csv)

**30 December 2026, Otto `8f679e0d`.** What exists now, what a later edit could disturb and how to get it back. Refresh at each cutover.

| File | Holds |
| --- | --- |
| [`manifest.csv`](manifest.csv) | Every guidance document, asset, starter and pack source, old path to new, with parent, role, skill, callers, action and reversal |
| [`resources.csv`](resources.csv) | The 158 files behind the four shipped templates, by content digest at four revisions |
| [`projects.csv`](projects.csv) | All 56 Otto Dev projects, their shape and disposition |
| [`checks.csv`](checks.csv) | 46 check obligations, what each catches, what it does today and its one future home |
| [`cases.toml`](cases.toml) | The acceptance fixtures |
| [`probe.py`](probe.py) | Current behaviour on disposable workspaces |

```sh
python3 dev/projects/workspace-operating-practices/evidence/wop-1/baseline.py verify   # Git only
python -I dev/projects/workspace-operating-practices/evidence/wop-1/probe.py           # any installed Otto
```

## Roster

This run read Otto's files alone. From the receivers it asked Git only for a default branch revision, and opened no file. The five other roots rest on existing evidence and stay pending.

| Workspace | Card | Accountable owner | Known here | State |
| --- | --- | --- | --- | --- |
| Otto Dev | WOP-4 | Otto Lead. Pin window undecided, WOP-D5. | Pin `fb38a210`, `software` v1 digest `9a3ef9ef…`. 75 pages under `agent/`. | **Baselined** at `8f679e0d` |
| Astrid Dev | WOP-5 | Receiving lead not named. WOP-D4 open. | Pin `05ebd45e`, digest `8bff9df2…`, from `7ab24193`. The default branch has since moved to `acab6dc9`. | Pending refresh |
| Second Renaissance Man | WOP-5a | The private owner. WOP-D7 open. | Counts and shapes from the planning survey | Pending. Synthetic fixtures until then. |
| Astrid Marketing | WOP-5b | Marketing lead not named. WOP-D7 open. | Counts and shapes from the planning survey | Pending. Synthetic fixtures until then. |
| Otto Hub | WOP-5c | Hub lead not named. WOP-D7 open. | Last recorded digest `c31f5fa7…` | Pending. Exact public bytes located below. |
| Mycelial Hub | WOP-5d | Hub lead not named. WOP-D7 open. | Survey revision `91344571`, still the default branch | Pending |

**No seventh workspace was found.** The other 24 `otto.toml` files in Otto are one starter, three examples, one project fixture and 19 test fixtures. This checks Otto's tree only. Each owner still confirms their own roots at cutover and at WOP-6.

**Changes since planning.** Otto Dev has 569 Markdown files under `dev/`, up from 547. The guide still has 75. All 162 effective documents from the earlier inventory are present with the same kind, path, parent, owner, audience and skill, on both the pinned and the source engine. The source engine adds five: `backstop-report`, `backstop-system-fix`, `backstop-throughput`, `reconcile-workspace` and `reliability-audit`.

## Manifest

| Otto and Otto Dev | Count | Decision |
| --- | ---: | --- |
| Effective documents | 167 | 63 local procedures move, 45 inherited or pack procedures are placed, 59 stay |
| Replaced originals | 8 | Stay readable. The local replacement is effective. |
| New introductions | 7 | Five activities, Shared and Roles. None publishes a skill. |
| Assets, overlays, cases, starters and tools | 156 | Stay, with their modes |
| Sources of packs this workspace has not selected | 59 | Stay. Outside discovery. |
| Astrid Dev, 164 effective and 12 replaced | 176 | Recorded at `7ab24193`. WOP-5 decides. |

- **Nothing moves before typed adoption.** Today a procedure under `review/` is read as a reference. A move under the old reader would lose it.
- **IDs change on a move.** Each of the 63 keeps its old ID as an alias. Skill names do not change, since they come from the filename.
- **Two local procedures stay put**, the Manager's `review` and `live-loop`. An inherited document already takes the same logical path.
- **Callers.** The moved pages have 175 references from guides, code, tests and starters, and 198 from project and release records. Fix the first group. The second is history and reaches the page through its alias or a forwarding link. A caller that names several pages is counted for each.
- **External callers** cannot be counted from here. The known ones are links into Otto from the five other workspaces, the Astrid friction scout and pinned GitHub links. Pinned links keep working. The owning card lists the rest.

`home` groups by subject and follows a parent. `parent_after` shows the 51 procedures that gain an activity as parent. `destination` ending in *(logical)* means the file stays where its publisher keeps it.

## Template digests and prior bytes

| Template, all version 1 | At `8f679e0d` | Files | Shared guidance files |
| --- | --- | ---: | ---: |
| software | `78926243dde98cc4daa4c785c775adb28e481e17d52f859d2862b4ba13368fc3` | 149 | 95 |
| hub | `81fe780c5583e663a95ab17c5ad4884ababba7e2dc5768aa137e2b9625aa4ed6` | 128 | 95 |
| projects | `d2309853571b16fec1c7a99a732636c7b34c50e2920c5b8c9a7420c7c381bfaf` | 121 | 95 |
| marketing | `7680f0b3146732a28fa4634d61b8230c14d9f53e97990de642cf39ce666dbccc` | 33 | 5 |

**Any edit under `guidance/` changes software, hub and projects together.** Marketing changes only with `operating-contract`, `settings`, `stand-up`, `plan` or `live-loop`, or with the shared project files. Every edit also needs a new line in `otto/catalogue_ledger.toml`.

| Prior revision | software | hub | projects | marketing |
| --- | --- | --- | --- | --- |
| `fb38a210` Otto Dev pin | `9a3ef9ef…` | `ebb403e2…` | `60601b01…` | `561efafd…` |
| `05ebd45e` Astrid Dev pin | `8bff9df2…` | `9fb21651…` | `e464825c…` | `321f10fd…` |
| `156893ca` Hub witness | `3345059b…` | `c31f5fa7…` | `69bddbe9…` | `925278a6…` |

The first two rows were recomputed with each revision's own engine, and again by the current engine reading the old package as data. Both agree with the pins on record. `baseline.py verify` proves every byte is still in Git at these commits. All are reachable from main. No release tag contains them, so **main history is the only recovery source**. Do not rewrite it, and keep a copy of the four trees before the first guidance edit.

**The Hub witness cannot be upgraded yet.** Its full digest is `c31f5fa78a3433c926a40b2f83febda2234fecf48a59dc6808ad1673a1e8ca66`, produced by [#742](https://github.com/banodoco/otto/pull/742) at `156893ca`. The current catalogue over those bytes reproduces it exactly. The installed upgrade path does not: `previous_organisation_bundle` answers *unknown organisation template 'hub'*, because that revision predates template packs. Software at that age fails the same way, and only Projects has a fallback. WOP-3a needs a historical entry for hub before it can prove the forward path.

## Checks and observed gaps

`8f679e0d` and `fb38a210` gave the same verdict on every probe but one. `otto packs add` refuses a pack whose required capability is missing on the first, and accepts it on the second.

| Case | Snapshot | With a base |
| --- | --- | --- |
| Loose note beside a Loop | passes | passes |
| Loop loses Stop rule | fails | fails |
| Loop loses its Template line | **passes** | fails |
| Implicit project loses Completion, Otto's common files | fails | fails |
| Implicit project loses Completion, the workspace's own common files | **passes** | **passes** |
| Task with a blank Focused proof | passes, as a draft should | not run |

- **A local copy of the common files switches the common check off.** Astrid Dev has one, so its implicit plans are exposed until `common.toml` lands there. Its native validator is the only guard meanwhile.
- **No hosted job supplies a base.** `shrinkage`, `packs-isolation` and `adapt-facts` are registered for pull requests and never run in Otto's CI. A lost Template line cannot be caught there either.
- **The coverage floor does nothing when installed.** It looks under the package root, and the wheel has no floor file. Both CI legs install Otto.
- **The loss detector has two false positives.** Deleting a comment from a surviving test file reads as a deleted file. Ticking a box reads as weakened acceptance. Fix these before WOP-2d supplies a base.
- **A pack activates by filename stem.** Selecting `workstreams/foo.md` also activates `workstreams/deeper/foo.md`.
- **Capabilities are checked only by `otto packs add`, and only since the current pins.** See [the contract](../../contract.md#1-declarations).

Unknown from here: branch protection and required status names, and every receiver's own jobs.

**Scheduled updates.** The rolling pin workflow is reusable and has no schedule in this repository. Its callers live in the receivers. None is confirmed, so each receiver lists its caller, version and hold file in its receipt. Until WOP-V2 lands the hold, no breaking default may reach main.

## Projects

56 projects: 55 implicit and one Loop. All have the three common files, and none is short of a heading in today's starter. `common.toml` can therefore apply to all of them with no exception. The nine finished or cancelled ones keep their bytes. Three copied starters under `dev/projects/templates/project/` differ from the installed trio and no reader uses them. WOP-4 redirects the instructions, then retires them. `Speed`, `Sweep` and `Qualification` belong to Astrid Dev and have no instance here.

## The rubric on real pages

Applied to existing Otto pages before any move. Private receivers get synthetic equivalents in [`cases.toml`](cases.toml) until their owners run the same pass.

| Page today | Question it answers | Decision | What the rubric showed |
| --- | --- | --- | --- |
| `dev/agent/start.md` | Where do I begin? | `reference`, keep the skill, hand-written | Too long for an entry page. It carries a release history and four rules that belong to the run contract. WOP-4 trims it before adding a Start block. |
| `dev/agent/README.md` | Who is responsible, and how do I search? | `reference`. The role table moves to `roles.md`. | Two pages in one. Old links to the README keep working. |
| `dev/agent/roles/planner.md` | What may a planner decide? | `role`, keep | Clear. Links to procedures and owns none of them twice. |
| `shared/workstreams/triage.md` | What should happen to this report? | `workstream`, move to `ingest/` | Its first step files evidence and its second makes a decision. Digest needs its own filing procedure. Do not split this one to get it. |
| `shared/workstreams/green.md` | Can I trust these results? | `workstream`, move to `review/` | Its first use is during Action. Link it there and keep one home. |
| `roles/manager/review.md` | How do I run a review round? | `workstream`, stay | Shares a name with the independent Review and has a different duty. Its description must say so. |
| `guidance/principles.md` | Which way should I decide? | `reference`, a good `principle` page in software | Shared by all templates, so the publisher keeps the core type. A software-only type here would leak. |
| `guidance/workstreams/battle-test/audit.md` | How do I do this step? | `reference` for now | Reads like a procedure, with Route, Input, Output and Stop. Keep the kind. Promotion is its owner's separate decision. |
| `codebase-inventory/phase-1-registry.md` | What does phase 1 fix? | `reference`, keep | Supporting detail for one parent. Useless as an independent entry. |
| `templates/marketing/guidance.md` | How do I plan a production? | `workstream` once it joins the guide | A real procedure outside the guide, reached only from a template. Keep the old path as a checked route. |
| `readers/deslop-findings.md` in the pack | What does this reader emit? | `reference`, keep | The pack owns it. The host only chooses where it appears. |
| `dev/vision.md` | What are we trying to achieve? | A record. Section by `path`. | Has no description, so the line goes on the section entry. Goals stay headings. |
| `live-improvement-loop/rounds.md` | What did each round prove? | A record companion. No type. | Evidence, even where it reads as a method. |

**Changes to the rubric that this suggests**, for WOP-2c: say what to do when a page files and decides in one procedure, and when a page is needed under two activities. Both came up on the first pass.

## Limits

- The manifest proposes homes. WOP-4 and each receiver approve them.
- `callers_*` finds links, paths and IDs in tracked text. It misses names built at run time.
- Nothing here ran a receiver's checks, a browser, a live update or a hosted job.
