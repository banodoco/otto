# PK-28 — Otto Dev first-class adoption, source vs installed fallback

**Status: OBSERVED, 2026-12-29 worker run.** Both named test modules were run against
the source checkout (main) and against a clean checkout of the installed fallback pin.
The reproduced rehearsal fact holds: the pinned software `v1` catalogue digest is
`9a3ef9ef…`, the main source catalogue digest is `8bff9df2…`, and the pinned wheel
refuses nothing when invoked with `-I` from the repository root. Nothing here is a
publication, pin bump, spend, or a switch of the released pin; the released switch
stays with SW-8.

This is a baseline receipt for [PK-28](tasks.md) and the shared
[consumer criteria](plan.md#first-class-consumers). It is not the independent `R`
review and does not close R.

## Identities

| Field | Value |
| --- | --- |
| Source head | `7f55efbda6b6b06f82aa110e9cefa40e211fa201`, tree `1aedd07ed4fd0551d78b1544864203d4f53fb5a2` |
| Installed fallback pin (`dev/otto.toml` `[otto] commit`) | `fb38a210786d5c8293cb13bed00c1dfb4333950e`, tree `fa539a7dfd734db6076a00b6255b3b64e1630501` |
| Pinned interpreter | `/home/ec2-user/astrid/otto.env/otto-pinned/bin/python3` (CPython 3.12.3), `banodoco_otto` `0.8.0`, `import otto` → `…/site-packages/otto/__init__.py` |
| Source interpreter | `python3` (CPython 3.12.3), `import otto` → `<checkout>/otto/__init__.py`, `__version__` `0.8.0` |
| `dev/otto.toml` | `sha256 17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b` |

The pin checkout was materialised read-only from the object store into a scratch
directory outside any checkout (`git archive fb38a210 | tar -x`, alternates pointed
at the shared object store, `git checkout -f fb38a210`), so `HEAD`/`git status` are
the real pin commit and tree. No checkout, `dev/otto.toml` or pin was modified.

## Rehearsal fact — catalogue digests

```sh
# source catalogue
python3 -c "from otto.templates import organisation_selection as s; x=s('software'); print(x.version, x.sha256)"
# 1 8bff9df239352986afcc711bad9b8b1ac35b7503dd74168283e0d4c2b2b0e1ea

# installed fallback
/home/ec2-user/astrid/otto.env/otto-pinned/bin/python3 -I -c \
  "from otto.templates import organisation_selection as s; x=s('software'); print(x.version, x.sha256)"
# 1 9a3ef9ef69ff61194eccbbf429bf1bfdc0967df08bea791285601b7420851b8b
```

- Source catalogue `software@1` = `8bff9df2…` (matches the `8bff9df2` rehearsal fact).
- Pinned catalogue `software@1` = `9a3ef9ef…`, **byte-equal to the `[organisation] sha256`
  `dev/otto.toml` declares** (`9a3ef9ef69ff61194eccbbf429bf1bfdc0967df08bea791285601b7420851b8b`).
- So source and the installed fallback disagree on the catalogue, and the committed
  declaration is deliberately held at the *installed* digest — the disagreement below
  is by design, not drift.

## Focused proof — named modules

All runs use the repository's ordinary unittest runner. Source runs use `python3`;
the pin run executes the pin checkout's own copy of the same modules, whose `otto`
package is the code the pinned wheel was built from.

| Run | Command | Result |
| --- | --- | --- |
| Source `test_sw8_rehearsal` | `PYTHONPATH=tests python3 -m unittest tests.test_sw8_rehearsal -v` | exit `0` — `Ran 6 tests … OK` (281.450s) |
| Source `test_foundation_acceptance` | `PYTHONPATH=tests python3 -m unittest tests.test_foundation_acceptance -v` | exit `0` — `Ran 1 test … OK` (1219.559s) |
| Pin `test_sw8_rehearsal` + `test_foundation_acceptance` (`fb38a210`) | `PYTHONPATH=tests python3 -m unittest tests.test_sw8_rehearsal tests.test_foundation_acceptance -v` | exit `0` — `Ran 7 tests in 1148.809s … OK` |

Source `test_foundation_acceptance` emitted (real stdout):

```
F-5 exact checkout HEAD=7f55efbda6b6b06f82aa110e9cefa40e211fa201 tree=1aedd07ed4fd0551d78b1544864203d4f53fb5a2
F-5 0.8.0: source-sha256=baac28ddee1a391e7c80c88d5a16626875bc268db801133cef4eea97a1fb49ad wheel=banodoco_otto-0.8.0-py3-none-any.whl wheel-sha256=79fffb8ff5720d5e8facb23dea125c7bb0dfdcdc3a5acc5f5189b9c796673223
F-5 0.0.0.dev5: source-sha256=b84844e6372f52da7bad3a8f80abb1367a2c3ad6d57df8042346a7028bf48fcd wheel=banodoco_otto-0.0.0.dev5-py3-none-any.whl wheel-sha256=546547941173de888dc780d821e24f81b28cf16afd922a3b215982d655ac35e8
F-5 dev: 170 exact source/wheel inventory rows; 90 inherited, 80 local
F-5 engineering: 95 exact source/wheel inventory rows; 90 inherited, 5 local
F-5 notes: 93 exact source/wheel inventory rows; 90 inherited, 3 local
F-5 marketing: 92 exact source/wheel inventory rows; 90 inherited, 2 local
F-5 R1.1: actual historical front door repaired by reviewed setup; installed candidate operating layer reached; regeneration converged
F-5 populated upgrade: local authored bytes retained, shared guidance changed, owned skill links preserved, generation converged, new template consumed; actor/judge and real handoff not run
ok
```

Pin `test_foundation_acceptance` emitted (real stdout):

```
F-5 exact checkout HEAD=fb38a210786d5c8293cb13bed00c1dfb4333950e tree=fa539a7dfd734db6076a00b6255b3b64e1630501
F-5 0.8.0: source-sha256=fae4522a778bfe5892b8aa15a89e9593e8a4613da8f3e9cd81f53ce6fc6bb5b9 wheel=banodoco_otto-0.8.0-py3-none-any.whl wheel-sha256=f5f8cc52ea9e9e46fc61eebd6416a9ea28c0fc25fe63d1bafdfea1c4215a5c55
F-5 0.0.0.dev5: source-sha256=4b5ff8e19e4df0f78074186f5bcd3668da4415516c2672d02c6e5f81417af478 wheel=banodoco_otto-0.0.0.dev5-py3-none-any.whl wheel-sha256=912e45218b551e557166c3d3888693fc41a2d35a74790366732cc7392dc79648
F-5 dev: 175 exact source/wheel inventory rows; 90 inherited, 85 local
F-5 engineering: 95 exact source/wheel inventory rows; 90 inherited, 5 local
F-5 notes: 93 exact source/wheel inventory rows; 90 inherited, 3 local
ok
```

(`F-5 engineering/notes/marketing` match across the runs; the `dev` row differs —
170 vs 175 — because each run inventories its own checkout's `dev`.)

## Focused proof — the pinned wheel refuses nothing from the repository root

```sh
/home/ec2-user/astrid/otto.env/otto-pinned/bin/python3 -I -m otto.cli --root dev check
# exit 0, no output (nothing refused)
```

Contrast, source reader on the committed declaration:

```sh
python3 -m otto.cli --root dev check
# otto.toml:13: organisation 'software' sha256 does not match the installed catalogue
# exit 1
```

This is the documented source/installed disagreement: the committed declaration holds
the *installed fallback* digest `9a3ef9ef`, while the source catalogue is `8bff9df2`.
It is expected and already handled — `tests/dev_candidate.py` rewrites the declaration to
the source selection in a scratch copy (`prepare_candidate_dev`), which is what
`test_sw8_rehearsal` and `test_foundation_acceptance` consume, and
`scripts/ci_dev_workspace.py` rehearses the authenticated source upgrade in a disposable
checkout. No local correction is required for parity (see the proposed patch below).

Pinned inspection (all exit `0`):

```
$ python3 -I -m otto.cli --root dev packs show desloppify
id: desloppify
origin: local
select: ['sweep-coordinator', 'desloppify-triage', 'desloppify-sweep', 'deslop-findings', 'deslop-board', 'deslop-sweep', 'deslop-sweep-due', 'desloppify', 'objective-score']
vendor: .otto/packs/desloppify
current: True
problems: []
bindings: bindings/desloppify
name: Desloppify
version: 1

$ python3 -I -m otto.cli --root dev packs list
delivery	wheel	software	current
desloppify	local	sweep-coordinator, desloppify-triage, desloppify-sweep, deslop-findings, deslop-board, deslop-sweep, deslop-sweep-due, desloppify, objective-score	current

$ python3 -I -m otto.cli --root dev packs status --json
… entries[0].signal_id = "adaptation-due:desloppify/deslop-sweep-due", owner_role = "sweep-coordinator",
  due_at = "2027-01-05T16:21:08+00:00", overdue = false …   (adaptation queue, no refusals)
```

## The nine contributions and `deslop-policy` preserved

`dev/otto.toml` `[[packs]] id = "desloppify"` selects exactly nine contributions; the
pinned reader resolves all nine, unchanged (`packs show`/`packs list` above):

| # | Contribution | Kind |
| --- | --- | --- |
| 1 | `sweep-coordinator` | role |
| 2 | `desloppify-triage` | workstream |
| 3 | `desloppify-sweep` | workstream |
| 4 | `deslop-findings` | reader |
| 5 | `deslop-board` | view |
| 6 | `deslop-sweep` | declaration |
| 7 | `deslop-sweep-due` | obligation |
| 8 | `desloppify` | tool |
| 9 | `objective-score` | check |

The tenth declared contribution is the `deslop-policy` binding
(`dev/.otto/packs/desloppify/pack.toml:122`), and it is preserved with its answer and
review state:

| Artefact | Digest / value |
| --- | --- |
| Answer `dev/bindings/desloppify/answer.json` | `sha256 a7e0dc79f797b373514044991ada59736e9bac30c13e9e750e3362748dade5ab` — equal to the shard's recorded binding digest |
| Answered value | `zones = [mechanical, subjective, holistic, test]`, `weights = {mechanical 1, subjective 3, holistic 5, test 2}`, `threshold 80.0`, one `wontfix` exception (`otto/pack_cli.py _comms_readers`) |
| Effective policy `dev/.otto/packs/desloppify/state/policy.toml` | `sha256 cebb59f88642d07dc4f8b319a31eae1a91e426ea344eac9a40fbe40443a3ddcd` — equal to the shard's `prior_digest` |
| Provenance shard `dev/.otto/provenance/desloppify/adopt-desloppify.toml` | `state = "applied"`, `digest = 4df5109334879b6b6c4816d1bb383dda7b3c24ab85d1b06be4bb323a007eb24b`, `triggers = ["select"]`, `approval = "route:review-pending"` |
| Semantic PR `dev/semantic-prs/desloppify/adopt-desloppify.md` | `packet_digest 631867f4fbb6bc57aa9ceea301ceead9bcecba12fe5d95054bad8f78c01db76`; Facts block `chunk = 466aa9a9…`, `upstream = ba13079ab5b0853b065d1ddc88cfbc67e0e00199`, `changed = ["state/policy.toml"]`, `stale = ["otto/adaptations.py","otto/pack_cli.py","otto/views.py"]` |
| Ratchet floor `dev/.otto/ratchet.toml` | `["desloppify"] "objective-score" = 84.0` |
| Measured baseline `dev/.otto/checks/desloppify/objective-score.json` | `score = 84.3`, `strict_score = 78.4`, `overall_score = 81.3`, threshold `80.0`; open T4 IDs `F-0010`, `F-0018`, `F-0023` (24 findings, 21 resolved) |
| Trust grant `dev/.otto/trust.toml` | `tool = desloppify`, `origin = local`, `sha256 = 801fab74f8e16f92bd918bd9b8b2d8f7a47d2ed632cd11cb9e457039bf4a45cb`, `operations = [scan, report, board]` |

## PK-15 acceptance — traced from the local review marker

The local review marker is the provenance shard's
`approval = "route:review-pending"` on `adopt-desloppify`, whose `state = "applied"`
(not `held`, `declined` or `retiring`) and whose recorded binding digest
`a7e0dc79…` still equals the live answer. From it:

- The accepted witness is PK-15's merged adoption — PR
  [#1060](https://github.com/banodoco/otto/pull/1060) `91f5f546` and the
  [acceptance comment](https://github.com/banodoco/otto/issues/863#issuecomment-8158331523)
  — preserved in [tasks.md](tasks.md) line 54 and [plan.md](plan.md) line 24.
- The shard's `prior_revision = target_revision = ba13079a…`, matching the Semantic PR's
  `upstream`, so the local edit is still the reviewed one.

The shard carries no independent `review` record locally (the ACCEPT lives on the
board), so R still needs the current consumer receipt against the integrated revision.

## Proposed `dev/otto.toml` change — **NOT APPLIED**

No correction is required for parity: the committed declaration holds the installed
fallback and the source rehearsal rewrites it in scratch. This row requires that any
required diff be recorded here as a proposal only. If the owner instead wants the
source reader to accept the committed declaration directly (for example when SW-8
advances the released switch), the minimal edit is:

```diff
--- a/dev/otto.toml
+++ b/dev/otto.toml
@@ -8,9 +8,9 @@
 [otto]
-commit = "fb38a210786d5c8293cb13bed00c1dfb4333950e"
+commit = "7f55efbda6b6b06f82aa110e9cefa40e211fa201"
 
 [organisation]
 name = "software"
 version = "1"
-sha256 = "9a3ef9ef69ff61194eccbbf429bf1bfdc0967df08bea791285601b7420851b8b"
+sha256 = "8bff9df239352986afcc711bad9b8b1ac35b7503dd74168283e0d4c2b2b0e1ea"
```

This is deliberately **not applied** — it would move the fallback and belongs to
T1-SW/SW-8, not to this evidence row. `dev/otto.toml` is owned by `@peteromallet`.

## What is proved, and what is not

Proved: source and pin rehearsals both green on the named modules; the pinned reader
accepts the committed declaration with `-I` from the repository root and refuses
nothing; the nine contributions plus `deslop-policy` (answer, state and ratchet) are
intact; the source/installed digest disagreement is the documented one and is handled
by the existing candidate-selection seam.

Not proved here: the independent `R` review; the released pin switch (SW-8); the
five disposed-root fixtures (PK-27b); Astrid's authorised two-pack adoption (PK-16).
No owner decision blocks this row's evidence; the only decision it surfaces is whether
the fallback pin itself should advance, which stays with T1-SW/SW-8.
