# R round 1 — Post-RS completion and landing verification

**Project:** `p2-decision-and-commit-boundary` — *Decision and commit boundary*
**Head under review:** `banodoco/otto` `main@11b01524595b105df56bb9f5774378c33dc422b4`
**Reviewed change:** the project's integrated landing P2-1 … P2-7 (P2-1 `1432241`, P2-2 `911dd80`+`b1d54a0`, P2-3 `16348c6`, P2-4 `40bbcfcd`, P2-5 `d6f65ac9`, P2-6 `c0aa6988`, P2-7 `61f29dbf`), the `RS2 → P2-6 → RS2-verify → P2-7 → RS2-verify-2` record chain, and the adoption-proof bundle. Pre-fix base `c937bcb963a5870e9e62596e7afd2355d4b606a7`.
**Worktree:** `/home/ec2-user/wt/bh-orch-p2r` (read-only; nothing in any repository was modified)
**Route:** `S` — independent read-only verifier; author of none of P2-1 … P2-7, RS2, RS2-verify, RS2-verify-2, R.

## Verdict: **HOLD**

Criteria 1–4 and the "no consumer repository was edited" half of criterion 5 **hold** on the reviewed head: every card's merge is an ancestor of `11b01524`, the post-RS corrections are in the landed code, the four preserve-check files are byte-unchanged versus `c937bcb9` and `tests.test_strata_dag` is green, `otto check` in `dev/` is byte-identical to the base, and the project touched no consumer path.

Criterion 5's **two-part deletability claim does not hold**: the throwaway `astrid-dev@8a160af7` proof branch — the seven `*-transition` sections deleted and rewired onto `pack:delivery`, passing parity — was never produced, the pinned `astrid-dev` result is a *neutral no-regression* result rather than parity, and `2nd-RM@6f79e4fb` parity was never run. `plan.md` (Completion 3), the lane brief's two-part consumer rule (§94) and the release master's *Qualification and handoff* (line 89) place that proof on the framework card, and `RS2` round 1 explicitly assigned it to P2 and "carried \[it\] to the Owner venue at `R`". One blocking finding (R-1) opens. No other blocking finding.

## Criterion table

