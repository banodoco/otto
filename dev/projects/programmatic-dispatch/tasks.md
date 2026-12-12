# Tasks — Programmatic dispatch

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** PD-1 through PD-6.

**Critical path:** PD-1 and PD-2 in parallel, then PD-3 and PD-4. PD-5 connects admission and execution for a supervised pass. PD-6 connects project and time selection to the same pass.

**Test inventory:** Existing admission, holder, queue and review suites plus the focused tests below.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| PD-1 Confirm a worker reservation under the existing custody guard | X | — | Admission and binding modules | test_dispatch_binding.py with a real coordinator and fake board | [x] [Local evidence](evidence.md#pd-1) |
| PD-2 Isolate an exact Git base and prove only the worker commit | X | — | Git workspace adapter | test_dispatch_workspace.py with moving refs and failing tests | [x] [Local evidence](evidence.md#pd-2) |
| PD-3 Claim a handoff once and reconcile outcomes across parents | X | PD-1, PD-2 | Worker execution, review and recovery | test_dispatch_workers.py including concurrency, interruption and findings | [x] [Local evidence](evidence.md#pd-3) |
| PD-4 Document staged consumer adoption | N | PD-3 | Usage and migration guide | Verify examples, routes and package imports against the candidate | [x] [Local evidence](evidence.md#pd-4) |
| PD-5 Run a project or lane from admission to tested commits | X | PD-3, PD-4 | Pass orchestration, simulated board and CLI exercise | Two actual concurrent processes, exact verified artifacts, restart with no duplicate claims, scope and failed pool isolation | [x] [Local evidence](evidence.md#pd-5) |
| PD-6 Select project rows and due occurrences under one admission policy | X | PD-5 | Cards reader, admission, demo and adoption guide | Existing project pack, time boundary, repair order, stale claim, simultaneous mixed pass and safe restart | [x] [Local evidence](evidence.md#pd-6) |
