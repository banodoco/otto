# DT-7 landing evidence — consumer pins at Otto v0.5.0

**Task:** DT-7 landing (records GO-02 #131/7788639804; owner approval
16 Dec ~22:00Z recorded at #175/7787791922; Lead ruling "Transitions, do
now" item 1). Dispatcher-executed in records form after the route-X
packet was refused at preflight (#131/7788567719). One pull request per
consumer; each changes only its `otto.toml` pin. The dispatcher merges
nothing: the Transitions lane merges each consumer PR when its CI is
green (Lead ruling item 3).

Release: Otto tag `v0.5.0`, commit
`31249c4d46c88c55825c4fba2be005d4b02bbcd2`, wheel SHA-256
`9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4`.

## Astrid Marketing — landed green, and merged

- PR: banodoco/astrid-marketing#29, head
  `1bb5fda7cc40d278dc14b77e696da5f76ba012be`, branch `dt-7-pin-v0.5.0`
  off main `6f79e4fb48bb46abce85da1ce64d4ecde7f4359b`.
- Pin: commit `2c444949cf8a691431345c2199ca7df08ca8b65c` → `31249c4d…`,
  tag `v0.3.0` → `v0.5.0`. Two lines, nothing else.
- Proof: consumer CI on the exact head, clean GitHub Actions
  environment — `otto-check` PASS (40s, run 49932739641). This meets the
  ruling's proof shape (consumer's own CI on the exact head, clean env,
  DT-7.d diagnosis applied: no ambient interpreter shadowing in CI).
- Recovery: restore the two pin lines (`2c444949…` / `v0.3.0`) — the
  one-line-pair reversal already named in `dt-7-recovery.json`.
- Landed: merged to astrid-marketing `main` at 2026-12-16T23:37:26Z as
  `41b7598`, by the Transitions orchestrator on the proof above. This
  line and the heading were recorded after the merge; the dispatcher
  wrote the rest of this section before it.

## astrid-dev — STOPPED on a real failure (not merged)

- PR: banodoco/astrid-dev#5028, head
  `4de4cdf670f521abbe32ecf599d2e3e47c110029`, branch `dt-7-pin-v0.5.0`
  off main `bcd9d825a7ab…` (read before branching; pin verified
  `bea16be4712545516aba154361527b965ca00f13`, no tag line).
- Pin: commit `bea16be4…` → `31249c4d…`, one line, no tag line added.
- Proof result: consumer CI on the exact head (run 49932683841) FAILED:
  - `workspace-validation`: `ERROR delivery-guards-active: delivery
    guards are inactive: record kind lane not declared; the package's
    delivery checks and tran…`
  - `documentation-tests` shards 0–5 all fail (shard 0 alone:
    `FAILED (failures=37)`), dominated by `test_dev_transitions`
    claim/accept/close dry-runs failing in clean CI (e.g.
    `transition plan-claim: failed`, changed: none).
- Disposition per the ruling ("a consumer failure that is real, not
  environmental, stops that consumer's landing; post it on #174 at
  once"): posted at #174/7789863810 before this file. Nothing was
  merged; no test was weakened; declarations/scripts/tests untouched.
  Whether the break is package semantics in 0.5.0 or consumer config
  the new pin exposes is for the Lead's diagnosis/fix row — the
  failure is real in clean CI, unlike the DT-7.d invocation failures.
- Recovery if ever needed: restore the one pin line to `bea16be4…`.

## Environment and commands

- Consumer heads/pins read via GitHub API before branching (stop
  condition in the packet: neither differed).
- Scratch depth-1 clones under `/tmp/tdmgr/dt7land/` (`GIT_LFS_SKIP_SMUDGE=1`
  for Marketing), pin-only edits, pushed only the `dt-7-pin-v0.5.0`
  branch in each repo; clones deleted after pushes.
- Proof venue per consumer: its own GitHub Actions CI on the exact PR
  head (no Mac run needed or taken for the landing proof; the DT-7.d
  clean-environment conditions — no ambient `python3`/PYTHONPATH
  shadowing, env interpreter first — hold by construction in CI).
- This evidence file is the only change in banodoco/otto on
  `repair/declared-transitions/DT-7`.

Signed: transitions-dispatch-manager (records execution, merges nothing)

## Migration addendum — astrid-dev selects the canonical declaration (17 Dec)

Per Lead ruling #174/7790998739 item 1 (records GO-02 #131/7792939225
after three route-X preflight refusals), executed by the dispatcher:

- PR #5028 gained, on branch `dt-7-pin-v0.5.0` (new head
  `6157b9163576903d9ae054cea7abf7eae1c67928`): the `lane` record kind
  (form: root `releases`, files `*/briefs/*.md`, reader `adapter`, plus
  its `[ids.lane]` policy `[a-z0-9][a-z0-9-]*` — lane briefs exist at
  `releases/15/briefs/`, `releases/16/briefs/`); relations `has-lane`
  and `includes-project` field-equal to the package's
  `templates/delivery/declarations.toml`; and `pipelines/delivery.toml`
  replaced with the package's own content unedited (astrid-dev's prior
  custom pipeline file is preserved in the PR diff history). No other
  declaration, script or test changed. The lane kind/id-policy additions
  follow from the selection (guard requires kind `lane` declared;
  workspace config requires an ID policy per kind).
