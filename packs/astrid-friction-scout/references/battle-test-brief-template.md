---
description: The reusable remote battle-test brief, with the four-step tooling escalation ladder, the on-disk hand-off contract and the programmatic-first check every deployed agent owes the run.
---

# Battle-test brief template

A brief is the only document a deployed agent is guaranteed to read. It is pasted into the run, it names the segment's acceptance criteria, and it is the one place a supervisor can change agent behaviour before an hour of render time is spent. [Supervise a battle-test](../workstreams/supervise-battle-test.md) owns *when* the brief is issued and what the run must produce; this file owns what the brief says.

Copy the skeleton at the end, fill in every angle bracket, and hand the result over *with the segment* rather than describing it in chat. A brief that exists only in a transcript is not a brief, and an agent that improvises its own is the friction this file exists to prevent.

Three things are non-negotiable in every brief, because each one was learned by losing a run: the escalation ladder (how the agent solves an obstacle), the hand-off contract (how the work survives the session that produced it), and the programmatic-first check (how the run avoids paying for a re-render it did not need).

## The four-step escalation ladder

Every deployed agent works this ladder in order and records the rung it used for every obstacle it meets. The rung belongs in the entry's `fix_or_bypass` and the rung it *skipped* belongs in the reflection — see [the friction log](friction-log.md) for the fields and the `agent_mistake` category that carries a skipped rung.

### Rung 1: native Astrid tools first

Start from the catalog, not the shell. `astrid.sdk.discover()` and `astrid.sdk.get_capability(...)` are the inventory, and `astrid.sdk.invoke(...)` is how a run reuses a capability that already exists; the pack CLI is how a run reads a pack back. Most of what a battle-test needs — generation, timeline, rendering, references, media — is already a declared capability, so ad-hoc Python is the slowest way to discover that and the most likely to produce an artifact the workspace cannot see.

The pack-builder invariants that apply to a pack apply to a run agent too: never open the runtime database, never create a local state authority, never invoke `run.py` directly, and never guess a capability id from a source-tree name. Rung 1 is finished when the entry lists the capability ids and packs that were inspected, because "there is no native tool" is otherwise a first guess dressed as a finding.

### Rung 2: build or extend a custom pack

A barrier is the input to the pack-builder path, not a licence to write a script in the scratch directory. The missing primitive becomes a declared contribution: `pack.yaml` carries the public surface, its implementation lives under the matching role folder (`actions/`, `ui/`, `rendering/`, `shared/`), and exactly one ordinary `docs/SKILL.md` is pointed at from `documentation:`.

The authoring path is the supported one, not a remembered one:

- scaffold with `python3 -m astrid.core.pack.cli new <pack_id> --starter standalone|wrapper|nested`, repeating `--role` for the roles that apply;
- declare what the pack touches in `permissions` (network, files, subprocesses, environment, GPU, external services) and name each secret environment variable in the pack-level `secrets` list — the metadata is disclosure-only today, which makes it the only record of the pack's reach;
- validate with `python3 -m astrid.core.pack.cli validate <path> --json` and read the result back with `inspect` before anything depends on it.

Prefer extending the pack that already owns the nearest capability over creating a second pack, and register aliases on the owning pack rather than beside it: capability ids are pack-qualified, and a shadow source is a permanent routing question for every later reader.

### Rung 3: custom code, with the pack limitation named

Sometimes the pack system genuinely cannot express the thing, and the run's own script is the right answer. The diagnosis is still mandatory, and it is one sentence that names the exact limitation. "Pack building was too slow" is not a diagnosis; it is an `agent_mistake` entry. The refusal vocabulary is the pack-builder skill's own, so a real diagnosis is one of these, quoted with the file that states it:

- a **schema gap** — a pack may not add a schema pack, an SQL migration, a local schema registry or a new top-level gateway family, so a run that needs a new persisted shape has found a genuine ceiling;
- a **state-authority gap** — durable projects, media, timelines, tasks, runs, receipts and events belong to the workspace runtime, so a pack cannot become a parallel ledger and a run script certainly cannot;
- a **runtime-contract gap** — executors stay atomic and inspectable and the workflow shape (retries, conditional branches, child calls) belongs in an orchestrator, so a script that needs to sequence or retry work has found the boundary between the two roles;
- a **permission gap** — the capability exists but the manifest cannot declare the network, filesystem, subprocess, GPU or secret the call actually needs, or the alias the run needs is owned by another pack and cannot be shadowed;
- an **interface gap** — the contribution would only work by adding a branch to the facade or asking a caller to import a backend module, which capability authoring forbids.

The fallback script itself stays in the run directory as a delivery artifact. It is never vendored into the tree, never copied beside a pack, and never left to become an undeclared second implementation. What it *produces* is a `structural_gap` entry whose `root_cause` names the missing extension point and whose `evidence` holds the working script, so the next run starts at rung 2 instead of rediscovering the ceiling.

### Rung 4: reflect continuously and log every friction

The ladder only pays if its use is written down while the terminal still holds the output. Append one entry per friction to `frictions.md` at the moment it happens, in the schema of [the friction log](friction-log.md), and record the frictions that rung 2 *solved* as well as the ones it could not: a pack that removed an ad-hoc script is the run's cheapest product win and the easiest one to lose.

