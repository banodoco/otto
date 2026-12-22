---
description: A worked friction-scout pass over the 2026-12-20 Minkhole R18 and R22f runs, from 32 observations to filed issues, plus the audio batch still awaiting its harvest.
---

# Worked example: Minkhole R18 and R22f, 20 December 2026

One pass of [scout-friction](../workstreams/scout-friction.md) over a real end-to-end Astrid run (source install → import `Minkhole-Explainer-R22d.astrid` → HiveMind research → Modal L40S ACE Music Flash covers → Remotion render and assemble), followed by the R22f audio-polish pass on the same day. Every id, issue and pull request below is a real artefact of that run.

The pass is worth keeping because it shows the three things the pipeline exists to produce: a closed count, one home per entry, and an honest statement of what is *not* yet filed.

## Step 1: capture while the run was live

`frictions.md` was appended to as the run went, one `## F<n> — <title> (SEVERITY, status)` block per friction with the four bullets the [log schema](../references/friction-log.md) fixes: symptom, root cause, fix or bypass, upstream. The entries were written from the terminal rather than from memory, which is why the count below is checkable: the log still holds the commands, the exit codes and the frame numbers.

## Step 2: ground against the live repositories

- **Baseline read for the ledger:** `banodoco/astrid-dev` `main` at `7e4074346902eba9cd21bd7adc4e3cf8015c347b`; the evidence pack itself was compiled from `astrid-dev` `main` at `78aa06c9…` and `banodoco/otto` `main` at `c1d7b146…`.
- **Repositories in the run:** `astrid-dev` (bootstrap and release scripts), `astrid-agent` (product), `astrid-runtime` (pack host), `astrid-app` (timeline import), `astrid-marketing` (review archives), `otto` (managed worker and deploy), `hivemind` (search RPC).
- **Plans that owned the touched files:** 38 (one process identity), 133 (portable generation), 135 (release 18 friction sweep), 136 (shot windows and sound), 146 (deployment pin registry and dogfood gate).
- **Quarantine in force:** Plan 133 owned `astrid/packs/cloud_tools/modal_worker.py` and the `portable-generation` lane issue `#4080`, fenced under `R209(5)`.
- **Board:** the Release 18 Lead board was `banodoco/astrid-dev` issue `#4341`.

## Step 3: route to one home per entry

Thirty-two distinct observations: `F1-F20` (20, product and behaviour), `H1-H8` (8, EC2 worker `i-09a7e0ff309b28d3c`), and the net-new `P2`, `P3`, `B2`, `B9` (4). Alias discipline closed the arithmetic: `P1≡F8`, `P4≡H1`, `P5≡H2`, `P6≡H5`, `P7≡H6`, `B1≡F10`, `B3≡F16`, `B4≡B11≡F12`, `B5≡F17`, `B6≡F15b`, `B7≡F14`, `B8≡F11`, `B10≡F13`, `B12≡F18`, so 20 + 8 + 2 + 2 = 32 and only `P2`, `P3`, `B2`, `B9` were new.

| Entry | Bucket | Home |
| --- | --- | --- |
| `F1`, `F3`, `F5` clean-machine bootstrap | 1b | `astrid-dev` `env/` |
| `F2`, `F11/B8`, `F15a` product fixes; `F4`, `F7`, `F13/B10` triage-only | 1a (fixes) and 2 (sweep intake) | `astrid-agent`, via `astrid-dev`; Plan 135 for the triage-only three |
| `F8`, `H1`, `H2`, `H3`, `H4`, `H5`, `H7`, `H8`, `P3` worker and fleet | 1c | `otto` deploy and runtime; `#422` sub-issues |
| `F6` rediscovery contract | 3 | Plan 38, referral |
| `H2-F1 ≡ H3-F2` cover duration fit | 3 | Plan 136, referral |
| `F10`, `F12`, `F14`, `F15b`, `F17` registry scope | 3 | Plan 146, one-way `release/18/main → release/19/main` forward join recording consumed SHAs |
| `F9` stale import name | 1a | `astrid-app`, with `astrid-marketing` as the data owner |
| `P2` hivemind search taxonomy | 1a | `hivemind`, deliberately separate from the `astrid-dev` umbrella issue |
| `B2`, `B9`, `F16/B3`, `F18/B12`, `H6/P7` | none | Recorded as deliberate design boundaries: host-only paid-call approval, import-first verb, 600 s machine ceiling, 2 GiB payload cap, single-op-per-host lease |
| `F19`, `F20` agent mistakes | 1a | The creative-work brief and skill pre-spend checklist |