- CI rerun on the exact new head (run 49960870957): the
  `delivery-guards-active` error is gone (selection accepted).
  Remaining failures, sorted per the ruling:
  1. `delivery-invariants` ×4 — `releases/{12,13,14,16}.md` State
     `Final` is not in the canonical STATES vocabulary. Astrid-dev
     configuration following from the selection; normalising those
     four State lines is the named fix, outside this packet's named
     files, so not done here.
  2. Documentation-test shards (all 6; shard 0 failures=37) —
     dry-runs fail with `_api() missing 1 required keyword-only
     argument: 'credentials'`. Identical before the selection edits
     (run 49932683841): follows from the pin bump itself (the 0.5.0
     package calls consumer `_api` with a credentials kwarg the legacy
     astrid-dev adapter lacks — the adaptation DT-5's trial made).
     Posted on #174 at once (7794020498) as a possible TD repair row
     vs DT-5-landing sequencing question for the Lead. No script was
     changed under this packet.
- PR #5028 remains unmerged at the new head pending that ruling.
  Astrid Marketing's landing (#29) is merged and unaffected.

Signed: transitions-dispatch-manager (records execution, merges nothing)

**Addendum (invariants sorting, 17 Dec):** the four `delivery-invariants`
errors are not a one-line consumer fix. Renaming State `Final` →
`Released` locally clears the package invariant but breaks astrid-dev's
own `dev-record-contracts` ("State must be Draft or Final") and flips
release-carry semantics (16/17 errors). The trial edits were reverted;
PR #5028 stays at `6157b91`. Sorted as a package-candidate (STATES
vocabulary compat) vs DT-8-scope consumer migration, posted on
#174/7794078034 for the Lead's ruling. The `_api` credentials candidate
(#174/7794020498) stands independently.

**Addendum 2 — migration executed, remaining failures sorted (17 Dec):**
PR #5028 heads: `6157b91` selection → `da6fb067` DT-5 adapter/test-fixture
landing (from `b1ac3fe`, pushed first as `dt-5-trial-b1ac3fe` on
astrid-dev; declarations excluded) → `a8a72e89` release-state migration
(contract/current logic accepts `Released`; releases 12/13/14/16 moved;
before/after current lists identical: open {17,18,19}, terminal
{12,13,14,16}) → `f8c75543` frozen-record State-only exemption →
`c93e5395` regenerated views. CI run 49974570177 on `f8c75543`:
workspace-validation PASS; documentation shards 11 failures + 2 errors
(all pre-canonical pipeline/format expectations, e.g. lane-summary
rendering and authored-traversal tests) after the `_api` credentials
fix landed; vision-consumer-contract FAIL (app parser rejects
`Released` in the exported feed). Sorted on #174/7797117046 for the
Lead: shard expectations are consumer migration follow-up (DT-8 scope),
vision state vocabulary is app-side or exporter mapping. PR #5028
unmerged at `f8c75543` pending those rulings.

**Addendum 3 — third part executed (17 Dec, GO-06 records):** exporter now maps
package `Released` → app term `Final` in the public feed only
(`feed_state()` + test; vision-consumer-contract PASS on the new head).
Expectation updates following the named intended changes: declared
pipeline inventory (canonical stages/links replace the custom
goal/gap pipeline), verdict refusal diagnostic (`comment unavailable`
under the landed DT-5 adapter), lane-flow current-release selection
(`Released` terminal — the `account cap` suffix restored by selecting
the same current release as before). Remaining shard failures
(traversal/membership/multipath through the retired custom pipeline, and
the two skill-builder crash tests whose builder code is unchanged
candidate→release) are consumer delivery-machinery migration (DT-8
scope) or regression candidates, sorted on #174 — not expectation
tweaks. PR #5028 at `fa6d198` pending that ruling; nothing merged by
the dispatcher.

**Addendum 4 — CI on `fa6d198` (run 50003593883, complete):**
workspace-validation PASS, vision-consumer-contract PASS (exporter
mapping verified in CI), documentation shards 0/1/4 PASS (lane-flow
current-release fix and inventory expectation update verified; _api
adapter landing verified). Remaining failures are exactly the sorted
group from Addendum 3: shard 2 traversal/crash tests (5), shard 3
authored membership (1), shard 5 multipath roles (1). PR #5028 remains
unmerged at `fa6d198` pending the Lead's sorting rulings (DT-8 consumer
machinery migration vs TD regression rows). No further code changed
under this packet.

