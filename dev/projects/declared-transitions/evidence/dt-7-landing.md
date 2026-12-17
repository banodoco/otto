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
