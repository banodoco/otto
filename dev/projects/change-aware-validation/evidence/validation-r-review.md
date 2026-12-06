# Validation R — independent final review, change-aware validation (round 1 of 1)

Reviewer: fresh Claude (Opus), read-only. I did not author any of the work. I pushed nothing, committed nothing, posted nothing on GitHub and changed no file outside this report. `git status` in `/tmp/rev-ad` was clean before and after.

Candidate: astrid-dev main `a4ba7de8578b9b6054d7c4b49e9e14f28acd17a9`, containing CI-5 `e1cb2fea`, CI-6 `b7242a55` and CI-5R `41f81099`. Otto project files are at `project/change-aware-validation` `e7cbba6`.

## Verdict: HOLD (2 blocking findings, both record or decision corrections, no code defect)

**The merged code is sound and safe to keep on main.**
- The required `documentation` gate is fail-closed for every realistic failure I could construct or check.
- CI-6's shard job and aggregate compute the same partition from the same inputs.
- The proof for each merged head is exact. Each squash commit equals its tested merge candidate plus intervening main commits that touch only records, and each squash has its own green post-merge full run.
- I found no way for the shadow selection to omit a breakable test under the current group map.

**The HOLD is about claims that gate the project's next decisions:**
- **R1.1:** the record says the routing-switch preconditions are met. They are not met in hosted CI.
- **R1.2:** the pending owner question on CI-6's budget assumes the 45 s budget becomes reachable after a routing switch. Under the current group map it does not, and the required consumer job alone already exceeds 45 s.

Both are cheap to fix: correct the record and the owner question, and carry the code work as cards. Once both are corrected, R can be ACCEPTED for the shadow-only scope.

## What I checked (exact identities, commands, results)

### 1. Identity of the merged heads against the tested candidates

I cloned `/tmp/rev-ad` to a scratch directory and fetched the tested merge commits by SHA. Candidate SHAs come from each run's workspace-validation log line `Candidate <sha> tree <tree>`.

| PR | Tested candidate (run) | Squash | `git diff tested squash` = `git diff tested^1 squash^` ? | PR-side files identical in squash? | Post-merge push run |
| --- | --- | --- | --- | --- | --- |
| #3033 | `c7c4affe` = merge(`2bed6404`, `e9764adc`), run **47585493466** green | `e1cb2fea` | yes. 6 files, all `agent/`, `plans/`, `releases/` | yes (6/6) | 47586460928 green |
| #3047 | `ca053ac5` = merge(`3a3b48bd`, `6c1cccde`), run 47593688809 green | `b7242a55` | yes. 5 `plans/*/tasks.md` files | yes (5/5) | 47594514892 green |
| #3059 | `46b42a00` = merge(`3bd77424`, `bb4c87d4`), run 47597912814 green | `41f81099` | yes. 2 `plans/*/tasks.md` files | yes (1/1) | 47598773077 green |

- I confirmed that F3's scratch commit `9ae84821` touches only `docs.yml`.
- I confirmed that its revert `c9fe95ac` restores the blob `7f09d2be` byte for byte.
- The merged #3059 diff is `scripts/test_ci_selection.py` only.

### 2. Census and verdict parity across runs

I downloaded all `docs-shard-*` artifacts for six runs and recomputed the census from them:

| Run | Commit | IDs | Pass | Skip |
| --- | --- | --- | --- | --- |
| 47585493466 | `c7c4affe` | 1211 | 1200 | 11 |
| 47586460928 | `e1cb2fea` | 1211 | 1200 | 11 |
| 47593688809 | `ca053ac5` | 1179 | 1168 | 11 |
| 47594514892 | `b7242a55` | 1179 | 1168 | 11 |
| 47597912814 | `46b42a00` | 1182 | 1171 | 11 |
| 47598773077 | `41f81099` | 1182 | 1171 | 11 |

For every one of these runs:
- all six shards are present;
- commit, tree, run and attempt agree;
- `ok=True`;
- no ID appears twice across shards;
- the 11 skip IDs are identical in every run.

