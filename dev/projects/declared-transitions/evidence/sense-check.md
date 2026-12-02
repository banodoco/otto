# Sense check — Declared transitions

_Reviewer: Codex Astra (`gpt-6.2-astra`, high reasoning), read-only sandbox, run by workspaces-orchestrator on the owner's Codex permission, 2 December 2026. Report reproduced verbatim; dispositions are in [inputs.md](../inputs.md#sense-check-dispositions)._

Verdict: HOLD

Reviewed: Otto proposal `c96a23cf9665bd21b096acff6d5942a05cf04bef`, Otto engine baseline `2c444949cf8a691431345c2199ca7df08ca8b65c`, astrid-dev Plan 117 `04016c34f7433c825e9065dd571d73e182cc4f4e`, and Astrid Marketing `c9a62f9a1add8f298c00b090d0a94fab8f43eb87`. Marketing was read from the named commit, which differs from the checkout’s `HEAD`. This was a local source review. The Plan 117 task ledger supplies the HOLD dispositions. The original issue comments and December 1 critique were available only through local references and summaries. No workflows were run.

Below, `DT/` means Otto’s `dev/projects/declared-transitions/`. `Dev/` and `Marketing/` identify the two consumer repositories.

**1. Keep the project separate and remove the assumed RD-4 dependency**

**What is wrong.** The proposal says Otto dev and RD-4 need the same commands and directs RD-4 to consume this vocabulary. RD-4 already owns delivery invariants and can implement them with existing checks and registered transitions. RD-2 owns structure and adoption, RD-3 owns procedures, and Foundation owns guidance discovery and setup. The release master assigns final Otto dev adoption to RD-7. None of these requires a new command-file format. (`DT/plan.md:51`, `DT/plan.md:85`, `dev/projects/release-lane-delivery/tasks.md:17–19`, `dev/projects/complete-workspace-foundation/tasks.md:19–20`, `dev/releases/workspace-delivery.md:81`)

**Impact.** Folding the two external migrations into delivery would expand an accepted four-project release. Making RD-4 wait would change its critical path without a demonstrated need.

**Smallest fix.** Choose D2(a) for the declaration facility and its two consumer migrations. Invite RD-1/RD-4 to identify a specific shared operation. Record a dependency in the release and lane only if their owners accept it. Leave delivery policy and final adoption with their current owners.

**Blocking:** yes

**2. The line counts do not establish the claimed extraction or savings**

**What is wrong.** `scripts/otto_dev.py` is 2,725 lines, but its transition section starts at line 351. The command table is lines 2681–2715: eleven registrations including an alias, each pointing to Python argument, guard and effect functions. The preceding code resolves evidence, prepares edits and handles recovery. Other parts of the module supply records, checks and views that Dev still registers. The test file is 1,563 lines and defines **25** `test_*` methods across three classes, not 26. Marketing’s file is 351 lines and describes three read-only responsibilities. (`DT/plan.md:17`, `DT/plan.md:51`, `DT/plan.md:90`, `DT/inputs.md:16–17`, `Dev/scripts/otto_dev.py:278–351`, `Dev/scripts/otto_dev.py:2679–2725`, `Dev/otto.toml:138–144`, `Dev/otto.toml:181`, `Dev/scripts/test_dev_transitions.py:55`, `:381`, `:421`, `Marketing/scripts/workspace.py:1–16`)

**Impact.** The six-day estimate and under-500-line target reward moving code into Otto even when its policy belongs in Dev. The reduction would also exclude the new declarations and their maintenance cost.

**Smallest fix.** Correct the count. Inventory each callback as retained, reused, moved or deleted. Report transition-only Python, declaration size and newly maintained Otto code separately. Use preserved behavior and fewer duplicated rules as the acceptance criteria.

**Blocking:** yes

**3. The proposed core vocabulary already contains workspace policy**

