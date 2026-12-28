# Workspaces still carry generic code

**Status:** open

**Goal:** [Workspaces keep only what is their own](../vision.md#workspaces-keep-only-what-is-their-own), under Pillar 1.

**Assessed:** 5 December 2026 from the adoption inventory. Environment evidence refreshed 15 December 2026.

## Desired state

astrid-dev, Astrid Marketing and this workspace declare their record shapes, commands and rules in `otto.toml` and pinned templates. The only local code left is each organisation's product binding and its named judgement rules, each with a reason. astrid-dev runs on a released Otto package.

## Present reality

- The original inventory found astrid-dev on Otto v0.2.0 with about 26,000 lines of Python in 100 scripts, 53 agent documents, five GitHub workflows and its own project, release and gap templates ([astrid-dev adoption](../projects/astrid-dev-adoption/plan.md)).
- Much of that code is generic: record shapes, lifecycle commands, release checks, contribution bots and board delivery ([design, section 3](../proposals/otto-only-organisation/design.md)).
- Record shapes and guarded commands that Otto could declare are still coded in both astrid-dev and Astrid Marketing; that is the starting point of [declared workspace shapes](../projects/declared-workspace-shapes/plan.md) and [declared transitions](../projects/declared-transitions/plan.md).

This does not show which of astrid-dev's code is product binding; the [design's section 5](../proposals/otto-only-organisation/design.md#5-what-stays-astrids-the-product-binding) lists the current view.

The [15 December comparison](../projects/workspace-environments/inputs.md#source-identities) found different Otto pins and two inherited skill names shared by Astrid and Otto dev. Astrid delegates Python skill installation to Otto but still has its own shell loop to compose the two workspaces.

## The gap

Generic behaviour lives in a workspace, so every other workspace either copies it or goes without, and an improvement to it reaches nobody else.

## Closure evidence

- astrid-dev's remaining local code is only its product binding and named judgement rules, each listed with its reason, and it runs on a released Otto pin.
- Astrid Marketing has no local Python for common shape.
- Deleting a generic script from astrid-dev changes no behaviour, because the released package covers it.

## Projects

- [Declared workspace shapes](../projects/declared-workspace-shapes/plan.md) and [declared transitions](../projects/declared-transitions/plan.md): shapes and commands become declarations.
- [Astrid-dev adoption](../projects/astrid-dev-adoption/plan.md) moves the agreed copies in Astrid's own releases from Release 18.
- [Workspace environments](../projects/workspace-environments/plan.md) compares machine preparation across consumers before extracting any additional shared behaviour.
- [Contribution automation](../projects/contribution-automation/plan.md), running: contribution bots without copying astrid-dev's.
- [Software development template](../projects/software-development-template/plan.md): the astrid-dev cutover (SW-9) that leaves only the product binding.
- [Composable record operations](../projects/composable-record-operations/plan.md) lets a new author use one checked edit contract across different workflows.
- [Linked records and conversations](../projects/linked-records/plan.md) tests that contract through real citations and corrections across clients.
