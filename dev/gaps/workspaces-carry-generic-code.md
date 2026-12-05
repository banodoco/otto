# Workspaces still carry generic code

**Status:** open

**Goal:** [Workspaces keep only what is their own](../vision.md#workspaces-keep-only-what-is-their-own), under Pillar 1.

**Assessed:** 5 December 2026, from the astrid-dev adoption inventory and the Otto-only organisation design.

## Desired state

astrid-dev, Astrid Marketing and this workspace declare their record shapes, commands and rules in `otto.toml` and pinned templates. The only local code left is each organisation's product binding and its named judgement rules, each with a reason. astrid-dev runs on a released Otto package.

## Present reality

- astrid-dev pins Otto v0.2.0, behind v0.3.0, and carries about 26,000 lines of Python in 100 scripts, 53 agent documents, five GitHub workflows and its own project, release and gap templates ([astrid-dev adoption](../projects/astrid-dev-adoption/plan.md)).
- Much of that code is generic: record shapes, lifecycle commands, release checks, contribution bots and board delivery ([design, section 3](../proposals/otto-only-organisation/design.md)).
- Record shapes and guarded commands that Otto could declare are still coded in both astrid-dev and Astrid Marketing; that is the starting point of [declared workspace shapes](../projects/declared-workspace-shapes/plan.md) and [declared transitions](../projects/declared-transitions/plan.md).

This does not show which of astrid-dev's code is product binding; the [design's section 5](../proposals/otto-only-organisation/design.md#5-what-stays-astrids-the-product-binding) lists the current view.

## The gap

Generic behaviour lives in a workspace, so every other workspace either copies it or goes without, and an improvement to it reaches nobody else.

## Closure evidence

- astrid-dev's remaining local code is only its product binding and named judgement rules, each listed with its reason, and it runs on a released Otto pin.
- Astrid Marketing has no local Python for common shape.
- Deleting a generic script from astrid-dev changes no behaviour, because the released package covers it.

## Projects

- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md) and [declared transitions](../projects/declared-transitions/plan.md): shapes and commands become declarations.
- [Astrid-dev adoption](../projects/astrid-dev-adoption/plan.md), running in the workspace-delivery release: the first removal of astrid-dev's copies, within its accepted scope.
- [Contribution automation](../projects/contribution-automation/plan.md), running: contribution bots without copying astrid-dev's.
- [Software development template](../projects/software-development-template/plan.md): the astrid-dev cutover (SW-9) that leaves only the product binding.
