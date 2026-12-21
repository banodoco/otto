# Tasks — Managed worker startup

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** WS-1, RS1, WS-1a, WS-2, WS-3, WS-3a, R.

**Critical path:** WS-1 → RS1 → WS-1a → WS-2 → WS-3 → WS-3a → R.

**Test inventory:** Existing tests/test_dispatch_admission.py, tests/test_dispatch_holders.py and tests/test_hosts.py. New tests/test_worker_start.py, tests/test_worker_brief.py, tests/test_worker_limits.py and tests/test_worker_helpers.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| WS-1 Define the first launch | S | — | Map otto/dispatch_admission.py, otto/hosts/base.py and controller inputs. New tests/test_worker_start.py. Choose whether the reservation or a durable launch record owns attempt identity. Compare both against a late launch reply after takeover. Local uniqueness alone could still admit two live writers across hosts. | Show valid intended worker, wrong role, stale generation and a fresh start with no invented predecessor. Pin the issue, run, task, attempt, generation, start time and operation ID shared with SR-1, RT-4 and AW-3. Verify that no price is required. | [x] [Proof and independent review](https://github.com/banodoco/otto/pull/477) |
| RS1 Check the custody boundary | N | WS-1 | Review identity mapping across admission, host and checkpoint consumers before they depend on it. | Record allowed rounds, findings and their resolution against the fixture. | [x] [HOLD](https://github.com/banodoco/otto/issues/422#issuecomment-7912751769) |
| WS-1a Default managed projects to dispatch and render the brief | N | RS1 | Extend the installed managed profile resolver and add otto/worker_brief.py with tests/test_worker_brief.py. Adapt the [Astrid renderer](../../releases/managed-workers/dispatch.md). Archive exact private text, source revisions, helper rules and digest. | Omitted mode resolves to programmatic for a new managed project. Preserve unmanaged and existing projects. Refuse missing authority or unavailable role text. Compare new and retry briefs for a different target repository. | [ ] |
| WS-2 Launch an admitted local worker | X | WS-1a | New otto/hosts/worker_start.py and tests/test_worker_start.py. Reconcile reservation and startup races. | After confirmation verify the exact brief in the first loopback model request on both OMP versions. A missing or changed brief blocks execution. Duplicate launch and lost start reply produce one native ID. A mismatched ID cannot send or accept. | [ ] |
| WS-3 Bound provider use | X | WS-2 | Use existing capacity checks. Add missing runtime limits in the selected profile adapter and tests/test_worker_limits.py. | Refuse expired access and full capacity. Race 50 callers for one slot with no price feed. Count an owned orphan until confirmed stopped. Release capacity exactly once. | [ ] |
| WS-3a Delegate within the parent grant | X | WS-3 | Join the approved PD-19 helper interface with OMP task launches and tests/test_worker_helpers.py. Race the final slot under the parent grant. Give each helper a scoped brief and record launch intent. | Prove N default, justified X, permitted delegation, same-call siblings, restricted writes, refused recursive grants, missing host capability, expired parent and one winner for a final slot. Preserve the parent as sole submitter. | [ ] |
| R Check startup and shutdown | N | WS-3a | Review receipt, first prompt, helper scope, isolation and shutdown evidence. | Resolve findings or record the hold before joining the consumer rehearsal. | [ ] |
