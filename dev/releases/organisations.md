# Release — Organisations from Otto

**Release:** organisations

**Status:** paused

**State:** paused by the owner ([#127](https://github.com/banodoco/otto/issues/127#issuecomment-7443902990)). It resumes after workspace delivery and then the astrid-dev adoption, third in the [release order](README.md#release-order) the owner set on 6 December 2026. Both lane briefs keep the owner's go (5 December 2026); the lane orchestrator sessions stay idle placeholders until the owner's launch messages.

**Owner:** POM

**Release lead:** the **Otto Lead** session ([session_011EzfW1Lc24EARJQsmbgNfo](https://claude.ai/code/session_011EzfW1Lc24EARJQsmbgNfo)), which is also workspace-delivery's lead and lane orchestrator (signing `otto-workspace-orchestrator` there). Here it signs `organisations-lead`.

**Board:** the Lead's board, [#127](https://github.com/banodoco/otto/issues/127).

**Package version:** chosen at publication; see Package milestones.

This page is the release's master document and the Lead's brief. It holds current state only. Procedure lives in Otto's guidance and, until Otto ships its own, in the pinned astrid-dev procedures bound by the [bootstrap](organisations/references/astrid-execution.md). History lives in git and on the boards.

## Highlight

Anyone can start an organisation from Otto alone by choosing a template, and one person can see every workspace's day in one place.

## Intent

An astrid-dev-like organisation, a marketing one and a management workspace over them all run from Otto alone. Each is a chosen template plus its own product binding, with nothing copied from astrid-dev. Workspaces declare their shapes and commands instead of coding them; agents are reached and woken on any host; templates are chosen and inherited by pin; astrid-dev's way of working becomes Otto's software development template; and one shared skeleton lets a management workspace show every workspace's day.

The [Otto-only organisation design](../proposals/otto-only-organisation/design.md) holds the reasoning and its independent review. The [vision's gaps](../vision.md#gaps) are what this release bridges. Listing a project here authorizes no run: each lane starts on the owner's go on its brief.

## Included projects

Membership is authored in each lane brief's Relationships table.

- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md): fields, links, tables, states, dates and lists declared in `otto.toml`; the skeleton the management workspace reads.
- [Declared transitions](../projects/declared-transitions/plan.md): guarded commands declared over Otto's engine.
- [Agent hosts and boards](../projects/agent-hosts-and-boards/plan.md): boards that wake sessions once, host adapters, health and usage.
- [Task dispatch and flow](../projects/task-dispatch-and-flow/plan.md): one dispatcher per lane admitting work under a shared capacity limit, the flow view, and each role's queue of what waits on it.
- [Organisation templates](../projects/organisation-templates/plan.md): the empty base, templates for every kind, `otto new --template`, inheritance and upgrade, the marketing template.
- [Software development template](../projects/software-development-template/plan.md): astrid-dev's way of working as a template; Otto dev, astrid-dev and the next development workspace on it.
- [Workspace management](../projects/workspace-management/plan.md): snapshots, the management workspace, the day view, upgrading together.
- [Guided organisation design](../projects/guided-organisation-design/plan.md): stand-up that discovers an organisation and binds a template.

## Lanes

| Lane | Projects, in order | Brief | Board | Orchestrator |
| --- | --- | --- | --- | --- |
| mechanism | declared workspace shapes → declared transitions → task dispatch and flow; agent hosts and boards alongside | [briefs/mechanism.md](organisations/briefs/mechanism.md) | opened at launch | `mechanism-orchestrator`, the placeholder session [session_011EzfW2wSoUEAWA4VcZjbsZ](https://claude.ai/code/session_011EzfW2wSoUEAWA4VcZjbsZ); it starts on the owner's launch message |
| templates | organisation templates → software development template; workspace management and guided organisation design alongside | [briefs/templates.md](organisations/briefs/templates.md) | opened at launch | `templates-orchestrator`, the placeholder session [session_011EzfW4goHrw646kS9JkUGY](https://claude.ai/code/session_011EzfW4goHrw646kS9JkUGY); it starts on the owner's launch message |
| Lead | — | this page | [#127](https://github.com/banodoco/otto/issues/127) | `organisations-lead`: the Otto Lead session |

**Why two lanes** (owner's direction, 5 December 2026: split in two where the split is natural; one orchestrator per project is too much coordination). The mechanism lane changes how Otto works: its loaders, transition engine, boards and effects. The templates lane changes what workspaces are made of: templates, guidance and the management workspace. Projects that build on each other share a lane. Both lanes run on the ChatGPT option (owner, 5 December 2026): each lane's orchestrator is a Claude cloud session, each project has a Codex-app manager the owner opens by hand, and each task runs in its own ChatGPT chat.

**Not chosen:**
- **One lane:** one orchestrator would hold eight projects across two layers and become the bottleneck.
- **One lane per project:** in an 8,300-line package, the setup and coordination cost more than they save. The real limit is concurrent writers in one repository.

## Joins between lanes

A consumer builds from Otto main once the slice it needs has landed there, not after the producer's release.

| Producer slice, landed on main | Consumer | What it unblocks |
| --- | --- | --- |
| Declared workspace shapes DS-2 | Organisation templates TM-3 | Record templates for any kind, on DS's field bindings |
| Declared workspace shapes DS-4 and DS-5 | Workspace management WM-2 | The skeleton: state categories, date roles and holders |
| Declared transitions DT-2 and DT-3 | Software development template SW-2 | Lifecycle commands as declared transitions |
| Agent hosts and boards HB-3 | Software development template SW-10 | The clean-room rehearsal on a supported host |
| Agent hosts and boards HB-4 | Workspace management WM-4 | Health across workspaces |

## Cut line

- **Never slips:** declared shapes; the template model, inheritance and upgrade; the software development template through Otto dev's adoption and the clean-room rehearsal; board wake on a host adapter; the day view across three real workspaces.
- **Slips first:** guided organisation design; workspace management's newcomer documentation and fleet upgrade; model-usage recording; astrid-dev's second shape layer (DS-11) and remaining commands (DT-8).
- The Lead reorders work within scope. Moving a promised outcome out of the release, or accepting a consequential limitation, goes to the owner.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Hourly | 60 min | cross-lane conflict check; collisions with workspace-delivery's reservations | the release closes |
| Zoom-out | 6 h | is each lane on its biggest win; what blocks next | the release closes |
| Deep | 24 h | the gaps this release bridges, against their closure evidence | the release closes |

## Package milestones

Package numbers are chosen at publication. Each publication is the owner's go on an exact qualified candidate. No package from this release precedes workspace-delivery's M2.

| Milestone | What must exist first | What it enables |
| --- | --- | --- |
| P1: shapes and hosts | Declared workspace shapes R and agent hosts and boards R, on the integrated candidate | Astrid Marketing adopts shapes (DS-9); Otto dev declares its shapes (DS-12) and runs its lanes on the host adapter (HB-8) |
| P2: transitions and templates | Declared transitions R and organisation templates R | Consumers adopt transitions (DT-7); Marketing moves onto its template (TM-7); the marketing rehearsal (TM-8) |
| P3: software template and management | Software development template R, workspace management R, and task dispatch and flow's commands (TD-3, TD-4 and TD-6) | astrid-dev adopts in one cutover after AD-4 (DS-10, SW-9, HB-9, TD-5); the clean-room rehearsal (SW-10); the day view (WM-8) |

## Qualification

| Promise | Receiver and evidence |
| --- | --- |
| A new organisation starts from Otto alone | SW-10: a fresh actor, the shipped front door only, one project through to a published release and a carried item; TM-8: a fresh marketing workspace runs one production and survives an upgrade |
| Workspaces keep only what is their own | SW-9, DS-10, HB-9 and TD-5 receipts: astrid-dev's remaining code is its product binding, each item with a reason |
| One person sees every workspace's day | WM-8: the owner's real day across three workspaces |
| Agents are reached on any host | HB-8: a live addressed message wakes a session on Otto dev |

Each project's remaining claims come to the Lead, who maps each to a promise, a named remaining check or an explicit limitation.

## Rulings

- **Hierarchy:** release → lane brief → project pack → task card; one home per fact, linked upward, and a lower rung may narrow a ruling but never widen it (owner, 5 December 2026).
- **Slice landing:** a project lands an accepted slice on Otto main (its contract, or merged cards with their focused proof and green CI) so the other lane builds from main. The Lead approves and merges each slice and project PR (owner's go on each brief delegates this; package tags stay with the owner).
- **Planning on main:** planning is merged to main before it is handed over (owner, 5 December 2026).
- **Sessions and launches** (owner, 5 December 2026):
  1. The owner messages the Otto Lead. It stays workspace-delivery's lead and lane orchestrator until that release closes, and leads this release too.
  2. The Lead creates each lane orchestrator's Claude cloud session as an idle placeholder (title `Otto organisations — <lane> orchestrator`, repository banodoco/otto), whose first message is:
     ~~~text
     You will be the <lane> lane orchestrator for Otto's organisations release. Wait for a message from the owner in this session with your instructions. Until it comes, do nothing: read no files, start no work, schedule nothing, and post nowhere.
     ~~~
     It then gives the owner each session's link with that lane's launch message. The owner sends the launch message in that session. A message from the Lead is never a launch or a go (Otto's [operating contract](../../guidance/operating-contract.md#who-decides-what)).
  3. Each lane orchestrator gives the owner its manager list: which projects get a new Codex-app manager (with its `LAUNCH`) and which reuse an existing manager thread. A thread is reused only when the Lead has named it on #56 as free (its own project finished, context still fresh enough) and assigned it to one lane. The owner opens or redirects each thread.
- **Alongside workspace-delivery:** the Lead holds both releases, so it settles collisions between them itself and records them on #56. Before each `GO`, the lane orchestrator reads the RESERVE posts on #57, #58, #59, #61 and #72 and names any overlap in the `GO`. astrid-dev changes wait for its AD-4.
- **Procedure source:** the [bootstrap](organisations/references/astrid-execution.md) until Otto's release and lane delivery and the Lead and lane procedures (software development template SW-7) are released. This release is their second witness.

## Lead orientation

The owner sends this to the Otto Lead session:

~~~text
You also lead the organisations release in banodoco/otto, signing organisations-lead there; you stay workspace-delivery's lead and lane orchestrator until it closes. Read dev/releases/organisations.md on main, then both lane briefs and the bootstrap. Both briefs have the owner's go and every owner decision for their projects is recorded. Open your organisations board, titled "Otto organisations — Lead board", and link it in the release page. On #56, name any workspace-delivery manager thread that is free to reuse and assign it to one lane, or say none is. Then create the two lane orchestrator sessions, mechanism and templates, as idle placeholders, exactly as the release page's "Sessions and launches" ruling says: each is told to wait for a message from me with its instructions. Send them nothing else. Then give me each session's link, with that lane's launch message from the Launch section of its brief and your board URL filled in, ready for me to send in that session. From then on run the check-ins the release page sets, and settle anything between the two releases yourself, on #56.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:mechanism | delivery |
| has-lane | lane:templates | delivery |
