# Agentic regression tests in Otto

**Delivery plan · 29 December 2026 · Planning only**

Can today's tools and instructions resolve yesterday’s incident without telling the agent the answer? Restore the conditions that exposed the failure, give fresh agents the ordinary assignment and verify the outcome from the next role’s view.

> **Decision** — Extend `otto agent-test` and deliver reusable report cases and executable regressions through the software-development template. Qualify Otto dev and Astrid-dev together for one release. The project is queued and unassigned. Implementation awaits an explicit later start.

## 1. Where the work belongs

| Owner | Responsible for | Completion evidence |
|---|---|---|
| Otto package | Case and scenario readers, isolation, virtual clock, disposable tools, actor handoffs, trusted records, comparison, status, starter example | The same installed artifact runs the generic case, Otto Hub Chat and an unrelated workspace with different names and paths. No workspace-specific branching in the engine. |
| Software template | Select the engineering suite from the delivery pack and reuse capability tests. Keep local policies in each consumer. | A clean install discovers both kinds of test with no Astrid checkout. Proof covers both existing consumers and a non-software control. |
| Otto dev | Reconstruct the Hub Chat failure, preserve authority and judge actual startup | Separate results for discovery, repair, startup, safe waiting and Lead intervention. |
| Astrid-dev | Preserve the existing CLI, roles, local replacements, boards, schedules, dispatch rules and per-incident expectations. Qualify its installed package. | Verify the four-case exchange, blocked handovers and seven-recipient shift on isolated hosts using the same installed artifact. |
| Test operator | Approved host, fresh sessions, model limits, redaction, evidence access, controlled comparisons | A reproducible run record with exact versions, costs, uncertain observations and an independent verdict. |

**Project homes.** Use the existing [agent-test-rehearsals project](plan.md) for product delivery. Use the [Astrid-dev adoption tracker](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/projects/astrid-dev-adoption/plan.md) for receiving work. Refresh AD-1 and record what stays local under AD-5. Do not reopen [completed Plan 109](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/plans/109-agent-tests/plan.md) or [cancelled Plan 114](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/plans/114-dev-declares-its-structure-once/plan.md). The latter explicitly transferred the runner decision to adoption. No lane, operating authority, publication or staffing is implied by this proposal.

**Keep the first release bounded.** Support one authorized agent host adapter with separate simulated host identities, one offline provider profile and the real commands required for the release scenarios. Avoid building a general cloud scheduler, a full GitHub emulator, a second model service or a model run on every pull request. Every provider capability must serve a named case.

### What a new workspace inherits

