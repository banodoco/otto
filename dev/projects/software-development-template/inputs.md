# Inputs — Software development template

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Split on 5 December 2026 from [organisation templates](../organisation-templates/plan.md) in a planning session. The owner plans several development workspaces based on the astrid-dev way of working, Otto included, and wants them to run from Otto alone.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- In astrid-dev at `01f781b`:
  - Plan 117's transitions;
  - its release scripts and workstreams.
- The [AD-1 inventory](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence).
- Release-lane delivery at `b9ca15f`: `otto/delivery.py`, `dev/delivery.py`, `RELEASING.md`.
- Contribution automation's read-only auto-merge.

**Approach:**
- declarations, guidance and settings over Otto mechanism;
- the trimming rule keeps only what both Otto dev and astrid-dev use.

**Challenge:** Codex Astra's independent map and sense check of the design (`../../proposals/otto-only-organisation/evidence/`).

**Proof and limits:**
- the clean-room rehearsal;
- Otto dev and astrid-dev receipts.

No claim about product qualification.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**Run start:** Prepared — [templates lane](../../releases/organisations/briefs/templates.md) of the [organisations release](../../releases/organisations.md); waiting for the owner's go on that brief. The brief says when each card starts.

## Owner decisions

- [x] **O1 — Auto-merge:** Otto ships it as a configured effect, after proof on a disposable venue. Decided 5 December 2026.
- [x] **D1 — Declared transitions' ruling against shipping astrid-dev's commands as defaults:** Leave the ruling; the lifecycle commands ship in this template, and DT-8 keeps only astrid-dev's local command families. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- release-lane delivery branch `b9ca15f`;
- astrid-dev `01f781b`.

Recheck every identity at dispatch.

## References

- [Design](../../proposals/otto-only-organisation/design.md).
- [Organisation templates](../organisation-templates/plan.md), [agent hosts and boards](../agent-hosts-and-boards/plan.md), [workspace management](../workspace-management/plan.md).
- [astrid-dev adoption](../astrid-dev-adoption/plan.md).