**What is wrong.** DT-1 is supposed to discover the boundary, yet its proof requires selected HOLD findings to become primitive behaviors. DT-3 already mandates the Actions proof reader and verdict semantics. Dev recognizes particular test runners and log layouts, resolves managers from Astrid lane prose, and builds its `closed:` line as text inside a `MERGED` board message. Marketing supplies no second use for those rules. Principle 8 says to fix a recorded failure at its home and prefer reuse. “Two consumers or a recorded failure” is a proposed admission test, not its wording. (`DT/plan.md:23–38`, `DT/tasks.md:18–21`, `Dev/scripts/otto_dev.py:812–845`, `:1549–1592`, `:1715–1752`, `guidance/principles.md:14–20`)

**Impact.** A migration could pass while permanently making Astrid’s board grammar, supported test runners and role conventions part of every Otto release.

**Smallest fix.** Keep the fixed, parameterized vocabulary and named local rules. Start with configured record kinds, fields, uniquely keyed rows, existing checks and bound effects. Keep `closed-line`, verdict-to-finding policy, release carry, role-text parsing and runner-specific proof interpretation local initially. Reuse registered views for refresh where their semantics match. Let DT-1 justify each promotion, including `date-window`, with a concrete failure or independently used operation.

**Blocking:** yes

**4. The declaration is missing the bindings that would actually remove Python**

**What is wrong.** The proposal lists selectors and effects but does not say how an argument selects a related record, how a registered check receives its context, or how a later edit obtains a confirmed result from an earlier post. Existing `Guard.from_check` already resolves registered checks and enforces PR prerequisites. Dev’s plan claim records the issue number learned after creation. Its verdict effect finds the confirmed comment URL before writing the task record. Marketing needs the same result-to-record operation. Otto preflights *all* effects before applying the first. (`DT/plan.md:21–35`, `otto/transitions.py:49–82`, `:220–251`, `Dev/scripts/otto_dev.py:1257–1271`, `:2096–2118`, `Marketing/otto.toml:57–71`)

**Impact.** Two apparently declarative commands would still require custom Python for their central bookkeeping, or would record a fabricated URL during preview.

**Smallest fix.** Specify argument-to-record/row binding, a named registered-check reference and one bounded way to record a confirmed effect result by stable identity. Prove all three on `task close` and `campaign-launch`, including a fresh-process resume. Keep receipt status and confirmed results under runner control. No general expression evaluator is needed.

**Blocking:** yes

**5. The named-rule escape hatch has no implementation owner or acceptance test**

**What is wrong.** The plan promises named predicates and effects. DT-2 tests legacy transition registration, DT-3 implements built-ins, and DT-4 tests registration of an outbound adapter. None proves loading and invoking a named local guard and local effect from a declaration. The existing `[transitions].register` export returns complete `Transition` objects. (`DT/plan.md:35`, `DT/tasks.md:20–22`, `otto/config.py:766–771`, `otto/transitions.py:173–192`)

**Impact.** The flexibility on which the design depends could be deferred until DT-5, after publication. An adapter could end up recreating a whole transition to contribute one rule.

**Smallest fix.** Give DT-2 one explicit, workspace-local registration contract using the existing trusted module. Test a mixed declaration with a local predicate and bound effect, unknown and duplicate names, wrong callback shape, and a refusal before any write. Keep arbitrary import paths and shell fragments out of command files.

**Blocking:** yes

**6. The migration specification is still on HOLD**

**What is wrong.** The proposal says the final review “hardened” the relevant guards. At the supplied SHA, R1.13 governing-rule diagnostics and blocking R1.16 external prerequisites remain open. `_dev_dependencies` still splits ordinary dependency prose into task IDs. R1.10 behavioral proof, R1.11 live scratch proof and R1.12 landing-tree reconciliation are also open and blocking. R1.6–R1.7 were explicitly declined for their stated scope. (`DT/plan.md:51`, `DT/tasks.md:18`, `Dev/plans/117-workflow-cli/tasks.md:20–36`, `Dev/scripts/otto_dev.py:883–892`)

**Impact.** Freezing the branch as the parity specification would preserve known defects. Treating every HOLD row as a core requirement would also reverse upstream scope decisions.

**Smallest fix.** Use `04016c34…` for inventory and disposable compatibility trials now. Record each finding as closed, open or declined, with its upstream owner. Start the actual DT-5 migration from the landed Plan 117 SHA, diff its code, tests and dispositions against the inventory, and rerun the affected contract cases. Keep the Plan 117 pin and proof reservations with that project. (`dev/projects/complete-workspace-foundation/inputs.md:38`)

