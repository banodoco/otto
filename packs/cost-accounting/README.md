---
description: Opt-in competence pack that adds one Accountant role, its period schedule, an offline reconciliation tool and check, two workstreams and one removable Chairman check-in step.
---

# Cost accounting (competence pack)

This pack is the contract's worked example
([contract.md, section 15](../../dev/projects/interoperable-packs/contract.md)).
It is an **opt-in competence pack**: nothing here activates until a workspace
names `cost-accounting` in its own `[[packs]]` selection, and nothing here runs
code, reads the network, spends money or installs a timer.

What selecting it contributes:

| Kind | Contribution |
| --- | --- |
| Role | `accountant` — portfolio cost reconciliation, reporting to the Chairman |
| Workstreams | `reconcile-period` (the Accountant), `capture-receipts` (a participating project) |
| Obligations | `reconcile-daily` (`daily`), `review-weekly` (`weekly`) — both owned by `accountant` |
| Tool | `reconcile` with operations `compare-windows` and `import-snapshot` |
| Check | `freshness` — a `provider_call` check that reads a recorded result offline |
| Extension | `accountant-review` at point `chairman.check-in`, order `500` — **one removable step** |
| Binding | `cost-drivers` — the workspace's answer lives in `bindings/cost-accounting/` |

Rules this pack obeys rather than restates:

- **One Accountant.** The role is contributed once; a workspace that selects only
  `capture-receipts` gets the evidence contribution and schedules no second
  Accountant.
- **Declared, never installed.** The obligations name a role, a period and the
  condition that clears them. The host's own declared-slot planner decides when
  the host wakes anyone; this pack installs no timer, and its periods are
  `daily`/`weekly`, which the host planner does not itself express (see
  [the operating contract](../../guidance/operating-contract.md)).
- **Removable.** Deselecting the pack removes exactly the `accountant-review`
  step and nothing else, including when the workspace has replaced
  `otto:workstreams/check-in` with its own procedure.
- **The workspace owns the answer.** `bindings/cost-accounting/` is never
  written, replaced or deleted by a pack upgrade or a removal.

## Layout

```
pack.toml                     the manifest (pack.toml v1)
roles/accountant.md           the Accountant role
workstreams/*.md              the two workstreams
schemas/drivers.json          the binding's answer schema
adapt/find-cost-drivers.md    the binding's instructions
tools/reconcile               the declared command (a workspace names it in .otto/trust.toml)
```

## Adopting it

A workspace vendors the pack, selects it, grants its tool at a pinned ref in
`.otto/trust.toml`, and answers the binding in `bindings/cost-accounting/`.
Live provider collection, credentials and publication are **not** part of this
pack and are not authorized by adopting it.
