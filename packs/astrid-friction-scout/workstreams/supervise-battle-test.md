---
description: Run live cloud battle-tests at a fixed segment length, hold every deployed agent to the four-step tooling escalation ladder, hand off on disk, roll frictions up across parallel projects, and promote every workaround.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager
---

# Supervise a battle-test

## When to use

A release candidate is being exercised on real remote hardware — an EC2 fleet worker, a Modal or attached GPU, a chain of jobs that spends real money and runs for hours — and that run has to survive a model provider session ending underneath it. Stand this workstream up before the first long segment is launched, beside [the scout procedure](scout-friction.md): the scout owns the friction ledger, this owns the run itself — segment length, the deployed agent's escalation ladder, provider hand-off, milestone checkpoints, and how four or five parallel projects roll their frictions up into one backlog instead of five.

Do not start it after the first failed resume. Nearly every loss it prevents is decided in the first ten minutes: how long a segment may run, which provider serves it, where the state lives between segments, and which rung of the ladder the deployed agent may reach for before it writes a script.

## Outcome

One run per project whose artifacts and state outlived every provider switch, and four or five of them in flight without sharing a state directory or filing one friction five times: each segment inside its token-and-lease budget, every deployed agent working the four-step escalation ladder and reflecting into a log it uploads as it grows, every milestone in `$OMP_OUT` with its digest recorded, every hand-off made from disk rather than by replaying another provider's transcript, the ledger harvested on its own cadence with the frictions of every parallel project rolled up by root cause, and every local workaround promoted into its real owning pack with red-first proof or explicitly declined by an owner. A later operator starts the next segment from the disk state alone, without reading the transcript.

## Inputs

The run brief, generated from [the battle-test brief template](../references/battle-test-brief-template.md), and its acceptance criteria; host access to the machine the run leases, the lease or voucher that keeps it alive, and its `omp-job` / `omp-upload` / `omp-vertex` runner surface; the `$OMP_OUT` destination; the provider route table that names which model serves the run and which route `N` normalises the ledger; the live `frictions.md`; one persistent state directory per project under `~/work/<project>/`; and the scratch directory the run is allowed to write into.

## Procedure

Run the seven steps in order. Steps 1 to 5 repeat once per segment; step 6 closes each workaround as it appears; step 7 closes the run.

1. **Fix the segment length before the first launch.** A segment is one long-running job from launch to uploaded artifact, and its ceiling is the shortest of three budgets, not the run's ambition.

   - Cap a Vertex AI segment at 55 minutes. `omp-vertex` mints an OAuth access token with a ~60 minute lifetime and does not refresh it mid-session on a non-interactive run, so a segment that crosses the boundary dies with `Provider or client failure (exit 1)` and takes its un-uploaded artifacts with it. Leave the headroom: cap at 45 minutes when the segment also mixes CPU-heavy renders.
   - Keep the lease alive for the whole segment. Renew or heartbeat the host lease while the job runs, and keep the workspace's task state out of `reconciliation_required`: a machine-side lease that expires while a render or a download is still running reports a failure for a job that is still producing valid output. Recover the artifact from the attempt directory and cancel the task rather than re-running the segment.
   - Write the segment's budget into the run brief, so the next operator inherits the cap instead of rediscovering it.

