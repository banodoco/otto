# Declared transitions

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-declared-transitions; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (active)
<!-- block:delivery-links:end -->

**Project:** Declared transitions

**Goal:** Any Otto workspace declares its guarded commands as configuration over Otto's transition engine: what must be true, what changes, what is sent. Workspace Python is kept only for genuinely local named rules. astrid-dev's workflow commands and an Astrid Marketing campaign launch both run that way on one released Otto.

**Status:** active

**Owner:** `transitions-dispatch-manager`, the transitions-and-dispatch lane's manager, under `transitions-dispatch-orchestrator`

**Estimate:** Provisional 5–8 engineering days for the first slice: the contract, declaration bodies, one astrid-dev command family and the Marketing launch, all against one integrated candidate. The remaining astrid-dev commands are re-estimated after DT-5 from the callbacks that actually remain. External waits are separate from effort: Plan 117 landing, the owner's approvals, a Friday, and credentials.

**Waiting on:** astrid-dev's Release 18 / 19 Lead landing the three remaining astrid-dev rows — DT-M3 (live half), DT-7.1 and DT-8 — inside astrid-dev as astrid-dev pull requests, per the owner's 20 December 2026 ruling ([#628](https://github.com/banodoco/otto/pull/628)); no astrid-dev release holds these rows any more — `release-18-lead` released Release 18 custody of all four lane rows on 26 December 2026 ([astrid-dev#6098/8085010442](https://github.com/banodoco/astrid-dev/issues/6098#issuecomment-8085010442), Option (2) formal deferral: no R18 PR, holder or ETA, and no silent transfer to Release 19) and R19 declined, so the handover now waits on [astrid-dev#5476](https://github.com/banodoco/astrid-dev/issues/5476) (`SW-9`/`AD-1`) or [astrid-dev#6069](https://github.com/banodoco/astrid-dev/issues/6069) for a post-R18 pickup, pending a fresh `@peteromallet` Owner scheduling decision. The [dispatch mechanism](../../releases/dispatch-mechanism.md) release launched 10 December 2026 and every other Otto-side row in this pack is merged; DT-1 ran natively on route S via AWS Bedrock `aws/us.openai.gpt-6.3-astra` (N build cards as Modal DeepSeek workers; X/S cards and reviews natively on EC2, `dev/model-routing.yaml`). Cross-project waits are on specific cards landing on main, listed in the [release's joins](../../releases/dispatch-mechanism.md#joins-between-lanes).

## Outcome and scope

Otto v0.3.0 already checks guards before any effect, preflights every effect, supports dry-run and returns a receipt. A workspace registers each transition as a Python `Transition` through `[transitions].register`. Otto also already reads TOML declarations for pipelines. What is missing is a **configuration-only command body**: arguments bound to records, references to registered checks and rules, ordinary record effects, and the recording of a confirmed send. Without it, astrid-dev wrote its eleven command registrations as Python callbacks, and every new workspace would do the same.

**Included:**

- **Declaration bodies, opt-in.** One file per command in a configured folder (D1: `transitions/*.toml`). Each declares:
  - its arguments, and how each binds to a record or a uniquely keyed table row;
  - the recorded role allowed to run it;
  - guards: built-ins, registered checks by name, or named local rules;
  - effects: built-ins, named local effects, and the binding of a confirmed effect result (an issue number or post URL) into a record by stable identity.

  There is no expression language. Discovery and structural validation never contact a provider, never modify records and never run callbacks. Declarations and legacy `[transitions].register` coexist, with defined duplicate-name behaviour and a preserved way to invoke legacy commands named `list` or `show`. The public `docs/contract.md` is amended to match.
- **Typed refusals and a shared state reader** (amendment, 7 December 2026; see [inputs](inputs.md#amendment-7-december-2026)). Today a guard returns plain strings and any string refuses. The contract adds:
  - **gates,** which refuse: what protects real work, such as the holder, the exact commit or a green proof on it;
  - **decisions,** which refuse and name the role that decides and the exact step that clears them;
  - **fixes,** which are form problems the command repairs itself as an ordinary effect. A fix shows in the dry run and never refuses.

  A gate may name the recorded decisions that satisfy it (a ruling of no new failures against a base run, a forward-merge's run standing for the proof, a known-red entry), so a new exception is a declared decision rather than new code. The holder gate compares actors, a role plus its session resolved in one place, never a mailbox name against a session id ([task dispatch and flow](../task-dispatch-and-flow/plan.md), items 4 and 6; astrid-dev [#3684](https://github.com/banodoco/astrid-dev/pull/3684)).

  A refusal lists every gate and decision in one pass, grouped by the role that acts. A plain string stays a gate, so existing registrations keep working.

  The second addition is a **state reader:** a named local reader that a declaration binds once per invocation, with its result passed to every guard and effect. Card state is derived from what the tool and the host already hold (board markers, branch tips, proof runs on an exact commit), not parsed from a table cell. Table cells become output only.
- **Named local rules.** One workspace-local registration contract on the existing trusted module provides named predicates and effects that a declaration calls. Arbitrary import paths and shell fragments stay out of command files. This is where astrid-dev keeps its policy: evidence readers, the closed line, verdict-to-finding rules, release carry, role parsing and runner-specific proof.
- **A minimal set of built-ins,** each admitted by DT-1 with its source and a concrete failure or second use:
  - record status and fields;
  - uniquely keyed rows;
  - set-field, append-row and tick;
  - Otto's existing board issue and comment effects;
  - view refresh through registered views.

  A time guard such as `weekday` or `date-window` is admitted only with that justification; otherwise it stays a Marketing rule.
- **A safe-send contract for outbound effects.** This is a generic helper, not provider adapters in core. Each send has:
  - a stable operation identity bound to its exact content and target;
  - a single writer, or the provider's own idempotency where it has one;
  - a confirmed lookup, or an explicit reconciliation path.

  An unknown outcome stops any automatic resend. Credentials come from destination-scoped secrets, available only to an authorized live invocation, and are redacted in errors and redirects. Provider adapters (Discord, X) start in Marketing, built on the existing `Effect` interface (D3).
- **Publication consent bound to the exact item.** A live send is checked again just before sending, against the owner's recorded approval of the exact content and version, the channel and account, and the permitted poster.
- **Consumer trials against one installable candidate,** before any tag:
  - **astrid-dev:** `task claim`, `task close` and `task accept` together, on astrid-dev `main` at dispatch, sharing one state reader. Behavioural assertions are frozen by outcome (status, effects, and each refusal's kind and role), not by message text. Smoke tests run through `otto` and `scripts/astrid_dev.py`, with proof that the retired Python cannot supply the result;
  - **Marketing:** `campaign-launch`, on disposable records, with fake two-channel transports, an injected clock, partial-failure recovery and a separate live scratch Discord send.
- **Guidance and a discovery proof.** A "declare a command" page, reachable from the installed starter. A fresh low-cost actor writes a declaration from the front door, and that exact file is then executed. The actor's judgement and the execution receipts are kept as separate evidence.
- **Live record migration (DT-M1/M2/M3).** The records already written are migrated, not just the code:
  - every live card's record shapes are inventoried;
  - the new readers run in shadow beside the old code on every live card;
  - legacy shapes are either read as they are or normalised by one reviewed, idempotent effect;
  - the cutover happens with the cards in flight listed, and is re-checked afterwards with a tested revert.
- **Publication and adoption, then the rest of astrid-dev:**
  - R reviews the integrated candidate;
  - the owner tags it;
  - both consumers pin it, re-run their smoke tests and keep a recovery pin;
  - astrid-dev's remaining commands migrate on a re-estimate.

**Not included:**

- An expression or conditional language.
- Provider adapters in Otto core: they are promoted later only on proven reuse.
- A scheduler (a CI cron example only).
- Session authentication.
- Concurrency within one checkout (astrid-dev #2619).
- A Marketing `piece post` command: Marketing posts nothing today, and its checks and views stay.
- Any change to release-lane-delivery's scope or critical path (D2).
- Granting posting authority.

## Existing work and decision

On 1 December an independent critique advised against declarative transitions while astrid-dev was the only consumer. The owner has now set the goal with two consumers: astrid-dev, and Marketing's launch. The 2 December Astra sense check ([report](evidence/sense-check.md), HOLD with 19 findings) kept the core idea of a fixed parameterised vocabulary plus named local rules, but narrowed it in three ways:

- **Policy stays local.** Otto gains the bindings that actually remove Python, not astrid-dev's policy.
- **Sends are safe.** Outbound effects carry an exact-item consent and idempotence contract.
- **Review before publication.** The integrated candidate is reviewed before any tag.

Every finding was accepted; see [dispositions](inputs.md#sense-check-dispositions).

## Sequence and readiness

1. **DT-1, inventory and contract.** Read-only. DT-M1 inventories live record shapes after it.
2. **RS1,** reviewing the contract and the two worked declarations.
3. **DT-2** builds declaration bodies, bindings and named rules. DT-3a (admitted built-ins), DT-3b (the safe-send helper) and DT-4 (guidance and discovery) then run in parallel on disjoint scopes.
4. **DT-5 and DT-6** run in parallel against the same installable candidate. DT-M2 compares the DT-5 reader in shadow beside the retired code and prepares any normalisation dry run.
5. **R** reviews that exact integrated candidate and DT-M2's zero-difference shadow evidence, before any live cutover.
6. **DT-7: publication and adoption,** after the owner's tag. DT-M3 then performs the live cutover and its 24-hour recheck with a tested revert.
7. **DT-8: the remaining astrid-dev commands,** split into one N row per family after re-estimation. **Overlap with the [software development template](../software-development-template/plan.md), recorded 5 December 2026:** SW-2 ships the generic lifecycle commands (project new, ready, claim, complete and move; task claim and close; review start and verdict) in the template, and SW-9 moves astrid-dev onto them in one cutover shared with DT-5/7/8. If the owner settles the template's D1 as recommended, DT-8 keeps only astrid-dev's local command families, and declared transitions stays the engine, the `task close` trial and the Marketing launch.

A product defect found by a consumer goes back to its owning card and produces a successor candidate. See [tasks](tasks.md).

Recording this plan authorizes no implementation, release, post or repository change.

## Interfaces and handoff

**Consumes:**

- Otto `v0.3.0` (`2c444949`): `otto/transitions.py`, `otto/effects.py`, `otto/pipelines.py` (the TOML declaration precedent) and `docs/contract.md`;
- astrid-dev Plan 117, at the landed `main` SHA recorded at DT-5 dispatch, with its open, closed and declined finding dispositions;
- Astrid Marketing `main`: its records, checks, views and approval rules.

**Produces:**

- the amended public contract, the declaration loader and named-rule contract, the built-ins and the safe-send helper, in a reviewed and released Otto;
- both consumers pinned to it, each with a recovery pin;
- an inventory showing which astrid-dev callbacks were retained, reused, moved or deleted.

release-lane-delivery may adopt the facility for a specific shared operation if its RD-1 or RD-4 owners identify one. That is their decision, not a dependency created here.

## Completion

1. **A fresh agent can declare a command.** Given only an installed starter and a small unfamiliar workspace, a low-cost actor finds the guide and writes a declaration. That exact file then passes `otto check`, previews, applies once, does nothing on retry, and refuses with two independently missing items named, each with its source or rule location. An action beyond the recorded authority is refused.
2. **astrid-dev `task claim`, `task close` and `task accept` run from declarations** on astrid-dev `main` at dispatch, over one shared state reader:
   - the behavioural assertions are frozen by outcome, and only reviewed fixture plumbing changes;
   - a refusal names every gate and decision in one pass, with the role and step for each, and a form problem is fixed by the command, not refused;
   - smoke tests pass through both entry points, covering the alias, argument errors, dry-run, exit status, receipts and a restart;
   - changing the declaration changes behaviour;
   - the retired registration cannot supply the result;
   - the inventory reports transition-only Python, declaration size and newly maintained Otto code separately.

   Acceptance is preserved behaviour and fewer duplicated rules, not a line-count target.
3. **astrid-dev's live records survive the cutover (DT-M1/M2/M3):**
   - an inventory of every live card's record shape, reproducible by command;
   - a shadow comparison of the old and new readers on every live card (closed, holder, dependency satisfied), with zero unexplained differences before cutover and again 24 hours after;
   - any normalisation applied by one idempotent effect whose dry run the Lead reviewed, with no record edited by hand;
   - the cards in flight at cutover listed and each closed or resumed afterwards, and one revert to the previous pin rehearsed.
4. **Marketing `campaign-launch`, on disposable records:**
   - it refuses with zero sends on a non-Friday, with no approval, on a placeholder handle, with changed copy, a changed destination or poster, and with withdrawn approval;
   - with fake transports it confirms both sends, records them on the piece's Posts rows, refreshes views, and activates only once every required send is confirmed;
   - a partial failure (Discord sent, X failed) reconciles on Saturday without a new send;
   - a lost acknowledgement, a restart before the record write and two independent callers never double-send;
   - one owner-approved live send to a scratch Discord destination succeeds. Amended by the owner on 15 December: no live send is made for 0.5.0, which makes no live-send claim, and this proof is deferred until a workspace needs outbound sends ([#174, 7736181118](https://github.com/banodoco/otto/issues/174#issuecomment-7736181118));
   - a hand-edited invalid record still fails `otto check`.
5. **Release and adoption:** R accepts the integrated candidate, or closes at its limit with blocking rows done. After the owner's tag, the published identity is verified, both consumers pin it and re-run their smoke tests, and the previous pin stays available for recovery.

**Limits:**

- identity is recorded, not authenticated;
- no concurrency safety within one checkout;
- outbound sends are proven only on the named scratch destination;
- the remaining astrid-dev commands are covered by DT-8's own proof.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
