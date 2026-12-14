# Vision

Otto is a minimal structure for building agentic organisations. General primitives guide how people and agents work together. CI checks the rules they rely on. A team can choose a working process, adapt it or own its own. Shared improvements reach the teams that select them through a reviewed pin update. One person can run many workspaces as one organisation.

## How the vision becomes work

Follow the [strategy](strategy.md) from these goals to the [release map](releases/README.md) and [project directory](projects/README.md).

- **The vision** is the high-level direction: what we are building and why, in four pillars and a set of driving principles.
- **Goals** connect each pillar to practice. Each goal says what must observably be true when that part of the vision is real.
- **A gap** is the distance between one goal and present reality, recorded with dated evidence in [gaps/](gaps/).
- **Projects** bridge gaps. Each project names the gap it bridges in its `## Relationships` table, and `otto check` refuses a gap that does not exist. A gap closes on its closure evidence, not because a project finished.

## Four pillars

### 1. A minimal structure for agentic organisations

**A small, fixed set of records and relations that any organisation can build on.**

Vision, gaps, projects, releases, lanes and tasks are kept as files, with the relations between them declared. A workspace adds its own record kinds and relations on top. It never forks or copies Otto's. The structure stays small on purpose: a kind or relation earns its place only when real work needs it.

**Goals:**

#### Workspaces keep only what is their own

Workspaces declare their own structure and rules. Otto dev, astrid-dev and Astrid Marketing should be able to share proven procedures without maintaining parallel copies. A workspace can own an intentional replacement or an independent operating model. Each effective rule has one identifiable source.

#### One person runs many workspaces as one organisation

Each workspace does its work its own way, but all of them share one small skeleton: what their items are, which state category each is in, who holds it, which dates are set and what happened when. A management workspace reads that skeleton from every workspace, so one owner sees, for any day and across about ten public workspaces, what was done, what is due, what is active or blocked and what waits on them.

### 2. General primitives that guide agents

**Roles, workstreams and the operating contract shape how agents behave, whatever the organisation.**

A role says who you are and what you may decide. A workstream says what to do when something triggers it. The operating contract says which source wins. Boards, hand-offs, check-ins, skills and declared transitions are how agents coordinate. The primitives are generic: any host or model can fill any role, and the task's difficulty chooses the model.

**Goals:**

#### A new organisation starts in one step

A workspace made with `otto new` is useful within its first hour: a stand-up interview, a first project and a fresh agent who can pick it up from the files alone. Choosing a template, such as software development, marketing or workspace management, gives it every structure a real workspace has proved generic, inherited by pin and never copied.

#### Records show the work as it really is

Every meaningful operational action (launch, delegation, blocking, handover, completion) leaves the authoritative records consistent with the actual work. A person or a fresh agent can tell what is active, who holds it and what is waiting or blocked, without reconstructing it from conversations.

#### Any host or model can fill any role

Agents are reached, woken, handed off and kept healthy through a host adapter that says what it can do. An addressed message arrives once, and a role does not depend on where its session runs.

### 3. Enforced by CI

**Guidance says what should happen; checks and guards make it true.**

Structure checks, generated views, guarded transitions, change-aware validation and contribution automation run where the work runs, in GitHub's CI. An agent that drifts from the guidance meets a failing check rather than a reminder. A rule that matters gets a check, and a check fails when it is unsure.

**Goals:**

#### The rules a workspace relies on ship in the package

Every guard and check a workspace depends on is in the released Otto it pins, and refuses there, not only in Otto's own development workspace.

#### Proof costs only what the change needs

A pull request runs the smallest set of checks and tests that can prove its change, with an explainable selection and a safe full-suite fallback, so the merge gate stays short as a workspace grows.

### 4. Optimisation at every level

**Workflows that keep improving the organisation itself: its guidance, primitives, checks, routing and speed.**

Every run leaves evidence, and that evidence drives improvement. Friction becomes issues and gaps. Audits and agent tests prove guidance the way code is proved. Validation gets faster as it learns what each change can affect. Model routing follows measured difficulty. Each improvement lands at its home, in the right layer, and reaches every workspace by a pin bump. The aim is that these loops run as workflows, not as one-off efforts.

