# DS-10 preparation — astrid-dev layer 1 (status record)

**Worker:** Otto dev author, dispatched worker `worker-e745a0c8…`, this checkout.
**Date:** 17 December 2026.
**Task:** `declared-workspace-shapes` / DS-10, orchestrator packet under otto-lead's
ruling #176/7776903234.
**Otto base (this checkout):** `552f409087e535343fe9b5951e2a6ae0d67118a6` on
`task/declared-workspace-shapes/DS-10` — equals the packet `base`.

## Requested identities (re-verified this turn)

| Side | Exact identity |
| --- | --- |
| astrid-dev witness (dispatcher-placed clone) | `banodoco/astrid-dev` main at `59bf961f45007bfe558677b3fa088438f921fdd3` |
| Otto old pin (astrid-dev's declared pin) | `bea16be4712545516aba154361527b965ca00f13` — `otto 0.3.1` |
| Otto candidate | tag `v0.5.0` → `31249c4d46c88c55825c4fba2be005d4b02bbcd2` — `otto 0.5.0` |
| Otto-side note base | `552f409087e535343fe9b5951e2a6ae0d67118a6` |

```sh
$ git -C control/ds10-witness rev-parse HEAD
59bf961f45007bfe558677b3fa088438f921fdd3
$ git -C control/ds10-witness log -1 --format='%H %s'
59bf961f45007bfe558677b3fa088438f921fdd3 Release 18 deep sweep: briefs and records match the owner's paid-use and start-by-default directions (#4991)
$ git rev-parse HEAD ; git rev-parse --abbrev-ref HEAD
552f409087e535343fe9b5951e2a6ae0d67118a6
task/declared-workspace-shapes/DS-10
$ otto --version
otto 0.3.1
```

Wheels present locally:

| Side | Path | SHA-256 |
| --- | --- | --- |
| old `0.3.1` | `…/Library/Caches/pip/wheels/92/44/10/6ba71c5e…/banodoco_otto-0.3.1-py3-none-any.whl` | `30dc837e7d440d7aec7a106fe2743e0682c009f96aca71ae87d708e84422e7e5` |
| candidate `0.5.0` | `…/dispatch-1213/evidence/banodoco_otto-0.5.0-py3-none-any.whl` | `f8a023254fbf5e76efecfc1447d92ae8a087346d358ca37aea7437393d192eff` |

## Status — the branch cannot be committed on the placed copy: it is read-only in this sandbox

The dispatcher placed the exact-head clone at `control/ds10-witness`; it is clean and
detached at the requested head, but it lies outside this worker's writable roots (the
sandbox writes only this checkout, `/private/tmp` and the temp dir), so every write is
refused:

```sh
$ touch control/ds10-witness/__ds10_probe
touch: …/ds10-witness/__ds10_probe: Operation not permitted            # exit 1
$ mkdir control/ds10-witness/__ds10_probe_dir
mkdir: …/ds10-witness/__ds10_probe_dir: Operation not permitted        # exit 1
$ git -C control/ds10-witness checkout -b ds10/layer1-declarations
fatal: cannot lock ref 'refs/heads/ds10/layer1-declarations': unable to create directory for .git/refs/heads/ds10/layer1-declarations   # exit 128
$ git -C control/ds10-witness commit --allow-empty -m probe
fatal: Unable to create '…/ds10-witness/.git/index.lock': Operation not permitted   # exit 128
$ git -C control/ds10-witness status --porcelain=v1     # (empty: unmodified)
```

Escalation is unavailable in this non-interactive run: a `require_escalated` write to the
witness was auto-rejected (`Rejected("approval request failed")`). The branch
`ds10/layer1-declarations`, its local commit and the RS1.6 proof therefore cannot be
produced **on the placed copy** from this sandbox. This checkout's own `.git` is likewise
read-only (`git add …` → `Unable to create …/.git/index.lock: Operation not permitted`,
exit 128), so even this packet is left uncommitted for the dispatcher to commit.

## Verified finding — the layer-1 change is required for adoption, and it is a multi-day migration

Running the two ordinary front doors on the **unmodified** witness shows the candidate
does not yet accept astrid-dev's current shapes:

```sh
$ cd /private/tmp/ds10-work            # byte-identical copy of the witness at 59bf961f
$ PYTHONPATH=<this checkout> python3 -m otto.cli check   # otto 0.5.0
ERROR delivery-guards-active: delivery guards are inactive: record kind lane not declared; the package's delivery checks and transitions are not registered until the workspace selects the canonical declaration in templates/delivery
candidate_exit=1
$ /private/tmp/ds10-venv-old/bin/otto check              # otto 0.3.1
old_exit=0
```

So the candidate refuses astrid-dev until astrid-dev declares the canonical delivery
shapes: the `lane` record kind, the `has-lane` and `includes-project` relations and a
`pipelines/delivery.toml` equal to the package's `templates/delivery/delivery.toml`
(`otto/delivery_guards.py::_selection_problem`). astrid-dev declares `release` and
`project` kinds and its own `pipelines/delivery.toml` (goal/gap/project/release with
`measures`/`addresses`/`includes`), so the guard fires on the `release` kind alone.

DS-1's own record estimates DS-10 at **2–3 days** (`evidence/ds-1.md`, "DS-10, N … 2–3
days"), and RS1.6 makes a full installed negative/revert harness mandatory. This is not a
single-turn change.

## Layer-1 scope (read from the copy at `59bf961f`)

- **Plan headers.** `templates/project/plan.md` — catalog fields (`Project`, `Goal`,
  `Status`, `Owner`, `Estimate`, `Waiting on`) plus `Start`, `Vision gaps`/`Vision role`,
  `Contributes to closure`, and the optional `**Target milestone:**` line
  (`templates/project/plan.md:15`). Instances: `plans/*/plan.md` (139 plan folders; 35
  carry a `Target milestone` line — 36 files including the template).
- **Gap headers.** `templates/gap.md` — the `**Aspiration:** … **Assessment:** …` line
  (`templates/gap.md:3`). Instances: `vision/gaps/*.md` (24 gaps).
- **Release tables.** `templates/release/release.md` and `releases/*.md` — `Release`,
  `State`, `Kind`, `Release lead`, `Opened`, `Freeze`, `Cut`.
- **Lane tables.** `templates/release/lane.md`; lane briefs at `releases/<N>/briefs/*.md`
  (e.g. `releases/18/briefs/*.md`, `releases/17/briefs/*.md`); the `## Lanes` table in
  `releases/*.md`. astrid-dev's lane shape (`**Releases:** 18`, `**State:**`, `**Go:**`,
  `**Orchestrator:**`, `**Reviewer:**`, `**Board:**`) differs from the package's canonical
  lane (`**Lane:**`, `**Release:** release:$release`, `**Status:**`, a `Relationships`
  table), so the switch must reconcile the two.
- **Issue ledger.** The `## Issues` tables in `releases/*.md`, read by `release_brief` and
  emitted as `listed-in`/`frozen` memberships (`scripts/otto_dev.py:242–276`). **131
  frozen memberships** = release 14 (`releases/14.md`, 94 rows) + release 16
  (`releases/16.md`, 37 rows), verified by counting the `| [#N] |` rows.
- **Freeze/Cut become date fields.** Today free text: `releases/17.md:8` `**Freeze:** =
  Cut`; `:9` `**Cut:** 15 Dec 2026 12:00 UTC …`. The plan's declared freeze role is
  "09:00 Europe/Berlin".
- **Rename the version header `Target milestone`** (`templates/project/plan.md:15`) so it
  does not clash with dated milestones.
- **Reader switch.** `otto.toml` declares every kind with `reader = "adapter"` and
  `[adapters] module = "scripts/otto_dev.py"` (`load_dev_records`). The adapter
  (`scripts/otto_dev.py`, 7857 lines) plus `scripts/records.py`, `project_contract.py`,
  `gap_relationships.py`, `release_carry.py`, `workspace.py`, `relationships.py`,
  `vision_subject.py` own the shapes. Layer 1 moves the shapes above to declarations and
  switches the readers — shape readers only, no other astrid-dev behaviour change. The
  adapter currently emits no `lane` records and no `has-lane`/`includes-project` edges, so
  the switch also has to produce those.
- **Reference pattern.** The package's own `dev/otto.toml` + `dev/pipelines/delivery.toml`
  + `dev/delivery.py` (DS-12) is a working canonical delivery declaration to adapt.

