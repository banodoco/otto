---
description: Run a live cloud battle-test at a fixed segment length, hand off between model providers on disk, checkpoint every milestone into $OMP_OUT, and promote every working local workaround into its owning pack.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager
---

# Supervise a battle-test

## When to use

A release candidate is being exercised on real remote hardware — an EC2 fleet worker, a Modal or attached GPU, a chain of jobs that spends real money and runs for hours — and that run has to survive a model provider session ending underneath it. Stand this workstream up before the first long segment is launched, beside [the scout procedure](scout-friction.md): the scout owns the friction ledger, this owns the run itself — segment length, provider hand-off, milestone checkpoints, and what happens to the workaround you built to get here.

Do not start it after the first failed resume. Nearly every loss it prevents is decided in the first ten minutes: how long a segment may run, which provider serves it, and where the state lives between segments.

## Outcome

One run whose artifacts and state outlived every provider switch: each segment inside its token-and-lease budget, every milestone uploaded to `$OMP_OUT` with its digest recorded, every hand-off made from disk rather than by replaying another provider's transcript, the friction ledger harvested on its own cadence, and every local workaround promoted into its real owning pack with red-first proof or explicitly declined by an owner. A later operator starts the next segment from the disk state alone, without reading the transcript.

## Inputs

The run brief and its acceptance criteria; host access to the machine the run leases, the lease or voucher that keeps it alive, and its `omp-job` / `omp-upload` / `omp-vertex` runner surface; the `$OMP_OUT` destination; the provider route table that names which model serves the run and which route `N` normalises the ledger; the live `frictions.md`; and the scratch directory the run is allowed to write into.

## Procedure

Run the six steps in order. Steps 1 to 4 repeat once per segment; step 5 closes each workaround as it appears; step 6 closes the run.

1. **Fix the segment length before the first launch.** A segment is one long-running job from launch to uploaded artifact, and its ceiling is the shortest of three budgets, not the run's ambition.

   - Cap a Vertex AI segment at 55 minutes. `omp-vertex` mints an OAuth access token with a ~60 minute lifetime and does not refresh it mid-session on a non-interactive run, so a segment that crosses the boundary dies with `Provider or client failure (exit 1)` and takes its un-uploaded artifacts with it. Leave the headroom: cap at 45 minutes when the segment also mixes CPU-heavy renders.
   - Keep the lease alive for the whole segment. Renew or heartbeat the host lease while the job runs, and keep the workspace's task state out of `reconciliation_required`: a machine-side lease that expires while a render or a download is still running reports a failure for a job that is still producing valid output. Recover the artifact from the attempt directory and cancel the task rather than re-running the segment.
   - Write the segment's budget into the run brief, so the next operator inherits the cap instead of rediscovering it.

2. **Hand off between providers on disk, never through a transcript.** A provider switch and a multi-hour chain are both hand-offs, and both are state transfers, not continuations.

   - Never chain `--resume-job` across providers. Replaying a JSONL transcript minted by one provider into a different one — `gcp-native/gemini-4-neon` transcripts replayed into Bedrock `aws/us.openai.gpt-6.3-astra`, in the run that produced this rule — dies `exit 1` before the first tool call does useful work, while a fresh session pointed at the same on-disk state starts immediately.
   - Make the hand-off an artefact: `STATE.md` with what is finished, what is in flight, the exact commands and their digests, plus the artifacts themselves. If it is not on disk it did not survive, and the next session must be able to start from those files alone.
   - Same-provider resume is still bounded. A resume is legitimate continuity inside one provider's budget and is the wrong tool for crossing a provider or a multi-hour chain; start a fresh session at those boundaries and keep the segment count visible on the ledger.

3. **Harvest frictions every 30 minutes on route `N`.** A live cloud battle-test produces frictions faster than a normal run, so its harvest cadence is 30 minutes rather than the scout's 30 to 60, and the harvest is the normalising pass only.

   - Hand the whole raw `frictions.md` to route `N` (DeepSeek) and ask for the ledger pass: normalise ids, reject duplicates and aliases, flag every entry whose root cause is still unknown. Ask for no fixes — a harvest that starts editing code stops being a harvest, and the run it was protecting loses its only cheap reader.
   - Run the harvest inside the run's own loop, not at the end of the day. Route `N` is fast and cheap enough to read the file while the next segment runs, and that is the whole reason the cadence is affordable.
   - Keep the raw entries and their evidence untouched; see [the friction log](../references/friction-log.md) for the fields a harvest may rewrite, and route the entries themselves with [the routing matrix](../references/routing-matrix.md).

4. **Checkpoint every milestone into `$OMP_OUT` as it lands.** The runner returns `1` immediately on a non-zero exit and does not flush `$OMP_OUT` when it does, so anything not already uploaded at the moment of the failure is lost — unlike a timeout, which does flush.

   - `omp-upload <file>` at each milestone, immediately after the artifact is created and verified, rather than once at the end of the job. A run that reaches minute 74 and dies has produced nothing that a later reader can check.
   - Record beside each upload the file, its SHA-256 and the command that produced it, in `STATE.md` and on the ledger entry. The digest is what lets the next session trust the artefact without re-running the segment.
   - Mirror the run's log and state into `$OMP_OUT` too, and never let `$OMP_OUT` be the only copy of something you cannot regenerate.

5. **Promote every working workaround into its owning pack (mandatory).** When the battle-test builds a local script to survive a missing or broken product primitive — `audio_bounce.py` for a Chromium-free partial-range audio bounce, `audio_listen.py` for multimodal audio QA with objective DSP telemetry, a render flag, a pin bump — the run is not finished when it goes green. A workaround that stays in the scratch directory is a private fix: the next run pays for it again, and the product still cannot do the thing this run just proved it must.

   - Promote it into the pack or repository that owns the primitive, with red-first proof: the failing test or command captured against the base commit, then green. Name the branch and the commit in the request.
   - Submit it through the release contribution workstream — for Astrid, [release-contribution.md](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/release-contribution.md) — and state there what it does not touch.
   - If the owning pack is fenced, file the request with its evidence against the lane's owner instead of patching around the fence, exactly as [the routing matrix](../references/routing-matrix.md) requires.
   - If no pack owns the primitive yet, record it on the ledger as a new-project entry with the one sentence that says why the existing homes could not take it. A workaround with no owner is a recorded gap, never a dropped file.
   - Never promote something that is only correct as an operator step. A pin bump, an environment export or a paid-call approval is recorded as an operator pin and stays out of the tree.

6. **Close the run from the disk state, not from the transcript.** Finish the segment, upload the last milestone, and write the closing summary into `STATE.md` and onto the ledger: what ran, what was proven, what was promoted, what was refused and what is waiting for the next harvest. Termination reason, provider, lease state and segment count belong in that summary, because the next reader is deciding whether to trust the artifacts and whether to resume or restart.

## Completion

Every segment stayed inside its cap and ended with its milestone uploaded to `$OMP_OUT` and its digest recorded; the run's state and artifacts live on disk and were restored from there at least once; no hand-off between providers or across a multi-hour chain used a resumed transcript, and each fresh session started from `STATE.md` alone; the ledger was harvested on the 30-minute cadence with its unknown root causes flagged; and every local workaround is either a red-first contribution on its owning pack, a filed request against a fenced lane, or a recorded new-project entry with its reason. `STATE.md` names the next segment's provider, its budget and the exact command to start it.
