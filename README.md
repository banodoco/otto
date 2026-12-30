# Otto

A minimal structure for building agentic organisations. Otto owns the shared records, primitives, checks, views and skill tooling; a workspace owns its direction and work. Read the [vision](dev/vision.md) for the driving principles and how progress is measured.

## Build on Otto

**Otto owns mechanisms; templates own reusable workflow opinions; workspaces own meaning, policy and proof standards.** Promote a capability only when it is stable, independently useful and separable from one workspace. [Build on Otto →](guidance/workstreams/building-on-otto.md)

[Add a CLI executor](packs/cli-starter/README.md) to try the Claude Code or Codex examples, copy a two-file starter and check the new command offline without a provider account. See [local host setup](docs/local-cli-executors.md) for installation and approval.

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

Python 3.11 or later is required. Install a published Otto release by its Git tag (for example, once v0.7.0 is published):

```sh
python3 -m pip install "banodoco-otto @ git+https://github.com/banodoco/otto@v0.7.0"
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

The [software template](templates/delivery/strategy.md) adds a strategy, release map and project directory. For an existing delivery workspace, see [generated delivery links](#generated-delivery-links).

Run `otto --help` for the other commands. See the [contract](docs/contract.md) for workspace configuration and the [guidance](guidance/stand-up.md) for standing up a workspace.

Licence: MIT.

## Read the pulse

`otto pulse` is the one read-only heartbeat: it reports **Output**, **Flow**,
**Cause** and **Effort** for a scope over one or more windows, for one viewer, and
prints one verdict per scope. It writes nothing — no claim, resume, wake, close or
publication follows from it.

```sh
otto pulse                              # the workspace, the viewer's 1h, 3h and 24h windows
otto pulse --for chairman               # the same read from the Chairman's seat
otto pulse release:organisations --for release-19-lead
otto pulse lane:templates               # one lane
otto pulse project:actor-agenda         # one project
otto pulse task:actor-agenda/AG-1       # one card
otto pulse --window 7d --json           # the same read, machine-readable (otto.pulse/2)
otto pulse --full                       # every folded row, drilled all the way down
python3 -m otto pulse                   # the same command straight from a checkout
```

One command serves every reader — the owner, the Chairman, an initiative, release
or lane lead and a project manager — and all five zooms — initiative, release,
orchestrator/lane, project/manager and card. `--window` takes one duration or a
comma-separated list and defaults to `1h,3h,24h`; `--for <role>` names the viewer,
so a row whose open ask is theirs reads `NEEDS YOU` and the rest read `WAITING ON`
their owner. Each scope reduces its own evidence rather than summing its children.
A verdict is one of `MOVING`, `JAMMED`, `GATED`, `DRY`, `QUIET`, `DARK`,
`SPINNING` or `UNKNOWN`, decided first-match-wins; `UNKNOWN` means a source could
not be read, and the report names it instead of guessing.

**Execution state lives on a Git ref, not in a pull request.** `otto task-events
emit|sync|show` appends claims, ticks, holds, evidence and review verdicts to
`refs/otto/tasks/<plan>` under compare-and-swap, so routine progress opens no
review and cancels no `main` CI. `otto pulse` folds exactly those events.

Pulse shows what stalled; [the self-improving loop](docs/self-improving-loop.md)
shows how Otto checks that each system fix for it actually worked.

Read [Read the pulse](docs/pulse.md) for the four axes, the five zooms, the
verdict order, coverage and attribution, the `.otto/branch-policy.toml`
declaration and the `otto task-events` verbs. Roles fold the read into their
cadence in [Check in](guidance/workstreams/check-in.md).

## Plan a day or a week

Use [`otto plan tomorrow`](docs/plan.md) for a private checklist across
workspaces. Set `OTTO_ACTOR=person:owner` to your own identity and add
`--me`. Agents can add `--json` to the same query. Try the
[two-workspace example](examples/plan/README.md) with a fixed clock.

For an existing workspace, [map dated tasks, requests and blocks](guidance/workstreams/dated-work.md)
next to the source records. Read [Plan the week and unblock work](docs/dated-work.md)
for personal and lead views, dependencies, edit previews and scoped parent reports.
Try `python3 -B -m otto.cli --root examples/dated-work today --week 2027-01-11 --zone UTC`
from this checkout. The fictional example stays outside dispatch.

## Generated delivery links

Start with `otto new my-team --template software`. A release's `has-lane` rows and a lane's `includes-project` rows are the source of membership. Write the reasons, handoff conditions and owner decisions in the surrounding prose. Run `otto views generate` and `otto check` in the workspace after changing records. Generation uses the record paths, so a continuing lane can link to several releases without moving.

Existing workspaces with the delivery declarations can opt in by adding the following pair to `strategy.md`. The two lines must stand alone outside code fences.

```markdown
<!-- block:delivery-map:start -->
<!-- block:delivery-map:end -->
```

Use the same pair in `releases/README.md` for a second map. Use `delivery-projects` in place of `delivery-map` in `projects/README.md` for the directory, and `delivery-links` in each release, brief or project plan that should show navigation. Unmarked records still appear in the indexes. Only marked regions are refreshed. A link records membership and confers no authority to run.

## Development

See [Otto development](dev/README.md) for active work, the [strategy](dev/strategy.md) for how a development template becomes reusable, and the [release map](dev/releases/README.md) for priorities, lanes and adoption. Agents start at [AGENTS.md](AGENTS.md).

See [Project checks on pull requests](docs/project-ci.md) for the CI policy, local commands and adoption guide.
