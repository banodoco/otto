# Delivery R: independent review, round 1 of 1

**Verdict: HOLD**, with 2 blocking findings. Both are cheap; a focused confirmation can close them without a second round.

| | |
| --- | --- |
| Date | 6 December 2026 |
| Candidate | `project/release-lane-delivery` @ `76119e05364d86aaf3684400aaa0162e1052719f` |
| GO | [#61/7456804549](https://github.com/banodoco/otto/issues/61#issuecomment-7456804549) |
| Reviewer | A fresh, read-only reviewer with no stake in the work, given the code, boards and evidence rather than the orchestrator's conclusions. It was launched by the orchestrator session that authored and merged RD-6 (see N7). |

## Summary

The delivery implementation works:

- the realistic bad inputs tried did not get through;
- the rehearsal reproduces on current `main`;
- RD-1 to RD-5 are real.

## Blocking findings

### B1: the package's delivery checks switch off silently

**Evidence:**
- `otto/delivery_guards.py:73-98` (`delivery_selected`) turns the guards on only when the workspace's `pipelines/delivery.toml` and its relation rules equal the installed package's copy exactly. Otherwise `checks.py:440` and `transitions.py:193` drop them without a diagnostic.
- The reproduction used a delivery workspace with the installed wheel, with two active lanes sharing projects:
  - `otto check` exited 1 (`conflicting current lanes`);
  - after changing one valid line (`includes-project per_source` from `one-or-more` to `any`), `otto list` showed no delivery checks and `otto check` exited **0**;
  - transitions still refuse (`unknown transition`).
- Any future package change to `templates/delivery/delivery.toml` would switch the checks off in every adopted workspace in the same way. No test covers this.

**Smallest fix:** when the workspace declares release or lane kinds, either delivery relation, or a `delivery.toml`, and the selection is not canonical, register a failing check that says the delivery guards are inactive.

**Proof:** a test with a drifted pipeline that expects `check` to exit 1, then the guard and wheel suites rerun.

### B2: the identities in the publication proposal cannot be re-verified

**Evidence:**
- Two builds of the same tree give different wheel digests (`c41a7cbe…` and `8b0d7ebc…`).
- The installed RECORD depends on the venv, because the `bin/otto` shebang differs: one wheel gave `ff6ed548…` and `da33cc4b…`.
- `resources_sha256` is keyed by absolute path (`cli.py:321`): one wheel gave `cc68cb68…` and `864f73e1…`, and the preview IDs differed too.
- So the RD-6 evidence overstates that the preview identity discriminates a changed source. Only the guidance `content_sha256` does.
- `workspace-delivery.md:116-117` asks RD-7 to match `$WHEEL_SHA256` and `$INSTALLED_RECORD_SHA256`. Consumers install from the git tag, rebuild the wheel, and cannot match these values.

**Smallest fix:**
- Build with `SOURCE_DATE_EPOCH` set to the commit time; this was reproducible (`5468d520…` twice).
- Use the wheel-internal `dist-info/RECORD` digest as the content identity. It was identical for `f1be6a4b` and `76119e0` (`50b55c60…`).
- Treat the installed RECORD as specific to its venv.
- Correct the RD-6 evidence claim.
- Update `RELEASING.md`, `workspace-delivery.md` and the RD-6 evidence accordingly.

**Proof:** two independent builds and installs give the same identities.

## Non-blocking findings

**N1: the candidate is not the joined M2 package.**
- The contribution implementation is not in `76119e0`: `otto/contribution*.py`, `templates/contribution`, the workflow and its guidance, 20 files and +5,007 lines.
- Foundation, validation and `main` add no packaged change.
- A trial merge (contribution, then validation, then `main`) has record-only conflicts, and the full suite passes on it: 873 OK, 1 skipped.
- M2 assembly must rebuild and refresh the RD-6 proof on the real merge.

**N2: stale records.**
- On the candidate, the `tasks.md` RD-6 row is `[ ]` and still says the installed refusal is blocked and that there are 13 references.
- RD-5 FIX is not recorded, although `main` has it via PR #141.
- The real figures are Gate A 4/9, Gate B 6/9 and 15 errors; the reviewer reproduced 15 with both v0.3.0 and v0.3.1.
- Reconcile with `main`, and tick RD-6 citing MERGED #61/7456542878.

**N3: `_run_start` matches by substring** (`delivery_guards.py:348-349`).
- `--manager m --session s` was accepted against "mgr s1".
- An old `s1` would pass after a rebind to `s12`.
- Match whole tokens instead.

**N4: the pinned check is red only on the old pinned reader.**
- The candidate passes `otto check` on `dev/` (exit 0), so this is not an M2 blocker.
- The owner's exception (#56/7456531088) covers only PRs into the project branch. Merging into `main` before the tag needs an explicit ruling.

**N5: version.**
- `__version__` is still `0.3.1`, the same as M1. M2 needs a reviewed bump; the version guard would refuse `v0.3.1`.
- The README install example still says `v0.3.0`.

**N6: local adapters.**
- A local adapter whose check IDs match the package's replaces them; this is labelled `[adapter]` in `otto list`.
- Otto dev keeps `dev/delivery.py` until the declaration cutover.

**N7: independence.** The reviewer was launched by the session that authored and merged RD-6 and relayed the owner's rulings, and could not confirm the owner's words.

## Operational claims carried to M2 and RD-7

**At M2:**
- the exact joined commit, tree, version and tag, with the B2 identities;
- the final installed RD-6 refresh;
- the 4 owner-disposition rows: foundation actor/judge, contribution live claims, RD-3 cold-read, and host/tool/wake;
- the publication decision.

**At RD-7:**
- recapture Gate B against current `main`, including the changed contribution pack and the live boards, cursors and custody;
- decide whether Route B (the 5-line `[delivery]` block in `dev/otto.toml`) is part of RD-7;
- rebuild `.generated/` after the install moves;
- retire the adapter and the bootstrap;
- show a real handoff and the cold-read and wake limits;
- apply each preview from the same venv that produced it.

**Unenforced and correctly disclaimed:** receipt authenticity, any `reviewed_updates` authority, and fork self-trust.

## What the reviewer ran

- Re-verified candidate `76119e0` with `ls-remote`. The diff from `f1be6a4b` touches only `dev/`.
- Built wheels for `76119e0` and `f1be6a4b` and installed each into a fresh venv:
  - their contents and wheel-internal RECORDs are identical;
  - RD-6's wheel digest `71d90847…` and RECORD `adb5c8cd…` were not reproducible (B2).
- `python -m unittest discover -s tests`: 727 OK, exit 0.
- Installed refusals from site-packages:
  - conflicting lane: `check` exit 1 and ready exit 1;
  - baseline ready: exit 0;
  - then the B1 and N3 probes above.
- `rd6_rehearsal.py` on current `main` `f93f356`:
  - Route A was empty and a no-op;
  - Route B gave the same 5-line delta;
  - the second run was a no-op, and rollback was exact.
- Pinned v0.3.0 and v0.3.1 checks on `dev/`: exit 1, 15 errors. The installed candidate's check on `dev/`: exit 0.
- Board #61 (198 comments): every RD-1 to RD-6 READY-PROOF and MERGED comment exists, and every cited head is an ancestor of the candidate.

**Not verified:**
- the owner's quoted words;
- live custody and cursors;
- actor, judge, host or wake runs;
- a CI run on `76119e0` itself, as none exists. PR head `ac2037a8` has Tests green and `check (pinned)` red.

## Fixes applied

On `claude/rdr-fix-1796558591`, after `bea16be4`. No version, tag, pin, workflow or `tasks.md` change.

| Finding | Commit | Change |
| --- | --- | --- |
| B1 | `9f1f303` | `otto/delivery_guards.py`, `otto/checks.py`: a workspace with delivery intent (a `release` or `lane` kind, a `has-lane` or `includes-project` relation, or `pipelines/delivery.toml`) whose selection is not canonical gets a failing `delivery-guards-active` check that names the reason. Workspaces with no delivery intent are unchanged. |
| N3 | `2f9b18d` | `otto/delivery_guards.py`: `_run_start` matches `--manager` and `--session` as whole ID tokens. |
| B2 | `7798bec` | `RELEASING.md` [package identities](../../../../RELEASING.md#package-identities), `dev/releases/workspace-delivery.md` and the [RD-6 evidence](rd6-installed-adoption-rehearsal.md#reproducible-identities-r-b2-2026-12-06). `resources_sha256` is unchanged and carried as a limit. |

Proof, in a fresh clone with Python 3.13.18:

| Command | Exit | Result |
| --- | ---: | --- |
| `python -m unittest tests.test_delivery_guards` | 0 | 20 OK, including the new B1 drift, no-intent and N3 token tests |
| the same B1 and N3 tests against the pre-fix code | — | `FAILED`, as expected (B1: no `delivery-guards-active`; N3: `m`/`s` accepted) |
| B1 drift through the `otto check` CLI entry point in that test (pipeline `includes-project per_source = "any"`, then the same in the `otto.toml` relation) | 1 | `delivery-guards-active: delivery guards are inactive: …`; canonical restore exits 0 |
| `tests.test_delivery_setup` / `test_delivery_qualification` | 0 | 4 OK / 9 OK |
| `test_starter_wheel.py` / `test_starter.py` / `test_starter_upgrade.py` | 0 | 1 OK (wheel-run guards 20 OK) / 10 OK / 2 OK |
| `python3 -m unittest discover -s tests` | 0 | 730 OK |
| two `SOURCE_DATE_EPOCH` builds of `76119e05`, then installs into two venvs at different paths | 0 | whole wheel `414253e1…` twice; wheel-internal `RECORD` `50b55c60…` for every build; installed `RECORD`, `resources_sha256` and preview ID differ by venv |
| from `dev/` with this checkout installed in a fresh venv: `otto skills build`, `otto views generate`, `otto check` | 0, 0, 0 | |
| `git diff --check` | 0 | |

## Focused confirmation (2026-12-06): ACCEPT

This is a focused confirmation of the fixes above, not a second round; round 1 of 1 stays the only round. A fresh reviewer was given the original findings and the code and its proof, but not the lead's conclusions. They worked in their own clone at fix head `4a837561`, which was merged as `14312f2b` (#148), using Python 3.13.18.

**Verdict: ACCEPT.** B1, B2 and N3 are resolved, with no new blocking findings.

**Reruns**
- Focused suites (`test_delivery_guards`, `test_delivery_setup`, `test_delivery_qualification`): 33 OK.
- `unittest discover -s tests`: 730 OK.
- `git diff --check`: exit 0.
- From `dev/`: `otto skills build`, `otto views generate` and `otto check` all exit 0.

**B1: the reviewer's own drift cases on a copy of `dev/`**

| Case | Exit |
| --- | ---: |
| pipeline `per_source = "any"` | 1 |
| the same change in the `otto.toml` relation | 1 |
| `delivery.toml` renamed | 1 |
| comment-only edit (TOML equal) | 0 |
| plain `otto new` starter | 0 |

Intent drifts silently only on full de-adoption. A local override with the same ID needs deliberate code, which matches N6. Transitions fail closed with "unknown transition".

**N3:** `_has_token` refuses `s1` against `s12`, `s1-old`, `old-s1`, `s1_2` and `s1.2`, and refuses an empty token. It accepts dotted and hyphenated IDs, a backticked ID, and an ID at the end of a sentence.

**B2:** builds with `SOURCE_DATE_EPOCH` and `--no-build-isolation` of `76119e05`, using setuptools 84.2.1.

| Build | Whole wheel | Internal RECORD |
| --- | --- | --- |
| `tar.umask=0022` export, twice | `137a74e9…` | `50b55c60…` |
| `git+https` | `137a74e9…` | `50b55c60…` |
| `0664` export | `414253e1…` | `50b55c60…` |
| setuptools 80.9.0 | — | `22bee821…` (only the `WHEEL` line differs) |

- The fix head gives a stable RECORD of `d91f0a22…`, so M2 must record a fresh identity.
- The docs no longer overclaim.
- The fixer's two open points (the whole-wheel digest depends on file modes and the setuptools version; transitions say "unknown transition" on drift) are acceptable.

**New, non-blocking (carried to M2)**
- **N-a:** a workspace that declares its own `release` or `lane` kind, without adopting delivery, now fails `delivery-guards-active`. A plain starter with `[kinds.release]` exits 1, and there is no opt-out. This goes in the M2 release notes.
- **N-b:** when the guards are inactive, a local override of `delivery-guards-active` shows no `[adapter]` label in `otto list`. This joins N6.
- **N-c:** the `RELEASING.md` setuptools sentence was too general. It is narrowed in this change to the versions that were compared.