| # | Criterion | Exact command | Observed result |
| --- | --- | --- | --- |
| 1 | Integrated landing: P2-1…P2-7 merged on `main@11b01524`; receipts consistent | `for c in 1432241 911dd80 b1d54a0 16348c6 40bbcfcd d6f65ac9 c0aa6988 61f29dbf; do git merge-base --is-ancestor $c HEAD && echo "$c ancestor"; done` | All eight **ancestor of HEAD** (`14322411`, `911dd804`, `b1d54a0b`, `16348c6b`, `40bbcfcd`, `d6f65ac9`, `c0aa6988`, `61f29dbf`) — every merge commit each row names is present. **PASS** |
| 1b | `R`'s declared predecessor `RS2-verify-2` is `[x]` | `grep -n 'RS2-verify-2\|^| R ' dev/projects/p2-decision-and-commit-boundary/tasks.md` | Row **RS2-verify-2** = `[x] [ACCEPT]`; row **R** depends on `RS2-verify-2`. **PASS** |
| 1c | Seven rows and receipts consistent | `git log -1 --format='%H %s' <each receipt>` | P2-1 `#907`; P2-2 `#912`+`#931`; P2-3 `#925`; P2-4 `#949`; P2-5 `#951`; P2-6 `#959`; P2-7 `#962` — all match the rows. **PASS** |
| 2 | Post-RS fixes in the code | `git diff c937bcb9 61f29dbf -- otto/declarations.py otto/transitions.py` (stat `declarations.py` +120, `transitions.py` +15/−) | `invoke_declared` binds `**_declared_binding(item, workspace)` and `_argument_items(args)`; `_argument_items` accepts a `Mapping`; `_declared_binding`/`_content_identity`/`_declared_target`/`_resource_key` present. P2-6 seam present: `otto.application.apply is otto.transitions.apply` → `True`; `grep "from . import application\|_application" otto/declarations.py otto/transitions.py` → no match. **PASS** |
| 2b | RS2 accounting: `1 of 1`; both verifications uncounted | `grep -n 'rounds used\|uncounted' …/tasks.md` | RS2 = `[x] [Round 1 HOLD] … rounds used: 1 of 1`; RS2-verify = `[x] [HOLD] … uncounted`; RS2-verify-2 = `[x] [ACCEPT] … uncounted`. **PASS** |
| 3 | Pinned files byte-unchanged vs `c937bcb9` | `git diff --exit-code c937bcb963a5870e9e62596e7afd2355d4b606a7 -- dev/otto.toml tests/test_builtins.py tests/test_declarations.py tests/test_strata_dag.py` | `exit=0` (empty diff). Blob SHAs equal at base and head: `dev/otto.toml` `452cd7bf…`, `tests/test_builtins.py` `1cefe455…`, `tests/test_declarations.py` `0669082f…`, `tests/test_strata_dag.py` `20cf6661…`. **PASS** |
| 3b | `tests.test_strata_dag` green | `python3 -B -m unittest tests.test_strata_dag` | `Ran 15 tests in 4.766s` / `OK`. **PASS** |
| 4 | Package identity matches the landed commit | `git rev-parse HEAD HEAD^{tree} HEAD:otto`; `python3 -c 'import otto; otto.__version__'` | head `11b01524…`, tree `85ed77f2…`, `otto/` tree `65550907…`, distribution `banodoco-otto` `0.6.0`. See *Package identity* below. **PASS** |
| 4b | `otto check` in `dev/` no worse than base | `python3 -B -m otto.cli --root dev check > head.txt` (head) and at `/tmp/p2r-base` (`c937bcb9`, base) `> base.txt`; `diff base.txt head.txt` | `diff exit=0`; both `exit=1` with the single line `ERROR skill-packages-current: generated skill packages are missing`. **PASS — no new gap** |
| 5 | Adoption-proof bundle: two-part deletability claim evidenced | see *Adoption-proof bundle* below | **NOT MET** — framework-side deletability is evidenced, but the throwaway `astrid-dev@8a160af7` deletion proof branch (part 1's second half) is absent, `astrid-dev` parity is neutral, and `2nd-RM` parity was not run. **HOLD** |
| 5b | No consumer repository edited by this project | `git diff --name-only 6f2cf077 HEAD \| grep -iE "astrid\|2nd-rm\|otto_dev\|marketing"` | `grep exit=1` (no match). P2 files: `otto/{checks,transitions,application,effects,boards,send,health,release_train,permissions,builtins,declarations,delivery_guards,…}.py`, `templates/delivery/transitions/*.toml`, `tests/test_p2_*.py`, `dev/projects/p2-decision-and-commit-boundary/**`. **PASS** |
| 6 | New blocking finding | — | One (R-1), the open half of criterion 5. No other new blocking finding. **HOLD** |

### Focused suites run on the integrated head (all from `/home/ec2-user/wt/bh-orch-p2r`)

```
$ python3 -B -m unittest tests.test_p2_6_commit_boundary tests.test_p2_6_lifecycle_state \
      tests.test_p2_6_release_gate tests.test_p2_7_declared_change_identity \
      tests.test_strata_dag tests.test_declarations
Ran 73 tests in 17.505s
OK

$ PYTHONPATH=tests:. python3 -B -m unittest tests.test_p2_1_pure_plan tests.test_p2_2_apply_boundary \
      tests.test_p2_journal_key_scope tests.test_p2_3_boards_codec tests.test_p2_4_health_projection \
      tests.test_p2_5_delivery_lifecycle tests.test_release_train tests.test_effects tests.test_send \
      tests.test_transitions tests.test_builtins
Ran 215 tests in 18.210s
OK
```

Both green. No test, fixture or oracle line was edited, skipped or loosened by this review (read-only).

## Package / source identity

- Package: **`banodoco-otto`**, distribution version **`0.6.0`** (`otto.__version__`).
- Framework commit (the landing): **`11b01524595b105df56bb9f5774378c33dc422b4`**; commit tree **`85ed77f226da23dff2fa12d51b55c96114ec3fc6`**; `otto/` tree **`655509071da307b2766e5e47baa4b07a4bfc85e0`**.
- Pre-fix base: **`c937bcb963a5870e9e62596e7afd2355d4b606a7`**.
- `workspace_sha`: `dev/otto.toml` `sha256 = 03f4b3336ff0c1b1305c0142cdc65a2509a64d3de0d3c3fb8744e3104a601dfe` (blob `452cd7bf826d0de7941bb6a4f2acc121194e1312`), byte-unchanged versus the base.
- Sources reviewed: the evidence files `p2-5.md`, `p2-6.md`, `p2-7.md`, `rs2-round-1.md`, `rs2-verify.md`, `rs2-verify-2.md` under `dev/projects/p2-decision-and-commit-boundary/evidence/`. The P2-7 landing is exactly `c937bcb9..61f29dbf` (code: `otto/declarations.py`, `otto/transitions.py`, `tests/test_p2_7_declared_change_identity.py`); the later `61f29dbf..11b01524` range is the sibling `pk-11b-queue` lane plus the `rs2-verify-2` records and touches no P2 product file (`grep -E "otto/declarations.py|otto/transitions.py|otto/application.py|otto/release_train.py|templates/delivery|tests/test_p2"` over that range → no match).

## Adoption-proof bundle (criterion 5, the HOLD)

Evidence read: `plan.md` Completion 3 (`:52`), `tasks.md` P2-5 focused proof, the lane brief `guidance/workstreams/architecture-audit-and-refactor-lane/lane-pack-handoff.md:94–98`, the release master `dev/releases/architecture-consolidation.md:89` and its `Qualification and handoff` table, and `evidence/p2-5.md` §3/§6/§8.

Evidenced (framework side):

- `otto/dev` — all seven declarations resolve on `--root dev` (three workspace-shadowed, four packaged) and each runs its guards and refuses on workspace state, writing nothing (`p2-5.md` §8.2: digest files identical across two processes, `git status --porcelain dev/` empty).
- `astrid-dev@8a160af7` — the pin's own engine test is **neutral**: identical totals at base `40bbcfcd` and at the branch (`Ran 351 tests … FAILED (failures=6, errors=236)`), failing only on `cannot import name '_FENCE' from 'otto.views'` (`p2-5.md` §6.3.1). I confirmed `_FENCE` exists in `otto/views.py` at the framework pin `c2667fc1ec7e` and not at HEAD, so the failure is unrelated to P2.
- Seven successful dry plans — proven in-repo by `tests/test_p2_6_lifecycle_state.py::PackagedLifecycleDryPlanTests::test_all_seven_dry_plan_their_own_edits_and_posts_without_writing` (green in the 73-test run above), i.e. on a fixture workspace, not the pinned checkout.

**Not evidenced:**

- **No throwaway proof branch.** `p2-5.md` §6.3 states plainly: "The pinned checkout keeps its seven `*_effects` blocks, and no passing deletion parity is claimed … **No throwaway proof branch is pushed and no passing parity result is claimed for one.**" The lane brief §94 part 1 and the release master line 89 both require "a throwaway proof branch of that checkout at its pinned SHA, with the superseded code deleted and rewired onto the public seam, [passing] parity". `RS2` round 1 confirmed this and assigned it to P2: "the throwaway deletability proof still belongs to P2 (`plan.md:52`; release master:89) … The live check is waived for this merge and carried to the Owner venue at `R`, not counted as passed or itself a blocker here."
- **`astrid-dev` parity is neutrality, not parity** — the pin's suite fails identically before and after; no passing comparison exists.
- **`2nd-RM@6f79e4fb` parity was not run** (`p2-5.md` §6.2: the checkout is not reachable on this host; "No `2nd-RM` dry-plan parity was run and none is claimed").
- No dated owner disposition for the `astrid-dev`/`2nd-RM` parity rows exists in the project record (`inputs.md` "Owner decisions: None new") or in the release master's *Carried work* table ("At draft this release carries nothing").

The deletion itself is correctly **not** done here — no consumer path appears in the diff (`grep exit=1`) — so criterion 5's second clause passes; only the framework-side proof branch is missing.

## Findings

### R-1 (blocking) — The adoption-proof bundle's framework-side deletion proof is missing

- **Outcome.** Produce the throwaway proof branch the plan requires, **or** record a dated owner disposition deferring the `astrid-dev` / `2nd-RM` parity rows. Either closes R-1; both are cheap relative to the release gate it guards.
- **Route.** `X` (bounded execution off `main`), one author. The proof branch is a throwaway `/tmp` worktree of `astrid-dev` at `8a160af7` — **never** an edit to a consumer repository; the disposition is a records commit to `inputs.md`.
- **Scope.** `dev/projects/p2-decision-and-commit-boundary/evidence/**` and `inputs.md` (proof output / disposition record). No framework source; no consumer repository.
- **Depends on.** `R` (this report).
- **Focused proof.** A throwaway `astrid-dev@8a160af7` branch with the seven `*-transition` sections deleted and rewired onto `pack:delivery`, dry-planning its own edits/posts with parity to the pin — mirroring `tests/test_p2_6_lifecycle_state.py::PackagedLifecycleDryPlanTests` but on the pinned checkout; **or** a dated owner disposition (owner, claim, `baseline → adoption` tuple, remaining) recorded on the release master's `astrid-dev` parity and `2nd-RM` parity rows and in `inputs.md`.
- **Blocks.** Yes — `R` stays HOLD and the `P2 R → PK-4b-core` landing gate stays closed until the proof or the dated disposition is recorded.

### Why this is a finding and not a mere limit

`plan.md` Completion 3, `tasks.md`'s P2-5 focused proof ("the seven sections gone on the proof branch"), the lane brief §94 and the release master line 89 all put this proof on the framework card, and `RS2` round 1 — the project's own counted reviewer — ruled it "still belongs to P2" and carried it to `R`, "not counted as passed". `p2-5`'s two measured reasons (the pin's suite is incompatible with any current Otto, and deletion without the pack adapter leaves the consumer failing at its own call sites) are honest and I did not re-run them, but they explain *why the proof is absent*; they do not evidence it. An independent verifier must not accept an unevidenced contract item.