2. **Put every deployed agent on the four-step escalation ladder before it starts.** The run's own agent is the cheapest place to prevent a friction and the most expensive place to discover one, so the brief — generated from [the battle-test brief template](../references/battle-test-brief-template.md) — states the ladder, and the agent is held to it for the whole run: native tools first, a custom pack second, custom code with a named limitation third, and continuous reflection throughout.

   - **Native Astrid tools first.** The agent starts from the catalog — `astrid.sdk.discover()`, `astrid.sdk.get_capability(...)`, `astrid.sdk.invoke(...)` and the pack CLI — never from an ad-hoc shell or Python snippet, and it records the capability ids and packs it inspected in the entry, so "there is no native tool" is a searched claim rather than a first guess. The pack-builder invariants bind a run agent exactly as they bind a pack author: no runtime-database access, no local state authority, no invoking `run.py` directly, no capability id guessed from a source-tree name.
   - **A barrier is the input to a pack, not to a scratch script.** A missing primitive is built the pack-builder way — `pack.yaml` declares the public contribution, the implementation sits under the matching role folder (`actions/`, `ui/`, `rendering/`, `shared/`), exactly one `docs/SKILL.md` is pointed at from `documentation:`, `permissions` plus the pack-level `secrets` list name what the pack touches, and `python3 -m astrid.core.pack.cli validate <path> --json` passes before anything depends on it. Extend the pack that already owns the nearest capability rather than creating a second one, and never leave an alias or a sidecar implementation beside the owning pack.
   - **Rung 3 is legitimate, and it still owes a diagnosis.** When the pack system genuinely cannot express the thing, the run's own script is the right answer and it stays in the run directory — but the missing extension point has to be named and quoted: a schema gap (no new schema pack, SQL migration, schema registry or gateway family), a state-authority gap (durable projects, media, timelines, tasks, runs, receipts and events belong to the workspace runtime), a runtime-contract gap (executors stay atomic and inspectable; workflow shape belongs in an orchestrator), a permission gap (the manifest cannot declare the network, GPU or secret the call needs, or the alias is owned by another pack), or an interface gap (the change would need a facade branch or a backend import). "Pack building was too slow" is not a diagnosis; it is an `agent_mistake` entry.
   - **Reflect continuously, and upload the reflection.** The agent appends to `frictions.md` at the moment of each friction and `omp-upload`s the file at every milestone, so the 30-minute harvest reads the run's own account of itself while the next segment is still starting; at the end of each segment it writes which rung it used, which rung it skipped and why into `STATE.md`. A segment that ended with an unlogged rung-3 fallback has thrown away the observation the run was bought for, and the next pass pays for the same discovery again.

3. **Hand off between providers on disk, never through a transcript.** A provider switch and a multi-hour chain are both hand-offs, and both are state transfers, not continuations.

   - Never chain `--resume-job` across providers. Replaying a JSONL transcript minted by one provider into a different one — `gcp-native/gemini-4-neon` transcripts replayed into Bedrock `aws/us.openai.gpt-6.3-astra`, in the run that produced this rule — dies `exit 1` before the first tool call does useful work, while a fresh session pointed at the same on-disk state starts immediately.
   - Make the hand-off an artefact: `STATE.md` under the project's persistent state directory, with what is finished, what is in flight, the exact commands and their digests, plus the artifacts themselves. If it is not on disk it did not survive, and the next session must be able to start from those files alone.
   - Same-provider resume is still bounded. A resume is legitimate continuity inside one provider's budget and is the wrong tool for crossing a provider or a multi-hour chain; start a fresh session at those boundaries and keep the segment count visible on the ledger.

4. **Harvest frictions every 30 minutes on route `N`.** A live cloud battle-test produces frictions faster than a normal run, so its harvest cadence is 30 minutes rather than the scout's 30 to 60, and the harvest is the normalising pass only.

   - Hand the whole raw `frictions.md` to route `N` (DeepSeek) and ask for the ledger pass: normalise ids, reject duplicates and aliases, flag every entry whose root cause is still unknown. Ask for no fixes — a harvest that starts editing code stops being a harvest, and the run it was protecting loses its only cheap reader.
   - Run the harvest inside the run's own loop, not at the end of the day. Route `N` is fast and cheap enough to read the file while the next segment runs, and that is the whole reason the cadence is affordable.
   - Keep the raw entries and their evidence untouched; see [the friction log](../references/friction-log.md) for the fields a harvest may rewrite, and route the entries themselves with [the routing matrix](../references/routing-matrix.md).

5. **Checkpoint every milestone into `$OMP_OUT` as it lands.** The runner returns `1` immediately on a non-zero exit and does not flush `$OMP_OUT` when it does, so anything not already uploaded at the moment of the failure is lost — unlike a timeout, which does flush.

   - `omp-upload <file>` at each milestone, immediately after the artifact is created and verified, rather than once at the end of the job. A run that reaches minute 74 and dies has produced nothing that a later reader can check.
   - Record beside each upload the file, its SHA-256 and the command that produced it, in `STATE.md` and on the ledger entry. The digest is what lets the next session trust the artefact without re-running the segment.
   - Mirror the run's log and state into `$OMP_OUT` too, and never let `$OMP_OUT` be the only copy of something you cannot regenerate.