From `e1cb2fea` to `ca053ac5`, 51 IDs were removed and 19 added:
- **Removed:** 36 from `test_p38_native_proof`, 9 from `test_dev_transitions` and 6 from `test_38_continuation_close`.
- **Added:** 7 from `test_ci_shards`, 9 from `test_dev_transitions` and 3 from `test_38_continuation_close`.

This matches the CI-6 merge claim exactly.

At `a4ba7de8`, local discovery finds 1,182 unique IDs with no loader errors. The modelled partition is deterministic: two independent `assign(ids, load_model())` calls are equal. It gives 342.8 s on each of the 6 shards. The command was `PYTHONDONTWRITEBYTECODE=1 python3 -` with `/tmp/ci5venv` and pinned Otto 0.3.1 / `c9769e72`.

### 3. Focused tests (read-only, at `a4ba7de8`)

- `python3 -m unittest discover -s scripts -p test_ci_shards.py`: 7 tests OK.
- `python3 -m unittest discover -s scripts -p test_ci_selection.py`: 23 tests OK in 51 s, including F1, F2 and the scratch matrix.

### 4. Fail-closed behaviour of the required gate (`documentation`, `.github/workflows/docs.yml` lines ~185–310)

Code reading, plus hosted evidence where it exists:

| Failure | Result |
| --- | --- |
| Any needed job `failure`, `cancelled` or `skipped` | Refused by the first step. Hosted: #3033 job 145879494706 refused `cancelled`. |
| Missing shard artifact / receipt | `set(seen) != set(expected)` refuses. |
| Extra or unknown shard; duplicate shard | Refused. |
| Artifact name ≠ receipt's shard | Refused (`Unexpected receipt artifact`). |
| Wrong commit, tree, run or attempt; `ok` not `True` | Refused. A missing key raises `KeyError` and also exits nonzero. |
| Missing, extra, duplicate or reordered ID | `started` must equal the aggregate's own recomputed partition exactly. Hosted F3 run 47597084413 refused a dropped ID (below). |
| Nonpassing verdict (fail, error, unexpected success) or empty verdict | Refused. |
| Discovery error in the aggregate | Refused. |
| Workspace or consumer tree ≠ aggregate tree | Refused. |

**CI-6 consistency.** Both the shard job and the aggregate:
- discover with the same loader and the same `_ids` flattening;
- read the same committed `scripts/ci_shard_weights.json` through the same `load_model()` from the same exact checkout (`ref: github.sha`);
- call the same `assign()`.

`assign()` breaks ties by `(-weight, unit)` and `(load, shard)`, so it does not depend on dict order. Any divergence between the jobs, for example in environment-dependent discovery, can only cause a refusal. The aggregate requires the union of shard `started` lists to equal **its own** discovery, and each shard's list to equal **its own** computed partition. A shard cannot drop a test without the aggregate refusing.

**F3 (CI-5R) verified from logs.**
- In shard 3's job 145916490980 the log reads `CI-5R F3 fault injected: dropped test_vision_subject.SubjectStructureTests.test_wrong_section_order_is_rejected` and `201/202 IDs … ok=True`. The job succeeded.
- The aggregate, job 145918493529, passed its needs-result step. Its traceback ends `ValueError: Missing, extra, duplicate or reordered test IDs: 3`, then exit 1.
- The other required jobs and all six shards were `success`. The red check therefore came from the receipt check and nothing else.

### 5. Omission attack on the selection (CI-5)

**Path rules.** Otto `impact.plan` at the pinned `c9769e72` (installed at `/tmp/ci5venv/.../otto/impact.py`) forces `full` on any of:
- a change to any `.py`, `.sh`, `.toml`, `.yaml`/`.yml`, `.js`, `.ts`, `.lock`, `requirements*`, `package*.json` or `.gitignore`, or anything under `.github/`;
- any change to a declared `policy_inputs` file: `otto.toml`, `env/**`, the groups JSON, `ci_selection.py`, `ci_shards.py` or the weights file;
- a declaration that differs between base and candidate;
- a change to `README.md` or the guidance root (built-in view registration);
- any path not matched by a non-always group pattern whose first component is literal;
- a non-regular tree entry;
- an empty diff;
- a missing or non-ancestor base.

