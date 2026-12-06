# Lane brief — Templates

**Lane:** templates

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** go given; the Lead creates this lane's orchestrator session as a placeholder, which starts on the owner's launch message.

**Go:** given (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"). It covers this brief, its projects' owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead.

**Orchestrator:** `templates-orchestrator`, route X; session not started.

**Reviewer:** one fresh Pro ChatGPT chat per declared review (RS1 and R in each project), opened by that project's manager on its own `GO`.

**Board:** the lane board, opened at launch and linked here.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace is a chosen template plus its own product binding. Otto ships an empty base and a catalogue; astrid-dev's way of working is the software development template, which Otto dev, astrid-dev and the owner's next development workspace run on. A management workspace shows every workspace's day, and stand-up binds a template.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Organisation templates](../../../projects/organisation-templates/plan.md) | **Now:** TM-1, the contract, agreed with Foundation's template owner. TM-3 after DS-2 lands on main. | `project/organisation-templates` from main |
| [Software development template](../../../projects/software-development-template/plan.md) | **Now:** SW-1, the contract cut to what both witnesses use. SW-7 (guidance) after its RS1. SW-2 after TM-4, TM-5, DT-2 and DT-3 land on main. | `project/software-development-template` from main |
| [Workspace management](../../../projects/workspace-management/plan.md) | **Now:** WM-1, the skeleton and snapshot contract; its MERGED waits for DS-1's contract (`evidence/ds-1.md` on the shapes project branch) and is checked against it. WM-7 after WM-1. WM-2 after DS-4 and DS-5 land on main. WM-4 after HB-4. WM-6 after TM-4. | `project/workspace-management` from main |
| [Guided organisation design](../../../projects/guided-organisation-design/plan.md) | **Now:** GO-1, a read-only investigation. GO-2 after TM-2. | `project/guided-organisation-design` from main |

Organisation templates leads this lane: the software template and the management workspace are both templates.

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Organisation templates tasks](../../../projects/organisation-templates/tasks.md)
- [Software development template tasks](../../../projects/software-development-template/tasks.md)
- [Workspace management tasks](../../../projects/workspace-management/tasks.md)
- [Guided organisation design tasks](../../../projects/guided-organisation-design/tasks.md)

## How it runs

**Option:** chatgpt (owner, 5 December 2026), as set out in the bootstrap's [ChatGPT option](../references/astrid-execution.md#the-chatgpt-option), which wins over the astrid-dev procedures. The orchestrator is a Claude cloud session. Each project has one manager, a Codex-app thread the owner opens by hand from the orchestrator's `LAUNCH` post, and the manager runs one fresh ChatGPT chat per task.

| Manager | Project | First task | Checks in every 30 minutes at |
| --- | --- | --- | --- |
| `otto-templates-manager` | [organisation-templates](../../../projects/organisation-templates/plan.md) | TM-1 | :18 and :48 |
| `otto-software-manager` | [software-development-template](../../../projects/software-development-template/plan.md) | SW-1 | :24 and :54 |
| `otto-management-manager` | [workspace-management](../../../projects/workspace-management/plan.md) | WM-1 | :05 and :35 |
| `otto-guided-manager` | [guided-organisation-design](../../../projects/guided-organisation-design/plan.md) | GO-1 | :17 and :47 |

The minutes stagger the managers' wakes on the shared Chrome, clear of workspace-delivery's managers (:03, :09, :15, :21, :27 and 30 minutes later). The orchestrator checks its lane board and every manager board at :20 and :50.

