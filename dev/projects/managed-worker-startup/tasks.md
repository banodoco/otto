# Tasks — Managed worker startup

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** WS-1, RS1, WS-2, WS-3, R.

**Critical path:** WS-1 → RS1 → WS-2 → WS-3 → R.

**Test inventory:** Existing tests/test_dispatch_admission.py, tests/test_dispatch_holders.py and tests/test_hosts.py. New tests/test_worker_start.py and tests/test_worker_allowance.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| WS-1 Define the first launch | S | — | Map otto/dispatch_admission.py, otto/hosts/base.py and controller inputs. New tests/test_worker_start.py. The identity contract binds all consumers. | Show valid intended worker, wrong role, stale generation and a fresh start with no invented predecessor. Pin the receipt fields. | [ ] |
| RS1 Check the custody boundary | N | WS-1 | Review identity mapping across admission, host and checkpoint consumers before they depend on it. | Record allowed rounds, findings and their resolution against the fixture. | [ ] |
| WS-2 Launch an admitted local worker | X | RS1 | New otto/hosts/worker_start.py and tests/test_worker_start.py. Reconcile reservation and startup races. | Real private OMP launch after confirmation. Duplicate launch and lost start reply produce one native ID. A mismatched ID cannot send or accept. | [ ] |
| WS-3 Bound provider use | X | WS-2 | New otto/hosts/worker_allowance.py or the selected profile adapter. Race admission and cleanup in tests/test_worker_allowance.py. | Refuse expired access and exhausted caps. Race 50 callers for one slot. Simulate an orphan still billing, block reuse of its budget, stop and settle once. | [ ] |
| R Check startup and shutdown | N | WS-3 | Review receipt, isolation and cost evidence. | Resolve findings or record the hold before joining the consumer rehearsal. | [ ] |