**Blocking:** yes

**7. Preserve Dev’s evidence alternatives and their exact identities**

**What is wrong.** A “board comment by the holder,” an Actions run and a “merged PR that contains a SHA” are underspecified. Dev distinguishes the holder’s READY-PROOF from a board receipt proving the focused run. It checks the Actions attempt again after reading jobs and logs. Closure also checks fetched refs, cleanup attestations and an explicit review-not-needed route. Completion verifies the PR **source head** for every required repository, which matters for squash and rebase landings. The holder is a session recorded in a message envelope. (`DT/plan.md:25–31`, `DT/tasks.md:21`, `Dev/scripts/otto_dev.py:1452–1465`, `:1494–1514`, `:1655–1662`, `:1670–1714`, `:2369–2390`, `Dev/docs/workflow-transitions.md:23–29`)

**Impact.** A simplified guard could accept a successful run for different work or reject a valid board-proof, squash or multi-repository completion. A shared GitHub account cannot establish session identity.

**Smallest fix.** Carry these branches into the DT-1 source map and executable fixtures. Preserve the established evidence reader as a named local rule wherever a generic reader cannot express its exact contract. Document what is observed, what is attested and which legacy evidence requires the existing manual route.

**Blocking:** yes

**8. The format proposal omits behavior carried by the existing JSON**

**What is wrong.** Dev’s ordinary format fields can be conditional on role and message type, and can require a full-match pattern. The reader also rejects duplicate labels, empty lines and unfilled placeholders. READY-PROOF and verdict retain dedicated parsers and effects. “Fields, governing rule, example” does not describe that behavior. (`DT/plan.md:34`, `DT/plan.md:42`, `Dev/templates/submit-formats.json:8–46`, `:108–117`, `Dev/scripts/otto_dev.py:679–694`, `:2162–2192`, `Dev/docs/workflow-transitions.md:30–39`)

**Impact.** Flattening the format changes required fields for workers and managers. Translating it into a second authored schema creates two homes for one rule.

**Smallest fix.** Reuse the existing JSON and validator through a named rule first. If a shared `format-complete` is justified, preserve its bounded filters and diagnostics, keep one authored format source, and retain the test that adds an ordinary format without another Python dispatch branch. (`Dev/scripts/test_dev_transitions.py:1088–1113`)

**Blocking:** yes

**9. The runner returns a receipt and delegates idempotence to each effect**

**What is wrong.** “Writes a receipt” and “is idempotent” overstate v0.3.0. `run_transition` returns an immutable `Receipt`; the CLI prints it. A guard must allow an already-completed state where appropriate. Each effect supplies `needed()` and an idempotent `apply()`. On an exception, earlier effects remain applied and the failing target may already have changed. There is no durable runner ledger or rollback. The GitHub helper explicitly requires one writer per marker. (`DT/plan.md:33`, `DT/plan.md:51`, `DT/inputs.md:15`, `otto/transitions.py:7–17`, `:195–201`, `:249–263`, `otto/cli.py:137–141`, `otto/effects.py:7–11`)

**Impact.** A post accepted just before a timeout, process death or failed record write can be sent twice. Two clones can both observe “missing” before either sends. Excluding contention within one checkout does not address that race.

**Smallest fix.** Define the retry guarantee per destination. Use a stable operation identity bound to the exact content and target, a single writer or provider-supported atomic idempotency, and a confirmed lookup or explicit reconciliation path. Unknown outcome must stop an automatic resend. Test lost acknowledgment, restart before record write, conflicting content under the same key, and two independent callers. Dev already refuses marker/content collisions. (`Dev/scripts/otto_dev.py:1117–1127`)

**Blocking:** yes

**10. Publication consent must identify the exact outgoing item and authorized poster**

