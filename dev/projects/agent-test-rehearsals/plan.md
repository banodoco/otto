# Agentic regression tests from incident data

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-agent-test-rehearsals; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Agentic regression tests from incident data

**Goal:** Turn a production failure into a repeatable, isolated agent test. Restore the conditions that exposed the bug, let fresh agents act through normal tools and measure whether the intended outcome now happens.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Seven delivery cards and one independent review.

**Waiting on:** Appointment and run start. The first case is [Otto Hub Chat](hub-chat.md). The capability must also work outside Pulse.

## Outcome and scope

When an agent makes a bad decision, save the smallest environment that still elicits it. For each candidate fix, reset that environment and give a fresh agent the ordinary assignment. The next agent sees the results of actual tool calls in the same disposable workspace. The judge checks the resulting state and forbidden side effects. Keep the original incident out of the actor’s prompt.

The first user story is concrete. A project that was supposed to be underway fell outside its lane and stayed idle. Would the agents now discover the gap and start eligible work without a human prompt? A test that preloads the subsequent corrective messages, merge or worker start cannot answer that question.

## Existing work and decision

Extend [agent-test](../../agent-tests/README.md) with an opt-in execution mode. Keep the existing documentary cases, checkout, prompts, handovers, judge and run sheets working. Documentary tests remain useful for checking comprehension. The new mode checks behavior. Reuse Otto’s existing effects, permission checks, provider fakes, board readers and temporary send stores. See [inputs](inputs.md) for what works today.

Capture tool calls at the provider boundary. Writing an action list would miss failed reads, retries, recipient visibility and timing. A recording of the original agent’s calls would dictate the decisions under test. Let the new agent choose an entirely different safe solution.

## Sequence and readiness

1. **Capture and minimize.** Pin the relevant Git state and a cutoff. Export only approved inputs. Preserve relationships, timestamps, role bindings, board history, task evidence, partial reads, capability gaps and conflicting holds. Replace secrets and private identities consistently. Document missing facts and synthetic substitutions. Remove data one piece at a time and check whether the known failure remains reproducible.
2. **Restore and isolate.** Start each run with an immutable fixture and a clean writable copy. Keep the incident’s data revision separate from the software, prompts or models under test. Replace GitHub mutations, worker provisioning, time and other external effects with scoped test providers. No fallback to a live provider. Refuse an interactive test when isolation cannot be verified.
3. **Run fresh sessions.** Supply the normal role brief and starting message. Advance a controlled clock across natural turns. Simulated providers must support unexpected valid reads and actions, faults and retries. Later actors see only the effects already committed to their authorized view. The runner must never choose the answer for them.
4. **Judge the outcome.** Compare a known bad baseline and a candidate from the same starting data. Require a reproducible failure or report inconclusive. Record repeated independent attempts, model and tool versions, time and cost limits, differences and uncertainty. Conventional software checks validate the fixture and judge. They cannot establish an agent pass.
5. **Keep the regression.** Retain a named, versioned case that can run on demand and under an explicitly configured change gate. Recheck a nearby variation and a genuine hold. Ensure the second case, a generic lost acknowledgement, needs no Hub Chat-specific logic in the runner.

Start with [AT-1](tasks.md). A practical first provider supports GitHub issues, comments, incremental reads, simulated PRs, repository changes and a separate worker lifecycle. Exclude real deployment, a complete provider emulator and a new model scheduler. The [Pulse reviews project](../pulse-reviews/plan.md) supplies a candidate behavior to test. Its implementation can proceed independently.

## Interfaces and handoff

The proposed case bundle has three independently versioned parts.

| Part | Visibility and purpose |
| --- | --- |
| Starting environment | The controller restores sanitized repository objects, synthetic identities, board state, clock and permitted providers. Each agent sees only the ordinary inputs available to its role. |
| Hidden evaluation | A separate judge owns the success conditions, forbidden actions, historical outcome, variations and limits. Exclude these from actor exports, Git ancestry, retrieval tools and previous session history. |
| Run artifacts | A supervisor-owned JSON Lines trace records each attempted operation, virtual timestamp, actor, target, request identity, sanitized arguments, result, state change and receipt. Preserve final state, actor-visible reads and the independent verdict. |

An issue created through ordinary tooling becomes an object in a temporary provider store. A later list or read returns it. A timeout after creation can leave it in the store even though the actor saw an error. Reconciliation must find the original. The [sample](evidence/mock-provider-sample.json) shows current scripted tests of this behavior. Arbitrary host access, external writes and direct modification of the judge or trace are forbidden. Any model service runs outside the simulated business tools through separately authorized infrastructure.

## Completion

A fresh actor can reproduce the faulty outcome on a historical baseline, or the result explicitly stays inconclusive. Demonstrate that the candidate resolves the [Hub Chat case](hub-chat.md) in repeated independent runs, without feeding any corrective action into the environment. The judge rejects a convincing report without a matching effect. Prove a true hold prevents an unsafe start, another role can see a committed action and a retry is harmless. Show an unrelated case works unchanged through the same provider. Report simulated results separately from live execution.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:improvement-runs-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
