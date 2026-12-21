---
description: Author or revise the workspace Technical Philosophy record, align it with the vision and the owner, and wire it into the sense-check vision and elegance lenses.
skill: true
applies_to: leader, manager, orchestrator
---

# Author the technical philosophy

## When to use

When a workspace has a `vision.md` but no single record that states *how* its engineers are expected to build, or when an existing `technical-philosophy.md` no longer explains the architecture that actually shipped. Use it before a plan, release or lane is scoped against the codebase, so the philosophy the inventory and the sense check both read is the one the owner believes. Do not use it to re-open a settled architecture decision; a new decision arrives through the plan and its challenge, and this workstream records the philosophy that decision leaves behind.

## Outcome

One `technical-philosophy.md` at the workspace root, beside `vision.md`, that states the workspace's build invariants as falsifiable rules a reader can test against real files, names the layer each rule belongs to, and is the document the sense-check vision and elegance lenses read first. It is aligned to the owner and to `vision.md`, cites exact anchors, and carries no rule that no file or check enforces.

## Inputs

The workspace `vision.md`, its `principles.md` and `gaps.md` when present, the owner's recorded decisions, the accepted architecture records, and the codebase inventory this suite produces ([the inventory workstream](codebase-inventory.md)). Read the workspace's declared layer boundary document before writing, so each rule is placed in the layer that owns it. Any claim about what the code does must cite a path and a line from the inventory; a philosophy rule that cannot be pointed at a file is an aspiration and is marked as one.

## Procedure

### 1. Recover the philosophy that already exists

Read the codebase inventory's capabilities, layers and overlaps before writing a word. A codebase already states a philosophy through the shape of its modules: which capabilities share one identity, where authority is duplicated, which layers reach past their own interface. List the rules the code already follows, each with the capability or code-unit ID that demonstrates it. The overlaps and boundary observations are the fastest evidence of a philosophy that was never written down.

### 2. State each invariant as a falsifiable rule

Write each rule so a reviewer can test it. Name what must be unified and what must stay separate, in the form "unify X, not Y", and give each rule a counter-example: a real path or symbol where breaking it would be visible. Prefer a small number of load-bearing rules over a long list; a rule that no task could ever violate does not belong here.

### 3. Place every rule in its layer

Take the four-layer rule from Otto's build-on-Otto workstream — Otto core owns workspace-neutral mechanisms, templates own reusable workflow opinions, workspaces own domain meaning and policy, and projects own instance state — and mark each philosophy rule with the layer that owns it. A rule that reads as workspace policy must not be phrased as a core mechanism, and a core mechanism must not smuggle in one workspace's opinion.

### 4. Align the record with the vision and the owner

Read each rule beside `vision.md`: a rule that contradicts a stated vision gap, or that an obvious high-leverage vision item would need but the philosophy omits, is a finding, not a draft sentence. Bring only the load-bearing forks to the owner — the rules where two defensible philosophies would change the refactor lane's shape — with a recommendation and the exact consequence of each choice. Record the owner's ruling with its date and session, and leave settled points closed.

### 5. Wire the record into the lenses

State, in the record itself, the two sense-check lenses it feeds: the vision-and-strategy lens, which reads it beside the vision, principles, gaps and strategy, and the end-state elegance lens, which governs unification and deletion by the rule "unify identity, authority and evidence, not lifecycle, execution or state representation". Then apply the minimal amendment in [the core-doc amendments](architecture-audit-and-refactor-lane/core-doc-amendments.md) so both lenses read this record by name rather than by convention.

## Completion

A reader can open `technical-philosophy.md` and, for every rule it states, find either the path and line that demonstrates the rule or an explicit mark that the rule is aspirational; every rule names its layer; the owner's rulings are recorded with dates; and the vision and elegance sense-check lenses read this record by name. The record is short enough to read in one sitting and specific enough that the refactor lane can cite it when it decides what to unify and what to delete.