**What is wrong.** DT-6 checks “approval recorded” and a real handle. Marketing requires owner approval of the exact post on the exact channel, records approver in the piece’s Posts row and date/version in `direction.md`, and restricts who may post. The current table validator checks for a populated approver and, for a posted row, a link. It cannot establish that today’s payload or credential-selected account matches the approved item. (`DT/tasks.md:24`, `DT/inputs.md:54–56`, `Marketing/agent/start.md:27–33`, `Marketing/channels/astrid-x.md:7–13`, `Marketing/scripts/workspace.py:173–187`)

**Impact.** An edited post, changed attachment, different X account or substituted webhook could pass after approval was recorded. Approval to activate a campaign gives no authority for those sends.

**Smallest fix.** Bind each live send to the owner’s evidence, exact content/version, channel/account and permitted poster. Recheck that binding before sending. Test changed copy, destination, poster and withdrawn approval, with zero sends. Keep the owner’s judgment in its existing record.

**Blocking:** yes

**11. Keep provider implementations with the consumer until their guarantees are established**

**What is wrong.** D3 recommends Discord and X in dependency-free core because both can use `urllib`. Both serve one Marketing example. Otto already has a public bound-effect interface. DT-4 tests a missing credential and clean receipts, but the runner includes callback exception text in errors. A webhook URL can itself be the credential. Marketing’s normal CI runs on pull requests with read-only permissions. The supplied sources also do not establish D4’s claim about the X access tier. (`DT/inputs.md:51–56`, `DT/tasks.md:22`, `otto/transitions.py:87–104`, `:226`, `:239–240`, `:258–260`, `otto/effects.py:299–314`, `Marketing/.github/workflows/otto-check.yml:6–16`)

**Impact.** Core would acquire two authentication, transport and recovery commitments before either has demonstrated reuse. An error or preview could expose a secret even if the success receipt is clean.

**Smallest fix.** Start with D3(c), or an optional adapter if there is a named maintainer. Reuse `Effect` and promote only the common behavior the implementations actually need. Keep ordinary check/list/show and fake-transport tests credential-free. Supply destination-scoped secrets only to an authorized live invocation. Test redaction on errors and redirects, and verify X access for the actual proof account before scheduling a live claim.

**Blocking:** yes

**12. Marketing’s mixed live/dry-run acceptance case cannot prove a two-channel launch**

**What is wrong.** DT-6 requires both posts, links and an active campaign, while D4 recommends live Discord and simulated X. Otto’s `dry_run` applies to the entire transition. Marketing lists eight channels, all with placeholder handles, and no Discord channel. Its example campaign is proposed, has no linked work, and starts when the first explainer is posted. (`DT/plan.md:89–94`, `DT/tasks.md:24`, `otto/transitions.py:229–251`, `Marketing/channels/README.md:7–20`, `Marketing/campaigns/creators-share-samples.md:3–7`, `:24–28`)

**Impact.** Activating that campaign or recording a public X link after a simulation would create a false business record. Even with two live destinations, Discord could succeed on Friday and X fail. An unconditional Friday guard could then prevent recording the successful send on Saturday.

**Smallest fix.** Use a disposable campaign, piece and destination records. Prove the full two-channel command with fake transports and an injected clock. Prove the approved Discord transport separately on its scratch destination. Record only confirmed sends, activate only when the declared required sends are confirmed, and distinguish reconciliation of an earlier send from permission for a new send. Test the Friday-to-Saturday partial failure and preserve the actual campaign.

**Blocking:** yes

**13. There is no Marketing `piece post` command to replace**

**What is wrong.** Marketing registers a relationship reader, three persistent checks and generated views. `scripts/workspace.py` explicitly says it never posts. The piece owns its Posts rows; the campaign’s list is generated. DT-6 calls `piece post` a replacement and DT-1 asks that every Marketing rule map into the transition vocabulary. (`DT/plan.md:37`, `DT/tasks.md:18`, `:24`, `Marketing/scripts/workspace.py:3–16`, `:214–225`, `:312–340`, `Marketing/otto.toml:81–91`, `Marketing/campaigns/README.md:3–11`)

**Impact.** Removing a persistent check would let hand edits bypass validation. Updating only the campaign could leave the piece, generated calendar and CI inconsistent. A second publishing command also expands the owner’s campaign-launch example.

