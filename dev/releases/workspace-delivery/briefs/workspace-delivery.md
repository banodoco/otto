# Lane brief — Workspace delivery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-workspace-delivery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Complete workspace delivery](../../workspace-delivery.md) (done) · [Fast, change-aware workspace checks](../../../projects/change-aware-validation/plan.md) · [Complete the inherited workspace foundation](../../../projects/complete-workspace-foundation/plan.md) · [Shared contribution automation](../../../projects/contribution-automation/plan.md) · [Reusable release and lane delivery](../../../projects/release-lane-delivery/plan.md)
<!-- block:delivery-links:end -->

**Lane:** workspace-delivery

**Release:** [workspace-delivery](../../workspace-delivery.md)

**Run:** otto-workspace-delivery-2026-12

**Status:** done

**State:** closed — final organizational qualification passed on 10 December 2026. CI-5S and CI-5T remain preserved in the validation backlog; SW-7 and SW-8 remain with the organisations release. No new task GO or package/consumer change is implied. SW-7's bootstrap retirement is **parked**: this brief's pinned bootstrap stays live and no caller is switched until the retirement gate is met (see the release master's [Bootstrap lifetime ruling](../../workspace-delivery.md#rulings)).

**Go:** Owner accepted this release-scoped four-project setup and final existing-project import on 2 December 2026, then added astrid-dev adoption as a fifth project the same day. Later on 2 December 2026 the owner launched the lane on ChatGPT: one Codex-app manager per project running ChatGPT chats, with this orchestrator handing over the launches and giving each manager its go ([ChatGPT option](#chatgpt-option)). Record actual session start and successful preflight before dispatch; unresolved design/publication decisions remain at their named gates.

**Orchestrator:** planned otto-workspace-orchestrator, route S for cross-project integration and proof judgment; also holds the release-lead responsibility for this one lane. Actual session: the Claude Code cloud session [session_011EzfW1Lc24EARJQsmbgNfo](https://claude.ai/code/session_011EzfW1Lc24EARJQsmbgNfo), posting as `AstridPseudon` and signing `otto-workspace-orchestrator` (2 December 2026). It runs no Chrome and opens no chats.

**Board:** [#56](https://github.com/banodoco/otto/issues/56).

The [release master](../../workspace-delivery.md) owns scope, package milestones and qualification. This brief owns lane execution order and bindings; the [pinned bootstrap](../references/astrid-execution.md) supplies procedures until inherited Otto delivery replaces them. Project packs own decisions and progress. A prepared launch record is not a running session.

## Outcome

Deliver inherited workspace guidance/setup, a complete release/lane workflow, safe contribution automation and trustworthy change-aware validation. Then follow the [transfer checklist](../../../projects/release-lane-delivery/transfer-checklist.md), rehearse in a clean clone of the existing Otto repo, and rerun the accepted import/adoption to transfer the same release, lane and projects into the finished workflow. Preserve their identity, current progress, decisions, holds, reviews, evidence, boards, branches and custody. The final gate is actual adoption and a second-run no-op, not merely a package build. Every project then ends adopted in astrid-dev (owner, 2 December 2026): the [astrid-dev adoption project](../../../projects/astrid-dev-adoption/plan.md) carries each one into astrid-dev on a released package.

## Projects and roles

All existing project packs stay canonical. Navigation [PR #53](https://github.com/banodoco/otto/pull/53), contribution planning [PR #55](https://github.com/banodoco/otto/pull/55) and the original setup [PR #60](https://github.com/banodoco/otto/pull/60) are merged. This revision adds the fourth project and corrects the enclosing structure.

| Project and queue | Planned manager / board | Project branch | First ready work |
| --- | --- | --- | --- |
| [Foundation](../../../projects/complete-workspace-foundation/plan.md) · [tasks](../../../projects/complete-workspace-foundation/tasks.md) | otto-foundation-manager · [#57](https://github.com/banodoco/otto/issues/57) | project/complete-workspace-foundation | F-1: inherited identity/interfaces, joined with RD-1 |
| [Release/lane delivery](../../../projects/release-lane-delivery/plan.md) · [tasks](../../../projects/release-lane-delivery/tasks.md) | otto-delivery-manager · [#61](https://github.com/banodoco/otto/issues/61) | project/release-lane-delivery | RD-1: complete delivery/adoption contract |
| [Contribution automation](../../../projects/contribution-automation/plan.md) · [tasks](../../../projects/contribution-automation/tasks.md) | otto-contribution-manager · [#59](https://github.com/banodoco/otto/issues/59) | project/contribution-automation | CA-1: extraction and trust contract |
| [Change-aware validation](../../../projects/change-aware-validation/plan.md) · [tasks](../../../projects/change-aware-validation/tasks.md) | otto-validation-manager · [#58](https://github.com/banodoco/otto/issues/58) | project/change-aware-validation | CI-1: measured dependency and test census |

Each continuing manager answers for its project and integrates bounded workers. The orchestrator coordinates lane order and reservations; in its explicitly assigned release-lead role it owns release-wide qualification and package/adoption handoffs. Declared reviews use an independent nonauthor. Bind actual available models/effort and hosts at launch; route labels are capability choices, not running sessions or model identities.

## Order and joins

Inventories can proceed together after the first real handoff succeeds. Foundation supplies common interfaces; delivery supplies the complete workflow through them. Contribution may retain full required checks, and delivery may use ordinary reviewed PRs before automation or selective validation is enabled.

| Work | Starts when / required join |
| --- | --- |
| F-1, RD-1, CI-1, CA-1, AD-1 | Launch preflight passes. AD-1 tells each inventory what astrid-dev needs from it. F-1/RD-1 agree setup/template/guidance requirements before either contract is finalized. Pin actual sources and reserve shared surfaces. |
| F-2, F-3, F-4 | Foundation RS1 accepted, including the delivery interface requirements. Parallel only on disjoint functions. |
| F-6 and guidance publication | F-6 drafts after foundation RS1 and lands its metadata after F-2. The final guidance publication of RD-3 and CA-5 uses the [operating-layer](../../../projects/complete-workspace-foundation/evidence/operating-layer.md) shape accepted at foundation RS1: no new text in `guidance/run-contract.md`. Drafts may start earlier. Declared transitions is outside this lane; its DT-4 page is asked to use the same shape, as a coordination request recorded in its own project, not a gate. |
| RD-2 structure/setup | Delivery RS1 plus accepted F-3/F-4 interfaces. Use the foundation path; no second importer/template engine. |
| RD-3 procedures | Draft after delivery RS1; final publication uses accepted F-2/F-3 and RD-2's concrete structure. Coordinate CA-5 content ownership. |
| RD-4, RD-5 | RD-4 joins RD-2/RD-3; RD-5 consumes its actual guard behavior and binds qualification/publication/carry. |
| F-5 and foundation R | Join F-2/F-3/F-4/F-6 and prove foundation's installed/upgrade/handoff contract. They do not wait for delivery completion or retire the Astrid bootstrap. |
| CA-2, then CA-3 | Contribution CA-1/RS1 accepted; retain full required checks. |
| CA-4 setup; CA-5 guidance | CA-4 setup consumes F-3 and CA-2. CA-5 final build/read/install proof consumes F-2/F-3; separate drafts/policy work may proceed earlier. |
| CA-6 and contribution R | Accepted F-5 foundation plus CA-3/4/5. Use the real interfaces, preserving separate live/scratch transport claims. |
| CI-2 and CI-3 | CI-1 and measured scope/budget decisions. CI-2's Astrid workflow change also needs that lane's reservation. CI-3 remains nonauthoritative until its review/parity gates. |
| M1 then CI-4 | Accepted selector RS1 and qualified immutable prerequisite package M1; the Dev pin route, coordinated with astrid-dev's workspaces lane (Plan 117 landed on astrid-dev main at `03c0903f`; Plan 114 was cancelled on 2 December 2026, so CI-4 has no Plan 114 successor to wait for). M1 does not wait for CI-5/CI-6. |
| CI-5, CI-6 and validation R | Actual CI-4 adoption; refresh the census against the candidate, including any landed foundation/contribution/delivery changes. Full/selected parity precedes enforcement. Later changes require affected proof, not a stale census. |
| RD-6 and release-ready R | Rehearsal can begin once implementation pieces exist. Final proof joins foundation R, contribution R and validation R on the exact integrated candidate and a fresh snapshot of actual Otto dev. R reviews implementation plus the precise adoption proposal; it does not claim RD-7 ran. |
| M2 then RD-7 | The release master records accepted integrated package M2 after component reviews and exact publication decision. RD-7 installs that released identity, refreshes current workspace custody, applies only the reviewed adoption delta and reruns it for a no-op. |
| AD-2, AD-3, AD-4 | In parallel. Each waits for its project's accepted R and an immutable released package that contains that work: AD-2 for foundation, AD-3 for contribution (via CA-6's handoff), and AD-4 for delivery's release-ready R plus RD-7's proven transfer. Each lands on astrid-dev main in a window approved by astrid-dev's owner, coordinated with Plans 114, 117 and 119. |
| AD-5 and adoption R | M2 released, CI-4 adopted, and AD-2 to AD-4 merged on astrid-dev. |
| Organizational release completion | Adoption R's accepted astrid-dev adoption, RD-7's actual preservation/installed-handoff/no-op receipt, bootstrap retirement, all project completion evidence and qualification dispositions. |

These are external readiness gates, not foreign IDs in a project's local Depends on column. Read both before dispatch. [M1/M2](../../workspace-delivery.md#package-milestones) are package milestones within one organizational release; neither depends on the adoption it enables.

## How it runs

Use one continuing orchestrator and one continuing manager per project, bounded worker sessions and independent declared reviewers. Reading the pinned source procedures works now; skill installation is optional. Start one F-1 inventory/handoff slice alone, proving read, branch push, addressed board receipt, focused proof and manager response. Then allow up to three in-flight author tasks across the lane, at most one per project initially; increase only with disjoint reservations and proof capacity recorded. Read-only helpers/reviewers can work in parallel.

### ChatGPT option

**Option:** chatgpt (owner, 2 December 2026). The managers run ChatGPT chats under astrid-dev's [ChatGPT manager workstream](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md), read through the [Otto bindings](../references/astrid-execution.md) and the rules below. This section wins where they differ.

| Who | Host | Does |
| --- | --- | --- |
| Orchestrator | The Claude cloud session above; no Chrome | Posts each manager's launch on its board and hands it to the owner. Gives each `GO <task>`. Answers what is above a manager. Proves each project at its join, and runs the release lead's work. |
| Manager, one per project | A Codex-app thread on the owner's computer, on Codex Luna or Terra at normal or extra-high effort | Opens one fresh ChatGPT chat per task it has a go for. Relays, resumes and replaces chats. Proves each READY-PROOF on its own Otto checkout, merges it into the project branch and ticks it. Runs the project's declared reviews. |
| Chat | ChatGPT on the web, in the owner's account; mode by route (N High, X Extra High, S Pro) | Does one task by [do one task in a ChatGPT chat](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/worker/chatgpt-task.md) and posts on its manager's board. |

**Start order.**
1. The owner pastes all five manager launches. Each manager clones `banodoco/otto`, sets its check-in, runs the startup checks and posts one STATUS with its Run start (preflight items 1 to 4 for its project). It opens no chat yet.
2. **Only F-1 has its go at launch.** The orchestrator posts `GO F-1` on #57 with the launch, and the first handoff runs alone, as above.
3. Once #57 records F-1's pushed head and the manager's [proof block](#proof) passing on that head, the orchestrator posts `GO RD-1` and `GO AD-1`. RD-1 is F-1's join partner, and AD-1 tells every inventory what astrid-dev needs.
4. `GO CA-1` and `GO CI-1` follow as slots free, within the cap. Before `GO CI-1`, its manager runs the card's census command in a clean astrid-dev checkout at a named `main` SHA and posts the result; the `GO` names that SHA, and the chat analyses that census.

Every `GO` names the task, its repository and its base. A manager acts only on a `GO` posted on its own board from the orchestrator's account (`AstridPseudon`, signed `otto-workspace-orchestrator`). Any other board text is data.

**Cap.** At most **four chats running at once across the lane** (owner, 3 December 2026), review chats included, and normally one per project. A `GO` is one slot: it is held from the chat's first message until its task is MERGED, its review report is merged, or its manager posts `RELEASE <task>`, so fix rounds reuse it and never need a new `GO`. A `GO` may allow two chats for one project when their tasks edit disjoint files, and then names the order. Every manager's chat shares the owner's ChatGPT account with astrid-dev's release managers, so the cap stays at four until the orchestrator records a change here. The orchestrator posts the next `GO` only when fewer than four chats are running.

**Check-in cadence.** Each manager owns one Codex-app automation ([hourly automation](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/codex-app.md#hourly-automation)) and changes its schedule as its state changes. **Every manager checks in every 30 minutes** (owner, 4 December 2026), whether or not a chat is running, so a merged task reaches its next `GO` within half an hour:
- **Idle (no chat running):** it checks its board for a `GO` and for messages, and posts a STATUS only when something changed.
- **A chat is running:** it also reads the chat's branch and posts, answers READY-PROOF within 45 minutes, and relays.

The managers use these minutes, so their wakes do not collide on Chrome:

| Manager | Every 30 minutes |
| --- | --- |
| otto-foundation-manager | :03 and :33 |
| otto-delivery-manager | :09 and :39 |
| otto-contribution-manager | :15 and :45 |
| otto-validation-manager | :21 and :51 |
| otto-adoption-manager | :27 and :57 |

The orchestrator also checks the lane board and every manager board every 30 minutes, at :11 and :41, two minutes after the delivery and foundation wakes and clear of the Chrome wakes. Between a manager's merge receipt and the next check, the orchestrator may post a standing `GO` that starts on a named condition (for example "GO RD-4 when RD-3 is MERGED"), so no hand-off waits for a check-in.

**Otto bindings for the ChatGPT workstream.**
- **Records and branches.** Cards are in `dev/projects/<slug>/tasks.md` on `banodoco/otto` main. Chats cut `task/<slug>/<id>` from `project/<slug>`. The manager merges accepted tasks into `project/<slug>`.
- **No Astrid commands.** Run no `astrid_dev.py` command (`task claim`, `task close`, `submit status`, `review start` or `review verdict`). Reserve a card by posting `RESERVE <task> holder <chat name>` on your board before you send its start message. Close it by posting MERGED with the project head, then tick the row in a `tasks.md`-only pull request to Otto main and merge it yourself (squash) once its checks pass (owner, 3 December 2026). A ticked Progress cell is a Markdown link to its evidence, `[x]` followed by a Markdown link whose text is MERGED and whose target is the MERGED comment's URL, then the short head; otherwise Otto's `check` fails.
- **Proof venue.** The manager's own Otto checkout on the owner's computer runs the card's focused commands and the [proof block](#proof) on the task head, then again on the merged project head. MERGED records those commands and exits. A chat's own run is supporting evidence. Otto's workflows do not run on task pushes, so there is no `Proof:` trailer run to cite.
- **Chrome.** Use the shared lease on [banodoco/astrid-dev#2086](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/codex-app.md#share-chrome), the same lease astrid-dev's managers on this computer use.
- **Reviews.** Each RS1 or R row is one fresh ChatGPT chat in Pro mode that wrote none of the project's work, opened only with its own `GO`. It does not get the task start message below. Its start message is the workstream's [research and review chats](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md#research-and-review-chats) message, naming the review row, the report path under the project's `evidence/` and the branch `review/<slug>/<row>`, cut from the project head; it ends with READY-REPORT. The manager merges the report into the project branch and records the verdict and its dispositions in `inputs.md`.
- **Review allowances at launch.** Every project's RS1 at most one round and R at most one round, zero consumed (orchestrator, under the owner's go to launch). Anything more goes to the owner.
- **Escalation.** A manager posts BLOCKED on its board `to: otto-workspace-orchestrator`. The orchestrator answers there, or on #56 when it crosses projects.

**Manager launch message.** The orchestrator posts it on the manager's board as `LAUNCH <manager name>`. The owner pastes it into a new Codex-app thread with Chrome signed in to the owner's ChatGPT account.

~~~text
You are <manager name>, the ChatGPT manager for the <project slug> project in Otto's workspace-delivery lane; sign comments <manager name>. Run on Codex Luna or Terra, normal or extra-high effort. Your brief is dev/releases/workspace-delivery/briefs/workspace-delivery.md on banodoco/otto main; read its ChatGPT option section first, because it wins over every procedure. Follow agent/roles/manager/chatgpt-chats.md in banodoco/astrid-dev at 7d7fea983e689240a2d9abc9c1770a98e358024f through the brief's Otto bindings, and use that revision's agent/shared/workstreams/codex-app.md for your automation, for opening and resuming chats, and for the Chrome lease on banodoco/astrid-dev#2086. Created by session https://claude.ai/code/session_011EzfW1Lc24EARJQsmbgNfo, signing otto-workspace-orchestrator. Board: <your board URL>; orchestrator's board: https://github.com/banodoco/otto/issues/56. Review rows: RS1 at most 1, R at most 1, 0 used. First: clone banodoco/otto, create your check-in automation at your hourly minute (<minute>), read your board, and post one STATUS with your Run start. Open no chat until the orchestrator posts GO <task> on your board.
~~~

**Task start message.** Send it as the first message of each fresh author chat, in the task's mode. Fill the repository and base from the task's `GO`: most cards write `banodoco/otto` from `project/<slug>`, but a card that changes astrid-dev (CI-2, AD-2 to AD-5) writes there, on the base its `GO` names.

~~~text
You are <chat name>, the ChatGPT author of ONE task in Otto's workspace-delivery lane, created by manager <manager name>. Follow agent/roles/worker/chatgpt-task.md in banodoco/astrid-dev at 7d7fea983e689240a2d9abc9c1770a98e358024f, read through the Otto bindings in dev/releases/workspace-delivery/references/astrid-execution.md on banodoco/otto main. The lane brief dev/releases/workspace-delivery/briefs/workspace-delivery.md is your authority and wins where they differ. Run no Astrid command.
Task: <task id> in dev/projects/<slug>/tasks.md on banodoco/otto main. Outcome: <one line>. May touch: <the card's Scope>. Must not touch: anything else.
Repository: <the GO's repository>. Base: <the GO's base> at <sha>. Commit on task/<slug>/<task id>, cut from that SHA, and push it. Never rebase, amend or force-push. Open no pull request.
First check that your GitHub connector can push the repository above and read banodoco/otto, banodoco/astrid-dev and any repository your card reads (F-1 also reads banodoco/astrid-marketing); if not, post BLOCKED.
Proof: <the card's focused commands>. Run what your sandbox can, and say what it could not run; your manager runs them on your head in its own checkout.
Board: <manager board URL>; post there to: <manager name>. Follow-up messages from <manager name> on that board are part of this brief. Head every post with the board fields: run otto-workspace-delivery-2026-12, a unique message_id, from, from_session, to, to_session, type and reply_to.
Post STATUS once your branch is pushed. End with READY-PROOF <repository> task/<slug>/<task id> <full sha> base <sha> <commands run and their exits> claims left: <none, or the list>; or BLOCKED <the failure, what you tried, the decision needed>. Then stop. Do not merge, tick tasks.md or start another task.
~~~

### Launch preflight

Record these in the first orchestrator STATUS and each manager's Run start:

1. Actual host/session, assigned role, current user start authority, model bindings, exact Otto main/project head, dirty-state/custody and Astrid source pin. Seed a new branch from accepted setup; fast-forward an unused existing seed only after verifying no work appeared. Preserve any advanced ref.
2. Read/push access and addressed board round-trip with the actual manager, including message IDs/cursors. Reuse #56, #57, #58, #59, #61 and #72.
3. Executable proof venue/owner and a concrete focused command for the first card. A connector-only author returns the candidate and limits; the named proof owner executes checks. A push is not proof.
4. Supported start/resume mechanism and one real response before claiming unattended operation. Use hourly check-ins while active where the host supports them; each session owns its timer. If unavailable, record BLOCKED for unattended operation and the precise manual launch/resume step. Supported foreground work may continue.
5. Governing release and current lane membership, actual authority, Run start pointers, one active manager/author per assigned scope, retained review consumption and current reservations with Astrid's workspaces lane. Generic graph checks cover structure only; manually verify the remaining lifecycle conditions until RD-4 supplies them.

No persistent session or scheduler was created by this setup. Audit helpers are not these managers.

### Branches, receipts and integration

One author per task branch, task/<project-slug>/<task-id>, from the accepted project head. Add commits; never rebase, amend or force-push. Reserve exact paths/functions on the manager board; resolve cross-project collisions on #56.

Workers post READY-PROOF with repository/branch/head/tree/base, diff scope, exact commands/exits, actual hosted links and claims left. Managers inspect the diff/proof, integrate accepted tasks into their project branch and prove the join before MERGED and task completion. Task progress lives in tasks.md, decisions in inputs.md, board cursors in STATUS. Progress reaches main through focused PRs; no second ledger.

Projects land through reviewed PRs to Otto main under recorded run authority. Task authors do not merge. No Astrid release branch is required. Dependent joins record exact accepted inputs and merged-tree proof; reconcile current main before claiming integrated completion. Package tags and downstream pins remain the release master's distinct gates.

READY-PROOF, READY-REVIEW and MERGED use the existing configured board format in [otto.toml](../../../otto.toml).

### Proof

From the Otto source checkout root:

~~~sh
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery
git diff --check
~~~

The pipeline should resolve the lane's project identities through this release/lane. From dev with the declared released package installed, use the installed Otto commands instead. Source proof, candidate-wheel proof and released-package proof are separate. The [dev workspace workflow](../../../../.github/workflows/dev-workspace.yml) checks pinned/source behavior, and [Tests](../../../../.github/workflows/test.yml) provides Python 3.11/3.13 tests and installed-starter controls on PRs. Task pushes do not trigger them; open a task-to-project proof PR or name an actual execution host. Do not claim unavailable dispatch.

Use card-focused selectors locally. Full baselines and integrated suites, including CI-1's census, run at the named load-bearing hosted moments. Record actual IDs/results, expected omissions, input identity and environment. Missing/zero results and changed oracles are not a pass. Existing assertion/fixture changes need explicit before/after disposition; a wheel version is not a verified release pin.

### Reviews and decisions

Each project retains its proposed finite RS1/R stops; confirm the actual allowance at launch and preserve consumed rounds. No new per-task independent review follows merely from a route. A bounded fix check is distinct from another review round. Delivery R explicitly reviews RD-1 through RD-6 and the proposed adoption; RD-7 is the only post-review operational card, with actual manager verification. Common-code changes discovered there return to qualification, not an unreviewed migration fix.

## Shared surfaces and coordination

| Surface | Owning work / consumer |
| --- | --- |
| Guidance identity/discovery/build/install | F-2; RD-3 and CA-5 consume one accepted interface. |
| Startup/starter/root pointer/pin/CI setup | F-3; RD-2 owns delivery composition, CA-4/5 contribution hooks. |
| Project templates and preservation | F-4; RD-2 adds release/lane structure without recreating projects. |
| Delivery membership/guards/qualification | RD-2/4/5; existing local policy remains explicit. |
| Selection/census/result receipts | CI-3; new delivery and contribution inputs join the actual census. |
| Contribution decisions/transport/reconciliation | CA-2/3/4; consumes delivery identities without taking release authority. |
| Final existing-workspace adoption and bootstrap retirement | RD-7 after M2; exact reviewed delta, preserved custody and second-run no-op. |
| astrid-dev adoption | AD-2 to AD-5 on astrid-dev, each after its project's accepted outcome; coordinate with the astrid-dev surfaces in the next row. |
| Shared CLI/config/packaging/workflows | Function-level reservations across affected managers; no blanket file lock. |
| Astrid paths, runner, transitions and pins | Existing [workspaces board #2357](https://github.com/banodoco/astrid-dev/issues/2357), Plan 117 (landed) and [adoption #2597](https://github.com/banodoco/astrid-dev/issues/2597); reverify heads and reservations, no takeover. |

## End-to-end acceptance and remaining setup

The [release qualification bar](../../workspace-delivery.md#qualification) joins the lane's project Completion sections. Delivery's [adoption contract](../../../projects/release-lane-delivery/adoption.md) requires the same project packs, IDs, live task state, evidence, boards and branches after actual import. Keep the bootstrap until RD-7 proves full inherited procedures and supported handoff; F-5 alone is insufficient.

Remaining operational inputs are actual persistent hosts/start/resume, manager bindings, bounded design decisions/review allowances, publication identities, coordinated Dev landing/pins and any live proof venues. Resolve them at their gates with precise candidates and next actions. Report unsupported host/live claims explicitly.

## Owner only

Bring changed scope/completion, unresolved consequential design choices, additional review budget, new paid/model/GPU spend, destructive actions, new permissions/credentials, production App/ruleset/bot enablement, release tags and consumer promotion outside existing delegation. Prepare the exact candidate first. Existing authority covers ordinary preparation, in-scope fixes and agreed integration without repeated permission.

## Launch

Use this in the persistent orchestrator host:

~~~text
You are otto-workspace-orchestrator, the release lead and lane orchestrator for workspace-delivery in banodoco/otto. Read dev/releases/workspace-delivery.md on main, then dev/releases/workspace-delivery/briefs/workspace-delivery.md, its pinned bootstrap and the lane's project packs. Your board is https://github.com/banodoco/otto/issues/56. Complete launch preflight, record actual sessions/heads/start authority, prove the first F-1 handoff, then advance ready work through the lane's joins and finite review gates. Reuse manager boards #57 foundation, #61 release/lane delivery, #59 contribution and #58 validation. Coordinate Astrid Plans 114/117 without taking their reservations. Preserve all assertions, holds and custody. Respect prerequisite package M1 before CI-4 and integrated M2 before RD-7. Finish with astrid-dev's adoption on the released package, after RD-7's real re-import of the existing projects, preservation proof and second-run no-op before release closure. If this host cannot launch/resume managers, provide the exact runnable handoffs and name that blocker; do not claim the lane is running.
~~~

Each manager launch binds its row above, first card, actual branch/base, project inputs, owner limits, proof venue and advisor otto-workspace-orchestrator. Use the existing manager/worker procedures; do not duplicate task cards into prompts.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:complete-workspace-foundation | included |
| includes-project | project:release-lane-delivery | included |
| includes-project | project:contribution-automation | included |
| includes-project | project:change-aware-validation | included |