`omp-upload` the log at every milestone rather than at the end of the segment. The runner returns non-zero without flushing `$OMP_OUT`, so a log that is still only in the workspace at the moment of a failure is gone, and the 30-minute route `N` harvest is reading a file that will not exist.

Reflection is a required field, not a mood. At the end of every segment the agent answers three questions in `STATE.md`: which rung it used for each obstacle, which rung it skipped, and why. An `agent_mistake` entry that names the rung it skipped is worth more to the next run than a hundred-line transcript, because it is the only form of that lesson the scout can harvest.

## The hand-off contract

A provider switch and a multi-hour chain are both state transfers, not continuations, so the run's state lives on disk and the next session starts from it. The brief fixes where:

- **The state directory is persistent and per project:** `~/work/<project>/STATE.md`, on the host's persistent volume. Never the provider's session, never `/tmp`, never a notebook cell, never the repository checkout.
- **Never chain `--resume-job` across providers.** Replaying one provider's transcript into another dies `exit 1` before the first tool call does useful work. A fresh session pointed at `STATE.md` starts immediately.
- **`STATE.md` carries the segment, the provider, the cap, what is finished with the SHA-256 of each artifact, what is in flight, the remaining budget, the open friction ids, and the exact first command of the next segment.** If it is not on disk it did not survive, and if it is not in `STATE.md` the next session cannot trust it.
- **The blob is the hand-off.** Every artifact is uploaded to `$OMP_OUT` and referenced from `STATE.md` in the same breath; `$OMP_OUT` is never the only copy of something the run cannot regenerate.

## The programmatic-first check

Before a run reaches for a re-render, a manual edit or a fresh generation to fix a timing problem, it asks whether the timeline or the score can be augmented programmatically. When sync has to be frame-locked, programmatic augmentation of the timeline — or of the score — is the default, and a re-render is the exception that must record its reason.

- Read the timeline or score as data, compute the exact frame or beat offsets, write the augmented version back, and prove the fix with the measured offsets rather than by eye.
- An audio offset that one timeline edit can fix does not justify a nine-minute re-render, and a frame-locked re-render that drifts is worth less than nothing.
- Record which path was chosen and what the other one would have cost. A tool that augments programmatically is the promoted outcome; a hand-tuned render is a rung-3 fallback and needs its named limitation.

## Isolating a parallel run

Four or five projects share one managed fleet, so the brief names the run rather than the host, and every name is unique per project:

- host directory `~/work/<project>/`, workspace name `<project>-battle-test`, lease or worker tag `<project>-<n>`, artifact prefix `<project>/`;
- one `STATE.md` per project, with the supervisor's notes beside it rather than inside another project's directory;
- a `Fleet busy` refusal at launch is normal contention and is retried, not worked around by serialising the projects by hand — the project's queue position is recorded in `STATE.md` and the refusal is only escalated if it survives repeated attempts with the fleet idle;
- frictions are rolled up across projects before they are filed, so one shared root cause becomes one issue or one pull request instead of one per project.

## The brief skeleton

Fill every angle bracket. Keep the three sub-sections, including the ones this segment does not seem to need: the segment that skips the ladder is the one that spends an hour re-deriving a capability that already exists.

```markdown
# Battle-test brief — <project> segment <n> of <N>

You are the deployed agent for one paid remote segment. Read this once, then work it.

## Run
- Project: <project>; host: <host id>; workspace: ~/work/<project>/
- Segment: <n> of <N>; provider: <route>; cap: <45-55> minutes
- Acceptance: <the exact artifact, and the command that produces it>
- Out of scope: <what this segment must not touch>

## Escalation ladder (in order, mandatory)
1. Native Astrid tools first: start from astrid.sdk.discover() / get_capability() /
   invoke() and the pack CLI. Never jump to ad-hoc shell or Python. Record the
   capability ids you inspected in the friction entry.
2. A barrier is a pack: extend the pack that owns the nearest capability, or scaffold
   one with `python3 -m astrid.core.pack.cli new <pack_id> --starter <kind> --role <role>`,
   declare it in pack.yaml, and validate it before you depend on it.
3. If the pack system genuinely cannot express it, write the script and name the exact
   limitation — schema, state-authority, runtime-contract, permission or interface gap —
   quoted from the pack-builder skill with its file. "Too slow" is an agent_mistake entry.
4. Reflect continuously: append to frictions.md at the moment of each friction, naming
   the rung you used and the rung you skipped, and `omp-upload frictions.md` at every
   milestone.

## Hand-off
- State lives in ~/work/<project>/STATE.md only. Never chain --resume-job across providers.
- At each milestone: omp-upload the artifact and its log, then record the file, its
  SHA-256 and the command that produced it in STATE.md.
- Before you stop: write the next segment's provider, its cap and its exact first command.

## Programmatic-first
- If this segment is about timing or sync, augment the timeline or the score
  programmatically and prove the frame or beat offsets. Do not re-render to fix a timing
  error without recording why the programmatic path failed.

## Report
- frictions.md and STATE.md are this segment's output even if the artifact fails; upload
  them before you stop.
```
