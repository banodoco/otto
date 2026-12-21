---
description: Propose the minimal edits to Otto's sense-check and building-on-otto workstreams, and the path that graduates this suite into two interoperable packs.
skill: false
---

# Core-doc amendments

This suite needs five minimal edits in Otto's own guidance so the Technical Philosophy is read by name, the four-layer rule is explicit, agent-executed prose is treated as a contract, and the two packs keep one judge per question. Each is the smallest diff that wires the record in; none changes Otto's contract, its routes or its review counts. The last section is how the suite graduates into two interoperable packs.

## Amendment 1: sense-check Lens 0 reads the Technical Philosophy

In `guidance/workstreams/sense-check.md`, the vision-and-strategy lens currently reads the vision, principles, gaps and strategy documents and leaves the build invariants implicit. Add the Technical Philosophy to the list it reads.

```diff
- 0. **Vision and strategy alignment** — the workspace's strategy and judgment
-    route (`plan_judgment`, a fresh read-only reader). Read the vision,
-    principles, gaps and strategy documents beside the release or plan draft
+ 0. **Vision and strategy alignment** — the workspace's strategy and judgment
+    route (`plan_judgment`, a fresh read-only reader). Read the vision,
+    principles, gaps, strategy and the workspace Technical Philosophy
+    (`technical-philosophy.md`) beside the release or plan draft
     and judge whether the work advances the highest-leverage gaps, contradicts
     a stated principle, omits an obvious high-leverage addition, or leaves an
     older vision document unrevised where a new architectural ruling supersedes
     it.
```

Why minimal: the lens already reads the workspace's strategy documents; a Technical Philosophy is one of them, and naming it turns a convention into a check.

## Amendment 2: sense-check Lens 5 is governed by the philosophy's rule

The end-state-elegance lens already runs the dialectic pair and states the unify rule. Add the citation so the rule is read from the workspace record, not from memory.

```diff
  5. **End-state elegance and deletion audit** — a dialectic pair:
     `architecture_taste` proposes the unification and the exact code deletions,
     then `plan_judgment` stress-tests it against over-abstraction. Name the
     existing code that dies so the system does not accumulate duplicate engines
     or registries. Govern it by one rule: **unify identity, authority and
     evidence — not lifecycle, execution or state representation.**
+    Read the workspace Technical Philosophy (`technical-philosophy.md`) first:
+    its stated invariants are the rule this lens enforces, and each proposed
+    deletion must name the invariant it serves.
```

Why minimal: it adds one sentence and one citation; it does not change the lens's route, its readers or its output.

## Amendment 3: building-on-otto names the four layers

In `guidance/workstreams/building-on-otto.md`, the layer table lists three layers and defaults to the workspace. Add the project layer explicitly, so a refactor lane can place instance state without inventing a layer, and point at the philosophy.

```diff
 | Layer | Belongs here | Examples |
 | --- | --- | --- |
 | **Workspace** | Behaviour that depends on local meaning, policy or integrations | Schemas, role meanings, proof standards, routing, provider scripts |
 | **Template** | An opt-in workflow shared across projects or workspaces | Project types, lifecycle stages, workstream trees |
 | **Otto core** | A mechanism usable independently of any consumer | Records, guarded effects, declaration primitives |
+| **Project** | Instance state and scope for one delivery run | A project pack's `plan.md`, `inputs.md` and `tasks.md`; one run's decisions |
+
+Read each layer against the workspace Technical Philosophy (`technical-philosophy.md`)
+when present, so a rule is placed in the layer that owns it.
```

Why minimal: it turns the informal "default to the workspace" into a named fourth layer and cites the record that says which rule belongs where. No mechanism changes; the table is documentation of a boundary the plan workstream already enforces.

## Amendment 4: sense-check treats agent-executed prose as a contract

The vision-and-strategy lens already reads the Technical Philosophy (Amendment 1). Its ninth invariant makes prose a contract an agent executes, so the lens must check it at design time rather than leave it to review. Add one clause.

```diff
  0. **Vision and strategy alignment** — the workspace's strategy and judgment
     route (`plan_judgment`, a fresh read-only reader). Read the vision,
     principles, gaps, strategy and the workspace Technical Philosophy
     (`technical-philosophy.md`) beside the release or plan draft
     and judge whether the work advances the highest-leverage gaps, contradicts
     a stated principle, omits an obvious high-leverage addition, or leaves an
     older vision document unrevised where a new architectural ruling supersedes
     it.
+    Treat any agent-executed prose the change ships as a contract: every command
+    it names resolves against the shipped parser, and every rule it states has
+    one home (Technical Philosophy invariant 9, "executable prose").
```

