# Lane brief — Workspace delivery

**Lane:** workspace-delivery

**Run:** otto-workspace-delivery-2026-12

**State:** prepared — records and boards are established; persistent orchestrator/manager hosts have not been launched or rehearsed.

**Owner direction:** POM, 2 December 2026, asked to set up a lane for these three projects, reuse Astrid-dev's execution skills and prepare end-to-end orchestration. This establishes the lane and its launch preparation; pending design decisions remain in each project's inputs. Actual host/session identity and execution start must be recorded before dispatch.

**Orchestrator:** planned identity `otto-workspace-orchestrator`, route S for cross-project integration and proof judgment; actual session pending.

**Board:** [#56](https://github.com/banodoco/otto/issues/56).

This is the lane's one operating brief. Procedures remain in the [pinned execution guidance](workspace-delivery-bootstrap.md); project packs own scope, decisions and progress. A prepared launch record is not a running session.

## Outcome

Otto supplies inherited workspace guidance and templates, reusable contribution automation, and trustworthy change-aware validation. A new or upgraded workspace can use the released package without an Astrid-dev checkout or local framework copy. Otto dev is the first acceptance consumer; Astrid-dev and Marketing adopt exact accepted releases through their own coordinated changes.

## Projects and roles

All three projects are canonical on Otto main. Navigation [PR #53](https://github.com/banodoco/otto/pull/53) is already merged as `e19b0857c89daa8685c691d54934dd97de8991c4`; consume its indexes and tests. Contribution planning [PR #55](https://github.com/banodoco/otto/pull/55) is merged as `3e3c628701a65457b578cfa9c8608b3c349f1200`.

| Project and queue | Planned manager / board | Project branch | First ready work |
| --- | --- | --- | --- |
| [Foundation](../projects/complete-workspace-foundation/plan.md) · [tasks](../projects/complete-workspace-foundation/tasks.md) | `otto-foundation-manager` · [#57](https://github.com/banodoco/otto/issues/57) | `project/complete-workspace-foundation` | F-1: identity and interface inventory |
| [Change-aware validation](../projects/change-aware-validation/plan.md) · [tasks](../projects/change-aware-validation/tasks.md) | `otto-validation-manager` · [#58](https://github.com/banodoco/otto/issues/58) | `project/change-aware-validation` | CI-1: measured dependency and test census |
| [Contribution automation](../projects/contribution-automation/plan.md) · [tasks](../projects/contribution-automation/tasks.md) | `otto-contribution-manager` · [#59](https://github.com/banodoco/otto/issues/59) | `project/contribution-automation` | CA-1: extraction and trust contract |

Each continuing manager answers for its project; the orchestrator owns lane sequencing, shared reservations and integration coordination. Workers return bounded candidates to their manager. Each declared review uses an independent reviewer who did not author its candidate. Choose actual model/effort bindings from the available host at launch and record them; route labels are not model identities. Preserve card routes and use inexpensive helpers for mechanical inventory and checks.

## Order and joins

The inventories can run together. Foundation is the shared integration dependency; validation stays in shadow mode until its own parity gate. Contribution automation can use the existing full required checks throughout.

| Work | Starts when / required join |
| --- | --- |
| F-1, CI-1, CA-1 | Launch preflight passes; the first real handoff succeeds before increasing concurrency. Each manager pins its sources. |
| F-2, F-3, F-4 | Foundation F-1 and RS1 accepted. Parallel only with disjoint reserved functions. |
| CI-2 and CI-3 | CI-1 complete and its scope/budget decisions recorded. CI-2's Astrid workflow change also needs the existing workspaces lane's reservation and target. CI-3 is non-authoritative. |
| CA-2, then CA-3 | Contribution CA-1 and RS1 accepted; preserve existing full checks. No dependency on CI-5 enforcement. |
| CA-4 setup integration | Accepted F-3 setup/pin/root-versus-nested interface and CA-2. Policy/transport work on separate files can proceed earlier; do not build a competing setup path. |
| CA-5 inherited guidance | Draft after contribution RS1; final build/index/install proof waits for accepted F-2 and startup hooks from F-3. |
| F-5 and CA-6 | F-5 joins F-2/F-3/F-4. CA-6 uses that accepted foundation plus CA-3/4/5, not a local mock in its place. |
| CI-4 consumer adoption | Accepted selector review, exact Otto release/pin route and accepted Plan 114/117 successors on the actual Dev tree. |
| CI-5 enforcement, CI-6 timing | Refresh dependencies and exact test IDs against the actual candidate, including landed foundation/automation changes. Full and selected controls must agree; later additions trigger a new affected census. |
| Project completion | Declared R review, all blocking dispositions and actual integration proof; release/adoption handoff remains explicit. |

These are external readiness gates, not foreign IDs in a project's local `Depends on` column. Each manager checks both its task table and this table before dispatch.

## How it runs

Use the established pattern: one persistent orchestrator, one continuing manager per project, bounded worker sessions and independent reviewers. The [bootstrap](workspace-delivery-bootstrap.md) supplies the Astrid procedures and Otto substitutions. Reading those sources works now; installing skills is optional and is not a prerequisite.

Start one F-1 inventory/handoff slice alone to prove read, branch push, addressed board receipt, focused proof and manager response. Then allow up to three in-flight author tasks across the lane, at most one per project initially. Increase only after disjoint scope and proof capacity are recorded. Reviewers may read in parallel; nobody gets a second writer on the same function.

### Launch preflight

The orchestrator records the following in its first STATUS and each manager's `Run start`:

1. Actual host/session, authorized role, model bindings, exact Otto main and project branch SHA, dirty-state/custody and pinned Astrid guidance revision. Seed unused project branches from the accepted lane-setup merge; inspect an existing branch instead of overwriting it.
2. Read/push access to the assigned repository and successful board round-trip with the actual manager, including message IDs and cursors. Reuse these four boards.
3. Executable proof venue and named proof owner. A connector-only author returns code and exact limits; its manager runs the proof. A successful push is not a test result.
4. Supported start/resume mechanism and one real wake/response receipt before claiming unattended operation. Use hourly check-ins while the lane is active when the host supports them; each session owns its timer. If unavailable, post BLOCKED for unattended operation and provide the precise manual launch/resume step. Foreground inventory may continue.
5. Current reservations with the existing Astrid workspaces lane and a concrete focused command for the first card. Resolve pending design decisions at the relevant review stop before dependent implementation.

No persistent session or scheduler was created by the setup change. Local audit helpers are not these manager sessions.

### Branches, receipts and integration

Task branches are `task/<project-slug>/<task-id>` from the current accepted project head, with one author. Add commits; never rebase, amend or force-push. Reserve exact paths/functions on the manager board before editing. The orchestrator resolves cross-project collisions on #56.

Workers post `READY-PROOF` with repo/branch/head/tree, base, diff scope, exact commands and exits, hosted run links when required, and `claims left:`. Managers inspect the actual diff and proof, merge accepted tasks into their project branch and prove the join before recording `MERGED` and ticking a task. Keep task progress in `tasks.md`, decisions in `inputs.md`, and board cursors in STATUS. Progress updates go through a focused PR to main; do not create a second progress ledger.

Project integration uses a reviewed PR to Otto `main`; task authors do not merge. The orchestrator coordinates accepted project PRs and existing lane owners, and performs ordinary landing only within recorded execution authority. No Astrid release branch is invented for Otto. A project's first STATUS fixes its initial base; dependent joins record both parents and exact accepted proof. Reconcile current main before claiming integrated completion.

`READY-PROOF`, `READY-REVIEW` and `MERGED` are declared in [otto.toml](../otto.toml); use Otto's existing board parser and configured extension types. Do not add a second message format.

### Proof

From an Otto source checkout root, these existing commands check the development records:

```sh
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
git diff --check
```

From `dev/` with the declared released package installed, use `otto skills build`, `otto views generate`, then `otto check`. Source proof and released-package proof are separate. The existing [dev workspace workflow](../../.github/workflows/dev-workspace.yml) checks both, and [Tests](../../.github/workflows/test.yml) provides Python 3.11/3.13 tests and installed-starter controls on PRs. Task branch pushes do not trigger those workflows; the manager opens a task-to-project proof PR when hosted evidence is needed, or names an available execution host. Do not claim a dispatch operation that the host lacks.

Use each card's focused selectors locally. Full baselines and integrated suites, including CI-1's full census command, run at the declared load-bearing moments on hosted CI. Record actual test IDs and results, expected omissions, source/package identity and environment; zero tests, missing results or changed oracles are not a pass. Existing assertion/fixture changes need the card's explicit before/after ruling. Candidate wheels do not certify release pins.

### Reviews and decisions

Keep the existing RS1 and R stops: one focused design round and one final round per project is the proposed budget, initially zero consumed. Confirm the budget in the actual Run start; do not silently mark the current proposals owner-approved. No extra per-task review is created by a route label. At a stop, resolve its recorded D-items and accepted scope; blocked findings after its budget go to the orchestrator for an in-scope ruling or the owner for a reserved decision. Never reset a budget on replacement.

## Shared surfaces and coordination

| Surface | Owning work / required coordination |
| --- | --- |
| Guidance identity, discovery, skill builder/installer | Foundation F-2; CA-5 consumes the accepted interface. |
| Startup, starter, root pointer, pin/CI setup | Foundation F-3; CA-4/5 own contribution-specific hooks only. |
| Project templates and upgrade semantics | Foundation F-4; preserve authored and historical project bytes. |
| Selection, group census, result receipts | Validation CI-3; contribution consumes required results, never changes selection authority. |
| Contribution eligibility, API reconciliation and queue | CA-2/3/4; retain independent required checks and workspace policy. |
| `otto/cli.py`, `otto/config.py`, packaging and root workflows | Exact function-level reservations agreed by affected managers before writing; no project has a blanket file lock. |
| Astrid paths, agent runner, transitions and pins | Existing [workspaces orchestrator, #2357](https://github.com/banodoco/astrid-dev/issues/2357), Plans 114/117 and [adoption #2597](https://github.com/banodoco/astrid-dev/issues/2597). Reverify accepted heads and active reservations; this lane does not supersede them. |

Plan 113's common runner exists; do not recreate it. Navigation PR #53 is accepted, not a blocker. Dev's pin and corrected Plan 117 branch are distinct from Otto dev's v0.3.0 pin; never infer adopted consumer behavior from an Otto tag. Keep generic mechanisms in Otto and local product policy in the consumer.

## End-to-end acceptance and remaining setup

The lane is complete only with the projects' actual Completion evidence, including:

- An installed candidate outside the source checkout runs a fresh root/nested workspace, inherited roles/workstreams/skills, standard/loop templates, safe upgrade and a real bounded handoff without Astrid or workspace Python. F-5 then removes this lane's temporary Astrid bootstrap binding in a named change, with no shim.
- Selected and full verification agree on exact affected failures/IDs; injected omissions and missing receipts refuse. Guidance and contribution changes cannot evade the census. CI-2 concurrency preserves the full inventory before selection is trusted.
- Contribution policy preserves its regression guarantees, works across differently shaped repositories and proves both permitted and refused actions. Actual live/scratch transport and actor/judge evidence remain separate from mocked tests or cold reads.
- Reviewed project heads, merged-tree receipts, a release candidate and precise consumer handoffs are linked. Merge, tag, consumer pin and live enablement are separate facts.

Remaining operational inputs are the persistent hosts and their wake mechanism, actual manager starts/model bindings, design-stop decisions and review budgets, coordinated Dev landing/pin order, and any authorized live proof repositories. These are resolved at their named gates; they do not justify a fourth framework project.

## Owner only

Bring the owner changed scope/completion, unresolved consequential design choices, additional review budget, new paid/model/GPU spend, destructive actions, new permissions or credentials, production App/ruleset/bot enablement, release tags and consumer promotion outside the existing lane's delegation. Prepare the exact candidate and evidence before asking. Ordinary preparation, in-scope fixes and agreed task integration do not need repeated permission.

## Launch

Use this in the persistent orchestrator host; it reuses the established boards:

```text
You are otto-workspace-orchestrator. Set up and run the three-project workspace-delivery lane in banodoco/otto. Read dev/lanes/workspace-delivery.md on main and its pinned Astrid execution bootstrap, then the three project packs. Your board is https://github.com/banodoco/otto/issues/56. Complete the launch preflight, record actual sessions, exact branch heads and Run start authority, then start the first inventory/handoff and advance ready work through the recorded design, proof and review gates. Reuse manager boards #57, #58 and #59. Coordinate Astrid Plans 114/117 with workspaces-orchestrator; preserve all existing assertions, holds and permission boundaries. Keep progress in each project's tasks.md and report exact remaining claims. If this host cannot launch or resume managers, finish the runnable handoffs and name that specific blocker; do not claim the lane is running.
```

The first manager briefs bind the project, board and first card from the table above, link that project's `inputs.md`, name `otto-workspace-orchestrator` as advisor, and carry the actual owner start/limits. They use the existing manager/worker procedures; no third copy of the task cards is needed.
