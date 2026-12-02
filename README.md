# Otto

An importable framework for Markdown-first organisations. Otto owns the shared records, templates, checks, views and skill tooling; a workspace owns its direction and work.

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

Otto's own plans live in [Otto development](dev/README.md). The [workspace delivery lane](dev/lanes/workspace-delivery.md) coordinates the foundation, change-aware validation and contribution automation projects. Agents start at [AGENTS.md](AGENTS.md).
