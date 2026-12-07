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

**Run start:** None yet. It runs in the [mechanism lane](../../releases/organisations/briefs/mechanism.md) of the [organisations release](../../releases/organisations.md) when that release resumes; see D2.

## Owner decisions

- [x] D1 — Separate project or part of agent hosts and boards: a separate project, because admission and flow concern tasks, while agent hosts and boards concerns sessions; the two meet at HB-4's load signal. Decided (owner, 7 December 2026, in the astrid-dev Release 17 Lead session, session_011EzfVzwqZJRctZ5jAQnQc9, directing that task dispatch and flow be integrated into the upcoming lanes).
- [x] D2 — When it starts: in the organisations release's [mechanism lane](../../releases/organisations/briefs/mechanism.md). TD-1, the read-only inventory, starts at the lane's launch alongside DT-1 and HB-1. The rest waits until declared transitions' shared state reader (DT-2) and agent hosts and boards' board reader (HB-2) land on main, so it builds on them rather than on astrid-dev's free-text parsing. Decided (owner, 7 December 2026, in the same session).

## Source identities

Recorded at TD-1.

## References

- [Declared transitions](../declared-transitions/plan.md)
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md), HB-4
