# Inputs — Live improvement loop

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Decided. The owner chose an end state of *one declared loop, judged by five numbers, green on two workspaces at once* over a per-project bespoke loop. Recorded here rather than on a task list; the loop's method lives in [rounds.md](rounds.md). First action was Round 1, which has landed (see [tasks.md](tasks.md) IL-R1).

**Prior art:** Inspected. The pieces exist and are reused: Otto's `loop` template (`templates/loop/template.toml`, `version = 1`, `workstream = guidance/workstreams/iterate.md#live-loops`), the relay's `otto_tools/brief.py` (one deterministic four-layer launch renderer), `otto_tools/progress.py` and `otto_tools/lead_digest.py` (`kind: "lead-digest"`, one Lead check-in), and `run-otto-lanes.py` (one single-writer-locked supervisor over three lanes). The gap record [improvement-runs-by-hand](../../gaps/improvement-runs-by-hand.md) names the missing connection: nothing joins issues, gaps, sense checks, agent tests and retrospectives into a lifecycle ([otto#113](https://github.com/banodoco/otto/issues/113)).

**Approach:** Selected. Reuse the three existing pieces and make them agree on five metrics, then delete the `astrid-dev` copies (IL-2 to IL-4) instead of forking a second loop. This is the smallest complete approach: the Lead already runs `relay-cli lead-digest`; the supervisor already runs; the records already exist.

**Challenge:** Obtained. The main risk is that the loop becomes another thing to start by hand. Mitigations recorded in [rounds.md](rounds.md#method): the method is one command on a fixed cadence, the supervisor is the only writer, and the exit bar is measured, not asserted. A second simplification — building a new lifecycle module — was rejected because the digest and the supervisor already carry the state.

**Proof and limits:** From five objective metrics (M1 to M5 in [plan.md](plan.md#sequence-and-readiness)) over two consecutive 24-hour windows on `otto` and `astrid-dev`. Meaningful failure case: a lane stopped by the budget circuit-breaker must read as a red window, never a silent stall. Unresolved assumption: the digest's `summary` keys and `lane-status.json` are the loop's contract; a rename in either breaks the loop and must be fixed in both places at once.

**Review rounds:** Recommend one review round for IL-1 (the supervisor is the load-bearing change) and one for the IL-7 closure record. No round for the record-only IL-2 to IL-4 steps beyond their focused checks.

**Run start:** Authorized. Round 1 ran under the owner's standing Lead authority (below) and is recorded complete in [rounds.md](rounds.md#rounds); Round 2 is in progress.

## Owner decisions

- [x] **Standing Lead authority.** Decided 17–18 Dec 2026. The owner granted the Lead authority to (a) create isolated worktrees and open focused pull requests without a per-card wait, (b) run the lanes on DeepSeek V4.1 1214 (`modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1214`) and delegate exploration (X), strategy (S) and reviews to `gcp/google/gemini-4-neon` workers under `control/otto-current/scripts/neon-delegation-prompt.md`, and (c) work to the offline fence below. Evidence: `run-otto-lanes.py` (lanes on DeepSeek; neon-delegation-prompt), `control/lane-config.json` (`model`), and merged [#487](https://github.com/banodoco/otto/pull/487).
- [x] **Offline-only versus paid-cloud fence.** Decided 17–18 Dec 2026. Every lane works to offline code, tests, local proof and pull requests only; zero paid AWS cloud trials; zero tags, packages, releases or consumer pins. Evidence: the absolute safety boundary in every lane launch brief (`control/lane-logs/*.log`) and the Lane A owner hold on DS-9.
- [ ] **IL-5 paid-cloud carve-out.** Open. IL-5 (AWS EC2 proof offload) is the one element that crosses the offline fence. Options: (a) keep IL-5 offline-only and prove the offload on a local-managed GPU; (b) authorize a bounded EC2 budget for the offload proof. Recommendation: (b) with a per-run cap, because the offload's value is proving `omp-fleet` off the owner's machine. Needs the owner's dated cap before IL-5 starts.

## Source identities

Selected template: loop; Otto version 0.5.0 (package/version label, not a verified release commit).

- Otto package: templates/loop/template.toml; UTF-8 text sha256 7473346726464d67f64895107033886cb5c60373434d51741b83dbb8adca9d43
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 6aadcf525b7d84b4ff0f501fd8d56a4d73cb27fe5d7439c8e18a981544828c98
- Otto package: templates/project/tasks.md; UTF-8 text sha256 3fdb23ea0c93643ec398517dd4ca2ea233e0817090f3d8b37a4bbec1e4de5a69
- Otto package: templates/loop/rounds.md; UTF-8 text sha256 ff5938c0dd2e079ee17095a4c805eeceec89e41b3ab5d78e54eae18f8c322ee7

Retained sources and intended destinations:

- `otto` main `b967150` ([#487](https://github.com/banodoco/otto/pull/487), merged 18 Dec 2026 10:47Z): the role/workstream fix that unblocks check-in and holder traps. Consumed, not modified, by this loop.
- Relay `otto_tools/{progress,lead_digest,brief}.py` (`~/Documents/personal-relay/otto_tools/`): the loop's one brief renderer, rollup and check-in. `schema_version`/`kind: "lead-digest"` is the metric contract; `brief.py` pins the routes `N=deepseek-v4.1-1214`, `X/S/review=gemini-4-neon`.
- `run-otto-lanes.py` and `control/lane-status.json` (`~/Documents/Otto-Development/dispatch-1213/`): the supervisor and its run ledger (`lanes`, `updatedAt`, per-lane `cost`, `state`, `exitCode`, `turns`).
- `astrid-dev` (consumer): pinned Otto in its `otto.toml`; IL-2 to IL-4 land the cutover there. Historical snapshots of the removed scripts are distinguished from current source inside those tasks.

## References

- Gap: [improvement-runs-by-hand](../../gaps/improvement-runs-by-hand.md) — the goal this project closes.
- Otto [loop template](../../../templates/loop/template.toml) and the [projects README](../README.md) — the record rules this pack follows.
- Merged fix: [otto#487](https://github.com/banodoco/otto/pull/487) at `b967150`.
- Lead board: `banodoco/otto#174`; lane boards `#175`, `#176`, `#422`; `astrid-dev#4341`.
- Loop method and rounds: [rounds.md](rounds.md).

Keep credentials, private logs and machine-specific data out of shared records.
