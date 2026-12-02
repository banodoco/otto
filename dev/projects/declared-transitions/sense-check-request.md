# Sense-check request — Declared transitions

[Plan](plan.md) · [Inputs](inputs.md) · [Tasks](tasks.md)

**For:** a fresh high-judgment session that wrote none of this proposal. The owner asked for Codex Astra. It reads; it never edits, approves or executes. Procedure: astrid-dev's [sense check](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/sense-check.md).

**Kind and question:** A plan scope check. The end goal is fixed by the owner: any Otto workspace declares guarded commands in configuration over Otto primitives, astrid-dev's Plan 117 commands migrate to it, and Astrid Marketing's campaign launch uses it. The question is how to streamline this so it becomes a *proven* part of Otto while staying *flexible*. Is this plan the smallest sound route to that, with the right boundary between fixed primitives, parameters and named local rules?

**Proposal:** `banodoco/otto` `dev/projects/declared-transitions/` on the branch of the PR that adds this file, at its exact head commit. Read `plan.md`, `inputs.md` and `tasks.md`.

**Baseline it changes:**

- **Otto `v0.3.0`** (`2c444949cf8a691431345c2199ca7df08ca8b65c`): `otto/transitions.py`, `otto/effects.py`, `docs/contract.md` (its non-goals list a state machine and workflow language).
- **astrid-dev Plan 117:** plan branch `project/117-workflow-cli`. Read `scripts/otto_dev.py` (the data tables), `scripts/test_dev_transitions.py`, `templates/submit-formats.json`, `docs/workflow-transitions.md` and `plans/117-workflow-cli/`.
- **Astrid Marketing `main`** (`c9a62f9a`): `scripts/workspace.py`, `otto.toml`, `campaigns/`, `channels/`.

**Evidence to read:**

- The 1 December critique that advised against a declarative format. It is summarised in the plan's "Existing work and decision"; its points were:
  - with one consumer, generalising would bake in astrid-dev's process;
  - TOML drifts toward an expression language;
  - defaults through `otto new` would impose GitHub-board process.
- Plan 117's final review HOLD: https://github.com/banodoco/astrid-dev/issues/2498#issuecomment-7334783679
- Otto issues #40, #44, #45, #46 and #48.
- Otto `dev/projects/release-lane-delivery/` (RD-4) and `complete-workspace-foundation/`.
- Otto `guidance/principles.md`.

**Ask specifically:**

1. **Necessity and ownership:** should this be its own project or part of release-lane-delivery RD-2 to RD-4 (D2)? Does anything already cover it?
2. **The boundary:** is "a fixed parameterised vocabulary plus named local rules, no expressions" the right line? Name any primitive that should not be in Otto, and any missing one that would otherwise force local Python.
3. **Proof:** is astrid-dev parity (an unchanged assertion file) plus the Marketing launch enough to call this proven? What negative case is missing?
4. **Outbound posts:** are the adapters in core (D3), credential handling, idempotence and the approval boundary sound?
5. **Sequencing and size:** are DT-1, RS1, DT-2, DT-3 and DT-4, then the release, then DT-5 and DT-6 right, and is the estimate of about 6 days realistic? Should DT-5 wait for Plan 117, or start from its plan branch?
6. **Reviews:** are RS1 plus one R proportionate?

**Report:** ACCEPT or HOLD, with every finding numbered. For each finding give what is wrong (file and line, or commit), the impact, the smallest fix, and whether it blocks. Land it at `dev/projects/declared-transitions/evidence/sense-check.md`. If the session cannot push, return the report text for the requester to file verbatim.
