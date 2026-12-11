# Tasks — Bounded autonomy

[Plan](plan.md) · [Inputs](inputs.md)

Draft outline. No task or review is cleared to start.

**Task ids:** BA-1 through BA-5, with proposed RS1 and R.

**Critical path:** BA-1 → RS1 → BA-2 → BA-3 and BA-4 in parallel → BA-5 → R. Review stops depend on owner agreement.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| BA-1 Define what counts and when authority ends | S — a wrong identity rule could pass both examples in isolation | — | Two fixture traces, scope lifetime, policy source and refusal contract | Distinguish an identical retry, a new attempt and an unrelated scope. Compare dispatch slot expiry. Record a stop decision if reuse fails. | [ ] |
| RS1 Challenge the proposed contract, at most one round | S | BA-1 | Read-only on identity and authority | Record verdict and disposition of conflicts before both adapters depend on it. | [ ] |
| BA-2 Reserve and reconcile attempts | X — competing writers and crash recovery | RS1 | Shared guard and receipt interface, existing store transactions | Proposed `tests/test_action_limits.py` proves one winner at the cap, zero cap, replay, changed requests, missing state and lost acknowledgement. | [ ] |
| BA-3 Bind the review example | N | BA-2 | Software template fixture and review launch boundary | Extend `tests/test_review_budget.py` and `tests/test_review_limits.py`. A renamed verdict on a corrected head is refused. Focused retests and a separate authorized stage still work. | [ ] |
| BA-4 Bind the host example | X — preserve consumed attempts across migration | BA-2 | Host restart guard and binding store fixture | Extend `tests/test_hosts.py` and `tests/test_omp_controller.py`. Reopen a partially spent binding, preserve the original cap and exercise deliberate resume separately. | [ ] |
| BA-5 Show the stop and next actor | N | BA-3, BA-4 | Read-only status, handoff example and package fixture | Proposed `tests/test_action_limits.py` runs both installed examples. A replacement reads the same usage and refusal. An unauthorized edit cannot grant another attempt. | [ ] |
| R Check the integrated examples, at most one round | S | BA-5 | Read-only on installed proof and migration evidence | Record verdict and dispositions against [completion](plan.md#completion). | [ ] |

**Test inventory:** Recheck the named files against the dispatch base. Keep `tests/test_dispatch_admission.py` as a compatibility reference. No changes to slot accounting or live review journals are proposed.