- **Start order:**
  1. The orchestrator follows the bootstrap's [lane launch](../references/astrid-execution.md#lane-launch): manager list to the owner, project branches, boards, `LAUNCH` posts, one records PR and its own check-ins.
  2. The owner pastes each launch into a new Codex-app thread, or each redirect into the reused thread. Each manager clones banodoco/otto, sets its check-in and runs the [launch preflight](../references/astrid-execution.md#launch-preflight), ending with `PREFLIGHT-COMPLETE`.
  3. The orchestrator posts `GO TM-1, SW-1, WM-1, GO-1`: these first tasks are read-only, so they all start together.
- **GO:** every `GO` names the task, its repository and its base. Between check-ins the orchestrator may post a standing `GO` that starts on a named condition, such as "GO DS-3 when DS-2 is MERGED", so no handoff waits for a check-in.
- **Cap:** at most four chats running at once in this lane, review chats included, and normally one per project. The owner's ChatGPT account is shared with workspace-delivery and astrid-dev's managers, so the Lead lowers the cap if ChatGPT limits show. A `GO` holds its slot until the task is MERGED, its review report is merged or its manager posts `RELEASE <task>`.
- **Proof:** the manager proves each task on its own Otto checkout, on the task head and again on the merged project head. The orchestrator proves each project at its joins.
- **Reviews:** RS1 and R in each project, one Pro chat each, zero consumed at launch (owner, 5 December 2026).
- **Merges:** managers merge tasks into their project branch and tick `tasks.md` on main. The orchestrator prepares accepted slices and finished projects as PRs to main, and the Lead merges them.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Every 30 min | 30 min | `GO`s for ready tasks; reservations on #57, #58, #59, #61 and #72, named in each `GO`; landings from the mechanism lane | the lane is done |
| Zoom-out | off | none | — |

## Roles

- **Orchestrator:** accountable for every project in this lane, and signs `templates-orchestrator`. It decides within this brief and the cards, recording each decision in one line in `tasks.md`.
- **Managers:** one per project, listed under How it runs, each signing its own name and answering for its project's tasks and reviews.
- **Chats:** one ChatGPT chat per task, and one Pro chat per review.
- **Advisor:** the Lead, `organisations-lead`, on the Lead's board.
- **Owner:** opens each manager's Codex-app thread from its `LAUNCH`; see Owner only.

## Standing rulings

- **Empty base:** keeps identity, pin, entry point, stand-up guidance and the vision structure (vision, pillars, goals, gaps); roles, workstreams and release process come from the chosen template (owner, 5 December 2026).
- **Two witnesses:** a piece enters a template only when Otto dev and astrid-dev, or two other real workspaces, both use it; otherwise it stays the workspace's own code (owner, 5 December 2026).

## Context

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md), [pin bump misses copies](../../../gaps/pin-bump-misses-copies.md) and [guards not in the package](../../../gaps/guards-not-in-the-package.md).
- **Lead and lane procedures:** SW-7 brings this release's Lead and lane procedures, and fuller release and lane templates, into Otto; this release is their second witness.

## Cut line and coordination

- **Never slips:** the template model, inheritance and upgrade (TM-1 to TM-5); the software template through Otto dev's adoption (SW-8) and the clean-room rehearsal (SW-10); the day view across three workspaces (WM-8).
- **Slips first:** guided organisation design; workspace management's newcomer documentation (WM-7) and fleet upgrade (WM-6); outside templates (TM-6).
- **The mechanism lane:** this lane builds on its slices once they land on main; watch its board for landings.
- **Shared files:** `otto/cli.py` and `otto/templates.py`. Reserve exact functions on the lane board, and take collisions with the mechanism lane to the Lead.
- **Foundation:** TM-1 settles the empty base and the "goal"/"aspiration" wording with Foundation's template owner, `otto-foundation-manager` in workspace-delivery (board [#57](https://github.com/banodoco/otto/issues/57)). The orchestrator posts TM-1's draft contract there. That manager's agreement, or the Lead's ruling on #56 where they differ, is recorded in `evidence/tm-1.md` before TM-1 is MERGED. Foundation's running scope does not change.
- **Workspace-delivery:** the orchestrator reads its RESERVE posts (#57, #58, #59, #61 and #72) before each `GO`, and names any overlap in the `GO`. astrid-dev adoption steps (SW-9) wait for its AD-4.
- **CI:** shared with the mechanism lane and workspace-delivery. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Naming the next development workspace (SW-11).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

The Lead creates this lane's session as an idle placeholder (release page, Sessions and launches) and gives the owner its link with this line. The owner sends the line in that session:

~~~text
You are templates-orchestrator for the templates lane of the organisations release in banodoco/otto. Read dev/releases/organisations.md on main, then dev/releases/organisations/briefs/templates.md and the bootstrap it links, ChatGPT option first. The brief is your whole job. First, give me, the owner, your manager list: for each of the lane's four projects, either a new Codex-app manager (open its board and give me its LAUNCH to paste) or an existing manager thread to reuse (name it and give me the message that redirects it). Post GO for TM-1, SW-1, WM-1 and GO-1 once each manager posts PREFLIGHT-COMPLETE, and report every 30 minutes on your lane board to organisations-lead, whose board is <Lead board URL>.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:organisation-templates | included |
| includes-project | project:software-development-template | included |
| includes-project | project:workspace-management | included |
| includes-project | project:guided-organisation-design | included |