**Addendum 5 — DT-8 delivery migration stacked (17 Dec):** stacked PR
banodoco/astrid-dev#5051 (head `1173cf3b655ed9a7c47d14eb22bb3ec5a3e737d1`,
base `dt-7-pin-v0.5.0` reset to `f8c7554`) carries the third-part commits:
exporter mapping (7ae21ce), current-release terminal superset (b44add1),
inventory/verdict expectation updates (fa6d198), and delivery traversal
onto the canonical path (1173cf3: `deliveries_for_goal` composes retained
measures/addresses with includes-project/has-lane, direct includes
accepted where no lane chain exists; multipath traverse-spy assertion
replaced by exact-path/CLI assertions). Skill-builder crash tests pass on
astrid-dev main `d129e74c42` (old pin, both OK) and fail only on the pin:
explaining change is the builder staging layout (stage at public depth,
`bea16be4`→`31249c4d` diff in otto/skills/builder.py) — consumer test
paths updated in the stack, no package defect. CI run 50031872961 on the
stacked head: SUCCESS — workspace-validation, vision-consumer-contract
and all six documentation shards pass.

Merge order, recorded by the orchestrator at 12:33Z: the Lead ruled at
 [#174, 7802077427](https://github.com/banodoco/otto/issues/174#issuecomment-7802077427)
that the two pull requests merge together, base first. The base head
`f8c7554` does not hold the third-part commits, so it fails seven checks
on its own, among them the vision contract. It cannot go first without
putting a red head on astrid-dev's main. The orchestrator put the choice
to the Lead at
 [#174, 7804570977](https://github.com/banodoco/otto/issues/174#issuecomment-7804570977)
and again at
 [#174, 7805376673](https://github.com/banodoco/otto/issues/174#issuecomment-7805376673).
Nothing merges until the Lead rules on how the two land.
