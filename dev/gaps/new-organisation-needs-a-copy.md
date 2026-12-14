# A new organisation cannot start from Otto alone

**Status:** open

**Goal:** [A new organisation starts in one step](../vision.md#a-new-organisation-starts-in-one-step), under Pillar 2.

**Assessed:** 5 December 2026, from the Otto-only organisation design, Foundation's acceptance record and the open issues below.

## Desired state

`otto new`, with or without a chosen template, makes a workspace that runs its first real cycle from the shipped front door alone: a stand-up, a first project, a fresh agent picking it up, and, for a software workspace, a release through to Final. Nothing is copied from astrid-dev or Astrid Marketing.

## Present reality

- `otto new` makes a starter, but there is no way to choose an organisation's way of working. Running an astrid-dev-like organisation today means copying astrid-dev ([design](../proposals/otto-only-organisation/design.md)).
- Astrid Marketing's piece, Creative Journey and loop templates have no manifests, so Otto cannot offer them ([organisation templates inputs](../projects/organisation-templates/inputs.md)).
- Foundation's merged work adds the vision structure and common templates to the starter on its project branch, not yet released. Its acceptance left the lead check-in, worker hand-off and live installation unproved ([Foundation F-5](../projects/complete-workspace-foundation/tasks.md)).
- astrid-dev's Plan 113 first-hour proof did not require inherited role and workstream discovery ([Foundation](../projects/complete-workspace-foundation/plan.md)).
- The starter does not ship the Otto pin and a CI check ([#46](https://github.com/banodoco/otto/issues/46)). Stand-up discovery is still open ([#104](https://github.com/banodoco/otto/issues/104)).

## The gap

Otto's primitives exist, but an organisation's way of working is not something Otto can hand over, so each new organisation inherits by copying.

## Closure evidence

- A fresh actor, with only the shipped front door and no astrid-dev or Marketing checkout, starts a software workspace from the template and takes a project through merged-head proof, release approval, publication and a carried item ([software template SW-10](../projects/software-development-template/tasks.md)).
- An empty workspace passes `otto check` and can choose a template later.
- The marketing template stands up a workspace that runs one piece.

## Projects

- [Independent organisation templates](../projects/independent-organisation-templates/plan.md), queued: prove local authorship and a fork that works independently of its donor.
- [Complete workspace foundation](../projects/complete-workspace-foundation/plan.md), delivered: common roles, workstreams and the vision structure in the starter.
- [Release-lane delivery](../projects/release-lane-delivery/plan.md), delivered: the release and lane workflow without an Astrid checkout.
- [Organisation templates](../projects/organisation-templates/plan.md): the empty base, the template model, `otto new --template` and the catalogue.
- [Software development template](../projects/software-development-template/plan.md): the astrid-dev way of working as a template, and the clean-room rehearsal.
- [Guided organisation design](../projects/guided-organisation-design/plan.md): discovering the smallest useful organisation at stand-up.