Renames and deletes are diffed as delete plus add, so both endpoints are kept. A new or deleted test module is a `.py` change and forces `full`. Generated view targets propagate through the declared view sources.

**Closure.** I computed the group closure from `scripts/ci_selection_groups.json` for one sample path in each mapped root: `plans/`, `docs/`, `agent/`, `agent-tests/`, `templates/`, `pipelines/`, `releases/`, `vision/`, `strategy.md`, `CONTRIBUTING.md` and `README.md`. Every one selects every group except `sweep-runtime`. The would-skip set is always exactly `scripts/test_baseline_diff.py` and `scripts/test_sweep_check.py`.

- Those two modules read only `env/baseline-diff.py` and `scripts/sweep_check.py`/`sweep_check.toml`. Every one of those is a `.py`, `.toml` or `policy_inputs` file that forces `full`.
- **No current mapped change can omit a test that the change can break.** I found no unmapped-input, glob or edge gap that matters today. The cost of this safety is near-zero selectivity; see R1.2.

**Hosted shadow receipts.** I surveyed all 30 successful `Documentation integrity` pull_request runs since CI-5 merged, from 47586499160 to 47598811589, by downloading each `dev-impact-1` artifact:

| Receipt result | Runs | Reason |
| --- | --- | --- |
| `affected` | 21 | would-skip = those same two modules |
| `full` | 5 | control or policy change |
| `full` | 1 | App payload differs |
| `full` | 3 | `event identity unavailable` (N1) |

All 30 runs executed the full census green.

**Weight of the would-skip set.** The 30 IDs in the would-skip set carry a modelled weight of **0.02 s** in `ci_shard_weights.json`.

### 6. CI-6 timing (job API, `started_at` and `completed_at`)

| Run | Gate (first required job start → `documentation` done) | Max shard | Min shard | Sum of shard seconds |
| --- | --- | --- | --- | --- |
| 47568775747, pre (outlier) | 860 | 841 | 216 | 2439 |
| 47571019650, pre | 567 | 550 | 183 | 2171 |
| 47585493466, pre | 567 | 552 | 254 | 2319 |
| 47586460928, pre (main) | 544 | 530 | 303 | 2317 |
| 47592220739, v1 per-test weights | 587 | 569 | 230 | 2208 |
| 47593688809, post | 480 | 461 | 324 | 2387 |
| 47594514892, post (main) | 486 | 468 | 289 | 2316 |
| 47597084413, post (F3) | 445 | 427 | 272 | 2142 |
| 47597912814, post | 496 | 476 | 334 | 2540 |
| 47598773077, post (main) | 467 | 447 | 363 | 2345 |

- Queue time was 1–2 s for every run.
- The improvement is real. The gate went from 544–567 s (3 runs, excluding the 860 s outlier) to 445–496 s (5 runs), about 60–100 s or 11–20%.
- Total shard-seconds are similar on both sides, so the gain is from balance and not from the 32 fewer IDs. This is an inference from the totals.
- The spot-check matched the claims: the golden-oracle test's hosted weight is 207.7 s against the census figure of about 300 s, and `GoldenTests` setup is about 118 s.
- The PR comment's mm:ss figures equal the job-API seconds: 8m50 = 530 s and 7m41 = 461 s.

**Budget (carried; not a new finding).** I agree that 45 s is unreachable in shadow mode: the critical path is at least the slowest of six shards holding about 2,060 s of tests. It is also unreachable after a routing switch under the current map. See R1.2.

### 7. CI-5R F1/F2: are they real?

**F1 is real, not tautological.**
- The hidden module actually reads `layouts/project/a.md`.
- The control edit passes parity.
- The breaking edit gives `mode=affected` with the module in the would-skip set. The full control exits 1 on that ID, the affected run exits 0, and `_require_scratch_parity` raises.

