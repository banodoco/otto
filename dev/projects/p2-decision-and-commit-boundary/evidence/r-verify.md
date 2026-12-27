# P2 R-verify — independent read-only verification

**Project:** `p2-decision-and-commit-boundary` — *Decision and commit boundary*
**Stop:** the one uncounted read-only `P2 R-verify` authorized by the owner (`@peteromallet`, 2026-12-27, [#174/8108138417](https://github.com/banodoco/otto/issues/174#issuecomment-8108138417) §1) — **not** a second counted `R` round.
**Head under review:** `banodoco/otto` `main@36889e8e09d7642169bf7c6bd78fe125fe433f1c`
**Change reviewed:** the integrated P2 landing and its record chain, in the state reached after the `R1.1` owner disposition (Option A deferral).
**Worktree:** `/home/ec2-user/wt/p2-rverify` (read-only; detached HEAD, clean) · **Base control:** `/tmp/p2rv-base` at `c937bcb963a5870e9e62596e7afd2355d4b606a7`
**Route:** `S` — independent read-only verifier; author of none of P2-1 … P2-7, `RS2`, `RS2-verify`, `RS2-verify-2`, `R` or `R1.1`.

## Verdict: **ACCEPT**

The P2 landing is intact and green at the candidate head, no consumer repository was edited, and the one prior blocking finding (`R-1`) is closed by the owner's Option A deferral, whose record is accurate and durable and whose two load-bearing empirical claims reproduce from retained artifacts. No new blocking finding exists on the candidate head.

On this `ACCEPT`, `PK-4b-core → PK-9b → PK-13a` are dispatched and `P3-2`'s P2 gate is cleared.

## Criterion table

| # | Criterion | Exact command run | Observed result | Verdict |
| --- | --- | --- | --- | --- |
| 1 | All eight merges are ancestors of HEAD | `for c in 1432241 911dd80 b1d54a0 16348c6 40bbcfcd d6f65ac9 c0aa6988 61f29dbf; do git merge-base --is-ancestor $c HEAD && echo "$c ancestor"; done` | All eight report **ancestor** (`14322411`, `911dd804`, `b1d54a0b`, `16348c6b`, `40bbcfcd`, `d6f65ac9`, `c0aa6988`, `61f29dbf`). | **PASS** |
| 2a | Preserve files byte-unchanged vs base (literal) | `git diff --exit-code c937bcb9 -- dev/otto.toml tests/test_builtins.py tests/test_declarations.py tests/test_strata_dag.py` | `dev/otto.toml`, `tests/test_builtins.py`, `tests/test_declarations.py` **byte-identical** (blobs `452cd7bf`, `1cefe455`, `0669082f`). `tests/test_strata_dag.py` **differs** (blob `20cf6661` → `3e45f380`), introduced **after** the R head by non-P2 commits (`36628623` PR #979, `84028d6a` PR #984). Exit `1`. | **PARTIAL** — not P2-attributable (note N1) |
| 2b | Same preserve files unchanged across the P2 landing | `git diff --exit-code c937bcb9 11b01524 -- …` (and `c937bcb9 61f29dbf`) | Exit `0`, empty diff for all four; `tests/test_strata_dag.py` blob at `11b01524` = `20cf6661` = base. The P2 scope note holds. | **PASS** |
| 2c | `tests.test_strata_dag` green on candidate | `python3 -B -m unittest tests.test_strata_dag` | `Ran 15 tests in 9.082s` / `OK`. | **PASS** |
| 2d | Focused P2 suites green on candidate | `python3 -B -m unittest tests.test_p2_6_commit_boundary tests.test_p2_6_lifecycle_state tests.test_p2_6_release_gate tests.test_p2_7_declared_change_identity tests.test_strata_dag tests.test_declarations` | `Ran 79 tests in 27.443s` / `OK`. | **PASS** |
| 2e | Broader P2 modules green on candidate | `PYTHONPATH=tests:. python3 -B -m unittest tests.test_p2_1_pure_plan tests.test_p2_2_apply_boundary tests.test_p2_journal_key_scope tests.test_p2_3_boards_codec tests.test_p2_4_health_projection tests.test_p2_5_delivery_lifecycle tests.test_release_train tests.test_effects tests.test_send tests.test_transitions tests.test_builtins` | `Ran 222 tests in 26.162s` / `OK`. | **PASS** |
| 3 | Package identity | `git rev-parse HEAD HEAD^{tree} HEAD:otto`; `python3 -c 'import otto; print(otto.__version__)'` | head `36889e8e09d7642169bf7c6bd78fe125fe433f1c`, tree `b6cdf13b9edc39cf5abbbd39af0e2617f0462b3b`, `otto/` tree `e87ad3c193348e49c39935d938c2dc4a75574ba3`, `otto.__version__` = `0.6.0`; `pyproject.toml` name `banodoco-otto`. Distribution *metadata* is not installed in this interpreter. | **PARTIAL** (version/branch identity PASS; dist metadata uninstalled) |
| 4 | `otto check` in `dev/` no worse than base | `python3 -B -m otto.cli --root dev check` at the candidate and at `/tmp/p2rv-base`; `diff` | Both emit the single line `ERROR skill-packages-current: generated skill packages are missing`, both exit `1`; `diff` **identical**. No new gap. | **PASS** |
| 5 | No consumer repository edited | `git diff --name-only c937bcb9 HEAD \| grep -iE 'astrid\|2nd-rm\|otto_dev\|marketing'` (also over `c937bcb9 11b01524`) | `grep` exit `1` (no match) in both ranges. P2 landing files are only `otto/declarations.py`, `otto/transitions.py`, `tests/test_p2_7_declared_change_identity.py` and project records. | **PASS** |
| 6 | `R1.1` deferral record accurate and durable | read `inputs.md` "Owner decisions" + `tasks.md` rows; re-ran the underlying probes | (i) record states **"`R1.1` is deferred, not cleared"**; (ii) it states astrid-dev parity "was never produced; the pinned experiment is a **neutral no-regression result, not parity**"; (iii) `2nd-RM` pin corrected to `b65d700881…` with `6f79e4fb48` marked a **mis-pin**; (iv) the deferral assigns the parity proof and seven-section deletion to the `astrid-dev-adoption` pack's `SW-9`/`AD-4` cards. | **PASS** |
| 6a | `2nd-RM@b65d700881` dry-plan parity claim | probe on otto `v0.5.0@31249c4d` vs `main@5910977d` | **Identical on both revisions**: `complete-ta-task` dry-run, `record-attempt` failed, `record-review-verdict` dry-run — same changes/errors; `nothing written: True` on both. | **PASS** |
| 6b | `astrid-dev@8a160af7` measured-blocker claim | `git -C …/astrid-dev show 8a160af7:otto.toml \| grep -cE '^\[dispatch\]'`; `… grep -cE 'software_policy\|software_proofs'`; seven-name dry-plan probe | `[dispatch]` = `0`; `software_policy/software_proofs` = `0`; all seven resolve the pack declaration and `refused` with `gate:software-policy` / `gate:software-closure`; `files unchanged: True`; proof module `7747` lines vs `8101` (16 defs / 7 entries deleted). | **PASS** |
| 6c | `6f79e4fb48` mis-pin claim | `git -C /tmp/2rm-r11 cat-file -t 6f79e4fb48` | `fatal: Not a valid object name` locally; the reachable tip reproduces at `b65d700881`. The GitHub `HTTP 422` half needs network and was not re-run. | **PARTIAL** (mis-pin consistent locally; HTTP evidence not re-runnable offline) |
| 7 | Round accounting | `grep -nE 'rounds used\|uncounted\|R-verify' tasks.md` | `RS2` = "rounds used: **1 of 1**"; `R` = `[x] [HOLD] … 1 of 1` (no second counted round claimed); `RS2-verify` / `RS2-verify-2` = **Uncounted**; this `R-verify` recorded in `inputs.md` owner decisions only. | **PARTIAL** — intent PASS; no `tasks.md` row yet (note N3) |
| 8 | New blocking finding on candidate head | inspection + suites above | **No.** | **PASS** |

## Findings (blocking)

**None.** No patch-introduced blocking defect was found. `R-1`'s open half (the missing `astrid-dev@8a160af7` deletion-parity proof) is resolved by the owner's dated Option A deferral recorded in `inputs.md` and the `R1.1` row, and the deferral's two load-bearing empirical claims reproduce from retained artifacts (6a, 6b).

### Non-blocking observations

- **N1 — the literal preserve-check command is non-empty at the candidate head, from non-P2 commits.** `tests/test_strata_dag.py` differs vs `c937bcb9` (`20cf6661`→`3e45f380`), introduced by `36628623` (PR #979) and `84028d6a` (PR #984), both landed **after** the R head `11b01524` and outside P2. The P2 range `c937bcb9..11b01524` is byte-clean (2b) and the suite is green (2c). Not a P2 defect.
- **N2 — release master rows are stale by design.** `dev/releases/architecture-consolidation.md:95` (`astrid-dev` parity … `pass`) and `:101` (`2nd-RM` parity … `6f79e4fb → adoption SHA` … `pass`) still carry the pre-deferral status and the mis-pin; `evidence/r1-1.md` and `inputs.md` state the release master is not edited here (owner sign-off required). A deliberate, owner-gated omission, not an introduced defect.
- **N3 — no `R-verify` row in `tasks.md`.** The authorized uncounted `R-verify` appears only in `inputs.md`. Round-accounting integrity (no second counted `R`) still holds.
- **N4 — distribution metadata uninstalled.** `importlib.metadata`/`pip show banodoco-otto` finds no package in this interpreter; identity is source-derived (`pyproject` name `banodoco-otto`, `otto.__version__` `0.6.0`).
- **N5 — post-R commits touched the P2 seam.** `3df6827e` (PR #967) and `e555d326` (PR #970) modify `otto/transitions.py` and `otto/effects.py` after `11b01524`. These are separate fixes; `otto.application.apply is otto.transitions.apply` is still `True`, `_argument_items` / `_declared_binding` / `_content_identity` are present in `otto/declarations.py`, and every P2 suite is green on the candidate — no regression.

## Provenance

- **Worktree:** `/home/ec2-user/wt/p2-rverify` (read-only; detached HEAD, clean).
- **Candidate head:** `36889e8e09d7642169bf7c6bd78fe125fe433f1c`; tree `b6cdf13b9edc39cf5abbbd39af0e2617f0462b3b`; `otto/` tree `e87ad3c193348e49c39935d938c2dc4a75574ba3`.
- **Base control:** `/tmp/p2rv-base` at `c937bcb963a5870e9e62596e7afd2355d4b606a7`.
- **Package:** `banodoco-otto`, `otto.__version__` `0.6.0`.
- **Route deviation, disclosed:** the assignment named route `S`; the session ran natively on this EC2 host on the Modal DeepSeek family rather than route `S`'s provider — the same deviation `RS2`, `RS2-verify`, `RS2-verify-2`, `P2-5`, `R` and `R1.1` each recorded; not itself a finding.
- **Isolation:** only local `git` (read-only), `python3 -B` (`unittest`, module imports), `diff`, `grep`, `md5sum` were used. No network, no external provider, no `gh`/`pip install`, no consumer checkout mutation; `/home/ec2-user/astrid/astrid-dev` was inspected with `git show`/`cat-file` only and `/home/ec2-user/astrid/otto` was not touched. No test, fixture or oracle line was edited, skipped, loosened or deleted. Checks reported PARTIAL could not be fully re-executed offline and are marked as such rather than treated as pass.

Signed: boards-hosts-orchestrator (invoking the independent verifier on the owner's authorization)