Three post-32 findings were accounted for rather than filed: `H3-F1` **refuted** (the `use_abc=false` flag means "consume the wired ABC", so the ABC is consumed and the observation was not a bug), `H2-F1 ≡ H3-F2` as the same duration-fit finding, and `H3-DSML` as **external** (the harness's `auto-thinking` handling).

## Step 4: two independent sense-checks

- **`T` — logic and bloat, Opus (`opus-taste`): COHERENT.** The run kit no longer conflated a workspace deployment with release custody, the alias ledger closed at exactly 32, and the registry and forward-join splits removed the "two owners" and "in-place edit" contradictions.
- **`S` — engineering and process end state, Astra (`astra`, stage D): ACCEPT.** All seven findings incorporated, five blocking: split the run kit from release custody; make the registry single-writer with an explicit one-way `release/18/main → release/19/main` join recording consumed SHAs; canary-bootstrap that preserves ahead-of-agent checkouts; separate Otto source, deployment and continuation safety with an interim ≤55-minute fresh-mint credential segment cap; conditional Plan 135 intake. Two non-blocking: keep Plans 38 and 136 as referrals, and keep `P2` with `hivemind#3` rather than folding it into the `astrid-dev` umbrella.

## Step 5: execute in parallel, red first

Filed issues, one primary home each:

| Repository | Issues |
| --- | --- |
| `banodoco/astrid-dev` | [#5282](https://github.com/banodoco/astrid-dev/issues/5282) `cloud_tools` CLI crashes without the optional `modal` SDK · [#5283](https://github.com/banodoco/astrid-dev/issues/5283) `cloud_tools status` ignores shared `astrid.env` · [#5284](https://github.com/banodoco/astrid-dev/issues/5284) overlay `MODEL_ROOTS` omits `audio_encoders` · [#5285](https://github.com/banodoco/astrid-dev/issues/5285) auth status prints a phantom launcher path · [#5286](https://github.com/banodoco/astrid-dev/issues/5286) stale "Release 16" label · [#5287](https://github.com/banodoco/astrid-dev/issues/5287) `generate audio --help` omits `modal` · [#5288](https://github.com/banodoco/astrid-dev/issues/5288) cold source bootstrap on Ubuntu 24.04 · [#5289](https://github.com/banodoco/astrid-dev/issues/5289) pack-host rediscovery race · [#5290](https://github.com/banodoco/astrid-dev/issues/5290) fit cover duration to the 23.542 s clip window · [#5291](https://github.com/banodoco/astrid-dev/issues/5291) Plan 146 proposed scope |
| `banodoco/astrid-app` | [#478](https://github.com/banodoco/astrid-app/issues/478) rename imported `.astrid` timelines on import |
| `banodoco/otto` | [#646](https://github.com/banodoco/otto/issues/646) AWS EC2 managed worker lifecycle gaps, referencing `#422`-`#429` and cost accounting |
| `banodoco/hivemind` | [#3](https://github.com/banodoco/hivemind/issues/3) snippet-only `hivemind_public_search` with a distinct 0-hit / `57014` / `42P01` taxonomy |

Pull requests, kept separate from the records pass:

| Pull request | Repository | State |
| --- | --- | --- |
| [#5298](https://github.com/banodoco/astrid-dev/pull/5298) seed `pip` and pin the Runtime checkout for a cold source bootstrap — answers `#5288` (`F1`/`F3`/`F5`) | `astrid-dev` | open, branch `fix/r18-cold-source-bootstrap` |
| [#5300](https://github.com/banodoco/astrid-dev/pull/5300) file the Minkhole R18 referrals and evidence — referrals for `#5289`/`#5290`/`#5291` | `astrid-dev` | open, branch `records/minkhole-r18-battle-test-triage`, records only |
| [#647](https://github.com/banodoco/otto/pull/647) pin `git-lfs` and add the `sync-omp` startup check, with the run poll deadline derived from `--minutes` — answers `F8`, `P3`, `H1` | `otto` | merged 2026-12-20T20:08:37Z, branch `fix/aws-worker-lfs-and-sync-omp` |

The product fixes travelled as one contribution, cut cleanly from the release branch rather than rebased onto it, with red-first proof: **16 failed / 43 passed** against base `release/18/main` at `d656a287`, then **89 passed** on the focused set and **425 passed** across the modified and neighbouring suites in 97.16 s, with the lint ratchet unchanged. The commit was `7d6ff0c7f0389b99955854f7a64cad8766d493a8` on `astrid-agent:release/18/minkhole-cloud-tools-and-cli-fixes`, answering `#5282`-`#5287`.

## Step 6: hand the run back

The contribution request went to the Release 18 Lead board `#4341` as comment [7893048960](https://github.com/banodoco/astrid-dev/issues/4341#issuecomment-7893048960), written with the board's canonical header so the receiving agent could route it without parsing prose:

```text
run: release-18
message_id: 4eb411af-be0f-4d8f-87be-6569db57feca
from: minkhole-r18-contributor
from_session: peteromallet-minkhole-r18-2026-12-20
to: release-18-lead
to_session: all
type: REQUEST
reply_to: none
```

The request named the branch, the commit, the six issue ids, the two related `astrid-dev` pull requests, and — explicitly — that `astrid/packs/cloud_tools/modal_worker.py` was untouched because Plan 133 owns it, and that **no work was posted to the quarantined `#4080`**. That sentence is the part receivers read first.

## The next harvest: the R22f audio batch, still unfiled

The R22f audio-polish pass produced seven more entries. They sat in the live log at the end of the day and had **no filed issue** — which is the normal state of a log between harvests, and the reason the cadence in step 1 exists. `F26` and `F27` were blockers worked around locally, and the rest range from medium to minor:

| Entry | Severity | One line |
| --- | --- | --- |
| `F26` | BLOCKER for audio iteration, fixed locally | No audio-only render and no Chromium-free partial-range audio preview: `renderers/ffmpeg` rejects `--range` and no rendering planner ships, so a local sample-exact FLAC bounce tool was written instead |
| `F27` | BLOCKER for agent audio verification, fixed locally | No audio listening or multimodal audio QA verb, and the Gemini client is video-only and API-key-only: the local tool combined Vertex OAuth with objective LUFS, RMS and spectral-onset telemetry |
| `F28` | MEDIUM, fixed in the local tool | Multimodal audio pitfalls: clips under 1.5 s are unreadable, and leading pass/fail prompts induce hallucinations — so the harness pads short clips and asks blind non-leading A/B questions |
| `F29` | BLOCKER for SFX, worked around | `generate audio --mode sfx` is advertised in the CLI, catalog and defaults yet hardcoded unwired, and the Foley weights are absent from the Modal volume |
| `F30` | MEDIUM, caught by the listen loop | `AudioLDM2Pipeline` crashes on `transformers` 5.x, and the older CLAP-only pipeline produced four unusable takes that the blind audition rejected |
| `F31` | MINOR | The persistent Python kernel does not inherit the Vertex credentials from the shell environment, so the tool must be invoked from a shell |
| `F32` | MINOR, fixed | `scipy` is missing from the release venv, and OpenCV frame seeking on a variable-frame-rate MP4 drifts about four frames from the timeline's real frames |

Routing them is the next pass, and the buckets are already visible: `F26`, `F27`, `F29` and `F32` are merge candidates in `astrid-agent` (with `F29` also touching the overlay root that `F15b`/`#5291` already owns, so that entry joins Plan 146 rather than opening a second home), `F28` is a skill and tooling decision for the audio QA harness, `F30` is an `external` entry naming the pinned `diffusers`/`transformers` pair, and `F31` is a fleet entry for the worker runtime. None of them should be filed before the harvest normalises them against the entries above.
