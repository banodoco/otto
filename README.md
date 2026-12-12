# Otto

A minimal structure for building agentic organisations. Otto owns the shared records, primitives, checks, views and skill tooling; a workspace owns its direction and work. Read the [vision](dev/vision.md) for the driving principles and how progress is measured.

## Build on Otto

**Otto owns mechanisms; templates own reusable workflow opinions; workspaces own meaning, policy and proof standards.** Promote a capability only when it is stable, independently useful and separable from one workspace. [Build on Otto →](guidance/workstreams/building-on-otto.md)

## Four pillars

<!-- generated:pillars:start -->
1. **A minimal structure for agentic organisations** — A small, fixed set of records and relations that any organisation can build on. [Read more →](dev/vision.md#1-a-minimal-structure-for-agentic-organisations)
2. **General primitives that guide agents** — Roles, workstreams and the operating contract shape how agents behave, whatever the organisation. [Read more →](dev/vision.md#2-general-primitives-that-guide-agents)
3. **Enforced by CI** — Guidance says what should happen; checks and guards make it true. [Read more →](dev/vision.md#3-enforced-by-ci)
4. **Optimisation at every level** — Workflows that keep improving the organisation itself: its guidance, primitives, checks, routing and speed. [Read more →](dev/vision.md#4-optimisation-at-every-level)
<!-- generated:pillars:end -->

## Example: astrid-dev

[astrid-dev](https://github.com/banodoco/astrid-dev) is the primary real workspace built on Otto: the development workspace for Astrid, an open-source creative tool. It runs releases, lanes, plans and agent sessions on Otto's records, roles, workstreams and checks, and it is where most of Otto's primitives were first proved. Otto's own [development workspace](dev/README.md) is a second, smaller example.

## Install

Python 3.11 or later is required. Install a published Otto release by its Git tag (for example, once v0.5.0 is published):

```sh
python3 -m pip install "banodoco-otto @ git+https://github.com/banodoco/otto@v0.5.0"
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

Run `python3 scripts/dispatch_demo.py` from this checkout for a disposable two-project pass. See [supervised programmatic dispatch](docs/programmatic-dispatch.md) for the opt-in Python interface, disposable tests and consumer migration steps.