**F1's limit:** `_require_scratch_parity` exists only in `scripts/test_ci_selection.py:447`. No hosted job compares PR failures with the receipt's would-skip set (see R1.1).

**F2:**
- The **registry** scenarios (drop the module, drop the group) are genuine. Otto refuses a changed declaration.
- The **selector** scenario writes a fixture file at the path `scripts/ci_selection.py` while the reviewer's own selector code runs. It proves Otto's `.py`/`policy_inputs` rule. It does not show that a candidate's edited selector cannot exempt itself, because hosted CI runs the **candidate's** `scripts/astrid_dev.py impact` (docs.yml, the `vision-consumer-contract` "Emit non-authoritative Otto impact receipt" step).
- The CI-5 ruling 7447390697 required "falls back to `mode=full`, **or is computed from the base's selector**". The second limb is not met for selector-code edits.

## Findings (task cards)

### R1.1: "Routing-switch preconditions are met" is overstated. Hosted CI has no selected-vs-full comparison, and the receipt is computed by the candidate's code. **BLOCKING (record correction)**

**Evidence:**
- Board 7450019151 states "RS1 is clear and CI-5R is accepted, so the routing-switch preconditions are met."
- The only comparator between a PR's failures and its would-skip set is the test helper `_require_scratch_parity` (`scripts/test_ci_selection.py:447`). No workflow step reads `dev-impact.json`: `grep impact .github/workflows/*.yml` shows only the producing and upload steps, both `continue-on-error`.
- During the shadow period, a missed edge would show up only as a red full run. Nothing would attribute it to the selection, so the case "the shadow period exists to catch" (ruling 7447390697) is not caught automatically.
- The receipt is produced by the candidate's own `scripts/astrid_dev.py` and `scripts/ci_selection.py`, run under `pull_request`. A realistic accidental bug in an edit to `ci_selection.py` (for example in the `mode = "full" if reasons …` line) would compute its own, narrower receipt. Otto's raw receipt would still say `full`, but the Dev wrapper's `mode` and `selected_modules` are what routing would use.
- Plan completion criterion 5, "periodic selected-versus-full comparisons surface mapping drift", has no implementation and is not recorded as unmet.

**Smallest fix (closes R):**
1. Post a correction: routing preconditions are **not** met.
2. Add two cards before any routing switch:
   - **(a)** A hosted comparator. Main and periodic full runs read each merged PR's receipt and fail or alert when a failing ID's module was in that PR's would-skip set. Define the response time.
   - **(b)** Compute the routing decision from trusted code: the base or main selector run against the candidate tree. Alternatively, have the aggregate independently force full when any `policy_inputs` or control path changed.
3. Record criterion 5 as open.

**How to prove the fix:**
- For closing R: the board correction and the cards are recorded.
- For (a), later: a fixture plus one hosted run in which a planted missed edge turns the comparator red.
- For (b), later: a scratch PR that edits `ci_selection.py` to force `mode=affected` still yields a full or refused gate.

### R1.2: The pending owner question on CI-6 rests on a false premise. Routing as mapped would save about 0 s, and the required consumer job alone exceeds 45 s. **BLOCKING (decision input)**

**Evidence:**
- The orchestrator's question to the owner (board 7449763063) is to "record CI-6 as owner-approved exhausted scope … with the budget carried to after the routing switch". That implies the switch would make 45 s reachable.
- Every one of 21 hosted `affected` receipts since CI-5, and my closure computation for every mapped root, would skip only `test_baseline_diff.py` and `test_sweep_check.py`: 30 IDs, 0.02 s modelled.
- The always-run groups `workspace-wide` and `workspace-control` hold the heavy modules: `test_checks`, `test_golden`, `test_dev_transitions` and `test_renamed_paths`. The `depends_on` closure then selects every other group.
- Independently, `vision-consumer-contract` is required and took 63–97 s in all 10 runs, with `consumer_proof_required: true` on every receipt. The aggregate adds another 12–18 s.
- The floor with the current required jobs is therefore more than 75 s even if unit tests took no time at all.

