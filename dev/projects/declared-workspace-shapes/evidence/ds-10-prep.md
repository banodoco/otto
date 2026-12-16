# DS-10 preparation — astrid-dev layer 1 (blocker record)

**Worker:** Otto dev author, dispatched worker (`worker-464af0f5…`), this checkout.
**Date:** 16 December 2026.
**Task:** `declared-workspace-shapes` / DS-10, packet `packets/r1/packet-ds10.r4.json` (orchestrator packet under otto-lead's ruling #176/7776903234).
**Otto base (this checkout):** `c05282b8bf31851932bed1e57c630d26c1d1748d` on `task/declared-workspace-shapes/DS-10` — the tip of `project/declared-workspace-shapes` where the Otto-side note lands (equals the packet `base`; confirmed an ancestor of `HEAD`).

## Requested identities

| Side | Exact identity |
| --- | --- |
| astrid-dev witness (clone, disposable) | `banodoco/astrid-dev` main at `59bf961f45007bfe558677b3fa088438f921fdd3` |
| Otto old pin (astrid-dev's declared pin) | `bea16be4712545516aba154361527b965ca00f13` — `otto 0.3.1` |
| Otto candidate | tag `v0.5.0` → commit `31249c4d46c88c55825c4fba2be005d4b02bbcd2` — `otto 0.5.0` |
| Otto-side note base | `c05282b8bf31851932bed1e57c630d26c1d1748d` |

## Blocker — no network, so the requested clone and adoption PR cannot be produced

The RS1.6 proof runs on the exact astrid-dev head `59bf961f…`, and the adoption PR opens against `banodoco/astrid-dev` main. Both need network. This dispatch sandbox is network-restricted and its escalation path is unavailable in a non-interactive run. Exact commands and results:

```sh
$ git ls-remote https://github.com/banodoco/astrid-dev.git HEAD
fatal: unable to access 'https://github.com/banodoco/astrid-dev.git/': Could not resolve host: github.com

$ curl -sS -o /dev/null -w 'http=%{http_code}\n' https://api.github.com/repos/banodoco/astrid-dev
curl: (6) Could not resolve host: api.github.com
http=000

$ git ls-remote … (sandbox_permissions=require_escalated)
Rejected("approval request failed")   # non-interactive thread rejects approval requests
```

No `git clone`/`fetch`/`push` or `gh` call can reach GitHub from here, so the exact-head clone and the PR are blocked. **PR URL: none (blocker).**

## Local inventory — the exact head is absent

Every astrid-dev checkout on this machine was probed for `59bf961f…` (`GIT_NO_LAZY_FETCH=1 git cat-file -e`). None contains it:

| Checkout | HEAD |
| --- | --- |
| `/tmp/r11-astrid` | `cf985e62d8b284733ae89fe75c70360704ce3c4f` |
| `…/core-orchestrator/uspi-work/astrid-dev` | `22a466828828ca149950d491f1d59bba740f7694` |
| `…/astrid-r17/fork-agent` | `0da81251b95ddadf91304bc2e442587f56be9640` |
| `…/astrid-app-living-planet` | `549989271c9252184335c26568e61ecb85adb6ba` |
| `…/.gemini/antigravity/scratch/astrid-dev` | `5cac998476addd89e0de800352a23cb532b81fe5` |
| `…/.local/share/skill-sources/astrid-dev` | `c75633223d16c7cdbaa8d4a3f067d96c6fa7cdca` |
| `…/Library/Application Support/astrid/release-17-lead/astrid-dev` | `2939a538813f3f5b17daeff32a4060eb682b7f0d` |
| `…/Documents/Codex/2026-12-14/astrid-4790/astrid-dev` | `c48356b…` |
| `…/astrid-r17-preserved/core-38-L9-1/candidate.bundle` | `4073be46f61ecfffcdf77aa64e0a7659a04e6f05` |

All are Release 17-era (14 December 2026). None declares the `lane` record kind the card's "release and lane tables" need.

## The Otto side is available locally (not the blocker)

The shared checkout `…/dispatch-1213/otto` holds both the old pin `bea16be4…` and the candidate `v0.5.0` (`31249c4…`). `evidence/banodoco_otto-0.5.0-py3-none-any.whl` is present, SHA-256 `f8a023254fbf5e76efecfc1447d92ae8a087346d358ca37aea7437393d192eff`. Only the astrid-dev witness at the exact head is missing.

## What was attempted (disposable copy, no live write)

A disposable copy of the local astrid-dev checkout was made at `/tmp/ds10-astrid-dev2` on branch `ds10/layer1-declarations`. No live main was written. Running the ordinary front door against it fails on base incompatibility, confirming it is not the requested head:

```sh
$ otto --root . check                              # installed otto 0.3.1 = the declared pin
otto.toml:10: unknown key 'guidance' in otto.toml

$ PYTHONPATH=<otto v0.5.0> python3 -m otto.cli --root . check
ERROR delivery-guards-active: delivery guards are inactive: record kind lane not declared; …

$ PYTHONPATH=<otto main> python3 -m otto.cli --root . check
ERROR skill-packages-current: … missing heading 'live-loops' …
ERROR dev-workstream-structure: …
ERROR delivery-guards-active: … record kind lane not declared …
```

The local clone needs an Otto newer than 0.3.1 (`[guidance.replacements]`, `otto.toml:10`) but older than the `lane` kind, so it is neither the requested witness nor runnable against the requested candidate. No rehearsal on it is evidence for DS-10.

## Layer-1 scope (read from the card and the local templates; not implemented)

- **Plan headers** (`plans/*/plan.md`) and **gap headers** (`vision/gaps/*.md`) move to declared fields.
- **Release tables** (`releases/*.md`: `State`/`Kind`/`Opened`/`Release lead`) and **lane tables** (`releases/17.md`: "Repository | Branch | Role | Cut at | State") move to declarations.
- **The issue ledger** moves to declarations.
- **Release `Freeze:`/`Cut:` become date fields.** Today they are free text (`releases/17.md:8` `**Freeze:** at the cut. …`; `:9` `**Cut:** not declared yet; targeted for 15 Dec 2026, …`).
- **Rename the version header `Target milestone`** (`templates/project/plan.md:15`) so it does not clash with dated milestones.
- **Shape readers only** — no other astrid-dev behaviour changes.

## RS1.6 proof plan (not run — blocked on the witness)

Mandatory, on the exact heads above, through the ordinary installed front doors (`otto check`/`views generate`), old provider disabled on the candidate, no direct provider-export calls:

1. Old side (exact old pin, exact astrid-dev head): `skills build` / `views generate` / `check`; capture the 131 frozen memberships, catalog and status snapshot bytes.
2. Candidate side (exact released candidate head, declarations adopted, old adapter deleted/disabled): same front doors; assert 131 memberships unchanged and catalog + status byte-identical to the old side.
3. Re-assert all six original Marketing tests' semantic assertions through those front doors.
4. Planted stale generated block: candidate `check` fails before generation, passes after; second generation is a byte no-op.
5. Revert: restore old pin/config/adapter in the switched copy, regenerate with the old wheel, compare independently to the baseline (records, located edges, diagnostics, catalog, status bytes) — byte-identical; name every migration difference.
6. List deliberate tightenings explicitly; delete or weaken no assertion.

## Next steps (when network and the exact head are available)

```sh
git clone --filter=blob:none https://github.com/banodoco/astrid-dev.git /tmp/ds10-astrid
cd /tmp/ds10-astrid && git checkout 59bf961f45007bfe558677b3fa088438f921fdd3
git checkout -b ds10/layer1-declarations
# prepare declarations + shape-reader switch; shadow, then switch
# run the RS1.6 proof above on the exact old pin and v0.5.0
git push -u origin ds10/layer1-declarations
gh pr create --repo banodoco/astrid-dev --base main   # do not merge; owner lands in Release 18+
```

## Statement

No astrid-dev live main was written; the work ran in a disposable copy only. No adoption PR was opened (network blocker, recorded above). No assertion was deleted or weakened. This file is the only change in this checkout. The dispatch sandbox mounts `.git` read-only, so an in-sandbox `git commit` is refused (`Operation not permitted` on `.git/index.lock`); the file is left in the working tree for the dispatcher to commit.