**Smallest fix.** Keep readers, CI checks and views in place. Reuse their validation where appropriate. Have launch record the selected piece’s confirmed post and refresh affected views. Defer a separately exposed `piece post` unless a distinct user journey needs it. Test a hand-edited invalid record still fails `otto check`.

**Blocking:** yes

**14. The public contract and backward compatibility need an explicit change**

**What is wrong.** The existing contract explicitly excludes execution and transitions and says declaration reads do not contact providers or modify records. DT-1 writes a project-local `contract.md`; no implementation card owns the promised amendment to `docs/contract.md`. The current CLI accepts any registered token as the name, so `list` and `show` can already be workspace transition names. Existing configuration accepts `[transitions].register` and requires an adapter for that form. (`DT/plan.md:21–22`, `DT/plan.md:83`, `DT/tasks.md:18–22`, `docs/contract.md:16`, `otto/config.py:766–771`, `otto/cli.py:55–59`, `otto/transitions.py:34–36`, `:173–192`)

**Impact.** Discovery could shadow an existing command, invoke trusted callbacks during inspection, or force Python into the configuration-only starter. A malformed unrelated declaration could affect existing callers in an unspecified way.

**Smallest fix.** Assign the public contract amendment to DT-2. Make file discovery opt-in, define coexistence and duplicate-name behavior, preserve an invocation path for legacy `list`/`show` commands, and keep discovery and structural validation free of runtime probes. Test legacy-only, declaration-only, mixed, absent-folder, malformed and out-of-root inputs. Otto’s configured pipeline inventory provides a precedent. (`otto/pipelines.py:318–341`)

**Blocking:** yes

**15. Unchanged behavioral assertions are valuable but insufficient for migration parity**

**What is wrong.** The planning tests import `register_dev_transitions` and call `run_transition` with a synthetic workspace. Other tests import private format constants and `_dev_section`. The workflow tests exercise Otto invocation with fake GitHub transport. Dev’s user-facing CLI separately maps two-word verbs and maps `manager launch` to `plan-claim`. The public interface also has repeated `--pr` and `--range` arguments, choices and boolean cleanup flags. (`DT/tasks.md:23`, `Dev/scripts/test_dev_transitions.py:13–15`, `:71–77`, `:382–417`, `:442–459`, `:508–511`, `:1530`, `Dev/scripts/astrid_dev.py:24–44`, `Dev/docs/workflow-transitions.md:13–23`)

**Impact.** Assertions can remain green while the consumer wrapper, alias, argument parsing or declaration discovery is broken. Keeping unused Python just to satisfy private imports would also defeat the migration.

**Smallest fix.** Freeze the behavioral assertions at the landed SHA and review fixture rewiring explicitly. Add installed-candidate smoke tests through both Otto and `scripts/astrid_dev.py`, covering the alias, argument errors, dry-run, exit status, receipts and a restart. Demonstrate that a fixture declaration change changes behavior through those entry points and that the retired Python registration cannot supply the result. The pin belongs in `otto.toml`; `env/otto-setup.sh` already reads it there. (`Dev/env/otto-setup.sh:4–15`)

**Blocking:** yes

**16. The fresh-agent proof skips discovery and conflates rehearsal with execution**

**What is wrong.** DT-7 hands the agent the guide and asks for actor/judge proof of a working command. Otto’s actor is explicitly instructed to describe what it would do, and its judge evaluates that report. The current starter directs agents to a package locator. Foundation separately owns installed guidance discovery. (`DT/tasks.md:25`, `otto/agent_tests.py:188–199`, `:266–271`, `otto/starter/agent/start.md:20–30`, `dev/projects/complete-workspace-foundation/tasks.md:19`)

**Impact.** A weaker agent can pass a rehearsal without finding the guide from the front door, producing valid TOML, understanding a refusal, or recognizing when human approval is needed.

**Smallest fix.** Give a fresh low-cost actor only the installed starter and a small unfamiliar workspace using its own record names. Have it produce the declaration and respond to a refusal. Run that exact artifact in a disposable workspace for check, preview, apply and retry. Include two independently missing items, actionable source/rule locations, and an attempted action beyond the recorded authority. Keep the actor judgment and execution receipts as distinct evidence.

**Blocking:** yes

