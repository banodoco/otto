# Otto

A minimal structure for building agentic organisations. Otto owns the shared records, primitives, checks, views and skill tooling; a workspace owns its direction and work. Read the [vision](dev/vision.md) for the driving principles and how progress is measured.

## Four pillars

<!-- block:pillars:start -->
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

*From [Four pillars](dev/vision.md#four-pillars); edit it there.*
<!-- block:pillars:end -->

## Example: astrid-dev

[astrid-dev](https://github.com/banodoco/astrid-dev) is the primary real workspace built on Otto: the development workspace for Astrid, an open-source creative tool. It runs releases, lanes, plans and agent sessions on Otto's records, roles, workstreams and checks, and it is where most of Otto's primitives were first proved. Otto's own [development workspace](dev/README.md) is a second, smaller example.

## Install

Python 3.11 or later is required. Install a published Otto release by its Git tag (for example, the v0.3.0 release):

```sh
python3 -m pip install "banodoco-otto @ git+https://github.com/banodoco/otto@v0.3.0"
```

The starter commands below require a release that includes the starter; use that release's tag, or install a candidate wheel to try them before release. Check the installed version with `otto --version`.

## Start a workspace

```sh
otto new my-workspace
cd my-workspace
otto check
otto skills build
```

The destination must not already exist. Supply `--name my-workspace` to override the name derived from the directory. The starter records the installed package version in `otto-version.txt`; keep it with the workspace when upgrading. It is a version record, not a source-commit attestation for an unreleased candidate wheel.

Read the workspace's README and its agent front door. Copy the included project or gap templates when creating work. Otto regenerates the README's now block with `otto views generate`; edit the project records, not the block. The check reports stale views and broken links.

Run `otto --help` for the other commands. See the [contract](docs/contract.md) for workspace configuration and the [guidance](guidance/stand-up.md) for standing up a workspace.

Licence: MIT.

## Development

Otto's own plans live in [Otto development](dev/README.md). The [workspace delivery release](dev/releases/workspace-delivery.md) coordinates the foundation, release and lane delivery, contribution automation, change-aware validation and astrid-dev adoption projects. Agents start at [AGENTS.md](AGENTS.md).
