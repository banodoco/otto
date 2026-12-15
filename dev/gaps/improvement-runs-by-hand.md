# Improvement runs by hand

**Status:** open

**Goal:** [Improvement loops run as workflows](../vision.md#improvement-loops-run-as-workflows), under Pillar 4.

**Assessed:** 5 December 2026.

## Desired state

Friction becomes a gap, a fix lands at its home and a re-run proves it, as a workflow anyone can see progressing. Model routing follows recorded difficulty and usage.

## Present reality

- The pieces exist separately: issues, gaps, sense checks, agent tests and retrospectives. Nothing connects them into a lifecycle ([#113](https://github.com/banodoco/otto/issues/113)).
- Friction from the first workspaces (#37 to #42) is triaged by hand.
- Sense checks and audits are launched by hand, one session at a time.
- No workspace records model usage, so routing cannot follow measured difficulty.

## The gap

Improvement happens when someone remembers to start it, so it is uneven and its results are hard to compare.

## Closure evidence

- One friction item travels from issue to gap to landed fix to a re-run that proves it, driven by a declared workflow, in two workspaces.
- A model-routing choice cites recorded usage.

## Projects

- [Agent test feedback](../projects/agent-test-feedback/plan.md) proposes testing the handover, attributing a failure and replaying the correction with fresh agents. The wider goal remains open.
- Other pieces sit elsewhere: [software development template](../projects/software-development-template/plan.md) takes #113's learning lifecycle into its guidance, and [agent hosts and boards](../projects/agent-hosts-and-boards/plan.md) HB-5 records model usage. A project for the loop itself follows when those land.
