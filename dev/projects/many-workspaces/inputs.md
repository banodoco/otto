# Inputs — Many workspaces

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session. The owner expects about ten workspaces and other people using Otto publicly, and asked that the projects reach that end state rather than a midpoint.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- Otto dev's adoption projects and their consumer pins.
- Marketing's references to astrid-dev releases.
- `RELEASING.md` on the release-lane delivery branch.
- Issues #44, #32 and #38.

**Approach:** build on declared states, Now, template inheritance and board health, rather than new mechanisms.

**Challenge:** Codex Astra's sense check of the design (`../../proposals/otto-only-organisation/evidence/`).

**Proof and limits:** the public-documentation rehearsal. No claim about other people's hosting or permissions.

**Review rounds:** recommend RS1 and R, one round each. The owner decides.

**Run start:** Pending — no run is authorized.

## Owner decisions

- [ ] **D1 — Where the list of the owner's workspaces lives:** in a small workspace of its own, or in Otto dev. Recommend a small workspace of its own, so the view across workspaces does not depend on Otto's development.
- [ ] **D2 — When Otto is made public:** after organisation templates and the software development template, or earlier with the empty base and the marketing template. Recommend after both templates.

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- astrid-dev `01f781b`;
- Astrid Marketing `d81275f`.

Recheck at dispatch.

## References

- [Organisation templates](../organisation-templates/plan.md), [software development template](../software-development-template/plan.md), [agent hosts and boards](../agent-hosts-and-boards/plan.md), [declared workspace shapes](../declared-workspace-shapes/plan.md).