Why minimal: it adds one clause to a lens that already reads the philosophy, turning the ninth invariant into a design-time check without a new lens, route or count. The monotonic coverage ratchet that invariant 9 also carries is a workspace-`otto check` concern, not a sense-check edit, so it is not duplicated here.

## Amendment 5: one judge per question — the static `pack:desloppify` vs `pack:architecture-audit` boundary

Two packs must never judge the same question. `pack:architecture-audit` owns the cross-unit, cross-consumer and cross-surface questions (the inventory, the Technical Philosophy and the refactor lane); `pack:desloppify` owns the file-local mechanical detectors, the per-file subjective dimensions, the zones and the finding ledger. Three of desloppify's holistic dimensions overlap the architecture-audit pack's questions, so the boundary is **static** and declared once in the pack manifest: it takes effect only when a workspace **selects** `pack:architecture-audit` in its `[[packs]]`. Merely vendoring or installing the pack bytes — `available` — is not selection, so until it is selected the three dimensions stay on, never toggled per run. The pack loader, invoked by the composition root `bootstrap.py`, resolves that selection at compose time; when it resolves to selected, desloppify's `cross_module_architecture`, `incomplete_migration` and `package_organization` are disabled for the whole run.

```diff
  # pack:architecture-audit/pack.toml — the ownership boundary is declared, not a run flag
  applies_to = "*"
  requires.capabilities = ["records", "checks", "releases"]
+ # One judge per question: architecture owns the holistic questions, so
+ # desloppify's three overlapping dimensions are switched off statically.
+ [pack.disables."pack:desloppify"]
+ dimensions = [
+   "cross_module_architecture",
+   "incomplete_migration",
+   "package_organization",
+ ]
```

The boundary is proved offline, at compose time, with **zero runtime cross-import** between the two packs, by four fixed selection cases:

1. **`pack:desloppify` alone selected** — its three holistic dimensions run; the architecture-audit pack is absent, so nothing disables them.
2. **Both selected** — the loader disables `cross_module_architecture`, `incomplete_migration` and `package_organization` for the run.
3. **`pack:architecture-audit` unselected or removed** — the three dimensions return; a merely vendored, unselected pack changes nothing.
4. **`pack:architecture-audit` alone selected** — desloppify is absent, so the boundary is inert and nothing changes.

Each case runs `bootstrap.py` and the pack loader over a fixed `[[packs]]` selection and asserts the resolved dimension set, so the disable is a pure function of selection, not of installation.

Why minimal: it is one declared boundary in the architecture-audit pack's manifest. It changes no detector, adds no run-time switch and re-implements nothing; where `pack:desloppify` is not selected, nothing changes. The two remaining desloppify deliverables — the single finding ledger keyed `surface:path:symbol:class`, and the upgrade of its `test` zone from excluded to scored — stay queued in the lane's `next-candidates.md`, gated on the surface evidence rather than built speculatively.

## Graduation into interoperable packs

Today this suite is a drop-in tree under `guidance/workstreams/`. As its two halves stabilize, publish them as two packs under Otto's interoperable-packs mechanism (`dev/projects/interoperable-packs`), which vendors pack bytes under `.otto/packs/<name>/`, verifies their `sha256`, and activates only what a workspace selects in `[[packs]].select`:

| Pack | Ships | `pack.toml` |
| --- | --- | --- |
| `pack:codebase-inventory` | the four-phase inventory workstream and its schemas and tools | `applies_to = "*"`, `requires.capabilities = ["records", "checks"]` |
| `pack:architecture-audit` | the technical-philosophy and architecture-audit workstreams and their five reference docs | `applies_to = "*"`, `requires.capabilities = ["records", "checks", "releases"]` |

The first pack is self-contained and deterministic: it reads snapshots and writes a schema-valid dataset, so it can be its own pack with no judgement. The second depends on the first (it consumes the inventory) and on the release mechanism (it authors a lane), so it declares those capabilities and fails closed on a host template that lacks them. Graduation is complete when a fresh workspace pins both packs, selects them, and the inventory's own verification script and the pack's `otto check` both pass with zero network calls — the same deterministic, offline bar the pack mechanism sets for every pack.
