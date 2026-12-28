---
description: Author a pack — its closed pack.toml manifest, bindings, declared tools and checks — that runs deterministically and offline in any workspace that selects it.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Author a pack

## When to use

When a workspace, a template or a third party needs reusable behaviour — roles, checks, obligations, tools, adaptation instructions and the questions only a workspace can answer — carried as one versioned, selectable pack. Use it before a pack is ever selected, and to change the one pack it owns. Adopting, upgrading or removing an existing pack is [Manage packs](manage-packs.md); deciding whether the change belongs in a pack at all is [Build on Otto](building-on-otto.md).

## Outcome

A pack whose `pack.toml` is valid under the closed v1 schema, whose tree holds no symlink or escaping path, whose declared tools and checks resolve, and whose runtime — `otto check`, `otto views generate`, `otto skills build`, `otto transition` and `otto tool` — makes zero LLM calls and zero network fetches with the pack's Git source absent.

## Inputs

- The pack directory and its one `pack.toml`; the workspace's `otto.toml` for the real kind keys, paths and capability names.
- For a `git` pack, its repository and the exact commit that will vendor its bytes; for the workspace's own pack, the `local` origin under `.otto/packs/<id>/`.
- The named Lead or Owner authority for any tool execution grant, and the host-attested approval for a ratchet floor change.

## Procedure

### The manifest

Write one closed `pack.toml` per pack. The top-level keys are exactly `version`, `id`, `name`, `applies_to`, `requires`, `contributes` and `bindings`; `version = 1` and `id` is a lowercase kebab-case token. Unknown keys, wrong types and duplicate names are refused with file and line.

Declare where the pack may be hosted and what it needs, keeping eligibility separate from capability:

- `applies_to = "*"` for a universal pack any organisation template may host, or `applies_to = ["software", ...]` for a template-scoped pack. Selection resolves it against the host template.
- `requires.capabilities = ["releases", "checks", "boards"]` names the host-template capabilities the pack needs; a universal pack **fails closed** on a capability its host does not provide rather than naming a template.
- `requires.packs = ["delivery"]` names the versioned packs the pack needs. They are resolved and checked, and a missing or incompatible entry is a **named refusal** — never activated as a side effect of selection.

### Declarative contributions — shapes, not authority

A pack may declaratively contribute **role vocabulary**, **line names**, **message types** (the existing `@body-fields` grammar) and **suggested intake labels**, under `[[contributes.*]]`. These are **shapes only**: a pack may **not** carry concrete live assignments, authority, executable behaviour or wake ownership, and a shape that collides with a shipped or already-declared name is **refused**, never silently shadowed. The composed readers resolve the shapes; they never grant a permission from vocabulary alone. A pack **declares** obligations only — comms owns line and session resolution, the runtime owns wakes and leases, and no pack adds a queue or a scheduler.

### Bindings — the questions only the workspace answers

A pack ships the questions; the workspace holds the answers. Declare each `[[bindings]]` entry with all four keys:

```toml
[[bindings]]
id = "cost-drivers"
instructions = "adapt/find-cost-drivers.md"
schema = "schemas/drivers.json"
proof = "reconciles-to-source"
```

The workspace's tracked answers live in `bindings/<pack>/`. Changing a fact re-opens only the bindings that relied on it, and neither a pack upgrade nor a new starter file overwrites an answer. An answer that fails its declared `schema` or `proof` is refused.

### Tools and checks

- Declare runnable tools under `[[contributes.tools]]`. Shipping one is not authority to run it: execution needs a ref-only `.otto/trust.toml` grant and a byte check, per [Manage packs](manage-packs.md). A wheel pin is never implicit execution authority.
- Declare checks under `[[contributes.checks]]`. A pack declares checks but never governs a candidate round; the governed blind-review operations (`run-batches`, `external-start`, `external-submission`) are refused by name.
- Validate the manifest and tree with `otto packs check <path>`: it refuses a symlink, a path escaping the pack root, an unknown key and a malformed declaration. Read or advance one floor with `otto packs ratchet <pack> <check>` — raising is free, and lowering is a floor change the verb writes only when the host-attested approval record it consults covers exactly that lowering at that head.

### Prove it offline and deterministically

The runtime is deterministic and offline: pack bytes are vendored and verified, no downstream reader re-enters composition, and `otto check`, `otto views generate`, `otto skills build`, `otto transition` and `otto tool` make zero LLM calls and zero network fetches in CI. Prove it in a disposable workspace with the pack's Git source absent:

```sh
otto packs check <path>
otto packs list
otto packs show <id>
otto check
```

A fresh clone of a workspace that selects the pack composes the same result, local bytes intact.

## Completion

The pack parses under the closed schema, its declarations collide with nothing, its tools and checks resolve, and it pins, selects and runs offline with the pack's Git source absent. Nothing it declares carries authority, a live assignment or a wake of its own.
