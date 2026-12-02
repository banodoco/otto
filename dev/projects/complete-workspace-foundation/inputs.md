# Inputs — Complete the inherited workspace foundation

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Owner requested the common foundation on 2 December 2026: skills, roles and workstreams together; session startup conventions; workspace setup; project templates; all supported by Otto rather than only Astrid-dev. Owner also requested the change-aware validation project's move to Otto. That separate move is already complete ([PR #52](https://github.com/banodoco/otto/pull/52)); no duplication. The implementation detail, exact base, manager, review budget and start remain to be established.

**Prior art:** The [creation commit](https://github.com/banodoco/otto/commit/062b4a6ee2418acf857c4093618a78cd730ef9de) explicitly used v0.3.0's starter. The [pinned guidance](https://github.com/banodoco/otto/tree/v0.3.0/guidance) includes four roles and eight workstreams; the [workspace configuration](../../otto.toml) defaults to local agent sources. At the observed Otto main, [workstreams.py](https://github.com/banodoco/otto/blob/2c7f60e73b2bf6521e15a3365048d7e56e52e444/otto/workstreams.py) calls local discover_documents; [builder.py](https://github.com/banodoco/otto/blob/2c7f60e73b2bf6521e15a3365048d7e56e52e444/otto/skills/builder.py) builds from that same configured source root. The starter front door directs agents to a Python locator outside their workspace; [issue #44](https://github.com/banodoco/otto/issues/44) records a sandbox refusal. [#26](https://github.com/banodoco/otto/issues/26) records missing common skill build entry; [#27](https://github.com/banodoco/otto/issues/27) records guidance divergences. [PR #53](https://github.com/banodoco/otto/pull/53) is ongoing navigation work. Astrid-dev's [start-session procedure](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/start-session.md) contains reusable launch mechanics mixed with release-specific scope; Otto already owns packet dispatch and board rules. [#46](https://github.com/banodoco/otto/issues/46) records duplicated pin/CI setup; [#38](https://github.com/banodoco/otto/issues/38) records adoption gaps. Standard and loop manifests exist in Otto; the starter copies the common project pack at creation, so a later pin is not automatically a new template selection mechanism.

**Approach:** Recommend resolving the local and installed document sources into one provenance-bearing inventory, without copying guidance into workspaces. Reuse canonical parser, package ownership and common views; keep explicit local authority overrides distinct from packaging. Prefer a small public discovery/read interface so agents do not need an internal Python import or arbitrary external filesystem access. Preserve existing skill namespaces; define an explicit collision/override contract before changing generated names. Make setup and templates use existing packaged resources and checkers. A one-time copy of Astrid-dev would create stale guidance and arbitrary domain assumptions; a local-only workaround would leave every subsequent workspace with the same defect. Do not generalize product policy or introduce a second framework.

**Challenge:** Pending independent simplification critique. Challenge the smallest viable guidance resolution, the necessity of a new public read surface versus existing CLI, version-aware generated package ownership and explicit replacement semantics, setup pin evidence and the upgrade boundary for templates. Coordinate PR #53 before implementing; no independent review performed.

**Proof and limits:** Use existing Otto clean-wheel and upgrade tests, workstream/skill tests, built-in template tests, board and runner checks. Add only missing focused regression and behavioral cases in the current runner. Preserve case/test identity, exact results and installer ownership/refusal semantics; changed tests need explicit old-to-new rationale. Actual actor/judge runs and tool rehearsal require their separate authority. No implementation or tests have run for this plan.

**Review rounds:** Pending — recommend one focused design check before changing inherited identity/installation, and at most one final review of integrated clean-install/upgrade behavior.

**Run start:** Pending — record actual owner start, accountable manager, exact branch and source, coordination and permitted proof venue before dispatch. No tag or product release authorized.

## Owner decisions

- [x] D0 — Owner requested Otto itself provide the common foundation, not a copy or implementation unique to Astrid-dev; keep the change-aware validation project in Otto. 2 December 2026, direct conversation. 
- [ ] D1 — Confirm the proposed resolved guidance and skill identity contract, template upgrade behavior, and one focused review before releasing. Owner requested the outcome; detailed implementation and run authority remain pending.

## Source identities

Observed Otto main [2c7f60e7](https://github.com/banodoco/otto/tree/2c7f60e73b2bf6521e15a3365048d7e56e52e444); dev pin v0.3.0 [2c444949](https://github.com/banodoco/otto/tree/2c444949cf8a691431345c2199ca7df08ca8b65c). Astrid-dev observed main [dd4f4fbc](https://github.com/banodoco/astrid-dev/tree/dd4f4fbc1275ec813729dba8d480b2e9db2b5368) and Astrid Marketing [c9a62f9a](https://github.com/banodoco/astrid-marketing/tree/c9a62f9a1add8f298c00b090d0a94fab8f43eb87). Reverify at dispatch; observations are not approved implementation bases.

## References

- [Plan 113](https://github.com/banodoco/astrid-dev/blob/main/plans/113-cloneable-workspace-template/plan.md), TP-8 already delivered the common agent-test runner.
- [Plan 114](https://github.com/banodoco/astrid-dev/blob/main/plans/114-dev-declares-its-structure-once/tasks.md), DD-8 owns Dev runner adoption; DD-5 owns path migration.
- [Plan 117](https://github.com/banodoco/astrid-dev/blob/main/plans/117-workflow-cli/tasks.md), WF-4/5/6 own Dev transition/pin, role guidance and transition case proof. Do not take over those reservations.
- [Change-aware validation](../change-aware-validation/plan.md) owns test selection and CI speed; [Dev #2597](https://github.com/banodoco/astrid-dev/issues/2597) tracks adoption.
- [Otto #32](https://github.com/banodoco/otto/issues/32), [#38](https://github.com/banodoco/otto/issues/38), [#44](https://github.com/banodoco/otto/issues/44), [#46](https://github.com/banodoco/otto/issues/46), [#47](https://github.com/banodoco/otto/issues/47), [#48](https://github.com/banodoco/otto/issues/48), [#53](https://github.com/banodoco/otto/pull/53). Recheck each issue against current source; do not silently expand this project's scope to all of them.