**17. The release comes before review of the integrated implementation**

**What is wrong.** RS1 reviews a paper contract. The plan then tags Otto before either consumer trial, before DT-7’s packaged guidance, and before R. An immutable release cannot contain guidance added later. The stated sequence also disagrees with the task graph: DT-3 depends on DT-2, while DT-7 has no DT-5/DT-6 dependency. (`DT/plan.md:57–68`, `DT/plan.md:81–85`, `DT/tasks.md:7`, `:19–26`, `dev/releases/workspace-delivery.md:49–52`)

**Impact.** The first real discovery, migration or partial-post defect would arrive after publication. The proposed parallel schedule understates the integration work and leaves no owner for a corrective release or consumer recovery.

**Smallest fix.** Keep RS1 plus one R. Give RS1 the minimal contract and two worked declarations. Build an installable candidate with guidance, run the existing-Dev and Marketing fixture migrations against it, then use R on that exact integrated candidate before tagging. After the separately authorized tag, verify the published identity, pin consumers, repeat smoke/adoption checks, and retain the previous compatible pin and declaration state for recovery. A product defect returns to its owner and requires a successor candidate. No standing third review is needed.

**Blocking:** yes

**18. Six days is an unsupported estimate for the written scope**

**What is wrong.** The estimate assigns three days to the Otto layer and both providers and half a day to Marketing. It gives no explicit allowance for candidate packaging, correcting consumer fixtures, guidance rehearsal, failure recovery, review fixes or owner-gated live proof. DT-1 must inventory all Dev transitions, Marketing rules and planned RD-4 invariants before the boundary is known. (`DT/plan.md:11–13`, `DT/tasks.md:18–26`, `Dev/plans/117-workflow-cli/tasks.md:20–36`)

**Impact.** The estimate makes a data-file conversion look like the dominant work. Exact-evidence preservation and safe external effects are the larger uncertainties. Waiting for upstream landing, credentials, approval and Friday also affects elapsed time independently of engineering effort.

**Smallest fix.** Treat 5–8 days as provisional for a smaller first slice. Estimate one Dev command with real evidence and one Marketing launch with interrupted-post recovery against the same candidate, then estimate the remaining command families from the callbacks that actually remain. Show engineering effort and external waits separately.

**Blocking:** no

**19. The evidence record overstates what was verified**

**What is wrong.** The inputs attribute multiple requirements to issue summaries and say Otto has no primitive that “reads a declaration.” Otto already reads TOML pipeline declarations and an explicit Python transition-registration declaration. The missing feature is a configuration-only **command body**. The 1 December critique, five issue bodies and live service terms cannot all be independently verified from the cited local summaries. The baseline commit declares version `0.3.0`, but the supplied local Otto checkout has no `v0.3.0` tag ref to verify independently. (`DT/inputs.md:15–20`, `DT/inputs.md:64–69`, `DT/sense-check-request.md:17–25`, `otto/transitions.py:173–181`, `otto/pipelines.py:318–341`, baseline `otto/__init__.py:3`)

**Impact.** Requirements inferred from planning history can be mistaken for observed engine behavior, independently verified publication, or an accepted commitment by another project.

**Smallest fix.** Narrow the negative claim. Label direct code observations, upstream ledger dispositions, owner-reported decisions and unverified external references separately. Recheck the latter at the authorized dispatch or publication gate.

**Blocking:** no

## What is sound

The owner’s two examples justify testing a shared declaration facility. One opt-in file per command is a reasonable D1 default. Otto already supplies guard aggregation, effect preflight, dry-run, confirmed receipt items and explicit Python registration. Those are sound foundations for a small loader. (`DT/inputs.md:7–11`, `otto/transitions.py:195–263`)

The strongest acceptance evidence would be the same installed candidate running both consumers, preserving Dev’s exact refusals and recovering from an interrupted Marketing send without repeating it. The existing Dev assertions, Marketing’s exact-post approval rule, and two independent reviews at the contract and pre-publication boundaries are worth keeping. (`Dev/scripts/test_dev_transitions.py:746`, `:851`, `:1281`, `Marketing/agent/start.md:27–33`, `guidance/principles.md:15–19`)