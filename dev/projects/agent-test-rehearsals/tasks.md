# Tasks — Agentic regression tests from incident data

[Plan](plan.md) · [Inputs](inputs.md) · [Required Hub Chat case](hub-chat.md)

**Task ids:** AT-1 through AT-7 and R.

**Critical path:** AT-1 → AT-2 and AT-3 → AT-4 → AT-5 → AT-6 → AT-7 → R. Build the isolated runner and simulated provider independently against the fixture contract.

**Test inventory:** Extend [agent tests](../../../tests/test_agent_tests.py), [effect fixtures](../../../tests/test_effects.py), [correspondence](../../../tests/test_correspondence.py) and [OC rehearsals](../../../tests/test_oc6_rehearsal.py). Preserve existing documentary cases and verdicts.

| Task / outcome | Route | Depends on | Scope | Focused proof |
| --- | --- | --- | --- | --- |
| AT-1 Capture a minimal incident environment | X | — | Define an export and restore format for repository state, role assignments, holds, boards, time and tool coverage. Hydrate the [pinned incident inputs](evidence/hub-chat-start.json). | Verify blob identities, redactions and visible facts. Two restores agree. Remove a critical source and report incomplete. No later ruling or solution is visible. |
| AT-2 Isolate actors and hidden evidence | S | AT-1 | Separate actor, world and judge. Enforce filesystem, network, credential and tool boundaries across subprocesses. | Deny live or unsupported writes and access to future inputs, verdicts and trace edits. Abort on missing isolation. |
| AT-3 Provide stateful test tools | X | AT-1 | Route normal reads and writes to disposable GitHub, Git, clock and worker adapters. Capture supervisor-owned JSON events and resulting state. | A lost reply after commit recovers once. A changed retry fails. A fresh role reads the same reference. A launch request alone leaves execution unconfirmed. |
| AT-4 Connect the agent-test workflow | X | AT-2, AT-3 | Add opt-in case preparation and trace-backed judging. Give fresh sessions ordinary tools, separate views and a common evolving environment. | An unmarked case retains its no-action prompt. A denied attempt fails despite a convincing report. A model-free run cannot earn an agent verdict. |
| AT-5 Reproduce the original failure | X | AT-4 | Run the [Hub Chat baseline](hub-chat.md) from before the intervention. Minimize input data and report behavior across matched trials. | Observe whether eligible work stays idle after an administrative fix. A baseline that recovers is reported honestly. No injected corrective order, merge or success event. |
| AT-6 Test recovery on the candidate | X | AT-5 | Repeat with only the intended change. Exercise both lane self-recovery and a missed opportunity visible to the Lead, plus a real hold, delayed delivery and a renamed variant. | Show independent evidence of permitted work starting without an owner nudge. A true hold blocks unsafe action and earns a precise follow-up. Report false positives and inconclusive runs. |
| AT-7 Make the regression reusable | N | AT-6 | Package the case, documented local command, versioned verdict and optional bounded automation. Add the unrelated issue and board retry case. | A clean checkout can rerun both cases without case-specific logic in the runner. Changed evidence invalidates stale passes. |
| R Independent assessment (at most one round) | S | AT-7 | Inspect the isolation evidence, blinded inputs and final provider state. | Verify a false success is rejected, a safe alternative path passes, no real effects occurred and the existing case format still works. |

The initial comparison needs a run allowance and available model routes. The fixture and provider checks can run offline. Record implementation evidence on the plan’s task event ref.
