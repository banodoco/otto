# Inputs — Task dispatch and flow

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested by the owner on 7 December 2026 to astrid-dev's release lead, as a skeleton project "unless it fits into one of the existing ones". Fit was checked against agent hosts and boards, release-lane delivery and workspace management (see the [plan](plan.md#existing-work-and-decision)); none covers admission or task flow.

**Prior art:** In astrid-dev, at the commits to be recorded at TD-1:
- [Plan 127, task deployer](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer);
- `agent/roles/deployer.md`, `agent/roles/deployer/chatgpt.md`, `agent/shared/workstreams/switch-to-deployer.md`;
- `scripts/otto_dev.py`: `task ready --held` and `--free`, `task claim --holder`, `task accept`, `task release`, and `task flow` (being added);
- the shared account limit and "blocked is not open" change (being added).

**Approach:** Pending. Next: TD-1 maps each astrid-dev command to Otto mechanism or local policy.

**Challenge:** Pending.

**Proof and limits:** Pending; see the plan's Completion.

**Review rounds:** Pending.

**Run start:** None. Not authorised.

## Owner decisions

- [ ] D1 — Separate project or part of agent hosts and boards. Recommendation: separate, because admission and flow concern tasks, while agent hosts and boards concerns sessions; the two meet at HB-4's load signal.
- [ ] D2 — When it starts. Recommendation: after declared transitions' state reader and HB-2 land, so it builds on them rather than on astrid-dev's free-text parsing.

## Source identities

Recorded at TD-1.

## References

- [Declared transitions](../declared-transitions/plan.md)
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md), HB-4