**Goals:**

#### Improvement loops run as workflows

An improvement loop runs as a workflow, not by hand: friction becomes a gap, a fix lands at its home and a re-run proves it. Model routing follows recorded difficulty and usage.

#### Every improvement reaches every workspace by one pin bump

A workspace can take a shared improvement through a reviewed pin change. A preview identifies the affected procedures and any local replacements, preserves authored work and leaves an independently owned template alone.

## Driving principles

- **Minimal by default.** Add a primitive only for a recorded failure, and prefer removing to adding. A hook, kind or template enters Otto only once a second workspace needs it; until then it stays local.
- **Declared, not coded.** A workspace declares its structure and rules, and writes no Python for anything Otto covers.
- **Files are the state.** Everything that matters is committed to git; nothing lives only in a session, a chat or a service.
- **GitHub is the operating surface.** Repositories hold the files, issues are the boards, pull requests are the unit of change, and Actions is where enforcement runs. Otto runs no servers of its own.
- **Nothing to install but Otto.** Python standard library only; a workspace adopts Otto by pinning a release.
- **Generic by construction.** Otto holds nothing about any one organisation (below).
- **Otto grants no authority.** Checks enforce structure; approval to publish, spend, contact or merge stays with people. An effect that acts for a person, such as auto-merge, is off until a workspace's owner switches it on and scopes it.

## What Otto is, and what it is not

Otto is **how any workspace works**: the structure, guidance and machinery every workspace shares. A workspace is **what one organisation does** with them: its vision, product, records, people, accounts and local policy. Otto holds nothing about any one organisation, and a workspace keeps no copy of anything Otto holds. Where one change touches both, the mechanism goes in Otto and the policy stays local. The [layer rule](../guidance/workstreams/building-on-otto.md) is the test for each change.

Otto ships an empty base: the workspace's identity and pin, an entry point, stand-up guidance, the vision structure (vision, pillars, goals and gaps), and the loaders, checks and views every workspace shares. An organisation's way of working (its roles, workstreams and release process) comes from a template it chooses, inherited by pin and never copied.

## Gaps

One gap per goal today. Each gap page records the present reality, the closure evidence and the projects bridging it.

| Pillar | Goal | Gap |
| --- | --- | --- |
| 1 | [Workspaces keep only what is their own](#workspaces-keep-only-what-is-their-own) | [Workspaces still carry generic code](gaps/workspaces-carry-generic-code.md) |
| 1 | [One person runs many workspaces as one organisation](#one-person-runs-many-workspaces-as-one-organisation) | [No view across workspaces](gaps/no-view-across-workspaces.md) |
| 2 | [A new organisation starts in one step](#a-new-organisation-starts-in-one-step) | [A new organisation cannot start from Otto alone](gaps/new-organisation-needs-a-copy.md) |
| 2 | [Records show the work as it really is](#records-show-the-work-as-it-really-is) | [Operational state reflects reality](gaps/operational-state-reflects-reality.md) |
| 2 | [Any host or model can fill any role](#any-host-or-model-can-fill-any-role) | [Agents are reached by hand](gaps/agents-reached-by-hand.md) |
| 3 | [The rules a workspace relies on ship in the package](#the-rules-a-workspace-relies-on-ship-in-the-package) | [Guards live only in Otto's own workspace](gaps/guards-not-in-the-package.md) |
| 3 | [Proof costs only what the change needs](#proof-costs-only-what-the-change-needs) | [Every change pays for the full suite](gaps/full-suite-on-every-change.md) |
| 4 | [Improvement loops run as workflows](#improvement-loops-run-as-workflows) | [Improvement runs by hand](gaps/improvement-runs-by-hand.md) |
| 4 | [Every improvement reaches every workspace by one pin bump](#every-improvement-reaches-every-workspace-by-one-pin-bump) | [A pin bump does not reach copied material](gaps/pin-bump-misses-copies.md) |

Friction from the first workspaces is in issues #37 to #42 on banodoco/otto; triage turns a concrete one into a gap under the goal it blocks, or into evidence on an existing gap.