## Prepared declarations (draft the next worker can start from)

The declaration delta the guard needs in astrid-dev's `otto.toml` (mirrors the package's
`templates/delivery/declarations.toml`; `pipelines/delivery.toml` must be replaced by the
package's `templates/delivery/delivery.toml` byte-for-byte):

```toml
[[record_kinds]]
name = "lane"
root = "releases"
files = ["*/briefs/*.md"]
reader = "adapter"

[[relation_kinds]]
name = "has-lane"
sources = ["release"]
targets = ["lane"]
roles = ["delivery"]
per_source = "any"
per_target = "one-or-more"

[[relation_kinds]]
name = "includes-project"
sources = ["lane"]
targets = ["project"]
roles = ["included"]
per_source = "one-or-more"
per_target = "any"
```

## A concrete design gap the switch must resolve (found this turn)

Declaring `lane` as `files = ["*/briefs/*.md"]` under the `releases` root with the
built-in ID sources fails: astrid-dev reuses lane names across releases
(`releases/17/briefs/openshell.md` and `releases/18/briefs/openshell.md` both exist), so a
stem ID collides (`duplicate record identity` at `releases/18/briefs/openshell.md:1`) and a
parent ID would collide on `briefs`. `otto/ids.py::identity_from_path` supports only
`parent` and `stem`, so a release-scoped lane ID (`18/openshell`) is not expressible with
the current declaration surface; the switch must either rename/rehome the colliding
briefs, scope the lane identity through the adapter, or extend the ID source. This is a
real part of the 2–3 days.

## RS1.6 proof (mandatory for adoption; not run — needs a writable copy and 2–3 days of work)

On the exact old pin/head (`bea16be4` + `59bf961f`) and the exact released candidate head
(`v0.5.0` = `31249c4` + the switched copy), through both ordinary `otto check`/`views
generate` front doors, old provider disabled on the candidate, no direct provider-export
calls:

1. Old side: capture the 131 frozen memberships and the catalog + status snapshot bytes.
2. Candidate side: assert the 131 memberships unchanged and catalog + status byte-identical
   to the old side.
3. Re-assert all six original Marketing tests' semantic assertions through those front
   doors.
4. Planted stale generated block: candidate `check` fails before generation, passes after;
   second generation is a byte no-op.
5. Revert: restore old pin/config/adapter in the switched copy, regenerate with the old
   wheel, compare independently to the baseline (records, located edges, diagnostics,
   catalog, status bytes) — byte-identical; name every migration difference.
6. List deliberate tightenings explicitly; delete or weaken no assertion.

## Artifacts present locally (for the dispatcher)

- Writable byte-identical copy of the witness at the exact head: `/private/tmp/ds10-work`
  (`git rev-parse HEAD` → `59bf961f…`); git operations work here. (Carries only an
  untracked `scripts/__pycache__` from running Python; no tracked file differs from the
  witness.)
- Old toolchain venv: `/private/tmp/ds10-venv-old` (`otto 0.3.1`).
- Both wheels (paths/hashes above).
- Host disk: ~9.9 GiB free (94% full); the DS-9 proof lock's floor is 15 GiB.

## What the dispatcher must do

The work is blocked only by the copy's location, not by network. Re-dispatch into a
writable copy (or place the clone inside a writable root), then produce the branch and
proof:

```sh
git -C <writable-copy> checkout -b ds10/layer1-declarations
# layer 1: declare plan/gap/release/lane/issue shapes; switch the readers;
# Freeze/Cut -> date fields; rename "Target milestone"; shadow then switch
# run the RS1.6 proof on bea16be4 (old) and v0.5.0 31249c4 (candidate)
git -C <writable-copy> push -u origin ds10/layer1-declarations
gh pr create --repo banodoco/astrid-dev --base main   # do not merge; owner lands in Release 18+
```

## Statement

No astrid-dev live main was written; the placed copy was used read-only and is unmodified.
No branch, commit or PR was produced (read-only placed copy; recorded above). No assertion
was deleted or weakened. This file is the only change in this checkout, and it is left
unstaged for the dispatcher to commit (this checkout's `.git` is read-only).