6. **Promote every working workaround into its owning pack (mandatory).** When the battle-test builds a local script to survive a missing or broken product primitive — `audio_bounce.py` for a Chromium-free partial-range audio bounce, `audio_listen.py` for multimodal audio QA with objective DSP telemetry, a render flag, a pin bump — the run is not finished when it goes green. A workaround that stays in the scratch directory is a private fix: the next run pays for it again, and the product still cannot do the thing this run just proved it must. A workaround the run built at rung 3 is this step's raw material, and its entry already names the extension point the pack system was missing.

   - Promote it into the pack or repository that owns the primitive, with red-first proof: the failing test or command captured against the base commit, then green. Name the branch and the commit in the request.
   - Submit it through the release contribution workstream — for Astrid, [release-contribution.md](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/release-contribution.md) — and state there what it does not touch.
   - If the owning pack is fenced, file the request with its evidence against the lane's owner instead of patching around the fence, exactly as [the routing matrix](../references/routing-matrix.md) requires.
   - If no pack owns the primitive yet, record it on the ledger as a new-project entry with the one sentence that says why the existing homes could not take it. A workaround with no owner is a recorded gap, never a dropped file.
   - Promote the gap, not only the script. A rung-3 fallback promoted as a script leaves the pack unable to express the thing, so the pull request either changes the pack — a rung-2 outcome for the next run — or files the missing extension point as a new-project entry with the script as its evidence.
   - Never promote something that is only correct as an operator step. A pin bump, an environment export or a paid-call approval is recorded as an operator pin and stays out of the tree.

7. **Close the run from the disk state, not from the transcript.** Finish the segment, upload the last milestone, and write the closing summary into `STATE.md` and onto the ledger: what ran, what was proven, what was promoted, what was refused and what is waiting for the next harvest. Termination reason, provider, lease state and segment count belong in that summary, because the next reader is deciding whether to trust the artifacts and whether to resume or restart; an obstacle that was solved without the ladder belongs there too, as an `agent_mistake` entry naming the rung that was skipped.

### Running four or five projects at once

A pass can now be watching four or five battle-tests at the same time — the R22 generation is five projects deep — and the scarce resource is not CPU, it is a shared managed fleet and per-project state. These rules cover the failures that parallelism actually produces:

- **Name the run, not the host.** Every project gets one lowercase slug and every artefact carries it: host directory `~/work/<project>/`, workspace name `<project>-battle-test`, lease or worker tag `<project>-<n>`, artifact prefix `<project>/`. Two projects that share a state directory overwrite each other's `STATE.md`, and the loss is silent because both files open.
- **One state directory per project, on the persistent volume.** `~/work/<project>/STATE.md` is the hand-off; the supervisor's own notes live beside it, never inside another project's directory, and no two projects share a scratch directory.
- **Expect `Fleet busy`, and retry instead of serialising.** The managed fleet admits a bounded number of jobs at once, so a fourth or fifth launch can be refused while an earlier segment is still finishing. That refusal is normal contention, not a runtime defect: re-issue the launch on the platform's own cadence, keep the project's queue position visible in its `STATE.md`, and escalate only if the refusal survives repeated attempts with the fleet idle. Serialising four projects by hand to dodge a retry costs more than the retry ever will.
- **Roll the frictions up before filing them.** Four or five parallel runs hit the same root causes — the missing audio tool, the overlay root, the lease quirk — and filing each sighting per project produces five duplicate issues for the next reader to reconcile. Merge by root cause across projects first: one entry per distinct mechanism, carrying each project's own id and evidence as declared aliases, so a cause hit by three of five projects becomes one labelled issue or one pull request. The rollup uses the alias discipline in [the friction log](../references/friction-log.md) and the custody rules in [the routing matrix](../references/routing-matrix.md), and the number the pass reports is distinct causes, not sightings.
- **Report per project, decide per cause.** The board gets one status line per project and one backlog entry per cause; a project that is blocked does not block the other four, and the harvest cadence stays per project even when the rollup is shared.

## Completion

Every segment stayed inside its cap and ended with its milestone uploaded to `$OMP_OUT` and its digest recorded; every deployed agent ran the four-step ladder and its reflections arrived uploaded during the run rather than reconstructed at the end of it; the run's state and artifacts live on disk and were restored from there at least once, with each parallel project keeping its own state directory and the pass merging its frictions by root cause before filing; no hand-off between providers or across a multi-hour chain used a resumed transcript, and each fresh session started from `STATE.md` alone; the ledger was harvested on the 30-minute cadence with its unknown root causes flagged; and every local workaround is either a red-first contribution on its owning pack, a filed request against a fenced lane, or a recorded new-project entry with its reason. `STATE.md` names the next segment's provider, its budget and the exact command to start it.
