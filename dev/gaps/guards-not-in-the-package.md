# Guards live only in Otto's own workspace

**Status:** open

**Goal:** [The rules a workspace relies on ship in the package](../vision.md#the-rules-a-workspace-relies-on-ship-in-the-package), under Pillar 3.

**Assessed:** 5 December 2026, from the independent sense check of the Otto-only organisation design.

## Desired state

A workspace that pins a released Otto and selects a workflow gets that workflow's guards from the package, and they refuse there: a planted membership or a stale qualification fails in a workspace with no copy of Otto's development code.

## Present reality

- Release-lane delivery's guards are written in this workspace's `dev/delivery.py`, which the package does not contain.
- The RD-5 wheel was rebuilt and delivery selected for a new project: the installed selection exposed eight general checks and **zero** transitions, and the guard test copies `dev/delivery.py` ([sense check, finding 3](../proposals/otto-only-organisation/evidence/sense-check.md)).
- Release-lane delivery already promises installed refusals before M2. The finding was raised on its board, [#61](https://github.com/banodoco/otto/issues/61#issuecomment-7439000020), for RD-6.

This does not show the guards are wrong; it shows where they live.

## The gap

Otto's own workspace is enforced by rules that no other workspace receives, so "enforced by CI" holds only here.

## Closure evidence

- From the installed package alone, a fresh workspace refuses a planted membership and a stale qualification.
- The software development template selects the packaged guards, and Otto dev retires `dev/delivery.py`.

## Projects

- [Composable record operations](../projects/composable-record-operations/plan.md) exercises the same pre-write refusal in a clean external workspace and in Otto dev.
- [Release-lane delivery](../projects/release-lane-delivery/plan.md), running: RD-6's installed journey, before M2.
- [Software development template](../projects/software-development-template/plan.md): selects the packaged guards (SW-5) and retires `dev/delivery.py` (SW-8).
