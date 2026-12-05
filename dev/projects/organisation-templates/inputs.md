# Inputs — Organisation templates

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session. The owner asked for:
- the projects that let someone run an organisation like astrid-dev from Otto alone;
- Otto to ship empty, with chosen templates;
- auto-merge in Otto;
- support only for kinds of custom code used in two workspaces.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- astrid-dev's Plan 117 transitions, release scripts and workstreams at `01f781b`.
- The [AD-1 inventory](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence).
- Release-lane delivery at `b9ca15f`: `otto/delivery.py`, `dev/delivery.py`, `RELEASING.md`.
- Contribution automation's `contribution_auto_merge.py` (read-only by RS1-F1).

**Approach:** templates are declarations, guidance and settings over Otto mechanism. No template adds a new kind of custom-code hook.

**Challenge:** Codex Astra's independent map and sense check of the design (`../../proposals/otto-only-organisation/evidence/`), when they land.

**Proof and limits:**
- clean-room rehearsals from each template;
- Otto dev and astrid-dev adoption receipts.

No claim about product qualification, which stays each product's own code.

**Review rounds:** recommend RS1 (one round, on TM-1) and R (one round, before release). The owner decides.

**Run start:** Pending — no run is authorized.

## Owner decisions

- [x] **O1 — Auto-merge:** Otto ships it as a configured effect, after proof on a disposable venue. Decided 5 December 2026.
- [x] **O3 — Base and templates:** Otto ships empty; organisation templates are chosen at `otto new`. Decided 5 December 2026.
- [ ] **D1 — What the empty base keeps:** Foundation's inherited roles and workstreams in the base, or in the templates. Recommend deciding at TM-1, after the sense check.
- [ ] **D2 — Declared transitions' ruling against shipping astrid-dev's commands as defaults:** leave it, and put the lifecycle commands in the software development template, or reopen it. Recommend leaving it.

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- release-lane delivery branch `b9ca15f`;
- astrid-dev `01f781b`;
- Astrid Marketing `d81275f`.

Recheck every identity at dispatch.

## References

- [Design](../../proposals/otto-only-organisation/design.md).
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md).
- [Declared workspace shapes](../declared-workspace-shapes/plan.md) and [declared transitions](../declared-transitions/plan.md).
- [astrid-dev adoption](../astrid-dev-adoption/plan.md).
