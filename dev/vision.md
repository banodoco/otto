# Vision

Otto is a minimal structure for building agentic organisations: general primitives that guide how people and agents work together, enforced by CI, and continuously optimised at every level. Anyone can start one in a single step, and every improvement to Otto reaches every workspace by a pin bump.

## Four pillars

### 1. A minimal structure for agentic organisations

**A small, fixed set of records and relations that any organisation can build on.**

Vision, gaps, projects, releases, lanes and tasks are kept as files, with the relations between them declared. A workspace adds its own record kinds and relations on top. It never forks or copies Otto's. The structure stays small on purpose: a kind or relation earns its place only when real work needs it.

### 2. General primitives that guide agents

**Roles, workstreams and the operating contract shape how agents behave, whatever the organisation.**

A role says who you are and what you may decide. A workstream says what to do when something triggers it. The operating contract says which source wins. Boards, hand-offs, check-ins, skills and declared transitions are how agents coordinate. The primitives are generic: any host or model can fill any role, and the task's difficulty chooses the model.

### 3. Enforced by CI

**Guidance says what should happen; checks and guards make it true.**

Structure checks, generated views, guarded transitions, change-aware validation and contribution automation run where the work runs, in GitHub's CI. An agent that drifts from the guidance meets a failing check rather than a reminder. A rule that matters gets a check, and a check fails when it is unsure.

### 4. Optimisation at every level

**Workflows that keep improving the organisation itself: its guidance, primitives, checks, routing and speed.**

Every run leaves evidence, and that evidence drives improvement. Friction becomes issues and gaps. Audits and agent tests prove guidance the way code is proved. Validation gets faster as it learns what each change can affect. Model routing follows measured difficulty. Each improvement lands at its home, in the right layer, and reaches every workspace by a pin bump. The aim is that these loops run as workflows, not as one-off efforts.

## Driving principles

- **Minimal by default.** Add a primitive only for a recorded failure, and prefer removing to adding.
- **Declared, not coded.** A workspace declares its structure and rules, and writes no Python for anything Otto covers.
- **Files are the state.** Everything that matters is committed to git; nothing lives only in a session, a chat or a service.
- **GitHub is the operating surface.** Repositories hold the files, issues are the boards, pull requests are the unit of change, and Actions is where enforcement runs. Otto runs no servers of its own.
- **Nothing to install but Otto.** Python standard library only; a workspace adopts Otto by pinning a release.
- **Generic by construction.** Otto holds nothing about any one organisation (below).
- **Otto grants no authority.** Checks enforce structure; approval to publish, spend, contact or merge stays with people.

## What Otto is, and what it is not

Otto is **how any workspace works**: the structure, guidance and machinery every workspace shares. A workspace is **what one organisation does** with them: its vision, product, records, people, accounts and local policy. Otto holds nothing about any one organisation, and a workspace keeps no copy of anything Otto holds. Where one change touches both, the mechanism goes in Otto and the policy stays local. The [layer rule](../guidance/workstreams/improve.md#which-layer-otto-or-the-workspace) is the test for each change.

## How we recognise progress

- A new workspace, made with `otto new`, is useful within its first hour: a stand-up interview, a first project and a fresh agent who can pick it up from the files alone.
- Real workspaces (astrid-dev, Astrid Marketing, this one) need no local Python for the things Otto claims to cover.
- A change to Otto's guidance, checks or engine reaches those workspaces by bumping one pin.
- A new workspace gets every structure a real workspace has proved generic, such as the vision with its pillars, principles and gaps, by default and without copying it.
- An improvement loop runs as a workflow, not by hand: friction becomes a gap, a fix lands at its home and a re-run proves it.
- astrid-dev keeps only what is its own: every generic rule, procedure, template and script it once carried is deleted, and it runs on a released Otto package.

## Gaps

- [Operational state reflects reality](gaps/operational-state-reflects-reality.md) — Pillar 2; meaningful operational actions must leave authoritative records consistent with actual work. [Observed failure #111](https://github.com/banodoco/otto/issues/111).

- [Continuous organisational learning](gaps/continuous-organisational-learning.md) — Pillar 4; evidence from real work should inform direction and improve the way the organisation operates, using existing primitives before adding new ones. [Issue #113](https://github.com/banodoco/otto/issues/113).

Friction from the first workspaces is in issues #37 to #42 on banodoco/otto; triage turns a concrete one into a gap under the pillar it blocks.