**Smallest fix:** amend the owner question with these measurements. Reaching ≤ 45 s would need narrowing the always-groups or the consumer requirement for planning-only changes, which is new scope requiring a decision. The routing switch alone does not do it.

**How to prove the fix:** the owner's CI-6 ruling cites the corrected premise.

### N1: The shadow receipt falls back to `full` when the PR event's `base.sha` is stale. **Non-blocking**

**Evidence:**
- 3 of 30 post-CI-5 PR runs show `event identity unavailable: PR base/head do not identify the checked merge candidate`: 47591608463, 47593688809 and 47597912814.
- `_event` requires the merge parents to be `[event_base, event_head]`. GitHub merges against the current base tip, while the payload's `base.sha` can lag behind it.
- Workspace-validation already handles this by checking `HEAD^2 == head.sha` and then using `HEAD^1` as the base.

**Effect:** fail-safe, but it loses shadow data, and after a routing switch it would silently cost speed on longer-lived PRs.

**Fix:** in `scripts/ci_selection.py::_event`, require `parents[2] == event_head` and use `parents[1]` as the base. Keep `base not in (None, parents[1])`.

**Proof:** a fixture test in which main advances after the PR's recorded base, then one hosted PR receipt in `affected` mode for that situation.

### N2: Wrong run cited as the hosted proof for #3033's head and as CI-6's parity control. **Non-blocking**

**Evidence:**
- Run 47585079584 on `e9764adc` is `cancelled`.
- The green run is **47585493466**, a separate run on the same head triggered by the description `edited` event, not a re-run. `run_attempt` is 1 for both.
- Board 7448170316 says "run 47585079584 and its re-run". GO 7448581960 calls 47585079584 "the green full-control run". The R GO also lists it.

**Fix:** correct the citations to 47585493466.

**Proof:** `gh api repos/banodoco/astrid-dev/actions/runs/47585493466` shows `success` on `e9764adc`.

### N3: CI-5 parity evidence is for candidate `7ee3c309`, not the merged head. The evidence file lives only on a task branch. **Non-blocking**

**Evidence:**
- `evidence/ci5-parity.md` at `da14ee9b` covers the scratch merges `fe37346c` and `2a2d81f9` on `7ee3c309`.
- The merged head `e9764adc` adds main's `scripts/otto_dev.py` (+224/−64) and a groups-JSON line (`test_gh_cache.py`).
- Its only hosted receipt, run 47585493466, is `full` because the policy changed. So no affected-mode receipt exists for that exact head. Post-merge PR receipts do supply ongoing affected-mode shadow evidence on later mains (21 runs, all full census green).
- `da14ee9b` is reachable only as the head of `task/change-aware-validation/CI-5`. Task branches are being deleted after merges.

**Fix:**
- Copy `ci5-parity.md` into Otto `dev/projects/change-aware-validation/evidence/`.
- Add a note that the merged head differs from the measured candidate, and cite the post-merge receipt survey.

**Proof:** the file is present on the project branch, with its source SHA.

### N4: Project records lag the merges. **Non-blocking**

**Evidence:**
- At `e7cbba6`, the `tasks.md` rows for CI-5 and CI-6 are still `[ ]` with no MERGED link.
- `costs.md` has no CI-6 attempts. The measurement record is supposed to own timing, but the v1 regression (8m50 → 9m29) and v2 (→ 7m41) appear only in PR #3047's comments.
- #3047's description still describes v1: census weights, "six tests" and a 393 s model.

**Fix:**
- Add CI-6 attempt rows to `costs.md` with the run IDs and the table in §6 of this report.
- Mark CI-5 MERGED. Leave CI-6 open pending the owner's ruling.

**Proof:** the project-branch diff.

### N5: CI-6 weighting is static and only partly measured. **Non-blocking**

