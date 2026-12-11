# Inputs — Bounded autonomy

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Pending. On 11 December 2026 the owner requested a project skeleton for the general mechanism behind review limits. The [dispatch ruling](https://github.com/banodoco/otto/issues/174#issuecomment-7633564116) governs that release only.

**Prior art:** The [local review gate](../../../scripts/review_budget.py) reserves a round in a coordinator checkout. Its [policy reader](../../../scripts/check_review_limits.py) knows four projects, specific wording and two stage names. An [earlier adoption plan](../astrid-dev-adoption/inputs.md#planning-evidence) treats a fresh verdict as proof. That difference makes the definition of a chargeable action consequential. The [host restart budget](../../../otto/hosts/base.py) persists a cap per binding. [Dispatch admission](../../../otto/dispatch_admission.py) already reconciles operation identity and limits starts per slot.

**Approach:** Pending. Prefer one small reservation and refusal contract over copying the review script or building a general workflow engine. Keep domain rules and existing authoritative stores with their consumers. [SW-2 and SW-4](../software-development-template/tasks.md) own review commands and decision evidence. This project would supply the reusable enforcement they can call. No dependency is added to their plan.

**Challenge:** Pending. Before committing to a shared interface, test whether host recovery can use it without changing the existing treatment of automatic attempts, probes or deliberate resumes. Compare an implementation using existing stores with the cost of a new shared service. Document any case requiring two independent writers to agree.

**Proof and limits:** Use a one-round review fixture and a host fixture with a different cap, including an exhausted binding. Compare receipts and actual provider calls across competing callers, lost acknowledgements and recovery. Raw actions outside Otto cannot be controlled by this mechanism.

**Review rounds:** Pending. Recommend at most one RS1 after the shared contract to catch incompatible counting rules, then at most one integrated R for recovery and migration. Neither is authorized. No implicit rounds after corrections.

**Run start:** Pending. No release, lane, manager, reviewer or implementation start assigned.

## Owner decisions

- [ ] Scope — Start with count limits for independent reviews and automatic restarts, or keep these separate until another consumer appears? Recommend the two examples as the test for reuse.
- [ ] Exceptions — May a workspace delegate an extension to a named role? Recommend explicit, recorded grants only, with the original limit and consumed attempts visible. Until a grant is authorized, exhaustion stops the action.
- [ ] Review allowance — Decide whether to adopt the proposed RS1 and R limits before scheduling either.

## Source identities

Planning baseline [Otto 79e418f](https://github.com/banodoco/otto/tree/79e418f8217bf9a0d0bb01b69b138f4d62112a7f). Before dispatch record the actual base, selected package version, policy source and integration destination. Preserve existing receipts and active reservations.

## References

- [Review stop selection](../../../guidance/workstreams/review.md#select-review-stop) defines when an independent verdict is allowed.
- [TD-2b recovery demonstration](https://github.com/banodoco/otto/issues/177#issuecomment-7634432546) illustrates how to test a lost acknowledgement with separate processes.