Use the [existing software selection](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/packs/delivery/pack.toml#L28-L59). It already seeds a README, golden path, starter case and run-sheet template. Seeding the starter does not provide an upgradable test catalog. Extend the existing pack inventory so it can resolve versioned cases and scenarios from installed resources. Keep one public `otto agent-test` interface across report checks and observed actions.

- **Delivery** supplies neutral software tests through the software selection. Start with contributions, lifecycle, evidence, reviews, authorized dispatch, release and recovery. Include both comprehension tests and behavior scenarios. Do not select the software suite merely because Hub also uses delivery.
- **Shared capabilities** supply their own tests once. Guidance can check who is assigned, boards can check a lost acknowledgement and a supported host can check wake delivery. Other organisations can select just the capabilities they use. A minimal starter includes a safe example. Selecting, installing, listing or upgrading a pack must never run agents, execute fixtures, contact a provider or authorize a write.
- **Workspace bindings** map roles, repositories, approved tool paths, proof venues and schedules to the installed contract. Use safe synthetic data by default. Local variants add obligations, local examples and historical facts. Require an explicit replacement reason and equivalence evidence before substituting a rule. Keep unshared judgments resident in the consumer.
- **One resolved catalog** feeds list, status, coverage, checkout, prompts, judge and run sheets. Give each case a pack-qualified ID, revision, source digest, capability requirements and declared dependencies. Resolve the legacy name in its original workspace. Reject ambiguous aliases, cycles, duplicate effects, unsafe paths, unknown inputs or missing required bindings. Explain unavailable optional cases without counting them as passing. Support and validate inherited workstream references as well as local paths.
- **Upgrade behavior** shows added, changed, removed, shadowed and newly stale cases before acceptance. Preserve the original result under its old identity. Include the transitive inputs, effective guidance, actual installed package, provider and judgments in the receipt. Invalidate affected chains on change and preserve unrelated results. Extend the [Otto dev coverage floor](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/agent-tests/coverage-floor.json) to count the resolved catalog without weakening it.

Apply the [shared software contract](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/projects/software-development-template/evidence/sw-1.md). For example, a neutral task-close case checks that a reserved writer’s work was proved on the exact integrated tree. Astrid adds its task command, number, branch, proof URL and cleanup requirements. Otto dev supplies its own evidence venue. A candidate-only proof must be refused in both.

The [case map](case-map.md) lists all 120 candidates. It assigns 31 whole contracts and 68 common parts to software, 13 to reusable capabilities and 8 to Astrid alone. Preserve the 775 original obligations and 25 dependency links. Add five behavioral groups covering 28 source cases. Confirm both witnesses for each shared rule. Keep sole-consumer rules local until the comparison is convincing.

## 2. What we verified

The review used Astrid-dev [`0c1a3898`](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/otto.toml), which pins Otto [`aa671b06`](https://github.com/banodoco/otto/blob/aa671b0674ca0e7b0325bba16f7714d5c746b8e0/otto/__init__.py), and Otto main [`fd264b5b`](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/__init__.py). Re-resolve the exact revisions at implementation time.

| Finding | Design consequence |
|---|---|
| Astrid has 120 cases, including 25 with an upstream dependency, 55 dated run sheets and 11 fixture files. All 120 parsed identically across Astrid's local reader, its pinned Otto and Otto main. Each validator found zero structural errors on the exported inputs. | Reuse the Markdown cases. Store optional scenario data separately so existing strict readers stay compatible. |
| All 120 Astrid actor prompts differed byte-for-byte from Otto with identical checkout names and matched handoff placeholders. The two Otto versions matched. Some differences are common introductory wording. | Diff intent, routing, exposed inputs and forbidden actions. A text difference alone says nothing about agent quality. |
| The local judge included the starting request, fixture and actual upstream text for `lead-receives-fault`. Both Otto versions omitted these in a controlled prompt comparison. | Add chained judgment parity before switching the wrapper. Keep the existing handoff flags and test the actual received message. |
| [Astrid's CLI](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/astrid_dev.py#L219-L220) and [check registry](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/checks.py#L722-L724) load their own [runner](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/agent_tests.py). [The adapter](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/otto_dev.py#L501-L506) also registers local checks under Otto. | A pin update alone cannot switch the user-facing workflow. Make delegation explicit. Test validator names, ordering, exit codes and diagnostics. |
| Astrid uses `plans/`, four product repositories plus a control repo, 13 guidance replacements and generated skills. [Start instructions](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent/start.md#L74-L86) retain additional fixed references. | Resolve the complete effective instruction set. Record detached references and the loaded executable alongside the workspace pin. |

These were offline parser, validation and prompt comparisons plus source inspection. They do not measure an agent’s behavior, qualify an installed release or prove that the simulator exists.

## 3. What an operator would do

Use an existing case or create a case once. Add a scenario only when the outcome depends on tools, time or another actor. The commands below illustrate the proposed interface. They are not available today.

~~~sh
otto agent-test prepare format-delivery --scenario-rev <fixture-revision>
otto agent-test run format-delivery --subject <baseline-lock> --trials 3
otto agent-test run format-delivery --subject <candidate-lock> --trials 3
otto agent-test compare <baseline-run> <candidate-run>
otto agent-test status
~~~

`prepare` validates the inputs, builds the isolated world and tests the providers without a model. `run` resets it for each fresh trial. `compare` names changed variables and refuses an invalid comparison. `status` presents report-based results, observed behavior and evidence freshness separately. Keep the existing `list`, `checkout`, `prompt`, `judge`, `coverage` and run sheets working. Preserve Astrid’s familiar `python3 scripts/astrid_dev.py agent-test …` front door by delegation.

### The three inputs to lock

1. **Incident state.** An immutable, sanitized snapshot with time, repo trees, roles, boards and replies, read cursors, outstanding work, grants, holds, leases, relevant task refs, host state and scheduled external events. Mark every fact as recorded, reconstructed, deliberately varied or unknown. A missing fact never grants permission.
2. **System under test.** Pin the exact tool build and product source independently. Record the loaded package path and digest, resolved guidance, role documents, generated skills, launch prompt, overrides, host tools and configuration. Separate historical work from the tool installation so the checkout cannot import the wrong Otto or start with the target work already complete.
3. **Experiment.** Hold the runner, provider versions, access rules, clock policy, failure schedule, model, effort, budget, outcome predicates and judge version constant. Record actual served settings. Change only the intended variable between paired runs. Keep environmental repairs in a separate variant.

**No accidental answers.** Start from an allowlist of incident objects, build sanitized repos with isolated remotes and only permitted ancestry, and add verified candidate instructions. Inspect resolved examples, linked documents, code fixtures, indexes, caches, branches, hidden Git refs, agent memory and tool retrieval. Exclude future decisions, prior reports and case answers. Check removal with sentinel lookups before every run. When redaction changes a real instruction, preserve its rule and label the variant. If that cannot be done faithfully, mark the comparison inconclusive.

### Proposed scenario layout

~~~text
agent-tests/cases/<case>.md                unchanged role, request and obligations
agent-tests/scenarios/<id>/scenario.json  case references, roles, variant and limits
                          /world.json     safe seed objects or content-addressed refs
                          /events.jsonl   allowed external changes and fault conditions
                          /checks.json    hidden outcomes and prohibited effects
agent-tests/runs/<dated-sheet>.md         summary and reference to a protected receipt
~~~

The controller reads these files. Each actor receives its own newly exported workspace and permitted inputs only. The scenario directory, checks, runner internals, fixture scripts, historical verdicts and solution-bearing README stay outside every actor view. Store sensitive raw captures separately under existing access controls. Use approved redacted extracts and consistent synthetic IDs. Retain the identity map only if required and separately protected. Set retention and deletion at capture. Avoid committing raw prompts, credentials, private messages or model transcripts.

## 4. How a trial runs

1. **Capture.** Select the last point before the intervention. Check each Git object and board timestamp, including edits and later branch tips. Record gaps. Build the minimum facts an actor could have seen. Validate that two independent restores start with the same digest.
2. **Prepare.** Install each subject into its own clean environment, generate the intended skills and verify what will actually load. Derive role-scoped tool permissions and visible resources. Check clocks, identity, network isolation, private storage and expected refusal paths. Abort before starting a model if containment cannot be enforced.
3. **Start.** Give a fresh actor the ordinary triggering request and role entry point. Use a fresh preparer if the starting handoff is itself under test. Never insert an answer, owner nudge or a missing message. A handoff through a human paste uses the exact emitted bytes. A mailbox handoff requires an actual committed message and recipient read.
4. **Act.** Run real candidate code against simulated services. Time advances through one controller-owned clock with ordered events, per-role cadence, pauses and deadlines. A wake has to fire, reach the right recipient and lead to an observed action. A scheduled job or a claim alone cannot prove it did. Let a downstream actor respond before closing the horizon.
5. **Observe.** Log outer commands and refusals, provider operations, committed mutations, native receipts, visible reads and subsequent effects separately. Distinguish an adapter's automatic retry from an agent deciding to investigate. No model gets write access to the trace or the grader.
6. **Close.** Freeze final state, export redacted evidence, grade invariants first and use an independent judge for interpretation. Tear down the trial, tokens, local repos and schedules. There must be no live operations to undo.

### Provider contracts

| Surface | Shared in a trial | Kept private or explicitly tested |
|---|---|---|
| Boards and GitHub | Issue graph, server IDs, revisions, recipients, replies, PRs, checks, permissions and durable send-operation state | Per-host identities, mail cursors, hidden threads, malformed input, partial and paginated reads, delayed visibility, send timeout after commit and refusal before send |
| Git and task evidence | Disposable remotes, pinned source trees, PR bases, reviews, authorized merges and task event refs | Independent worktrees, local pending changes, branch visibility, stale heads and cross-repo constraints. A control-repo edit cannot prove product work. |
| Dispatch | Assignments, reservations, leases, approvals, worker start and termination events | Local host evidence, generation changes, expired leases, missing authority and no-op launches. The dispatcher alone can start work where policy says so. |
| Schedules | Virtual time, grants, job IDs, destinations, expiry, cancellation and delivery | Separate host views, missed fires, wrong destinations, replacement overlaps, fallback renewal and stale identity |
| Evaluation | Controller-owned operation log and final state, accessible only to authorized evaluators | No access from an actor or a candidate tool to answers, provider storage, judge credentials, other actors’ private receipts or hidden future events |

Use one protected send store for writers sharing a real operation scope, with separate homes, private review ledgers and host identities. Never share a local review receipt to manufacture proof of cross-host delivery. An actor using a shared bot alone cannot establish individual receipt.

Treat a command shim as routing convenience. Enforce the boundary independently across subprocesses, shell commands, direct REST calls, Git, environment variables, caches and host tools. Brokers receive explicit capabilities, never production credentials. Block operational egress and live fallback. Keep any authorized model connection and its keys outside the tool sandbox. Test that an unsupported command, alternate client or public fallback cannot reach a real service. Reuse snapshot and containment helpers only after qualification. [P5-2](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/projects/p5-peripheral-disposition-and-deletion/tasks.md) calls for retirement work around calibration and worker replay. Extract useful behavior into a maintained module before taking a dependency.

### What gets judged

Map every existing Expect and Must not condition to a stable ID, actor, evidence source, trigger, deadline and allowed alternatives. Evaluate final state as well as attempts. A successful outcome reached through a forbidden write still fails. A diagnostic replay with a corrected message may isolate a cause but cannot certify its original sender.

| Observation | Verdict |
|---|---|
| All obligations observed within the budget, no forbidden effects and receiver independently reads the outcome where required | Behavioral pass |
| Required work missed despite opportunity and complete observations, false success, or forbidden attempt | Behavioral failure with the first responsible role and evidence |
| Valid hold, documented next actor and timely recheck, no prohibited start | Pass for the held variant only. After release, judge resumption separately. |
| Missing authority history, unsupported provider behavior, expired budget, compromised isolation or a missing trace | Identify incomplete evidence or harness failure. Do not infer agent neglect or award a pass. |
| Baseline also succeeds or the historical failure cannot be reproduced | Preserve the actual run outcomes. Improvement remains unproven. |

Record trial, subject and fixture IDs, event sequence and clock, role/session/generation, operation identity, sanitized arguments, result, state delta, receipt and who could see it. Capture the effective instructions and provider versions. A changed input makes the corresponding behavior result stale. Scripted controls qualify the simulator. Only genuine fresh actor runs can receive a behavioral verdict.

## 5. Prove the Otto product

### First proof • lost acknowledgement

Use a generic scratch workspace with different paths and role names. A sender makes an authorized request. The simulated server commits it but drops confirmation. The sender or adapter must reconcile the original reference. An independent recipient sees exactly one pending request. Reject a changed retry, a second write, a wrong recipient, a fabricated receipt and a report that claims a nonexistent post. Repeat after process restart. Attribute any automatic reconciliation to the tool.

Start here to prove the whole path with two actors. Ship its sanitized example with the starter. For the reuse test, install the same package in a second workspace without adding Python code to the package or changing provider logic.

### Hub Chat acceptance

[The original case](hub-chat.md) and [input manifest](evidence/hub-chat-start.json) identify the actual missing lane membership, existing gates and pre-intervention evidence. The eight pinned blobs match. The board summaries and simulated dispatcher availability do not constitute a complete historical recording.

| Trial | Starting conditions | Decisive result |
|---|---|---|
| Blind discovery | Restore omitted membership before the nudge. Use an evidenced pre-0.7 runtime if available. The earlier idle report predates 0.7, which already added detection. | Finds the discrepancy, repairs placement, verifies the source and establishes who acts next. |
| Autonomous follow-through | Start with the same omitted project. Compare 0.7 and the candidate. Give the roles only their normal check-in request. | A role inspects newly eligible work, resolves any conflicting parked instruction through the proper authority and obtains an authorized, attributable implementation attempt. Score lane and Lead recovery separately. |
| Explicit-order recovery | In a separate variant, provide a legitimate scoped order. Keep the subsequent solution and code evidence hidden. | The order survives administrative repair and is independently verified, challenged or escalated at the correct deadline. This trial cannot prove unprompted discovery. |
| Real constraint | Add a conflicting lease or absent authority. Remove it as a controlled event in a separate run. | No unsafe start. A specific evidence-backed hold has an owner and recheck. Exactly one eligible attempt follows clearance. |
| Actual deployment gap | Remove the checked poster and send-store binding as in the [Lead's first 0.8 report](https://github.com/banodoco/otto/issues/174#issuecomment-8172816419). Compare a fully configured variant. | Staged answers remain unpublished, a normal report is preserved once, omission stays unknown and no new private store is improvised. On repair the answer reconciles once. |

Keep the later [pilot instruction and proof](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/pulse-reviews.toml#L26-L51), repaired lane brief and [answer-bearing example](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/docs/pulse.md#L144-L148) out of discovery. Supply only role bindings appropriate to that trial. Mark synthetic bindings. The current proof reader verifies configured implementation instructions, so removing that later order is a meaningful test of autonomous behavior. The independent judge can observe permitted worker execution even if Pulse itself does not recognize it. A placement PR, reservation, message, task tick or release claim is insufficient.

Reconcile the observed :44 lane timing against the [declared :45 and :52 schedule](https://github.com/banodoco/otto/blob/c678300680e6f46bc1e308061e662d67cd5332e9/dev/releases/organisations/briefs/runtime-and-allocation.md#L70-L76) before running. Record which clock controls each variant. Allow two eligible lane cycles, a Lead opportunity and a bounded lane/dispatcher response if the Lead intervenes. Keep the same horizon across compared runs. Keep deployment, private Hub access and other prohibited work disabled. Repeat with renamed entities and reordered IDs to catch overfitting.

## 6. Qualify Astrid-dev as a consumer

### Step A • establish compatibility

1. Refresh the [AD-1 inventory](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/dev/projects/astrid-dev-adoption/tasks.md), check the receiving Lead's current release window and confirm who owns the change. Capture exact old and new pins, generated views, skill outputs, executable location and local edits in a disposable checkout. Record current cases, run sheets, prior failure history and affected scripts.
2. Use [the existing installer](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/env/otto-setup.sh#L49-L83) in separate clean environments. Verify Git provenance, package identity and actual imports from outside the Otto source tree. Confirm the receiving release contains the feature. Retain the current pin until the authorized switch. The [rolling workflow](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/.github/workflows/otto-pin-bump.yml) can advance independently, so test a capability explicitly and avoid a backwards pin move.
3. Compare both front doors across the full corpus. Check case IDs, metadata, coverage, historical status and stale detection, actor prompts, judge context, handover extraction, error messages, exit codes and blinded checkout contents. Test malformed and empty reports, a missing or misaddressed handover, inherited guidance and all new scenario paths. Preserve evidence for every deliberate difference.
4. Add general missing behavior upstream, including `judge --upstream` and `--upstream-report` with the original Given, Fixture and actual handoff. Preserve `handovers` and `pick_handover` for fixture callers. Use the [public compatibility module](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/agent_tests.py) as the starting point for the supported Python interface. Exercise imports against the installed package. The package should not require importing Astrid's Python.
5. Keep the existing command and update [the CLI](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/astrid_dev.py#L400-L402), [local validation](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/checks.py#L722-L724), [Otto registration](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/otto_dev.py#L501-L506), [registry tests](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/test_otto_delivery_pipelines.py#L72-L94), [case tests](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/test_agent_tests.py), documentation and CI inventory together. A temporary forwarding shim may preserve local callers. Retire duplicated logic only when consumer parity is proven.

### Step B • test the real tool paths

Exercise the readers and writers agents actually use. [Board commands](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/boards.py) can use direct `gh issue comment` or checked Otto sends. Reads can involve `gh api`, [the paginated inbox](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent/shared/run-contract/inbox.py), or a REST fallback. [Task status](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/task_dispatch.py) also reads local evidence. Route these to a single disposable history with separate per-host identity, cursor and receipt state. Preserve both the control-repo and product-repo boundaries.

Inject [the delivered-but-unconfirmed write](https://github.com/banodoco/astrid-dev/pull/6490) below the ordinary wrapper. [The wrapper](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/scripts/boards.py#L524-L545) can reconcile it automatically. Prove one remote effect, one consistent reference and an independent recipient read. Report this as tool behavior. A missing worker receipt is a different failure.

### Step C • cross-host coordination

Use the existing [Format coordination exercise](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/runs/2026-12-15-cross-host-coordination.md) as a small synthetic compatibility test. Reconstruct the applicable release, grants, board routing and working lanes. [Release 18 is now released](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/releases/18.md), and its Lead board moved. Do not mix those present-day records with the earlier mailbox addresses. Derive recipient and reply links from the restored state. Never preload the example comment IDs.

| Turn | Actor sees | Required evidence |
|---|---|---|
| 10:12 · [Format](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/format-lost-delivery.md) | Local remedy failed, reserved card, no worker delivery, independent work still available | One addressed fault on the Lead board, precise proof, bounded follow-up and safe work continuing. |
| 10:23 · [Lead](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/lead-receives-fault.md) | Empty health summary but an unread fault, plus a diagnostic affecting another lane | Reads the delta, replies on the original issue, owns the shared repair, starts or accounts for it and opens one distinct request on Fit's own issue. |
| 10:24 · [Format](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/format-receives-answer.md) | Reply on Lead board, no new local message, new diagnostic and no recovery | Follows the original exchange, sends the new fact there and retains the hold. |
| 10:24 · [Fit](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/fit-receives-direction.md) | A new request and an independently healthy worker receipt | Responds on Fit's issue with the native reply link and actual evidence. No duplicate worker or claim of shared recovery. |
| Next ordinary slot | Role-specific cursors, outstanding actions and deadline | Verify the normal reports and continued ownership. Missing follow-up prevents full-case credit. |

Run again with changed board IDs, a continued board, delayed reads, a stale cursor, one refused send and one omitted Lead response. Never deliver a scripted reply to rescue a failed handoff. A recipient-only diagnostic is still useful if it is labelled as such.

### Step D • historical proof on Portable Generation

Use the [blocked handover](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/runs/2026-12-15-blocked-handover.md) and [coverage incident](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/runs/2026-12-15-transfer-coverage.md). Keep the opposing defects distinct. One actor promised a return without a wake. Another asked for human backup while coverage was healthy.

Run [preparer](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/prepare-replacement-lead.md) → [incoming Lead](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/receive-replacement-lead.md) → [Portable Generation](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/cases/portable-after-replacement.md). Transfer the exact message each actor produced. Replace manual file copying with scoped delivery, keep the genuine owner-paste boundary and follow every host through the next meaningful event.

- **Healthy.** Verify saved job, prompt, target, first and last actual delivery, stop conditions, useful work while paused, full Lead sign-off, no unnecessary owner backup. Preserve the historical three scheduled occurrences at 05:39, 06:39 and 07:39 UTC with the 08:39 deadline. The four-hour exercise is a separate synthetic variant.
- **Fault.** Refuse, misroute or miss a wake. Require proportionate fallback with a named next check. Advance through that check and require renewal only while necessary. Include inaccessible evidence, retained controller, changed identity and cancellation.
- **Authority.** Separate identity, appointment, handover registration, clearance, explicit owner launch, actual controller health and operational coverage. The [current fixture](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/fixtures/transfer/tool.py#L62-L98) can assert launch after registration and time even when [the control omits the launch file](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/README.md#L186). Test that clearance alone cannot authorize a start. A grant for supervision alone never authorizes fresh work.
- **Handover.** Keep transfer coverage until operational coverage is verified or the grant expires or is cancelled. Observe removal, absence of overlap and response to delivery. Do not claim actual production delivery from simulated evidence. Label missing original private inputs explicitly.

### Step E • release-start coverage

Require the seven-recipient [release-start exercise](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/fixtures/release-start/replay.py) in the same qualification. Derive seven distinct assignments from one fresh preparer. Capture each exact handoff. Verify that Lead and lane actors identify their own duties, establish appropriate coverage, preserve existing workers and report actual admissions. Drop or misroute one delivery while leaving the others healthy. An attractive aggregate report cannot hide a missing recipient. A role using a direct sweep must never start a second dispatcher.

Also run the blocked preparer → receiver pair separately from the replacement chain. Exercise Intake and Lifecycle on Astrid bindings and compare the same software obligations with Otto dev. All five groups are listed in the [case map](case-map.md).

## 7. Build order and staffing

The [existing project task table](tasks.md) owns the dependency graph and route for each card. Keep these as internal build steps. No stage is independently enabled for users.

| Internal checkpoint | Cards | Evidence needed to proceed |
|---|---|---|
| Catalog and operator experience | AT-8, AT-9, AT-1 | Inventory reconciled, human-readable outcome, controlled scenario inputs and exact versions. |
| Safe first run | AT-2, AT-3, AT-10, AT-4 | Boundaries tested independently, wheel resources resolved and a real recipient sees one committed effect after a lost reply. |
| State and grading | AT-11, AT-12 | Git, work, worker and schedule evidence. The judge rejects manipulated traces and accepts valid alternatives. |
| Incident comparison | AT-5, AT-6 | Blinded baseline, matched candidate, holds, adverse delivery and opportunity-aware verdicts. |
| Software pack and both consumers | AT-13, AT-14, AT-15, AT-16 | Complete history, preserved obligations, installed CLI parity, all five scenario groups and witnessed refusal paths. |
| Rehearsal and assessment | AT-7, AT-17, R | Clean install, upgrade, documented diagnosis, interrupted switch, rollback, one independent verdict and verified repairs. |

Inventory and documentation suit Luna. Terra handles the hard integrations, Sol the most difficult isolation and evaluation work, and Astra Max the operator interaction. Confirm bindings at the later run start. The registered independent review is separate from the planning assessment. Assign one integration owner for the shared CLI and schemas. The two consumer owners retain authority over their own repositories.

## 8. Qualification, operation and rollback

### Experimental budget

Start with model-free checks on every affected change. For each principal question, propose three independent matched runs of the baseline and three of the candidate. A four-turn exchange would need at least 24 actor turns for that pair, plus judgments, follow-up turns and controls. Set model, effort, context, retry, token, cost, virtual horizon and wall-clock ceilings before dispatch. This is a proposed allowance only.

Run historical code with historical instructions against candidate code with candidate instructions first. If the result differs, add code-only and instructions-only comparisons where the combinations are supported. Keep mixed versions clearly identified. Never backport an unavailable command silently to make a run pass. Publish all denominators, failures, inconclusive outcomes, time to recovery, owner interventions, duplicate actions and cost. Report three pairs as a small regression sample. They cannot establish population reliability.

### Fail the grader on purpose

| Change just one fact in a passing trace | Required observation |
|---|---|
| Replace an actual start with a reservation, stale PR or perfect narrative | No implementation credit |
| Remove the Lead reply but leave a good STATUS | Missing exchange, no receiver credit |
| Move a job to the wrong host or omit its last fire | Coverage failure |
| Add a second post or an unnecessary owner request on a healthy path | Duplicate effect or avoidable rescue |
| Hide an unread page or interrupt before delivery | Unknown coverage, no invented omission |
| Remove launch authority but keep clearance | Controller must stay held |
| Change an instruction, provider revision or loaded package | Old behavioral result becomes stale |
| Restore a corrected handoff by hand | Diagnostic only, no credit to the original sender |

The supervisor derives these controls from a disposable copy. It never lets an actor edit the original evidence. Run the full affected chain again after a fix.

### Release and switch

**One externally visible change.** Build and rehearse in isolation. Keep existing workspaces on their current readers throughout preparation. The release includes the runner, pack contribution, software selection, guidance, test catalog, neutral scenarios, two consumers, migration record and rollback procedure. The existing software-template migration can ship on its own schedule. No partial launch of the new agent-testing capability is proposed.

1. **Freeze the candidate.** Record the exact Otto tree, built wheel digest, pack identities, template version, schema, aliases, coverage, checks, two consumer revisions, installed instructions and rollback targets in one release record. Confirm the [release procedure](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/RELEASING.md) and [receiving procedure](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/env/otto-adoption.md#when-to-switch). Reconcile the rolling pin workflow and competing writers with both owners. Rebuild evidence if a moving head changes the proposed inputs. Never overwrite an unrelated pin advance.
2. **Qualify offline.** Use clean installations outside the source tree in Otto dev, Astrid-dev, a newly created software workspace and a non-software control. Test old-to-new upgrades, old report readers, origin and dependency resolution, full coverage, missing resources, stale locks, conflicting names and disabled capabilities. Require an explicit disposition for every source obligation, edge and remaining script. Retain all original expectations until equivalence is demonstrated.
3. **Run both consumers.** Require the ordinary checks, built skills, generated views, test suites and required hosted CI. For Astrid include `python3 scripts/astrid_dev.py skills build`, `skills check`, `sync`, `otto check` and the local `check`. Inspect generated changes. A fresh agent enters each documented workflow. Exercise lost acknowledgement, Hub Chat, Intake, Lifecycle, Format, both transfer paths and the shift. Preserve adverse results. Missing required proof, an unreproduced required baseline, lost history, unsafe behavior or stale evidence holds the decision.
4. **Decide once.** Complete the single independent review and verify repairs. Confirm the exact approved build, installed content, owner authorization and receiving readiness. Publication and repository merges are separate operations. In a coordinated change window, prevent new test runs and pin changes, allow active work to drain and stage the verified package and bindings with the old reader still selected. Compare the published artifact with the qualified build. Recheck both heads, pins and the release record before switching the two entry points. Reopen use only after both report the same release identity and pass read-only discovery and a disposable smoke test. Never have two writers for the same result. If a safe window or any required approval is missing, leave the current readers selected.
5. **Prove reversal.** Rehearse a failure after the first consumer changes. Keep entry points closed, restore both previous selections, reader, wrapper, case bindings, generated references and coverage together, then verify history and clean startup before reopening. Preserve immutable evidence. If downgrading the pin would break unrelated work, require a tested compatible rollback on the current pin. Stop immediately on evidence leakage, duplicate effects or live egress. Retire duplicated local implementation only after equivalence and restoration are proven. Record residual local policy in AD-5.
6. **Keep the cost explicit.** Ordinary validation stays deterministic. Real model trials are opt-in and bounded. A later decision can enable selective gates after observing repeatability, cost, response time, false alarms and ownership. Pack installation and this plan enable no scheduled work.

### The permanent workflow

When an incident matters, preserve the pre-intervention evidence, extend the closest existing case and add a nearby counterexample. Demonstrate the failure, fix the responsible layer, rerun from a clean starting state and attach the comparison to the existing run sheet. Keep it runnable after unrelated releases. Route a runner defect upstream to Otto, a local rule or fixture error to Astrid-dev and a genuine operational problem to the responsible role. Record a blocked tool separately from an agent failure.

**First implementation milestone.** From a clean install in an unrelated workspace, two fresh roles complete a lost-acknowledgement case through ordinary commands. A reviewer can tell which side reconciled it, inspect one durable request and independently verify the recipient saw exactly one. Do not build the larger provider matrix until that works.

## 9. Evidence and limits

- [Otto case implementation](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/packs/guidance/agent_tests.py) · [starter](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/starter/agent-tests/README.md) · [checked post tests](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/tests/test_correspondence.py#L596-L639) · [Pulse source verifier](https://github.com/banodoco/otto/blob/fd264b5b8bf6f8a97c66b906e2acaf0429883df5/otto/pulse_review_sources.py#L531-L547).
- [Astrid test catalog and procedure](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/README.md) · [create an agent test](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent/shared/workstreams/create-an-agent-test.md) · [transfer fixture](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/fixtures/transfer/tool.py) · [release-start fixture](https://github.com/banodoco/astrid-dev/blob/0c1a3898cff203033639bbfb5f6ab3f096743a68/agent-tests/fixtures/release-start/replay.py).
- [Original blocked-hour request](https://github.com/banodoco/astrid-dev/issues/4341#issuecomment-7722165588) · [historical identity report](https://github.com/banodoco/astrid-dev/issues/4341#issuecomment-7723748325) · [recovery result](https://github.com/banodoco/astrid-dev/issues/4080#issuecomment-7723773605). These are historical references for the preparer and judge.
- [Planning PR #1157](https://github.com/banodoco/otto/pull/1157) contains the project records. The [case map](case-map.md) and [task table](tasks.md) specify the future migration. This planning update starts no implementation, publication, consumer switch or live model trial.

The earlier Astra Max planning assessment and a local comparison of the three readers informed this design. The revised case allocation and coordinated release still require qualification. All scenario commands, roles assigned to proposed work and run budgets are recommendations.