**Evidence:**
- No fixed-fixture rounds, and cold and warm runs were not separated.
- The candidates differ between runs (1,211 against 1,179/1,182 IDs).
- After CI-6, the max−min shard spread is still 105–190 s, against the model's perfect balance of 342.8 s.
- At `a4ba7de8`, 10 split-class tests already run on the default weight (32.3 s each).
- A new heavy class would get the default of 1.708 s. This can never drop a test, but it can quietly re-create the imbalance.
- `_number` accepts `NaN` and `Infinity` from JSON. This cannot cause divergence, because both jobs compute identically, but it breaks the balancing.

**Fix:**
- Record per-ID durations in the shard receipts, as already proposed.
- Add a periodic weight refresh from named runs.
- Reject non-finite weights.

**Proof:** unit tests for the non-finite weights, plus two consecutive runs after a refresh.

### N6: Partial "Re-run failed jobs" can never pass the aggregate. **Non-blocking (inference, not hosted-tested)**

**Evidence:** the aggregate downloads only `docs-shard-${run_attempt}-*` and requires `receipt.attempt == current`. Shards that passed in attempt 1 are not re-run, so attempt 2 always lacks them.

**Effect:** fail-closed, but contributors may think the gate is broken.

**Fix:** document "re-run all jobs", or accept receipts from earlier attempts of the same run when the shard job itself was not re-run.

**Proof:** one deliberate partial re-run on a scratch PR.

### N7: Hosted fault coverage of the aggregate after CI-6 is a single fault. **Non-blocking**

**Evidence:**
- The injected-receipt attacks (missing or duplicate shard, wrong tree, run or attempt, duplicate or missing ID, serial mismatch) run only when `head_ref == task/change-aware-validation/CI-2`. They have not run against the new weighted partition.
- The aggregate's `validate()` is unchanged. My inference is that it still refuses these, but it lives inline in YAML and has no unit test.

**Fix:** move `validate()` into a `scripts/` module, or into `ci_shards.py`, with unit tests for each fault, and call it from the aggregate.

**Proof:** the unit tests, plus one green hosted run.

### N8: The receipt's module inventory is not the executed census. **Non-blocking (carry to routing)**

**Evidence:**
- `scripts/qualification/test_runpod_check.py` is mapped, in `workspace-wide` since #3033, and listed in `selected_modules`.
- `unittest discover -s scripts` never runs it, because `scripts/qualification/` has no `__init__.py`.

**Fix:** routing must translate modules into discovered IDs and refuse any module with no discovered IDs.

**Proof:** a fixture test.

### N9: Representative-matrix rows without injected defects. **Non-blocking (carry to routing)**

**Evidence:** per `ci5-parity.md`, these rows have no injected defect:
- the pack row (malformed header, missing dependency, bad link);
- the owner/status variants;
- the template and pipeline defects;
- a role or workstream independent of the handbook.

**Fix:** add these injected-defect fixtures before routing, alongside R1.1(a).

### N10: Editing a PR description cancels its running gate. **Non-blocking (operational)**

**Evidence:** `on.pull_request.types` includes `edited`, together with `cancel-in-progress`. This was observed on #3033 (job 145879494706).

**Fix:** drop `edited`, or document it.

## Carried limits

- **Shadow only.** No required work is skipped, and no receipt is authoritative. The merged changes are safe because the full census, the consumer proof and the unchanged checks all still run.
- **CI-6's 45 s budget:** unmet, awaiting the owner (R1.2 corrects the premise).
- **F4:** actor and judge freshness and sandbox provenance are outside CI-5's scope.
- **Workflow self-edit:** under `pull_request`, a PR's own `docs.yml` governs its run. Self-exemption by editing the workflow is excluded by the threat model (crafted bypass). Accidental edits are covered only by review and by the main-push full run.
- **Skips are accepted as-is.** The 11 skips are identical in every run I checked. The aggregate accepts any `skip` and `expected-failure` verdict without a baseline-count comparison, which is CI-2's pre-existing semantics.
- **Weights are a model.** I spot-checked the weights against one main run's logs and did not re-derive the setup-estimation method.
- **What I did not check:** I did not run the full census locally, did not re-run the hosted jobs, and did not inspect CodeQL or the App parser internals.
