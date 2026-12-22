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

## Owner decisions

- [x] 22 December 2026 — Hub owns the product. Use GitHub as the only durable app store. Use AWS transcription plus contextual rewriting. The later two-model instruction supersedes the Astra-only request.
- [x] 22 December 2026 — Proceed through private qualification. Stop before shipping until Peter explicitly authorizes the tested revision.

## Source identities

- Otto planning baseline `4c1c5c211429a2da6f0b23152d9c97c097db65ce`. Recheck [model routing](../../model-routing.yaml) and [comms work](https://github.com/banodoco/otto/pull/740) at start. A route declaration alone does not prove availability.
- Hub private handoff on branch `feature/otto-hub-chat`, under `app/reference/otto-chat/`. Pin the exact candidate before each review. Keep private links and host data on private surfaces.
- Current Astrid pin, checked during discovery, was `d0eb3775714513accd155825ba89aaab6acbc8ee`. Validate against the [live declaration](https://github.com/banodoco/astrid-dev/blob/main/otto.toml). Do not require a consumer upgrade to start.

## References

[Amazon Transcribe streaming](https://docs.aws.amazon.com/transcribe/latest/dg/streaming.html) · [Bedrock data retention](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) · [GitHub user attribution](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-with-a-github-app-on-behalf-of-a-user)
