# Tasks — Programmatic dispatch

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** PD-1 through PD-12.

**Critical path:** PD-1 and PD-2 in parallel, then PD-3 and PD-4. PD-5 connects admission and execution for a supervised pass. PD-6 connects project and time selection to the same pass. PD-7, PD-8 and PD-9 can proceed together. PD-10 checks the resulting head against provider observations. PD-11 lets a new user inspect the same work from a clone.

PD-12 checks the committed review receipt after the last authority check and before a provider can receive a request.

**Test inventory:** Existing admission, holder, queue and review suites plus the focused tests below.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| PD-1 Confirm a worker reservation under the existing custody guard | X | — | Admission and binding modules | test_dispatch_binding.py with a real coordinator and fake board | [x] [Local evidence](evidence.md#pd-1) |
| PD-2 Isolate an exact Git base and prove only the worker commit | X | — | Git workspace adapter | test_dispatch_workspace.py with moving refs and failing tests | [x] [Local evidence](evidence.md#pd-2) |
| PD-3 Claim a handoff once and reconcile outcomes across parents | X | PD-1, PD-2 | Worker execution, review and recovery | test_dispatch_workers.py including concurrency, interruption and findings | [x] [Local evidence](evidence.md#pd-3) |
| PD-4 Document staged consumer adoption | N | PD-3 | Usage and migration guide | Verify examples, routes and package imports against the candidate | [x] [Local evidence](evidence.md#pd-4) |
| PD-5 Run a project or lane from admission to tested commits | X | PD-3, PD-4 | Pass orchestration, simulated board and CLI exercise | Two actual concurrent processes, exact verified artifacts, restart with no duplicate claims, scope and failed pool isolation | [x] [Local evidence](evidence.md#pd-5) |
| PD-6 Select project rows and due occurrences under one admission policy | X | PD-5 | Cards reader, admission, demo and adoption guide | Existing project pack, time boundary, repair order, stale claim, simultaneous mixed pass and safe restart | [x] [Local evidence](evidence.md#pd-6) |
| PD-7 Select a lane outside the default release | X | PD-6 | Scope resolution, pulse and capacity views | test_dispatch_lanes.py with real release records, ambiguity and shared pools | [x] [Local evidence](evidence.md#pd-7) |
| PD-8 Correct a writer receipt without restarting the task | X | PD-6 | Event validation, state and holder readback | test_dispatch_receipts.py with original start, proof, nudges and custody | [x] [Local evidence](evidence.md#pd-8) |
| PD-9 Prove one authorized clean refresh on a newer destination | X | PD-6 | Private Git candidate, worker proof and replay | test_dispatch_refresh.py and concurrent mixed demo with a moving destination | [x] [Local evidence](evidence.md#pd-9) |
| PD-10 Bound readback of a stale draft after refresh | X | PD-9 | Draft observation adapter and proof identity | test_dispatch_draft.py with stale, wrong, missing, changed and late observations | [x] [Local evidence](evidence.md#pd-10) |
| PD-11 Provide an installed guide and task preview in cloned delivery workspaces | X | PD-7, PD-8, PD-10 | Package resources, delivery navigation and preview reader | Installed wheel in a fresh clone, scoped task identities and no workspace changes | [x] [Local evidence](evidence.md#pd-11) |
| PD-12 Verify a committed review reservation immediately before transport | X | PD-3 | Review adapter and coordinator ledger readback | Reject board-only receipts, changed heads, closed rounds and conflicting readback. Prove no duplicate send after interruption | [x] [Local evidence](evidence.md#pd-12) |
