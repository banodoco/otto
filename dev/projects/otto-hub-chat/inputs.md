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

## Owner decisions

- [x] 22 December 2026 — Hub owns the product. Use GitHub as the only durable app store. Use AWS transcription plus contextual rewriting. The later two-model instruction supersedes the Astra-only request.
- [x] 22 December 2026 — Proceed through private qualification. Stop before shipping until Peter explicitly authorizes the tested revision.

## Source identities

- Otto planning baseline `4c1c5c211429a2da6f0b23152d9c97c097db65ce`. Recheck [model routing](../../model-routing.yaml) and [comms work](https://github.com/banodoco/otto/pull/740) at start. A route declaration alone does not prove availability.
- Hub private handoff on branch `feature/otto-hub-chat`, under `app/reference/otto-chat/`. Pin the exact candidate before each review. Keep private links and host data on private surfaces.
- Current Astrid pin, checked during discovery, was `d0eb3775714513accd155825ba89aaab6acbc8ee`. Validate against the [live declaration](https://github.com/banodoco/astrid-dev/blob/main/otto.toml). Do not require a consumer upgrade to start.

## References

[Amazon Transcribe streaming](https://docs.aws.amazon.com/transcribe/latest/dg/streaming.html) · [Bedrock data retention](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) · [GitHub user attribution](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-with-a-github-app-on-behalf-of-a-user)