## New blocking finding

Only R-1 (above). No other new blocking finding. The post-RS corrections themselves are present and behave as their evidence claims: `run_transition` and `invoke_declared` both commit through `apply` (`otto/transitions.py:519–585`, `otto/declarations.py:2379–2393`), the four preserve-check files are byte-unchanged, `tests.test_strata_dag` is 15/15, and the P2-7 change identity and the P2-6 refusal families are green in the 73-test focused run.

## Provenance

Reviewed read-only from `/home/ec2-user/wt/bh-orch-p2r` at `main@11b01524595b105df56bb9f5774378c33dc422b4` under route assignment `S`. **Route deviation, disclosed:** the session ran on the Modal DeepSeek family rather than route `S`'s provider — the same deviation `RS2` round 1 and `RS2-verify`/`RS2-verify-2` recorded, and not itself a finding. Only local `python3 -B -m unittest`, `git` (read-only), `sha256sum` and `diff` were run; no external provider, network, gateway, install or consumer mutation. The base control was a throwaway read-only worktree `/tmp/p2r-base` of the same git directory at `c937bcb9`; `/home/ec2-user/astrid/astrid-dev` was inspected with `git show`/`cat-file` only and not modified. No test, fixture or oracle line was edited, skipped or loosened, and nothing was written into any repository. `RS2`'s single round stays recorded as the round-1 HOLD; this is `R` round 1 of 1.
