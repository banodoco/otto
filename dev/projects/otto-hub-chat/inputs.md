# Inputs — Otto Hub Chat

[Plan](plan.md) · [Tasks](tasks.md) · [Lead board](https://github.com/banodoco/otto/issues/174)

## Planning evidence

**Scope decision:** Peter, 22 December 2026. Preserve the accepted simple card and chat prototype in Otto Hub. Use GitHub alone for durable app data, AWS for speech and contextual rewriting, and Railway for private qualification. One Otto-led lane owns the work through testing. Peter reserves shipping.

**Prior art:** Hub channel records already map portfolio contacts. Workspace summaries can lag. [Astrid roster](https://github.com/banodoco/astrid-dev/blob/main/scripts/boards.py) discovers open boards and recent posters. [Release 19](https://github.com/banodoco/astrid-dev/blob/main/releases/19.md) and its briefs identify responsible roles. [Plan 24](https://github.com/banodoco/astrid-dev/issues/5168) opened without a manager. Recent posting is distinct from assignment and reachability. [A real exchange](https://github.com/banodoco/astrid-dev/issues/5476#issuecomment-7932784400) uses a native comment ID for reply correlation. Verify both logical and native IDs. Check the installed pin before depending on an Otto interface.

**Approach:** A stateless Hub application reads GitHub on demand with bounded, disposable caching and reconciles after reconnect. Existing boards receive addressed requests where visibility permits. An explicit private GitHub route requires a tested receiver. No public fallback. Use short-lived authenticated sessions, narrowly scoped access, verified account and authorized route checks. Protect drafts and exclude untrusted board content from instructions.

**Challenge:** Both models inspect the whole path, including the private design where available. Stress the wrong-recipient case, GitHub-only recovery, realistic owner attribution, agent wake, transcription quality, meaning drift, no new authority and deployment isolation. Ask what can be removed. The app must remain useful if a model, hook or host is unavailable.

**Proof and limits:** Link each finding to a disposition, changed task or test and evidence. Keep private details in Hub. Record failed probes and missing permissions honestly. Verify AWS credit applicability, regional model access, service retention and logging settings before sending private material. Streaming removes the need for application-owned audio files. Do not promise zero provider retention.

**Review rounds:** Peter requested Claude Opus 5.6 (only if unavailable, Claude Opus 5.5) and GPT-6.3 Astra on the same baseline before implementation. RS1 and RS2 record those two perspectives in order. Collect blind reads before sharing conclusions. Record actual served model, route, fallback reason, revision, receipt, findings and action. No unrequested substitute. Resolve blocking findings with evidence.

**Run start:** Owner direction on 22 December 2026 is to start the two checks now, incorporate the results and drive implementation and testing in one lane. Lead to record holder, lane, scope, source pins, available grants and start evidence. Keep existing access, cost and operational limits. Escalate any missing authorization. Testing does not lift the shipping hold.

## Reconciled findings (HC-2)

Two independent read-only checks ran on the frozen baseline before coding — RS1 (route `T`) and RS2 (route `plan_judgment`) — and both returned `HOLD`. Their verdicts, receipts and the full reconciled table are held in the run's private record; the owner asked for both before implementation, and neither was weakened by the review. Each finding below is adopted into a task and its test, or carries a reasoned disposition.

| Finding | Disposition (change) | Proved by |
| --- | --- | --- |
| D1 Owner-post wake and self-filter | Build a private per-route matrix (Chairman + one Lead + Quick chats) and a live owner-attributed probe as HC-2's exit gate; never weaken self-filtering; separate the host login when it is shared with the owner | HC-3 and the live probe |
| D2 Chairman receiver and canonical envelope | Emit the full canonical envelope; block Send when the route, run or mailbox is unresolved; validate with the recipient's pinned parser; show the Chairman unverified until a live pickup passes | HC-4 |
| D3 Verified role reply predicate | One server-side predicate (allowed account id + run + `from` role + owner `to` + unedited) across chat, preview, search and rewrite context | HC-4; owner policy below |
| D4 Reply correlation and wake reply authority | Accept both the logical UUID and the same-chain native comment id with `ANSWER`/`DECISION`/`DONE`; never close a turn on an uncorrelated reply or an ACK; verify a woken role may reply | HC-4 |
| D5 Private-to-public rewrite leakage | Bind a draft to a server-validated destination snapshot (live visibility, never a `banodoco/` prefix); scope rewrite context to the selected conversation plus a visibility-cleared glossary; a destination change discards the rewrite and needs explicit confirmation for private→public | HC-4 / HC-5 |
| D6 Stateless ambiguous-write recovery | Browser-minted UUID bound to destination and body hash; no local SQLite store; on timeout scan GitHub by UUID and author; an inconclusive scan shows `delivery unknown` with no auto-retry; state HC-8's guarantee honestly | HC-4 |
| D7 Contact source precedence | Key conversations by `(repo, root_board, run, role)`; live accepted assignments beat stale summaries; a conflict disables Send and shows routing unavailable | HC-3 |
| D8 Semantic safety and injection guard | Delimited data-only turns to Bedrock with no tools; a deterministic post-rewrite check on numbers, units, negations, names and approval verbs; revert to the original and highlight on drift; text-only bypasses AWS | HC-5 |
| D9 Isolated staging and rollback | Separate staging credentials; an owner-only encrypted HttpOnly cookie; a staging test-board allowlist that excludes production; an instant write-disable kill switch; no transcript or token logging; verified region, retention and credit posture; a rollback rehearsal that notes irreversible GitHub effects | HC-7 |
| D10 Bounded pagination | Bound conditional pagination against the board reader's cap | HC-3 |
| D11 Explicit Stop/Cancel state machine | Model Stop and Cancel explicitly; drop local unread counts | HC-4a / HC-6 |
| D12 Adopted simplifications | A text-first Chairman-to-Lead vertical slice, a single resolver, no unread, presence or body search, refresh-on-open with polling, a request-scoped glossary, explicit conversation switching; record the Astra `plan_judgment` route note | HC-3–HC-6 |

Two items remain pending an owner or access decision, and neither blocks the unblocked contract and fixture work:

- **Shared-login display (D3).** Several roles currently post through one installation login. Recommended: display such replies labelled `account verified (bot), role claimed`, still filtered by exact board, run and assigned role, until per-role identities ship. Until the owner rules, the code keeps strict suppression for untrusted or ambiguous authors.
- **Live capabilities.** Hub write/PR access, AWS Transcribe and Bedrock staging credentials, and a private Railway staging project with user-to-server owner attribution are the three live capabilities still to be granted; HC-4 live, HC-5, HC-7 and HC-8 wait on them.

## Quick chats and worker continuity

Peter added project-free chats on 22 December after the [Lead's original review baseline](https://github.com/banodoco/otto/issues/174#issuecomment-7936722788). Keep this in the [same lane](https://github.com/banodoco/otto/issues/590#issuecomment-7936723963). Apply the reconciled findings and separately assess the added scope. The original receipts do not cover the new flow.

- Pin Quick chats below initiatives. No project, lane workflow or project-specific rules required. Allow optional instructions per thread. Retain normal access, spend and approval limits. A later project link is explicit and preserves the private thread.
- First deliberate send creates one private Hub issue. Cancel creates nothing. Continue both ways on that issue from GitHub or the app. Bind each thread separately. Handle partial creation, first comment and hook redelivery without a second logical request. Archive closes the issue and disables wake. Reopen preserves history and waits for a new request.
- [LaunchOnWake](../../../otto/wake.py) queues or launches with a real fleet observer, route and durable state. Unobservable jobs block launch. [Worker health](../../../otto/hosts/worker_health.py) treats missing heartbeats as a reason to investigate. Confirm takeover authority and fence the previous holder before replacement. Reuse the [EC2 backend](../../../otto/runtime/launch.py) and verify per-chat isolation and cleanup on AWS. Check the installed Hub pin and prove GitHub-backed coordination survives host loss before enabling. No second scheduler or durable app store.
- Idle workers checkpoint safe progress, release ownership and stop. A new approved message can wake a worker for the same issue. [Native resume](../../../otto/hosts/omp_controller.py) requires a trusted exact handoff, compatible session state and proof the predecessor stopped. Otherwise label the fresh session and reconstruct from verified GitHub history. Never upload raw runtime files. Reconcile unfinished actions before retrying. Do not equate transcript recovery with exact process resume.

## Bounded parallel work (HC-4c.2 slice 1)

Slice 1 of the runtime-and-allocation parallel-work request (`banodoco/otto#590` → `hc-4c.2`, evidence `#issuecomment-8189550994`) fixes two reproducible hub-chat consumer defects. Both are proved by a focused repro test that fails on the previous code and passes here, and both fail closed:

- **Stale `run` / mailbox is not actionable.** `read_next`'s literal coordinator check now carries the envelope's own `run` and recipient `to_session`, so a trusted worker `REQUEST` for a prior run or prior mailbox reads as `context` (skipped, never invoked). The verified-owner path and owner-only isolation are unchanged.
- **One unscoped job cannot hold two threads.** `FleetJobObserver.running_job` requires positive thread identity before a job may be reported as a Quick-chat thread's holder: a run-level row that names no thread is `JOB_UNKNOWN`, a correctly bound live worker still reads as running, and a genuinely empty slot still reads as free (not a blanket refusal). This keeps two sibling Quick chats independently launchable in one run.

Both fixes are offline-only: no new dependency, no second coordination store, no live fleet or network call in tests. Card row kept open; receipt in [tasks.md](tasks.md). [PR #1198](https://github.com/banodoco/otto/pull/1198).

## Bounded parallel work (HC-4c.5 slice 2)

Slice 2 of the runtime-and-allocation parallel-work request (`banodoco/otto#590` → `HC-4c.5`, evidence `#issuecomment-8189550994`) lands the **recoverable first send** offline, in the new `otto/runtime/quick_chat_open.py`, over an **injected** `CoordinationRef`/`GitCoordinationRef` seam. It closes the B2 finding (`otto chat open` cannot recover from issue creation alone) with a durable creation protocol:

- **Caller-stable operation id.** The same logical request maps to one id across retries and crashes; an edited draft or another caller nonce is a different logical request.
- **Durable creation intent written before the POST.** It is a third **named sub-document** (`quick_chat_open.json`) at the one coordination ref the runtime authority already writes (`refs/otto/coordination/document`), moved by the **same** `GitCoordinationRef`/`GitTreeCas` compare-and-swap — no second CAS implementation and no second coordination store. Its state (`reserved` → `posting` → `bound`) is what tells a safe retry from a blind one.
- **Operation marker in the initial issue body.** Recovery **enumerates the authorized repository's issues**, verifies the **marker and the creator**, persists `(repo_id, issue)` on the one authority and **reconstructs the route before claiming a seat**; **never recover by title**.
- **A lost POST response resolves to `unknown`** — not permission to POST again; zero matches where a POST was attempted **holds**, more than one **quarantines**, and unreadable state **fails closed**.

Proof (offline; every remote read is a real `git ls-remote`/`fetch`/`push` against a disposable local bare repository):

- `tests/test_quick_chat_open_b2.py` — the **B2 crash matrix**: a crash **before** the POST, **after** GitHub acceptance but before binding, **after** binding and **after** claim each recover to exactly **one logical request** (one issue, one seat); lost-POST → `unknown` (landing and non-landing); quarantine; never-by-title; fail-closed. Plus the **HC-4c.2** proof: two independent hosts with **empty local state** both recover the same coordination document through `GitCoordinationRef` over a **local bare Git remote** — one winning seat, no cross-talk, both named sub-documents on the one ref.
- `tests/test_github_authority.py` — the **HC-4c.4** offline rehearsal: verified owner `/otto` adoption → one worker → a plain owner follow-up (no `to:`) → a confirmed idle stop → a later reply **re-wakes**.
- `tests/test_quick_chat_wake.py` — two same-title threads in one run never share one job.

`python3 -B -m unittest tests.test_quick_chat_open_b2 tests.test_quick_chat_wake tests.test_unified_thread_contract tests.test_github_authority tests.test_fleet_observer` → `Ran 144 tests … OK`; on the base tip the same command is `FAILED (errors=1)` (`.test_quick_chat_open_b2` cannot import `otto.runtime.quick_chat_open`). Offline only: no live launch, network, spend or production cutover. **No completion ticks:** `HC-4c.2`, `HC-4c.4`, `HC-4c.5`, `HC-4a-R` and `HC-4c.6` stay open; receipt in [tasks.md](tasks.md). [PR #1224](https://github.com/banodoco/otto/pull/1224).

## Bounded parallel work (HC-4c CLI Git-CAS + HC-4c.4 wake rehearsal)

The runtime-and-allocation lane (`banodoco/otto#590`) extends [PR #1224](https://github.com/banodoco/otto/pull/1224) `e93002bd` (HC-4c.5 slice 2, the recoverable first send) with the two proofs it left out, over the released **P4-2a** adapter ([PR #1199](https://github.com/banodoco/otto/pull/1199) `267cdfa0`, ticked by [PR #1228](https://github.com/banodoco/otto/pull/1228) `36245a49`) and touching none of the files **#1222** (the replacement for **#1175**) reserves — `otto/cli/__init__.py`, `otto/runtime/quick_chat.py`, `otto/wake.py`, `tests/test_unified_thread_contract.py`:

- **The real CLI entry point over Git CAS.** `tests/test_quick_chat_cli_git_cas.py` drives `otto.cli.main(["chat", ...])` (parse argv exactly as the CLI does) with `OTTO_CHAT_COORDINATION_GIT` pointing at a disposable local bare Git remote: two **sequential** invocations of two empty-local-state hosts each read generation 0 and the second's conditional write is refused as a **stale generation** — the loser never displaces the winner, and this is a stale-generation refusal, **not** simultaneous contention; naming **both** `--coordination` and the Git remote is refused ("never both") with nothing written; the parent/child ref collision (`refs/otto/coordination` vs its child) is proved **read-only before any write**; the one ref carries both named sub-documents — the coordination document and `quick_chat_open.json` — with a duplicate first send recovering to exactly **one logical request**; and `otto chat take-over` fences the live coordinator seat in one compare-and-swap, reading the successor and the fenced predecessor back through a fresh `GitCoordinationRef` reader, while a terminal acting on the generation it read before the takeover is refused.
- **The wake beats beyond adoption.** The extended `tests/test_github_authority.py` adds a **bot echo reading as `context`** (never obeyed, never a re-wake) and a **stale coordinator takeover fenced** after the seat moves at the next generation; the extended `tests/test_quick_chat_wake.py` proves a **lost wake reconciles by the one appointment it minted** (never a re-baseline) and an **unobservable holder never starts a second daemon**.

What this adds beyond #1224's existing offline adoption test: #1224 proved the reader/adoption half (normalise and pick up a plain owner reply, idle-stop, re-wake) and the `open` operation in process; it did **not** drive the CLI entry point, did not prove the transport ambiguity or the ref collision through the real CLI, did not show the coordination document and the creation intent coexisting on one ref via the CLI, and did not cover the lost-wake/stale-takeover/no-second-daemon wake beats. Every remote read here is a real `git ls-remote`/`fetch`/`push` against a disposable local bare repository — offline only, no network, no live launch and no spend.

Proof (offline):

- `python3 -B -m unittest tests.test_quick_chat_cli_git_cas tests.test_quick_chat_wake tests.test_github_authority tests.test_p4_2a_coordination_cas tests.test_quick_chat_open_b2` → `Ran 103 tests … OK` (the five modules; the takeover case is `TakeOverOverBareGitTests`).

**No completion ticks:** `HC-4c.2` (integration still open against the released adapter), `HC-4c.4` (live relay adoption still the relay owner's, Stream B §R1 / [#853](https://github.com/banodoco/otto/issues/853)), `HC-4c.5` (live canary still open), `HC-4c.6` and `HC-4a-R` (the live gates) all stay open; receipt in [tasks.md](tasks.md).

## Stream B reconciliation (B1–B5, #850, P4-2 adapter)

**B1 — a separate Git ref is permissible; an independent custody implementation is not.** A distinct Git ref behind `CoordinationRef` respects Stream A's freeze **provided it is the canonical backing for that resource namespace**, not another source of truth. `otto/cli.py:983–987` currently wires `FileCoordinationRef` (independent machines cannot fence each other); `otto/coordination.py:255–271` already supplies Git CAS transport, and its document differs from `otto/runtime/github_authority.py:549–557`. **P4-2a released the production adapter, schema migration and authority cutover ([PR #1199](https://github.com/banodoco/otto/pull/1199) `267cdfa0`, records tick [PR #1228](https://github.com/banodoco/otto/pull/1228) `36245a49`); P4-2b stays gated on `P3 R` ([#175](https://github.com/banodoco/otto/issues/175)), per the supplier table [`p4-headless-runtime-and-relay-boundary/tasks.md`](../p4-headless-runtime-and-relay-boundary/tasks.md). `HC-4c.2` consumes the released P4-2a adapter and proves chat integration — it must not independently implement `GitHubCoordinationRef`.** No dual writable fallback; local files remain fixtures or disposable projections; thread, seat and lane namespaces are preserved.

**B2 — `otto chat open` cannot recover from issue creation alone.** GitHub alone is sufficient, **but only with a durable creation protocol**: a caller-stable operation ID, durable creation intent on the existing authority **before** POST, and an operation marker in the initial issue body; recovery enumerates the repository's issues, verifies the marker and creator, then persists `(repo_id, issue)` and reconstructs the route before claiming a seat. A lost POST response is **unknown**, not permission to POST again; zero inconclusive matches → reconcile/hold; multiple → quarantine; **never recover by title**. (`quick_chat.py:208–242` requires an existing, unambiguous route, which creation does not supply.) `HC-4c.5` lands this and the crash matrix.

**B3 — a distinct coordinator bot identity is required before the first live canary.** `from: coordinator` under the owner's login is unsafe: `otto/runtime/quick_chat.py:1116–1129` classifies the verified owner ID before routing, so a header cannot downgrade authenticated owner authority. Require a **distinct verified coordinator principal**, reject owner-credential reuse, validate `seen_through` immediately before consequential writes, and keep owner-only requests read-only. Two additional real failures fixed here: `personal-relay/otto_tools/board_wake.py:596–599` skips plain owner comments without `to:` (normalise verified owner comments on adopted threads **before** ordinary addressing filters), and `quick_chat.py:1128,1165` matches the route role rather than the coordinator seat (resolve the literal seat and prove worker questions reach it without waking the worker).

**B4 — P3-5 owns extraction; SP owns permission semantics.** **Reject `SP-1a`.** Stream A's [`P3-5`](../p3-strata-cli-and-pack-composition/tasks.md) remains the **single implementation owner** for extracting `ROLES`, `RANK`, `ASK_LEVEL` and the trusted defaults (`otto/permissions.py:117–131,724–759`); [`SP-1`](../standing-permissions/tasks.md) supplies policy invariants and acceptance fixtures, then hands off file custody. Named side approvers may receive an escalation but **cannot** acquire implicit approval or bypass the four gates; `deny`, `owner_only`, strict precedence and self-resolution restrictions are preserved; untrusted pack vocabulary cannot redefine rank or authorization.

**B5 — fix the wire contract once.** Adopt absent = unknown, `0` = never claimed, canonical decimal ≥1 for commands, nonnegative numeric `seen_through`, no literal `none`; reject unknown authoritative fields (legacy extras tolerated only in non-authoritative relay parsing). Use `STATUS` in generic prompts (`quick_chat.py:982`); preserve workspace `ACK` ([`dev/otto.toml`](../../otto.toml)); use `to: owner`, not a new message type. (#850's current diff is guidance-only; its ledger/cursor wording is adopted here as the one contract.)

**Relay-owner adoption and grants recorded.** The immediate relay reliability repairs (Stream B §R1) route **separately to the relay owner** alongside [#853](https://github.com/banodoco/otto/issues/853); the chat's relay **adoption** contract is `HC-4c.4`. Live grants recorded as outstanding: Hub write/PR access, AWS staging credentials, private Railway staging, and now a **distinct coordinator bot identity** (`HC-4c.6`). **Lane placement request recorded here, not hand-edited:** add the `includes-project` relationship for chat to [`runtime-and-allocation`](../../releases/organisations/briefs/runtime-and-allocation.md) **only after Lead acceptance**, preserving [#590](https://github.com/banodoco/otto/issues/590)'s external-repository and compute restrictions (do **not** hand-edit the generated `plan.md:5`).

## Owner decisions

- [x] 22 December 2026 — Hub owns the product. Use GitHub as the only durable app store. Use AWS transcription plus contextual rewriting. The later two-model instruction supersedes the Astra-only request.
- [x] 22 December 2026 — Proceed through private qualification. Stop before shipping until Peter explicitly authorizes the tested revision.

## Source identities

- Otto planning baseline `4c1c5c211429a2da6f0b23152d9c97c097db65ce`. Recheck [model routing](../../model-routing.yaml) and [comms work](https://github.com/banodoco/otto/pull/740) at start. A route declaration alone does not prove availability.
- Hub private handoff on branch `feature/otto-hub-chat`, under `app/reference/otto-chat/`. Pin the exact candidate before each review. Keep private links and host data on private surfaces.
- Current Astrid pin, checked during discovery, was `d0eb3775714513accd155825ba89aaab6acbc8ee`. Validate against the [live declaration](https://github.com/banodoco/astrid-dev/blob/main/otto.toml). Do not require a consumer upgrade to start.

## References

[Amazon Transcribe streaming](https://docs.aws.amazon.com/transcribe/latest/dg/streaming.html) · [Bedrock data retention](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) · [GitHub user attribution](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-with-a-github-app-on-behalf-of-a-user)
