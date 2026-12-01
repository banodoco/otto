# Otto development

Where Otto's own development is planned: its direction, the gaps in the way, and the projects that close them. The Otto package is the rest of this repository; this folder is not part of it.

## Direction

The [vision](vision.md) records where we are going. Use [gaps](gaps/templates/gap.md) to record what stands in the way and [projects](projects/README.md) to organise bounded work.

## Now

<!-- block:now:start -->
<!-- Generated view: now; sources: otto.toml, project plan.md and inputs.md files. Do not edit. -->
### Active projects

None.

### Open decisions

None.
<!-- block:now:end -->

## Intake

Ideas, bugs and friction arrive as [issues on banodoco/otto](https://github.com/banodoco/otto/issues), triaged by [agent/triage.md](agent/triage.md). Friction from Otto's first real workspaces is issues #37 to #42.

## Front door

Start with [the agent front door](agent/start.md). It describes how to work in this folder. The project templates are under [projects](projects/README.md).

The now block reflects active projects and open decisions using the [project record conventions](projects/README.md). Regenerate it with `otto views generate` after editing sources. The rest of this README is yours to edit.

The installed Otto version at creation is recorded in [otto-version.txt](otto-version.txt). Run `otto check` to verify the workspace and `otto skills build` to regenerate local skills.
