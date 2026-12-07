# Lane brief — Mechanism

**Lane:** mechanism

**Release:** [organisations](../../organisations.md)

**Status:** active

**State:** launched (5 December 2026): the orchestrator is running; the manager threads wait for the owner to paste each `LAUNCH`.

**Go:** given (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues"). It covers this brief, its projects' owner decisions and their review rounds, and delegates merging accepted slices and project PRs to main to the Lead.

**Orchestrator:** `mechanism-orchestrator`, route X; [session_011EzfW2wSoUEAWA4VcZjbsZ](https://claude.ai/code/session_011EzfW2wSoUEAWA4VcZjbsZ).

**Reviewer:** one fresh Pro ChatGPT chat per declared review (RS1 and R in each project), opened by that project's manager on its own `GO`.

**Board:** the lane board, [#129](https://github.com/banodoco/otto/issues/129). Manager boards: [shapes #130](https://github.com/banodoco/otto/issues/130), [transitions #131](https://github.com/banodoco/otto/issues/131), [hosts #132](https://github.com/banodoco/otto/issues/132); dispatch opened at launch.

This brief is the orchestrator's master document: current state only. The release master owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

Workspaces declare their shapes and commands instead of coding them, and agents are reached and woken on any host. Declared workspace shapes, declared transitions, agent hosts and boards, and task dispatch and flow are released, Otto dev and Astrid Marketing run on them (Otto dev's lanes also on task dispatch), and astrid-dev's steps are ready for its single cutover after AD-4.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Declared workspace shapes](../../../projects/declared-workspace-shapes/plan.md) | **Now:** DS-1, a prototype in disposable copies, run by a Claude cloud worker the orchestrator creates. Then by its own cards. | `project/declared-workspace-shapes` from main |
| [Declared transitions](../../../projects/declared-transitions/plan.md) | **Now:** DT-1, a read-only inventory. DT-2 after its RS1 and the owner's D1 to D4. DT-5 after astrid-dev Plan 117 lands. | `project/declared-transitions` from main |
| [Agent hosts and boards](../../../projects/agent-hosts-and-boards/plan.md) | **Now:** HB-1, a read-only inventory. Then by its own cards. | `project/agent-hosts-and-boards` from main |
| [Task dispatch and flow](../../../projects/task-dispatch-and-flow/plan.md) | **At launch:** TD-1, a read-only inventory. TD-2 onward after declared transitions' shared state reader (DT-2) and HB-2 land on main (owner's D2, 7 December 2026). | `project/task-dispatch-and-flow` from main |

**Slices the templates lane needs, landed on main as soon as each is accepted:**
- DS-2 (field bindings);
- DS-4 and DS-5 (states, dates and lists);
- DT-2 and DT-3 (the engine slice);
- HB-3 (the host adapter);
- HB-4 (health signals).

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Declared workspace shapes tasks](../../../projects/declared-workspace-shapes/tasks.md)
- [Declared transitions tasks](../../../projects/declared-transitions/tasks.md)
- [Agent hosts and boards tasks](../../../projects/agent-hosts-and-boards/tasks.md)
- [Task dispatch and flow tasks](../../../projects/task-dispatch-and-flow/tasks.md)

## How it runs

**Option:** chatgpt (owner, 5 December 2026), as set out in the bootstrap's [ChatGPT option](../references/astrid-execution.md#the-chatgpt-option), which wins over the astrid-dev procedures. The orchestrator is a Claude cloud session. Each project has one manager, a Codex-app thread the owner opens by hand from the orchestrator's `LAUNCH` post, and the manager runs one fresh ChatGPT chat per task.

| Manager | Project | First task | Checks in every 30 minutes at |
| --- | --- | --- | --- |
| `otto-shapes-manager` | [declared-workspace-shapes](../../../projects/declared-workspace-shapes/plan.md) | DS-1, by a Claude cloud worker ([bootstrap](../references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session)) | :01 and :31 |
| `otto-transitions-manager` | [declared-transitions](../../../projects/declared-transitions/plan.md) | DT-1 | :06 and :36 |
| `otto-hosts-manager` | [agent-hosts-and-boards](../../../projects/agent-hosts-and-boards/plan.md) | HB-1 | :12 and :42 |
| `otto-dispatch-manager` | [task-dispatch-and-flow](../../../projects/task-dispatch-and-flow/plan.md) | TD-1 | :18 and :48 |

The minutes stagger the managers' wakes on the shared Chrome, clear of workspace-delivery's managers (:03, :09, :15, :21, :27 and 30 minutes later). The orchestrator checks its lane board and every manager board at :14 and :44. A check-in never falls on :30, by Otto's run contract.

- **Start order:**
  1. The orchestrator follows the bootstrap's [lane launch](../references/astrid-execution.md#lane-launch): manager list to the owner, project branches, boards, `LAUNCH` posts, one records PR and its own check-ins.
  2. The owner pastes each launch into a new Codex-app thread, or each redirect into the reused thread. Each manager clones banodoco/otto, sets its check-in and runs the [launch preflight](../references/astrid-execution.md#launch-preflight), ending with `PREFLIGHT-COMPLETE`.
  3. The orchestrator posts `GO DS-1 holder ds-1-worker` (then creates DS-1's worker), `GO DT-1`, `GO HB-1` and `GO TD-1`. None of them touches Otto's code, so they all start together.
- **GO:** every `GO` names the task, its repository and its base. Between check-ins the orchestrator may post a standing `GO` that starts on a named condition, such as "GO DS-3 when DS-2 is MERGED", so no handoff waits for a check-in.
- **Cap:** at most four chats running at once in this lane, review chats included, and normally one per project. The owner's ChatGPT account is shared with workspace-delivery and astrid-dev's managers, so the Lead lowers the cap if ChatGPT limits show. A `GO` holds its slot until the task is MERGED, its review report is merged or its manager posts `RELEASE <task>`.
- **Proof:** the manager proves each task on its own Otto checkout, on the task head and again on the merged project head. The orchestrator proves each project at its joins.
- **Reviews:** RS1 and R in each project, one Pro chat each, zero consumed at launch (owner, 5 December 2026).
- **Merges:** managers merge tasks into their project branch and tick `tasks.md` on main. The orchestrator prepares accepted slices and finished projects as PRs to main, and the Lead merges them.

## Check-ins

| Depth | Every | Additions | Until |
| --- | --- | --- | --- |
| Every 30 min | 30 min | `GO`s for ready tasks; reservations on #57, #58, #59, #61 and #72, named in each `GO` | the lane is done |
| Zoom-out | off | none | — |

## Roles

- **Orchestrator:** accountable for every project in this lane, and signs `mechanism-orchestrator`. It decides within this brief and the cards, recording each decision in one line in `tasks.md`.
- **Managers:** one per project, listed under How it runs, each signing its own name and answering for its project's tasks and reviews.
- **Chats:** one ChatGPT chat per task, and one Pro chat per review.
- **Advisor:** the Lead, `organisations-lead`, on the Lead's board.
- **Owner:** opens each manager's Codex-app thread from its `LAUNCH`; see Owner only.

## Standing rulings

None yet. A question that comes up twice gets its answer here, dated, with who ruled.

## Context

- **Decisions:** the [design](../../../proposals/otto-only-organisation/design.md), its [dispositions](../../../proposals/otto-only-organisation/dispositions.md), and each project's owner decisions in its `inputs.md`.
- **Gaps this lane bridges:** [workspaces carry generic code](../../../gaps/workspaces-carry-generic-code.md), [agents reached by hand](../../../gaps/agents-reached-by-hand.md), [no view across workspaces](../../../gaps/no-view-across-workspaces.md) (the skeleton) and [operational state](../../../gaps/operational-state-reflects-reality.md).

## Cut line and coordination

- **Never slips:** declared shapes through DS-8; board wake and the host adapter (HB-2, HB-3); the transition engine slice.
- **Slips first:** model-usage recording (HB-5); astrid-dev's second shape layer (DS-11); its remaining commands (DT-8).
- **The templates lane:** it builds on this lane's slices; land them on main promptly and post each landing on its board.
- **Shared files:** `otto/cli.py` is also changed by organisation templates (`otto new --template`); this lane changes it for `otto board` and `otto transition`. Reserve exact functions on the lane board, and take any collision to the Lead.
- **Workspace-delivery:** the orchestrator reads its RESERVE posts (#57, #58, #59, #61 and #72) before each `GO`, and names any overlap in the `GO`.
- **CI:** the release's two lanes share CI with workspace-delivery. Stagger full runs.

## Owner only

- The owner's go on this brief. It delegates merging accepted slices and project PRs to main to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Package publication, consumer pins, and any change to astrid-dev or Astrid Marketing (their owners land their own adoption PRs).
- Scope or completion changes, new spending, credentials or permissions.

## Launch

The Lead creates this lane's session as an idle placeholder (release page, Sessions and launches) and gives the owner its link with this line. The owner sends the line in that session:

~~~text
You are mechanism-orchestrator for the mechanism lane of the organisations release in banodoco/otto. Read dev/releases/organisations.md on main, then dev/releases/organisations/briefs/mechanism.md and the bootstrap it links, ChatGPT option first. The brief is your whole job. First, give me, the owner, your manager list: for each of the lane's four projects, either a new Codex-app manager (open its board and give me its LAUNCH to paste) or an existing manager thread to reuse (name it and give me the message that redirects it). Post GO for DS-1, DT-1, HB-1 and TD-1 once each manager posts PREFLIGHT-COMPLETE, and report every 30 minutes on your lane board to organisations-lead, whose board is <Lead board URL>.
~~~

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:declared-workspace-shapes | included |
| includes-project | project:declared-transitions | included |
| includes-project | project:agent-hosts-and-boards | included |
| includes-project | project:task-dispatch-and-flow | included |
