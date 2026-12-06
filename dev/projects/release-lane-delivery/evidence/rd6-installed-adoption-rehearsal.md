# RD-6 — installed journey and existing-workspace adoption rehearsal

**Status: OBSERVED on merged candidate `f1be6a4be31fb419f24bbc70406fc6a00a804a08` (2026-12-06 worker run).** The worker ran the installed journey, refusal controls and a dry-run adoption rehearsal on a disposable clean clone of current Otto `main`. Nothing was blocked by the network. This is not a project join, R review, real transfer, tag, pin or release qualification. Gate A rows 1, 2, 6 and 9 have evidence. Rows 3, 4, 5, 7 and 8 stay open; their reasons are in [Gate A](#gate-a--installed-obligation-map). Gate B preservation is observed for the release, the lane and the five packs. Board and custody rows remain open. The final proof refresh waits for the contribution join. Earlier BLOCKED and manager-venue sections are retained below as [history](#history--earlier-rd-6-attempts).

## Identities (re-verified with `git ls-remote`, 2026-12-06)

| Identity | Observed | Drift from brief |
| --- | --- | --- |
| Base `project/release-lane-delivery` (RD-5 FIX) | `0af51ebef1207d14d7973bc2d2a6310d413f5c91`, tree `3e55a991a253a0d88b317c189dfe70c33cb9fdd7` | none |
| Prior RD-6 `task/release-lane-delivery/RD-6` | `6666ab90abafc5e5bff37c448fb1c9fcaaae4373` (on `b9ca15f`) | none |
| Merge: `6666ab90` + `git merge --no-ff 0af51ebe` | `f1be6a4be31fb419f24bbc70406fc6a00a804a08`, tree `874de9509ed5e01aa37e615a0e4a167a7bb2ea80`; clean, no conflicts | — |
| Otto `main` (rehearsal source) | `27305370a7877251e5064bab5b706b6722c47981`, tree `36f207cc18dfcbd81db561831434a13ff016dabb`, `dev` tree `c98a830f82054f8bfb19e707cfd7a28de96327c8` | none |
| M1 `v0.3.1` | `c9769e72a1339ca8dcfd9b360374b27e7bab82f9`; ancestor of the merged head (`merge-base --is-ancestor` exit 0) | none |
| `project/change-aware-validation` | `b8136fd2402ae456b338df9abe60f65156beef97` | none |
| `project/contribution-automation` | `56f6c952717cad2a11fb37cc962224710e146613` | not in brief; observed |
| `project/complete-workspace-foundation` / `project/astrid-dev-adoption` | `e69234909e3c1e76c92abd363591be35acf7def0` / `8ab1c9376c982736fd8d5898a1f9ec109ed00d37` | not in brief; observed |

The evidence commit after the merge changes only `dev/projects/release-lane-delivery/` (this file, the checklist and four `rd6_*.py` helpers). It changes no packaged input (`otto/`, `templates/`, `guidance/`, `docs/contract.md`, `pyproject.toml`). The wheel below binds the merge commit.

## Build and install

`git archive` of `f1be6a4b` was exported to scratch, outside any checkout. The wheel was built there with Python 3.13.18, pip 26.3, setuptools 84.2.1 and wheel 0.48.0 (`pip wheel --no-deps --no-build-isolation`), then installed with `pip install --no-index --no-deps` into a fresh venv. Every run happened from a separate scratch directory, with `PYTHONPATH`/`PYTHONHOME` unset and `python -I`. The host's `/usr/local/bin/otto`, an editable install of another checkout, was never used: every call named the venv's `bin/otto` by absolute path.

| Field | Value |
| --- | --- |
| Wheel | `banodoco_otto-0.3.1-py3-none-any.whl`, SHA-256 `71d90847f55cfbc3febee6d0c5f9dc0cf9c88e8b6b3f083abf23855cec099ae9` |
| Installed `RECORD` SHA-256 | `adb5c8cd4144675cc8609f3a7b577dfd8f8516f542dc621aea29039fa3aa1aa4` |
| Version / `otto --version` | `0.3.1` / `otto 0.3.1` (exit 0) |
| Import path | `<venv>/lib/python3.13/site-packages/otto/__init__.py`; `is_relative_to(sys.prefix)` True |
| Delivery resources / guards | `<venv>/…/site-packages/otto/_assets/templates/delivery`; `<venv>/…/site-packages/otto/delivery_guards.py` |
| `sys.path` | stdlib zip, stdlib, lib-dynload and the venv `site-packages`; no checkout path |
| `direct_url.json` | local wheel, `archive_info` SHA-256 equal to the wheel digest; no VCS commit |
| Setup package evidence | `resources_sha256` `b88956fdba5f915c460ea78f656b603e757531e3595fe8b353f2488cc1e44fd5`, `qualification: candidate`; declared pin `v0.3.0`/`2c444949…` verified |

The version `0.3.1` equals M1's version string, but the candidate is M1 plus later commits. The version alone does not identify this artifact.

**Correction (R B2, 2026-12-06):** the wheel `71d90847…` and installed `RECORD` `adb5c8cd…` above identify this one build and this one install only; neither can be reproduced. The wheel was built without `SOURCE_DATE_EPOCH`, so its zip entries carry the build time, and from a `git archive` extracted with `0664` file modes, which the zip also records. The installed `RECORD` covers `bin/otto`, whose shebang names this venv, and `direct_url.json`, which names the local wheel path. The reproducible identities are in [Reproducible identities](#reproducible-identities-r-b2-2026-12-06).

## Reproducible identities (R B2, 2026-12-06)

The rule is in [RELEASING.md](../../../../RELEASING.md#package-identities). This proof used the reviewed candidate `76119e05364d86aaf3684400aaa0162e1052719f`, `SOURCE_DATE_EPOCH=1796557332` (`git log -1 --format=%ct 76119e05`), Python 3.13.18, pip 26.3, setuptools 84.2.1 and wheel 0.48.0, `pip wheel --no-deps --no-build-isolation`, in separate scratch directories:

| Build | Whole-wheel SHA-256 | Wheel-internal `RECORD` SHA-256 |
| --- | --- | --- |
| `git archive` export 1 (`0664` modes), `SOURCE_DATE_EPOCH` set | `414253e1041d1d9bf67558d78c3de2527baddb73e32168497ec3c1fba186edf2` | `50b55c6057ae7f608d5540166f8a6626c120f0a62bbb226b534eefe4ad9c87fc` |
| `git archive` export 2 (`0664` modes), `SOURCE_DATE_EPOCH` set | `414253e1…` (identical) | `50b55c60…` (identical) |
| `git -c tar.umask=0022 archive` export, `SOURCE_DATE_EPOCH` set | `137a74e943f42cbd55bdf77e0d69ea65b80a34a75be7df1dfb35e181560f06da` | `50b55c60…` |
| `pip wheel git+https://github.com/banodoco/otto@76119e05`, `SOURCE_DATE_EPOCH` set | `137a74e9…` (identical to the `0022` export) | `50b55c60…` |
| export without `SOURCE_DATE_EPOCH`, run 1 / run 2 | `87ca7ab5…` / `b00141f9…` (differ) | `50b55c60…` both |
| `0022` export, `SOURCE_DATE_EPOCH` set, setuptools 80.9.0 | `6d02a2b4…` | `22bee821…`: only the `dist-info/WHEEL` line (`Generator: setuptools (80.9.0)`) differs |

So the whole-wheel SHA-256 reproduces for the same `SOURCE_DATE_EPOCH`, file modes and toolchain, and the wheel-internal `RECORD` reproduces for the same setuptools whatever the time, modes or route. The wheel-internal `RECORD` `50b55c60…` matches the reviewer's figure; the reviewer's `SOURCE_DATE_EPOCH` wheel `5468d520…` was recorded without its epoch, modes or toolchain, which is why a whole-wheel digest is recorded only with them.

The `0022` wheel was installed with `pip install --no-index --no-deps` into `<b2>/a/venv`, and the `git+https` wheel into `<b2>/elsewhere/deeper/venv-b`:

| Identity | venv A | venv B | Same? |
| --- | --- | --- | --- |
| Wheel-internal `RECORD` | `50b55c60…` | `50b55c60…` | yes |
| `guidance list --json` `content_sha256`, `otto:workstreams/release-lane-delivery` | `3088f376f21b…0e3f` | `3088f376f21b…0e3f` | yes, and equal to RD-6's original |
| Digest of all 30 packaged guidance `(id, content_sha256)` pairs | `ecdc44b3…` | `ecdc44b3…` | yes |
| Installed `RECORD` | `ff4a9e05…` | `fd82b40c…` | no: only the `bin/otto` (shebang) and `direct_url.json` lines differ |
| Setup evidence `resources_sha256` | `a28fba32…` | `9ace6db8…` | no: keyed by absolute path |
| Setup evidence `import_origin` | `<b2>/a/venv/…/otto/__init__.py` | `<b2>/elsewhere/deeper/venv-b/…/otto/__init__.py` | no |
| `otto new --preview` preview ID, same target | `d418bfcc…` | `d2d894b6…` | no |

`resources_sha256` was not changed. The preview ID also binds `import_origin` and the installed `RECORD`, so relative keys alone would not make it portable. A preview identifies one install and is applied from the venv that produced it (carried limit, receiver RD-7).

## Repository test suite (merged head `f1be6a4b`, `PYTHONPATH` set to the checkout)

| Command | Exit | Count |
| --- | ---: | --- |
| `python3 -m unittest discover -s tests` | 0 | 727 OK |
| `test_delivery_guards.py` | 0 | 17 OK |
| `test_delivery_qualification.py` | 0 | 9 OK |
| `test_delivery_setup.py` (includes the clean-wheel fixture) | 0 | 4 OK |
| `test_starter_wheel.py` (wheel-run `DeliveryGuardsTests` inside: 17 OK) | 0 | 1 OK |
| `test_starter_upgrade.py` | 0 | 2 OK |
| `test_starter.py` | 0 | 10 OK |
| `test_packaging.py` | 0 | 2 OK |
| `test_release_version.py` | 0 | 3 OK |
| `skills.test_inherited_guidance` | 0 | 10 OK |
| `test_builtin_templates.py` | 0 | 9 OK |
| `test_foundation_acceptance.py` | 0 | 1 OK |
| `test_setup.py` | 0 | 11 OK |

## Installed journey: three shapes, replacement and refusals

Driver: [`rd6_installed_journey.py`](rd6_installed_journey.py), run with the venv's `python -I`. It uses the installed `otto` CLI for `new`, `views generate`, `skills build`, `check`, `pipeline show`, `list`, `guidance show` and `transition`. It uses the installed API for `create_project` and `delivery_setup`, which have no CLI spelling. Each shape got `first`, `second` and `loop` (loop template) plus an unassigned `backlog` project, and a `file://` bare origin with `[delivery]` trust declared through `delivery_setup`. No workspace has an adapter: `config.adapters` is `None` and there is no `delivery.py`.

| Shape | Unreviewed config | Reviewed preview effects | Apply | Repeat | views / skills / check / pipeline |
| --- | --- | --- | --- | --- | --- |
| root `root-workspace` | refused: foreign or changed `otto.toml` | `otto.toml`, `pipelines/delivery.toml`, `releases/README.md`, `releases/current.md`, `releases/current/briefs/continuing.md` | applied; `preservation_changes` [] | no-op (2 `unchanged` effects) | 0 / 0 / 0 / 0, 3 rows release→lane→first/loop/second |
| nested `work/studio` | same refusal | same five, under `work/studio/` | applied; [] | no-op | 0 / 0 / 0 / 0, 3 rows |
| second shape `different-studio` (nested; `initiatives`, `[paths] pipelines = "flows"`) | same refusal | `flows/delivery.toml` in place of `pipelines/` | applied; [] | no-op | 0 / 0 / 0 / 0, 3 rows |

In every shape, `otto list` shows `delivery-invariants` and `delivery-qualification-policy` tagged `[package: otto.delivery_guards]`. The baseline `otto transition --dry-run delivery-ready …` returned `dry-run`, exit 0, in all three shapes.

Refusal controls ran on the root shape, each published to its origin first. Every `transition` refusal below came from the installed `otto/delivery_guards.py`, with no donor adapter. Each reported `changed: none` and `posted: none`.

| Control | Command (installed `otto`) | Exit | Key output |
| --- | --- | ---: | --- |
| Missing release (unknown id) | `transition --dry-run delivery-ready --release release:absent …` | 1 | `current-delivery: unknown or incorrectly typed release: release:absent` |
| Missing release record | `check` | 1 | `ERROR relationship-validity: … lane:continuing has 0 incoming has-lane sources; expected one-or-more` (also `delivery-invariants`) |
| Missing release record | `transition --dry-run delivery-ready …` | 1 | `current-delivery: releases/current/briefs/continuing.md:1: lane:continuing has 0 incoming has-lane sources; expected one-or-more` |
| Unknown project (selection) | `… --project project:missing` | 1 | `current-delivery: unknown or incorrectly typed project: project:missing` |
| Unknown project (membership) | lane adds `project:missing` | 1 | `current-delivery: … includes-project names unknown project:missing` |
| Conflicting active lane | `check`; `transition … delivery-ready` | 1; 1 | `project:first: conflicting current lanes: lane:competing (releases/other/briefs/competing.md), lane:continuing (releases/current/briefs/continuing.md)` |
| False done | `check`; `transition --dry-run delivery-completion …` | 1; 1 | `project:first: incomplete task at tasks.md:15` (also loop, second) |
| Stale source | origin advanced; `… --source <old head>` | 1 | `current-delivery: selected source does not match the advertised planning ref`; current head accepted, exit 0 |
| Stale adoption preview | `delivery_setup(preview_id=…)` after a later authored edit | — | `status: refused` |
| Missing handoff context | `… --host unavailable`, no authority, proof owner or venue | 1 | `missing required context --authority`, `--host`, `--proof-owner`, `--proof-venue` |
| Non-durable authority | `… --authority not-a-receipt` | 1 | `--authority must reference a durable HTTPS receipt` |
| Qualification without identity | `transition --dry-run delivery-qualification --release release:current` | 1 | `exact-qualification: missing required context --gate`, `--source`, `--candidate`, `--tree`, `--version`, `--artifact`, `--installed`, `--evidence-file` |

Session replacement used the actor/proof-owner handoff the guards support. The project's `Run start` was rebound from `manager-one session-one` to `manager-one session-two` and published. The old session then refused with `Run start does not bind session` (exit 1), and the replacement session was accepted (exit 0). Installed `guidance show otto:workstreams/hand-over` (exit 0) supplies the procedure: refuse while the prior holder might still push, then start one new session at the same branch head with a new session identity and the old cursor. This is a deterministic guard and reader control. No live host, actor, judge, wake or cold-read was run.

## Gate A — installed obligation map

Obligation ids are from the [RD-1 contract](rd1-delivery-contract.md) (C01–C24, T01–T11). The artifact is the wheel above unless stated otherwise.

| Row | Source obligation | Installed artifact / interface | Success / refusal evidence | Verdict |
| --- | --- | --- | --- | --- |
| Release/lane templates | C01, C03, C04, C20; T01, T04, T06, T08 | `otto/_assets/templates/delivery/*`, `otto.delivery.delivery_setup`, `pipeline show` | Three shapes created, check 0, 3-row pipeline; missing release, unknown project and unreviewed-config refusals | **transferred** |
| Standard/loop packs | C03; T04 | installed `otto.templates.create_project` (standard, loop); `pack-shape` in `otto check` | Packs created in three shapes and checked 0; populated rehearsal created no project (`create_records=False`, zero effects); builtin templates 9/9, foundation acceptance 1/1 (source) | **transferred**; foundation's own R and actor claims stay with the foundation manager |
| Role responsibilities | C09, C13 | `guidance list/show` on the populated clone | 33 entries (30 `otto`, 3 `workspace:otto-dev`); full `show --json` exit 0 for `roles/leader`, `orchestrator`, `manager` and `worker`; reviewer is a responsibility in `workstreams/review`, not a fifth role | **reader transferred; live role handoff carried** (F4 provenance) |
| Procedures in full | C02, C09–C14, C19 | `guidance show` for operating-contract, settings and workstreams (release-lane-delivery, release-qualification, review, start-session, hand-over, boards, green, coordination, workspace-setup); `workstreams --role orchestrator --search "release lane"` exit 0 | Full source returned (for example release-lane-delivery 28,966 chars, content SHA-256 `3088f376…`) | **reader transferred; supported live behavior per step carried** |
| Startup binding | C07, C08, C14; T11 | `transition delivery-ready` (`otto.delivery_guards`) | Full context accepted; missing authority, host, proof owner and venue refused; non-durable receipt refused; session replacement refused old and accepted new | **deterministic transferred; real handoff, cold-read and wake carried** |
| Membership/readiness | C05, C06, C15; T02, T03, T05 | `delivery-invariants`, `delivery-ready`, `delivery-completion` from installed `delivery_guards.py`, no adapter | Missing release, unknown project, conflicting active lane, false done and stale source refused (table above); backlog unassigned with check 0; historical and continuation cases in guards 17/17, also run from a wheel | **transferred** |
| Contribution & validation | C18 | `otto impact` (shadow) present in the wheel | Validation R ACCEPT, shadow-only, [#58/7455163674](https://github.com/banodoco/otto/issues/58#issuecomment-7455163674); `project/change-aware-validation` @ `b8136fd2`. Contribution: every CA task and R is recorded done on one of two refs (CA-2 and CA-6 on `project/contribution-automation` @ `56f6c952`; CA-3, CA-4, CA-5 and R HOLD 1/1 disposition complete on `main`), but the two records diverge, R-F6 is open, and no reconciled join is accepted | Validation: **transferred, shadow-only**. Contribution: **blocked on record reconciliation and join acceptance, not on outstanding implementation**; receiver contribution manager. Final proof refresh pending that join |
| Qualification | C11, C16, C17, C19 | `delivery-qualification` transition, `delivery-qualification-policy` check, setup package evidence | Missing-identity refusal (table above); stale and mismatch controls in qualification 9/9 and release-version 3/3 (source), wheel-run guards 17/17; package evidence records wheel `RECORD`, resources digest and `qualification: candidate` | **checks transferred; publication and adoption result outside accepted scope** (M2 and owner) |
| Upgrade/repeat | C21–C24; T05, T07, T09 | `delivery_setup` preview/apply on the populated clone; `guidance list` digests | [Rehearsal below](#gate-b--rehearsal-on-a-clean-clone-of-current-main): exact delta, apply, preservation, second-run no-op, rollback, foreign-config and stale-preview refusals, changed-common-source visibility | **transferred (rehearsal)**; real pin upgrade awaits M2/RD-7 |

Local product policy, owner GO, live custody, publication and the declaration cutover stay **intentionally local**.

## Gate B — rehearsal on a clean clone of current main

Venue: a fresh `git clone` of Otto, detached at `27305370`, with clean status, driven by the installed wheel through [`rd6_rehearsal.py`](rd6_rehearsal.py) and [`rd6_manifest.py`](rd6_manifest.py). The real `dev/` workspace, its pin and its installed Otto were not touched. The supported route is `otto.delivery.delivery_setup` (preview, then apply of that exact preview ID). [Adoption](../adoption.md) names no import command, and none was invented.

Inputs: release and lane `workspace-delivery`; the five projects from the lane brief (complete-workspace-foundation, release-lane-delivery, contribution-automation, change-aware-validation, astrid-dev-adoption); owner `README.md`; intake `agent/triage.md`; `candidate=True`; `create_records=False`.

**Before manifest.** 24 scoped files, digest `6911d343b3ecda86ca5214a5657530016e9510b0b77c6b305dbf1718890df497`. All 100 tracked `dev/` files, digest `86cce058bc9754958f7bc0bae627eeefef759c316a645cd2647aeaa3ee5387be`. Semantic: 6 relationships (1 `has-lane`, 5 `includes-project`); the release and lane are `active`; task rows foundation 11, delivery 11, contribution 13, validation 8, adoption 7.

| Path under `dev/` | SHA-256 (before = after = after rollback) |
| --- | --- |
| `releases/workspace-delivery.md` | `0cf833719b91df2f83cdf478dca10c99d6982d1ce82dd4a9759c13f166f59b52` |
| `releases/workspace-delivery/briefs/workspace-delivery.md` | `10f787d05e4521dbd056b1893ee1f4168b696174623870203a3c25f4727756dd` |
| `releases/workspace-delivery/references/astrid-execution.md` | `76fc7432402aec7d8dc6a57ca41f2fc94469823e6d6ab42c5d0b97a285c0f247` |
| `projects/complete-workspace-foundation/evidence/operating-layer-review.md` | `739559aae63ba988fe9143a9d7a4642c3e9928fd797043c775a70f10ab4574fc` |
| `projects/complete-workspace-foundation/evidence/operating-layer.md` | `ca0c04cc9423aa14967cf257626a5929d0142a57dd59963ab7c24b9cebf163d3` |
| `projects/complete-workspace-foundation/inputs.md` | `5ecbf9841e3052f9fb7f3b71a3357df5f5ff09dd468f58861c7d099928ee2d09` |
| `projects/complete-workspace-foundation/plan.md` | `a5ce3ffed57b32838a02fde3e3a7fd46ee3f114751ed7ba95c84a5cc5e8e5d6c` |
| `projects/complete-workspace-foundation/tasks.md` | `ff653413f55a53539c40612eb92963ef2af0f9cbc57e76db664743dc2b202760` |
| `projects/change-aware-validation/costs.md` | `4e2ece4ea0ef2b3c7d935f51a41dbdd4d227d578bfa642bb62c3752d575d821d` |
| `projects/change-aware-validation/inputs.md` | `4297997710f77bd1f8dec81c53d03d1e1ad904bc7f662ac14866e3ad8df54909` |
| `projects/change-aware-validation/plan.md` | `71dcd87be0a50eea76609c78300c3aa731ec423f3c17309c6a43584cc2e72a51` |
| `projects/change-aware-validation/tasks.md` | `fe162a0c7128f0a29016552e57f87083b9ef15f61c14aeed8fd5ec7cb4266b60` |
| `projects/contribution-automation/inputs.md` | `6663bf186e1f61dd64379dd5a0adccf8e753bc91f16d3ee3876011f15f27bc37` |
| `projects/contribution-automation/inventory.md` | `514d11c4ad08a9c0ba4aa73b7a40ec657997c35d8dfca8ca0278e425d483e5d7` |
| `projects/contribution-automation/plan.md` | `cc26abc6ea7b6e621593a3512b625abf22a9d5aa34ef98310f62d954bec8a9ef` |
| `projects/contribution-automation/tasks.md` | `33600268751a55c37caf7152b809ab8127d9d56e51ff148d23c9e3a9b0a3765d` |
| `projects/release-lane-delivery/adoption.md` | `9f7eeb540de471b53fb3980e9f578dea60f2d822dd29cbf2ce844d85328da9a9` |
| `projects/release-lane-delivery/inputs.md` | `6cff23288f95e9bca9c7300de12907a054a71d7cee473cd0b9b37e48b628d4e5` |
| `projects/release-lane-delivery/plan.md` | `8ba3961e28df051db59f567e6f7198935e743ef4a8cc7b9d1f21c1ca3b4009fb` |
| `projects/release-lane-delivery/tasks.md` | `f9be60a3bff735aa4184f89389917381713922a2fd135012675dd73f4d669ed6` |
| `projects/release-lane-delivery/transfer-checklist.md` | `729090e5d7fff851cac0e869fb393018007aacf91a85e5bd9803e7015016920d` |
| `projects/astrid-dev-adoption/inputs.md` | `9a782c0a4a20d61fde5e84f47af8e9c7d1578fdd580f47b2fbae6617acb6f775` |
| `projects/astrid-dev-adoption/plan.md` | `cd23882ef11f59121b129e7507c7a7a3acdf494abc6e27c3958a2f5517a3333c` |
| `projects/astrid-dev-adoption/tasks.md` | `cdd49ee79919ce4fa1ca520184e8594eaec3b0d32b4d50d7c28f9194d16f2d29` |

| Step | Result |
| --- | --- |
| Installed `otto check` before (no generated skills in a fresh clone) | exit 1, one finding: `skill-packages-current: generated skill packages are missing`. `pipeline show delivery release:workspace-delivery` exit 0 |
| Route A (structural, no trust) preview | ID `fc6e0e7ebb51372332a7bbf82635c5d95ce15f932daca5bd926ceb9dbc76d4ae`; effects [], refusals [], 249 preserved; manifest unchanged |
| Route A apply, then repeat | `no-op`, completed/failed/uncertain/unattempted all []; repeat gave the same preview ID and `no-op`; manifest unchanged |
| Route B (rehearses the *deferred* trust-declaration cutover) unreviewed | refused: `foreign or changed destination: dev/otto.toml; preserve and resolve with its owner` |
| Route B reviewed preview — **exact delta** | one effect, `dev/otto.toml` `update`, SHA-256 `741fbab2…` → `431ba07f…`; preview `b4b2ac46e2f831bcb66dcc4fe9cd7b3bf6e4e7172c5325171d88f304fcfaba1a`; no mutation at preview |
| Route B apply | `applied`, completed `["dev/otto.toml"]`, `preservation_changes` []; `git diff --stat`: `dev/otto.toml \| 5 +++++` |
| After vs before | Changed tracked `dev/` paths: only `dev/otto.toml`. All 24 scoped hashes identical; semantic records, paths, statuses, relationships and task IDs/progress identical |
| Second run | preview effects [], apply `no-op`; manifest identical to after-apply |
| Rollback (retained reviewed prior bytes, after checking the current SHA equals the applied SHA) | All-`dev` digest back to `86cce058…`; scoped identical; `git status` clean; semantic identical |
| Installed `skills build`, `views generate`, `check` on the clone | exit 0 / 0 / 0; no tracked change (`.generated/` is ignored by `dev/.gitignore`) |

Exact Route B delta:

~~~diff
@@ -78,3 +78,8 @@ RELEASE = "A manager frees a task's slot without a merge."
 PREFLIGHT-COMPLETE = "A manager's launch preflight finished, including the board round trip."
+
+
+[delivery]
+planning_origins = ["https://github.com/banodoco/otto.git"]
+planning_ref = "refs/heads/main"
~~~

Route A is the candidate's adoption result for current `main` today: an empty structural delta. Route B is shown only to make the deferred declaration cutover reviewable. It is not proposed for the real `dev/` before a released reader exists (carried limit).

**Changed-common-source visibility.** One line was appended to `guidance/workstreams/release-lane-delivery.md` in a scratch copy of the candidate source and built as a second wheel (SHA-256 `1d4e697e2872310966c74bd3453c271788b4b9c5442bbf916addfc87cb2e44ba`, `RECORD` `ba7246d9fa7a599806bd598823ccc1d13a60be8c798149c97f8103de6a3ceb59`) into a separate venv. The script was [`rd6_changed_source.py`](rd6_changed_source.py). Against the same clone:

| Surface | Original wheel | Changed wheel |
| --- | --- | --- |
| `guidance list --json` `content_sha256` of `otto:workstreams/release-lane-delivery` | `3088f376…3f` | `77ffe165…36`; `guidance show` includes the marker line |
| Adoption preview `resources_sha256` / preview ID | `b88956fd…` / `fc6e0e7e…` | `2949e67e…` / `76fd60c6…` |
| Apply of the original preview ID | `no-op` | `refused`: `stale or refused preview; inspect and preview again` |

**Observed limit: generated skills depend on the install location.** Generated skill packages under ignored `dev/.generated/skills/*` contain a `repo` symlink to the *building* install's `_assets`. A different install path fails `skill-packages-current` (`expected canonical repo link`), and `skills build` refuses to replace the link. A third venv holding the *unchanged* wheel failed the same way, so `otto check` does not distinguish a changed common source from an install move. Only the guidance `content_sha256` above discriminates the changed source. The preview identity does not: `resources_sha256` is keyed by absolute path (`otto/cli.py` `_setup_package`), and the preview ID binds the import origin and installed `RECORD`, so both also change when the same wheel moves to another venv ([R B2](#reproducible-identities-r-b2-2026-12-06); corrected 2026-12-06). Removing `.generated/` and rebuilding with the new install gave check exit 0, and the regenerated skills' `repo` link resolved to the guidance containing the marker. RD-7 and the M2 pin change must rebuild generated output after any install-location change.

## Gate B — finding and custody

- **Contribution progress diverges between `main` and its project branch.** On `main` `27305370`, PR #117 (`22ac920`) records CA-3, CA-4 and CA-5 as `[x] MERGED` and R as `[x] HOLD 1/1 disposition complete`, with CA-2 and CA-6 `[ ]`. `project/contribution-automation` @ `56f6c952` records CA-2 and CA-6 `[x]`, with CA-3, CA-4, CA-5 and R `[ ]`. This rehearsal preserves `main`'s bytes exactly and does not adjudicate. Receiver: the contribution manager reconciles the canonical progress before the RD-7 snapshot. **Resolved 2026-12-06:** reconciled at `project/contribution-automation` @ `478ba6d1`, identical to `main` `tasks.md` via PR #145; join accepted for M2 ([#59/7456418103](https://github.com/banodoco/otto/issues/59#issuecomment-7456418103)).
- `main`'s `release-lane-delivery` pack has no `evidence/` folder, and its tasks show RD-6 `[ ]`; this branch's evidence is not on `main` yet. `main` also carries a separate `organisations` release outside the lane. It is preserved in the all-`dev` manifest and unaffected.
- Board identities (#56, #57, #58, #59, #61, #72) appear only inside preserved bytes. Live cursors, active writers, holds, review consumption and unpushed or uncommitted work were not attested by this worker.

## Joins, carried limits and receivers

| Item | State | Receiver |
| --- | --- | --- |
| Validation join | Accepted **shadow-only** ([R ACCEPT](https://github.com/banodoco/otto/issues/58#issuecomment-7455163674)); `project/change-aware-validation` @ `b8136fd2` | validation manager; no selected or full enforcement claimed |
| Contribution join | **accepted for M2** ([#59/7456418103](https://github.com/banodoco/otto/issues/59#issuecomment-7456418103)), records reconciled at `478ba6d1`; R-F6 open before consumer caller application; activation, pin and migration unclaimed | contribution manager (R-F6); lead |
| Final installed proof refresh | all three joins now accepted; rebuild the wheel and rerun this journey, the rehearsal and the census on the M2 assembly candidate | orchestrator / delivery manager at M2 assembly |
| Pinned `v0.3.0` reader: 13 unresolved old-reader references (carried count) | unchanged; `dev/otto.toml` still pins `v0.3.0`/`2c444949…`. A `v0.3.0` install from the Git tag, run on this branch's `dev/`, gave `otto check` exit 1 with **15** `agent-tests … covered file does not exist: otto:…` findings, all in `agent-tests/cases/release-lane-handoff.md`. The same 15 appear at the merge commit, so this evidence change adds none. The count differs from the carried 13 and needs reconciling | owner/lead at M2; delivery manager reconciles the count |
| Otto dev declaration cutover (adapter constant to `[delivery]` declaration) | rehearsed only (Route B, disposable); waits for a released reader (M2 or later) | delivery manager after M2 |
| Fork self-trust | a fork may trust its own planning source; no cross-fork authenticity claim | recorded, no receiver action |
| F4 provenance (actor/judge freshness, sandbox provenance) | no actor, judge or live host run here; real handoff, cold-read and wake unproven | foundation manager/lead |
| Generated-skill install binding | regenerate after an install-location change | delivery manager, RD-7 |
| Publication, tag, M2, consumer pins, Gate C | not authorised; not done | owner/lead |

## Reproduce

~~~sh
# W = clean export of the candidate; V = fresh venv; run from a scratch dir.
"$V/bin/python" -m pip wheel --no-deps --no-build-isolation --wheel-dir "$H" "$W"
"$V/bin/python" -m pip install --no-index --no-deps "$H"/banodoco_otto-*.whl
"$V/bin/python" -I rd6_installed_journey.py "$SCRATCH/journey"
git clone https://github.com/banodoco/otto.git "$C" && git -C "$C" checkout --detach <main sha>
"$V/bin/python" -I rd6_rehearsal.py "$C" "$SCRATCH/rehearsal" rd6_manifest.py
"$V2/bin/python" -I rd6_changed_source.py "$C" <route A preview id>   # V2 holds the changed wheel
~~~

## History — earlier RD-6 attempts

Everything below is retained history. Where it says BLOCKED or NOT RUN, the observations above supersede it for this candidate.

*Earlier status, superseded by the 2026-12-06 receipts above:* **BLOCKED — partial source inventory and executable handoff only.** No installed journey, replacement, adoption preview/apply, rollback, repeat, or actual transfer is claimed. Gate A/B remain unchecked.

## Identities and observed results

- [GO](https://github.com/banodoco/otto/issues/61#issuecomment-7417050708), [RD-5 MERGED](https://github.com/banodoco/otto/issues/61#issuecomment-7417462390), [reservation](https://github.com/banodoco/otto/issues/61#issuecomment-7417601769), [disjoint cross-check](https://github.com/banodoco/otto/issues/61#issuecomment-7419302698), [native manager venue](https://github.com/banodoco/otto/issues/61#issuecomment-7420041179). Actual Route X / Extra High [manager confirmed](https://github.com/banodoco/otto/issues/61#issuecomment-7419368277).
- Candidate implementation source: b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3, tree 25e5191438732523dd12650b125460a7ff66c30f; initial task ref and Git data verified remotely. This documentation change does not change packaged inputs. Prove pushed exact head and merged head separately.
- Refreshed committed planning source: c6fac63c1e8f2efdf3bfebb754ecf7b44e1492db, tree f4a0ea8316689489f825d6420639e0867d5b82ac; dev subtree f95ade9763c5eb0cebf06a71448f218403facb4c. Earlier c68b0e8705946a8cc6c512586ec363e2e902ed3e is historical only. Implementation candidate and populated planning snapshot are different.
- Package declaration banodoco-otto 0.3.0 at candidate (otto/__init__.py blob edd33e201baa0579d0f5e7eda608ef61e88246f5; pyproject.toml blob 5044369f8fc68766820ddc800896e88092829df6). Dev's old declared v0.3.0 / 2c444949cf8a691431345c2199ca7df08ca8b65c matches observed lightweight GitHub tag ref, not an observed install. Wheel/hash, actual RECORD digest, installed import path/version and guidance provenance: **not observed**. No new pin or tag selected.
- Native attempt, repeated on continuation: `git ls-remote https://github.com/banodoco/otto.git refs/heads/task/release-lane-delivery/RD-6` exit **128**, Could not resolve host: github.com. No clean native clone or candidate artifact accessible. No build, install, Python tests, or setup preview/apply run. Connector reads of exact Git refs, commits, tree and files succeeded; these are source observations only.
- Manager's RD-5 receipt reports 699/699 full suite, 8/8 qualification, 3/3 release-version, 10/10 inherited guidance and lane block exit 0 on the implementation base. Attributed prior proof, **not** RD-6 installed results. Manager owns native exact-head/merged proof.

## Gate A — obligation map and existing controls (NOT RUN)

Pinned [RD-1 C01–C24 / T01–T11](rd1-delivery-contract.md), Astrid source 30bd1f0fd1da92df6a230f35e61f6c920e42d450 and execution source 7d7fea983e689240a2d9abc9c1770a98e358024f. No Astrid commands. These interfaces are inspected at the candidate source, not installed.

| Obligation | Inspected interface / success and refusal selectors | Verdict / receiver |
| --- | --- | --- |
| C01/C03/C04/C20 release/lane/project shape | otto.delivery.delivery_setup, templates/delivery; InstalledDeliveryTests.test_clean_wheel_delivery_fixtures in tests/test_delivery_setup.py runs root, nested and differently named shapes, three projects plus backlog, populated fixtures and missing/foreign/conflicting/stale controls. | Blocked: exact installed artifact and observations; delivery manager. |
| C03 standard/loop | otto.templates.create_project, test_builtin_templates.py, installed delivery and test_foundation_acceptance.py | Blocked: same-candidate installed results; foundation/delivery managers. |
| C09/C13 role/review | guidance list/show, workstreams, skills build; RealPackageTests and InheritedWheelTests in tests/skills/test_inherited_guidance.py. Four role documents; independent reviewer is a responsibility under review, not a fifth invented role. | Blocked: full installed reads/links and independent review; delivery manager/R. |
| C02/C09/C10–C14/C19 procedures | otto:workstreams/release-lane-delivery, release-qualification, review, start-session, hand-over, boards, green, operating-contract/settings. dev/agent-tests/cases/release-lane-handoff.md defines positive, unavailable-host and replacement controls. | Blocked: installed reads and supported real handoff; delivery manager/R. Documentary case is not live proof. |
| C07/C08/C14 startup/replacement | SetupTests.test_startup_and_replacement_guidance_via_actual_reader; test_delivery_guards.py selected scope/source/start checks. Unknown old custody refuses; acknowledged stop, exact head and old cursor permit same reservation; mismatched head refuses. | Blocked: reader tests unrun and real replacement/tool/wake not established; delivery manager/R and lead for owner disposition. |
| C05/C06/C15 guards | test_delivery_guards.py missing release, unknown project, conflicting active lanes, historical/backlog/continuation, missing context, false done, stale source/origin, refusal before effects. | Blocked: current installed proof; prior manager RD-4/RD-5 evidence separate. |
| C18 contribution/validation | CA-6/R and CI-5/CI-6/R exact joined receipts, affected installed proof. | Blocked on other joins; respective managers and lead. |
| C11/C16/C17/C19 qualification | test_delivery_qualification.py, test_release_version.py and RELEASING.md; stale/missing/wrong receiver, candidate/tree/version/installed mismatch, carry and tag controls. | Blocked: actual exact installed packet and joined proof; delivery manager/lead; owner publication. |
| C21–C24 upgrade/recovery/repeat | test_starter_upgrade.py, SetupTests.test_consumable_delivery_recovery_fixture, test_delivery_setup.py; actual scratch rehearsal below. | Blocked: before/after, preview/apply/repeat, recovery and changed-source visibility; delivery manager. |

Local host/product release policy, actual start authority, proof venue, publication decisions and external custody intentionally remain local. A graph or a source link cannot prove them or waive required capability.

## Gate B — committed source inventory (before only)

Exact [source tree](https://github.com/banodoco/otto/tree/c6fac63c1e8f2efdf3bfebb754ecf7b44e1492db/dev). Git blob/tree IDs bind committed bytes (recursive contents, including supporting evidence and file modes); these are **not** observed runtime SHA-256 preservation manifests. Retain all canonical IDs and paths.

| Path under dev | Git blob/tree | Retain |
| --- | --- | --- |
| releases/workspace-delivery.md | 0c7ef625af63d6d628e138eef013e77744ad8cdb | release:workspace-delivery, scope/rulings/milestones/qualification; #56 |
| releases/workspace-delivery/briefs/workspace-delivery.md | 62591723dc9176fc720bb6990a3015303a37133d | lane:workspace-delivery, five memberships, bindings |
| releases/workspace-delivery/references/astrid-execution.md | 1c9f7380e0bf51bcb296713a4311a164e55c212f | preserve bootstrap until RD-7 proof |
| projects/complete-workspace-foundation | 55440595ec9934282fedb8d8ebff370d8febf98f | whole pack |
| projects/change-aware-validation | 40caf9678dcf0016c27d810805aba37b0266185f | whole pack, measurements |
| projects/contribution-automation | 314b546bfa31373ab5a8500ed59cbaf87ed5f3ac | whole pack, permission limits |
| projects/release-lane-delivery | 30e96a51ad92e5742d2905f17f3fa6db9abd7ee9 | whole pack, transfer contracts |
| projects/astrid-dev-adoption | 4e3f43cd98b62094a051005056d8448dfaf0e6fa | fifth pack, live work retained |
| README.md | 1212d176b57a185fd33b4c9a9b07bc2f93128d34 | front door, generated now block |
| agent (subtree) | 2bd177cb4c4cf5c3d1795030b0b368bb9aa5c12d | authored local guidance |
| otto.toml | 3e9b860387b9feffdba9e2c5bcd2a454bd7d8adb | local declaration and pin |
| otto-version.txt | 0d91a54c7d439e84e3dd17d3594f1b2b6737f430 | creation/version marker |
| pipelines/delivery.toml | 8b1d91b4e3eea9eb20a2148c63c960a5831df4cf | equals packaged pipeline blob |
| projects/README.md | 7d2c9e1e9ce67c73bad8a96e27b4ca27609c7787 | project navigation |
| releases/README.md | 0197c3be0beff09221ac28aae1288f067555bdbb | release navigation |

Plan/inputs/tasks blobs respectively:

| Project | plan | inputs | tasks |
| --- | --- | --- | --- |
| Foundation | b7734fb9e654ec4072d34f65f470f3125e3b5ea0 | 5dee711c481173f83a7ceb024ec6e258a1425f9c | ef4ee005ebc93e2aa9af32cd4529e7518b34a6a4 |
| Validation | 4a3fa60d58d96087fd7e57ab02fd437287e842fc | 76dc44c44c84310aad2c8ebfc7399ad4ebf89ed0 | 90e03ca1aecc275179bdac5b178b37cc50b1a242 |
| Contribution | 5c014dc51c501f3454ca2a5ebc57ff7fe2209147 | c5dcffd2e86ed929d6aa6e2f6953a28fb7ed2ec0 | 14de6badb30588bd5e008f17ea957c84d7fa1819 |
| Delivery | b48e0e29ef08f378611eca249a65f7dbd95ffd96 | 95f488e6a74d9dc852d95bb10c116b8adcd72413 | 0c431ffd17bb21d69a18cf4674305e09d1c22088 |
| Astrid-dev adoption | 4011d7b4be3f061819800fec68cf9c2071df53e1 | 752d256ffe37c2959f5d8ab7afb57aede1c05624 | 077e5a6c3e017240ddb170477be35f385ba8af18 |

Committed task state (marked/open in source, not a live-session judgment; exact dependencies, review history, decisions, holds and evidence are retained in these blobs). Branch observations are separate; no inferred task tick.

| Project | Marked | Open | Board / observed project/<slug> head |
| --- | --- | --- | --- |
| complete-workspace-foundation | F-1,F-2,F-3,F-4,F-6,F-5,R1.3,R1.2,R1.1 | RS1,R | #57 / f0fdea7e7e5036bfafd26337ef84cac5dfc9a0fe |
| change-aware-validation | CI-1,CI-3,RS1 | CI-2,CI-4,CI-5,CI-6,R | #58 / 230e9fc39d61ac209df580352cadd6259208f369 |
| contribution-automation | CA-1,RS1 | CA-2,CA-3,CA-4,CA-5,CA-6,R | #59 / cad3623acc45782945307c692211074f6e94cd43 |
| release-lane-delivery | RD-1,RS1,RS1.1,RS1.2,RD-2,RD-3,RD-4,RD-5 | RD-6,R,RD-7 | #61 / b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3 |
| astrid-dev-adoption | AD-1,RS1 | AD-2,AD-3,AD-4,AD-5,R | #72 / a8af9d2edd399693c37a663db7c0c36203630157 |

Board #56 remains the release/lane board. Delivery RS1 consumed 1/1, original HOLD retained with findings resolved; R not performed. Live board cursors, task heads, review budgets, active writers and unpushed/uncommitted custody require confirmation by each manager at the rehearsal/adoption window. Do not copy comments into a second ledger or infer local work from remote refs. The after manifest is **not observed**.

## Native scratch rehearsal specification — NOT EXECUTED

Manager can run the exact-head commands in the existing native venue; retain command exits and observed counts. No actor/judge, live install, real adoption, publication, or Astrid commands.

~~~sh
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -m unittest discover -s tests -p test_delivery_setup.py
python3 -m unittest discover -s tests -p test_foundation_acceptance.py
python3 -m unittest discover -s tests -p test_starter_upgrade.py
PYTHONPATH=tests python3 -m unittest skills.test_inherited_guidance
python3 -m unittest discover -s tests -p test_setup.py
python3 -m unittest discover -s tests -p test_delivery_guards.py
python3 -m unittest discover -s tests -p test_delivery_qualification.py
python3 -m unittest discover -s tests -p test_release_version.py
~~~

Existing installed fixture builds a real wheel and runs the root/nested/different-shape hierarchy, three projects plus backlog, populated synthetic adoption and refusals with isolated Python. Upgrade controls compare synthetic old and actual candidate distributions (not a historical release); record both hashes and stable authored manifest. Recovery fixture checks partial effect failure, fresh preview, recovery, repeat and later authored foreign-edit refusal; it does not prove atomic rollback. Startup/replacement guidance selector asserts actual reader contents, not a live replacement.

For the actual current populated workspace, build separately identified artifact from the exact clean candidate checkout and install in disposable scratch, outside source import path:

~~~sh
# CANDIDATE_CHECKOUT is the exact clean proof checkout, not the real workspace.
# PLANNING is the refreshed current main SHA, independently recorded.
SCRATCH=$(mktemp -d)
mkdir "$SCRATCH/wheelhouse" "$SCRATCH/run"
python3 -m venv "$SCRATCH/venv"
PY="$SCRATCH/venv/bin/python"
"$PY" -m pip wheel --no-deps --wheel-dir "$SCRATCH/wheelhouse" "$CANDIDATE_CHECKOUT"
set -- "$SCRATCH"/wheelhouse/banodoco_otto-*.whl
test "$#" -eq 1 && test -f "$1" || exit 1
WHEEL="$1"
"$PY" -I -c 'import hashlib,sys; from pathlib import Path; p=Path(sys.argv[1]); print(p.name,hashlib.sha256(p.read_bytes()).hexdigest())' "$WHEEL"
"$PY" -m pip install --no-index --no-deps "$WHEEL"
cd "$SCRATCH/run"
"$PY" -I -c 'import otto,sys,hashlib; from importlib.metadata import distribution; from pathlib import Path; d=distribution("banodoco-otto"); p=Path(otto.__file__).resolve(); assert p.is_relative_to(Path(sys.prefix).resolve()); print(p,d.version,hashlib.sha256(d.read_text("RECORD").encode()).hexdigest()); print(d.read_text("direct_url.json"))'
git clone --no-checkout https://github.com/banodoco/otto.git "$SCRATCH/populated"
git -C "$SCRATCH/populated" checkout --detach "$PLANNING"
git -C "$SCRATCH/populated" rev-parse HEAD HEAD^{tree}
git -C "$SCRATCH/populated" status --porcelain --untracked-files=all
~~~

Record build/package input source, exact wheel SHA-256 and installed RECORD/import origin. Use installed Otto with --root "$SCRATCH/populated/dev" to read guidance list --json and full guidance show <origin-qualified ID> --json for operating-contract, settings, roles/leader, roles/orchestrator, roles/manager, roles/worker, workstreams/release-lane-delivery, release-qualification, start-session, hand-over, review, green, boards, coordination, workspace-setup; search workstreams --role orchestrator --search "release lane" --format xml. Inspect full content, links and provenance, not merely discovery. Candidate source blobs: release-lane-delivery 8abf6caaf72cf475921cbe3d95e4cc435cd3ef51; release-qualification abd4798ad283ec4ebc88fe097ae03339dd4b9073; operating-contract 33c9a62107b16c37b91baef085da1cc40fc1654c; settings ca6c4b937ed1513c830d2fcc6d649e7d5c134f14.

### Actual populated preview, apply and repeat

Use installed RD-2 API, not an invented CLI. The committed planning snapshot already contains complete delivery declarations, identical packaged pipeline bytes, and existing navigation. Inspected otto/delivery.py blob f2c0930a69d364e8327b11f890c2c25daf8167fe returns existing declaration and records in this case. **Predicted structural delta: empty, not an observed preview.** Candidate mode still validates the declared old tag with native Git and does not qualify the installed candidate as a release. Current main lacks RD-4/RD-5 local adapter; zero-effect structural adoption is not complete cutover. Reviewed local adapter/config/navigation/front-door changes and current pin after joins remain required. Do not force an unexpected refusal or apply an unreviewed nonempty delta.

Run from external scratch using "$PY" -I - "$SCRATCH/populated" "$SCRATCH/run" and the following stdin program. Capture full receipts outside the clone; no real local work or credentials are read.

~~~python
import json, subprocess, sys
from pathlib import Path
from otto.delivery import delivery_setup
repo, out = map(Path, sys.argv[1:])
repo = repo.resolve()
root = repo / "dev"
out = out.resolve()
def git(*args):
    return subprocess.check_output(["git", "-C", str(repo), *args])
def snapshot(label):
    state = {
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "tracked_index": git("ls-files", "-s").decode(),
        "status": git("status", "--porcelain", "--untracked-files=all").decode(),
        "worktree_diff": git("diff", "--no-ext-diff", "--binary").hex(),
        "index_diff": git("diff", "--cached", "--no-ext-diff", "--binary").hex(),
    }
    (out / (label + ".json")).write_text(json.dumps(state, indent=2))
    return state
def receipt(label, value):
    (out / (label + ".json")).write_text(json.dumps(value, indent=2, sort_keys=True))
    print(label, value.get("status", "preview"), value.get("refusals", []))
before = snapshot("before")
assert not before["status"], before["status"]
options = dict(
    release="workspace-delivery", lane="workspace-delivery",
    projects=("complete-workspace-foundation", "release-lane-delivery",
              "contribution-automation", "change-aware-validation", "astrid-dev-adoption"),
    owner="README.md#owner-and-authority", intake="agent/triage.md",
    candidate=True, create_records=False,
    context={"purpose": "RD-6 disposable rehearsal only",
             "custody": "scratch clone; live custody not verified",
             "planning_head": before["head"],
             "authority": "board #61/7417050708; no real transfer"})
preview = delivery_setup(repo, root, **options)
receipt("preview", preview)
assert snapshot("after-preview") == before
assert not preview["refusals"], preview["refusals"]
assert not preview["effects"], preview["effects"]
result = delivery_setup(repo, root, preview_id=preview["preview_id"], **options)
receipt("apply", result)
assert result["status"] == "no-op", result["status"]
assert not result["completed"] and not result["failed"] and not result["uncertain"]
assert snapshot("after-apply") == before
again = delivery_setup(repo, root, **options)
receipt("repeat-preview", again)
assert not again["effects"] and not again["refusals"]
repeat = delivery_setup(repo, root, preview_id=again["preview_id"], **options)
receipt("repeat-apply", repeat)
assert repeat["status"] == "no-op"
assert snapshot("after-repeat") == before
assert again["preserved"] == preview["preserved"]
~~~

Preview contains observed package/selected paths/effects and preserved SHA-256/mode manifest for safe inputs. Retain full receipts; protected/unobserved paths and live local custody remain unverified. Run installed pipeline show delivery release:workspace-delivery; expect five existing paths, not recreated packs. Run installed checks/build/views only after capturing no-op, recording separate generated-output delta. Full guard/qualification must use correct candidate and selected source. Stop for revised exact reservation if code/test changes are necessary.

Rollback/refusal: use existing installed delivery missing/foreign/conflicting/stale fixture and SetupTests.test_consumable_delivery_recovery_fixture. Zero-effect adoption needs no rollback. If unexpected effects occur, stop, inspect completed/failed/uncertain paths and retained scratch before state; remove only known unchanged reviewed creations or restore reviewed prior bytes after confirming no later edit. No automatic rollback or real workspace mutation. Preserve original scratch/authoritative work; clean clone cannot establish local custody.

## Remaining claims / receivers

| Remaining | Receiver |
| --- | --- |
| Actual candidate build/wheel/RECORD, installed hierarchy and controls | Delivery manager native exact-head and merged proof; return exact receipts. |
| Full installed guidance, replacement, cold-read, actual supported host/tool/proof-owner handoff, wake | Delivery manager/R; distinguish deterministic controls from real proof; lead/owner for allowed dispositions. No RD-6 actor/judge. |
| Current actual scratch before/after, preview/apply/repeat, refusal/recovery, changed-common-source | Delivery manager executes above, confirms current source/custody and returns actual receipts; author cannot infer them. |
| Foundation F-5/R and separate authorized actor/judge | Foundation manager/lead, separate #57/7419334644 ruling. |
| CA-6/R and CI-5/CI-6/R including M1/CI-4 | Contribution/validation managers; lead/owner for live claims and publication. |
| Final proof refresh | Delivery manager/lead: repeat affected installed hierarchy, guidance, qualification, rehearsal, preservation and check census **after all three project joins** on exact integrated candidate; R reviews proposal, not future execution. |
| Reviewed local cutover, immutable M2, actual RD-7 adoption/no-op/bootstrap retirement | Owner/lead for publication and exact release; delivery manager for RD-7 after M2. Refresh pin/source/custody. |
| AD-5/R and other consumer pins | Adoption manager and respective owner, separate authority. |

No Gate C edits, task tick, review round, PR, merge, actual transfer or release claim.


## Sole-author continuation — source refresh and native receipt discriminators

**Still BLOCKED / not run.** The [orchestrator ruling](https://github.com/banodoco/otto/issues/61#issuecomment-7424645054) adopted the earlier author's evidence-only commit `e316d47ade9986fd8b866ea9fafecd63c9983e7a`, tree `72289f78ddf6d70bfba4618f69e24c65e3b3f8ba`, parent `b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3`. The manager independently confirmed its exact two-path scope and [finally closed the original author chat](https://github.com/banodoco/otto/issues/61#issuecomment-7425024840). The replacement author is the sole author venue, Route X / Extra High, same GO and slot. The continuation verified the live task ref and Git commit parent/tree before preparing this additive evidence; no code, tests, pin or generated output changed. The separately prepared draft is incorporated only where it adds source identity or sharpens the proof receipt. The manager owns the actual scratch proof, may append its own separately labeled observations, and must verify the exact task head and merged head. No native result is claimed by this continuation.

### Refresh the source without conflating M1 and RD-6

Live Otto main observed on this continuation: [`c9769e72a1339ca8dcfd9b360374b27e7bab82f9`](https://github.com/banodoco/otto/commit/c9769e72a1339ca8dcfd9b360374b27e7bab82f9), tree `32b7f5b42e8781ec15f3178b969ffad35fa8ca31`. The [compare](https://github.com/banodoco/otto/compare/c6fac63c1e8f2efdf3bfebb754ecf7b44e1492db...c9769e72a1339ca8dcfd9b360374b27e7bab82f9) is one commit ahead of the earlier planning snapshot, zero behind, and changes only `otto/__init__.py`, `otto/cli.py`, `otto/impact.py`, and `tests/test_impact_selection.py`. The untruncated recursive Git tree confirms the same dev subtree `f95ade9763c5eb0cebf06a71448f218403facb4c`, so the prior committed release/lane/project state remains byte-identical on this newer snapshot. Use the actual refreshed main SHA when rehearsing the populated clone, not the historical planning SHA, unless an even newer main requires a further refresh. The implementation source of RD-6 remains `b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3`; the task head adds documentation only. Do not mix the implementation and rehearsal-source identities.

Read-only verification of the Git tag ref `refs/tags/v0.3.1` resolves directly to `c9769e72a1339ca8dcfd9b360374b27e7bab82f9` (commit object). [Orchestrator status](https://github.com/banodoco/otto/issues/56#issuecomment-7424957501) identifies it as owner-approved M1, the selector package. This supersedes any earlier M1-pending observation. It is **not** M2, the installed RD-6 artifact, the final joined package, or an adoption authorization. Dev still declares `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c` in the unchanged config. No consumer pin or tag action by this author.

The source-derived hypothesis remains zero **structural composer** effects on the populated dev snapshot: both relationship kinds already present, the packaged and local pipeline have the same Git blob, and existing navigation/records must be preserved. Only a native preview can establish the actual delta. A zero-effect composer is not a cutover or retirement receipt.

### Board and join observation (not live custody)

| Scope | Observed project ref | Board receipt and consequence |
| --- | --- | --- |
| Release/lane | main `c9769e72a1339ca8dcfd9b360374b27e7bab82f9` | [#56/7424957501](https://github.com/banodoco/otto/issues/56#issuecomment-7424957501): M1 tagged; RD-6 scratch proof still manager-owned. |
| Foundation | `f0fdea7e7e5036bfafd26337ef84cac5dfc9a0fe` | [#57/7424209957](https://github.com/banodoco/otto/issues/57#issuecomment-7424209957): stand down actor/judge. Four cases (Lead check-in, worker hand-off, owner-go refusal, review-stop selection) remain not run/no verdict; isolation failed and baseline never ran. This later ruling supersedes the earlier actor/judge reference in Remaining claims above. No retry or withdrawn verdict citation. Foundation manager/lead receives the claim. |
| Validation | `230e9fc39d61ac209df580352cadd6259208f369` | [#58/7424957124](https://github.com/banodoco/otto/issues/58#issuecomment-7424957124): GO CI-4; M1 selector shadow only, not validation R or final join. |
| Contribution | `cad3623acc45782945307c692211074f6e94cd43` | [#59/7424644667](https://github.com/banodoco/otto/issues/59#issuecomment-7424644667): R HOLD, R-F1–R-F5 fixes, 1/1 review consumed, no second review. Final joined proof pending. |
| Delivery | `project/release-lane-delivery` at `b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3`; task continuation parent `e316d47ade9986fd8b866ea9fafecd63c9983e7a` | [#61/7424645054](https://github.com/banodoco/otto/issues/61#issuecomment-7424645054) and [#61/7425024840](https://github.com/banodoco/otto/issues/61#issuecomment-7425024840): sole replacement author; manager scratch proof. |
| Astrid-dev adoption | `a8af9d2edd399693c37a663db7c0c36203630157` | [#72/7424795608](https://github.com/banodoco/otto/issues/72#issuecomment-7424795608): local read-only draft updated; AD-2/3/4 await M2/GO, no project writes reported. Preserve local-only work separately. |

These refs/cursors are an observation, not proof of actual active writers, holds, local changes or settled review consumption outside the cited decisions. Recheck all current heads and actual custody immediately before native proof/actual adoption; no copying boards into a second ledger. Final installed proof refresh still requires all three accepted project joins and an exact new artifact. In particular, M1 publication does not discharge contribution's HOLD or validation's remaining gates.

### Complete committed before-manifest (refreshed source, not a native after-manifest)

GitHub recursive Git tree `32b7f5b42e8781ec15f3178b969ffad35fa8ca31` returned without truncation. All 61 tracked dev blobs below, including unrelated/backlog packs, are a source-only baseline for preservation, not a filesystem observation. Git object IDs bind bytes and modes, not raw SHA-256. No tracked path should be lost or recreated. No ignored/protected path, unpushed commit, local edit or scratch outcome is inferred from this table.

| Path | Git mode | Git blob |
| --- | --- | --- |
| `dev/.gitignore` | `100644` | `ecb842d7051cab349ecf2ff195246f176b25817d` |
| `dev/README.md` | `100644` | `1212d176b57a185fd33b4c9a9b07bc2f93128d34` |
| `dev/agent-tests/README.md` | `100644` | `853387a20bd12fc270cd594446f1118276fcc4d2` |
| `dev/agent-tests/cases/start-here.md` | `100644` | `e72d8a8e6b916a3719407ca75a3b0db9515d772b` |
| `dev/agent-tests/golden-path.md` | `100644` | `4de6f5a33a198d695e5e6a731d7fd115b18013c8` |
| `dev/agent-tests/runs/TEMPLATE.md` | `100644` | `7d78d103abbcccba1ec354623691c355d1edd938` |
| `dev/agent/stand-up.md` | `100644` | `ea23a69736a0b30136e2734bc7ea106120c3e097` |
| `dev/agent/start.md` | `100644` | `dfd6b9f99b36a1b1ef3eb41826975e2f03ef7b86` |
| `dev/agent/triage.md` | `100644` | `628db3ba52015486f4f580fad041d3b320e97326` |
| `dev/gaps/operational-state-reflects-reality.md` | `100644` | `960f4870b3f3c8c2487c62ffc7f0665a4403d4de` |
| `dev/gaps/templates/gap.md` | `100644` | `e36e1903fa2811b1c3cdaac8f90af3a0b4a953c3` |
| `dev/otto-version.txt` | `100644` | `0d91a54c7d439e84e3dd17d3594f1b2b6737f430` |
| `dev/otto.toml` | `100644` | `3e9b860387b9feffdba9e2c5bcd2a454bd7d8adb` |
| `dev/pipelines/delivery.toml` | `100644` | `8b1d91b4e3eea9eb20a2148c63c960a5831df4cf` |
| `dev/projects/README.md` | `100644` | `7d2c9e1e9ce67c73bad8a96e27b4ca27609c7787` |
| `dev/projects/astrid-dev-adoption/inputs.md` | `100644` | `752d256ffe37c2959f5d8ab7afb57aede1c05624` |
| `dev/projects/astrid-dev-adoption/plan.md` | `100644` | `4011d7b4be3f061819800fec68cf9c2071df53e1` |
| `dev/projects/astrid-dev-adoption/tasks.md` | `100644` | `077e5a6c3e017240ddb170477be35f385ba8af18` |
| `dev/projects/change-aware-validation/costs.md` | `100644` | `8de0e3c63e9a82fc967ae8b792e3200e359ac9b7` |
| `dev/projects/change-aware-validation/inputs.md` | `100644` | `76dc44c44c84310aad2c8ebfc7399ad4ebf89ed0` |
| `dev/projects/change-aware-validation/plan.md` | `100644` | `4a3fa60d58d96087fd7e57ab02fd437287e842fc` |
| `dev/projects/change-aware-validation/tasks.md` | `100644` | `90e03ca1aecc275179bdac5b178b37cc50b1a242` |
| `dev/projects/complete-workspace-foundation/evidence/operating-layer-review.md` | `100644` | `d755a3fa81ff34b3daf899f623603247786038ed` |
| `dev/projects/complete-workspace-foundation/evidence/operating-layer.md` | `100644` | `e78ad48557ca8a4ed7c841347143990b0c9f6f34` |
| `dev/projects/complete-workspace-foundation/inputs.md` | `100644` | `5dee711c481173f83a7ceb024ec6e258a1425f9c` |
| `dev/projects/complete-workspace-foundation/plan.md` | `100644` | `b7734fb9e654ec4072d34f65f470f3125e3b5ea0` |
| `dev/projects/complete-workspace-foundation/tasks.md` | `100644` | `ef4ee005ebc93e2aa9af32cd4529e7518b34a6a4` |
| `dev/projects/contribution-automation/inputs.md` | `100644` | `c5dcffd2e86ed929d6aa6e2f6953a28fb7ed2ec0` |
| `dev/projects/contribution-automation/inventory.md` | `100644` | `78bff8d8804a058327950b3be229159ceef48b21` |
| `dev/projects/contribution-automation/plan.md` | `100644` | `5c014dc51c801f3454ca2a5ebc57ff7fe2209147` |
| `dev/projects/contribution-automation/tasks.md` | `100644` | `14de6badb30588bd5e008f17ea957c84d7fa1819` |
| `dev/projects/declarative-workspace-modelling/adapter-audit.md` | `100644` | `d304b50b26720a80087286c2595aa6800596e367` |
| `dev/projects/declarative-workspace-modelling/inputs.md` | `100644` | `9855b66f9922b0d2a321478539796cd7f8bb0dba` |
| `dev/projects/declarative-workspace-modelling/plan.md` | `100644` | `c6b4c14ce9fd42ccd2a1c7b8795de93516a1353c` |
| `dev/projects/declarative-workspace-modelling/tasks.md` | `100644` | `f0c379a43d49e7a7faa9a70e8c20262564ad7aff` |
| `dev/projects/declared-transitions/evidence/re-check.md` | `100644` | `47f22adb028e65726ddb4589f6c8c9e730218429` |
| `dev/projects/declared-transitions/evidence/sense-check.md` | `100644` | `3b97610b0d3294e8010f9e54f4b3d1a26a9e4ae1` |
| `dev/projects/declared-transitions/inputs.md` | `100644` | `b399732cc390c592be13e59aeecfe70f1bd84ca5` |
| `dev/projects/declared-transitions/plan.md` | `100644` | `123fdf7679a080cb51a2b442cc375b8af51e096b` |
| `dev/projects/declared-transitions/sense-check-request.md` | `100644` | `c79492ae01b2b2aba0484781caa6496cc4ae15d1` |
| `dev/projects/declared-transitions/tasks.md` | `100644` | `43008b3a2414a318192c949d10bdf78d2f9517fb` |
| `dev/projects/guided-organisation-design/decision-trace.md` | `100644` | `42a4ea991a4b162145c505c58c49b996d8661df7` |
| `dev/projects/guided-organisation-design/inputs.md` | `100644` | `8686c14d4bf43b8cb61cf009eae464bc00b8790f` |
| `dev/projects/guided-organisation-design/plan.md` | `100644` | `0f7ed4a29ab5696dede8160b565293763c92aebc` |
| `dev/projects/guided-organisation-design/tasks.md` | `100644` | `dfd972a0bd3b7ccf44b564fe6598d9d69de1034a` |
| `dev/projects/milestones-calendar/inputs.md` | `100644` | `19baf764e0fecaf05cb71934ebb181aa29eeccea` |
| `dev/projects/milestones-calendar/plan.md` | `100644` | `00aeaa3ae30d08c65795f6140d3665a8001beda7` |
| `dev/projects/milestones-calendar/tasks.md` | `100644` | `93a16a70decfafdaef4237d8cbc7fd863acbe529` |
| `dev/projects/release-lane-delivery/adoption.md` | `100644` | `cb68e230f94c104d2a8c11d31f51583ae46768fb` |
| `dev/projects/release-lane-delivery/inputs.md` | `100644` | `95f488e6a74d9dc852d95bb10c116b8adcd72413` |
| `dev/projects/release-lane-delivery/plan.md` | `100644` | `b48e0e29ef08f378611eca249a65f7dbd95ffd96` |
| `dev/projects/release-lane-delivery/tasks.md` | `100644` | `0c431ffd17bb21d69a18cf4674305e09d1c22088` |
| `dev/projects/release-lane-delivery/transfer-checklist.md` | `100644` | `cc0addca9b3f8e60a22129fd63e873882c8f6ed3` |
| `dev/projects/templates/project/inputs.md` | `100644` | `2bac83fbc31ae53fc0995d4739242c6c3e092c95` |
| `dev/projects/templates/project/plan.md` | `100644` | `bb39965f218d7cee07ef449fda4edf33e42994bc` |
| `dev/projects/templates/project/tasks.md` | `100644` | `eb6652419c9bc84f087107f95d492e8b0a8d92ee` |
| `dev/releases/README.md` | `100644` | `0197c3be0beff09221ac28aae1288f067555bdbb` |
| `dev/releases/workspace-delivery.md` | `100644` | `0c7ef625af63d6d628e138eef013e77744ad8cdb` |
| `dev/releases/workspace-delivery/briefs/workspace-delivery.md` | `100644` | `62591723dc9176fc720bb6990a3015303a37133d` |
| `dev/releases/workspace-delivery/references/astrid-execution.md` | `100644` | `1c9f7380e0bf51bcb296713a4311a164e55c212f` |
| `dev/vision.md` | `100644` | `1cdaafaf6fd5d3e83e4ba7f51aa0d833d56ca59a` |

Related repository-root front door and CI sources (same snapshot):

| Path | Git mode | Git blob |
| --- | --- | --- |
| `.github/workflows/dev-workspace.yml` | `100644` | `abf7620c1f44be1e4a9dbe5218ae142421f5c2ed` |
| `.github/workflows/test.yml` | `100644` | `2685e160f5f2fd2fcde99d0c843d55f15ae31023` |
| `AGENTS.md` | `100644` | `25a970a77327d48ff428ee47545c26085c51577e` |
| `README.md` | `100644` | `5a903278bbee8743e42ad5c1a3fc992633573f88` |

### Packaged input and focused selector provenance (source only)

Exact input blobs at `b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3` (task documentation commits do not change these). This binds the intended wheel fixtures and packaged delivery composition to the same inspected source, not a wheel or test result.

| Path | Git mode | Git blob |
| --- | --- | --- |
| `templates/delivery/README.md` | `100644` | `585518feabe4dd67a41fd3e011939919c0ba2fb7` |
| `templates/delivery/declarations.toml` | `100644` | `6ab61a0ce4ecf46dc56efa76712455126b39f4bd` |
| `templates/delivery/delivery.toml` | `100644` | `8b1d91b4e3eea9eb20a2148c63c960a5831df4cf` |
| `templates/delivery/lane.md` | `100644` | `9cf2d8d2467aaeac2ebc61f8ee8f8d36f2c90544` |
| `templates/delivery/navigation.md` | `100644` | `ec3484d027185e06706b12437a9cf92d1eb9ed2a` |
| `templates/delivery/release.md` | `100644` | `15560aa3a572478b9f516286f3fdad35e40c4cf9` |
| `tests/skills/test_inherited_guidance.py` | `100644` | `f783a6fd91a686ed3c7032d060f201a630e9fe95` |
| `tests/test_builtin_templates.py` | `100644` | `ecfb116b2818594e83dccf401f986890761a78c5` |
| `tests/test_delivery_guards.py` | `100644` | `aee9cce55ab9e0e9196fbabe2a15bbc112e3b846` |
| `tests/test_delivery_qualification.py` | `100644` | `c813cb2cec2cb2ddc14c9ed55dfb8304effe4192` |
| `tests/test_delivery_setup.py` | `100644` | `1b1930db026f7248dac64f977101ecea12ced547` |
| `tests/test_foundation_acceptance.py` | `100644` | `42209ba18a81826255039069b1a4ba750de24628` |
| `tests/test_packaging.py` | `100644` | `260e8e2fb9ca3f114e434c2283c21b55d6d1d9d0` |
| `tests/test_release_version.py` | `100644` | `11f7ce040addcafbab52fe1330711a850e033e61` |
| `tests/test_setup.py` | `100644` | `10893d608fff134308ea00cd956880615c2fd46a` |
| `tests/test_starter_upgrade.py` | `100644` | `0d4e93bbc176001ef931880d7590ee4a9b8b2c28` |
| `tests/test_starter_wheel.py` | `100644` | `b139c9e5329387e8034e1fe575a134935beb8b75` |

The existing installed delivery fixture runs three projects (first, second, loop) plus unassigned backlog in root, nested and differently named shapes. The actual populated Otto dev rehearsal must instead preserve all five canonical projects. Do not conflate the two receipts. Run `tests/test_builtin_templates.py`, `tests/test_starter_wheel.py` and `tests/test_packaging.py` as applicable existing focused controls alongside the specification above; report individual commands/exits and actual counts, not a presumed pass.

### Native receipt acceptance — manager venue, NOT RUN

The native program above is the proposed rehearsal, not proof. For the manager's actual observations, record the following additional discriminators from the already inspected APIs. No code change is requested:

| Claim | Actual receipt must distinguish |
| --- | --- |
| Exact candidate package | Candidate checkout HEAD/tree and clean state, wheel SHA-256, installed module and resource origins, installed distribution RECORD digest and version. `_setup_package` returns separate `source_checkout`, `declared_pin`, `verified_tag_commit`, `installed_vcs_commit`, `distribution_record_sha256`, `artifact_sha256`, `qualification`. A wheel install can have null VCS/artifact fields in this API: record actual external artifact SHA-256, do not manufacture a VCS commit or qualification. Version equality with dev's old pin is not source equality. |
| Isolation | Separate disposable source/build, venv and actual-current populated clone; installed executable/import from that venv, outside source checkout. Clear PYTHONPATH/PYTHONHOME and pip target/prefix/root/user overrides. Do not use Astrid or a stale generated tree as a source of inherited policy. If required build dependencies or tag verification are unavailable, record the exact blocker instead of bypassing them. |
| Native preview and preservation | Exact full preview ID and receipt (including all effects, refusals, preserved SHA-256/mode observations, protected paths and source/index identity); no-mutation before/after comparison. Scope the independent manifest to the scratch clone's safe tracked paths; no opening excluded/protected or unrelated sensitive content. Match source Git manifest, record actual changes, preserve all safe paths, and identify unobserved inputs explicitly. Git status/diff equality alone does not establish protected-path or local custody. |
| Apply/repeat | For the predicted empty preview, require actual `status=no-op`, empty completed/failed/uncertain/unattempted, no `preservation_changes`, no observed new directories or unexpected actual effects, unchanged source/index and safe bytes, same canonical paths, then a fresh preview and repeat with the same guarantees. Inspect `result["preview"]`, not only the status; log actual values. If effects are nonempty or refused, stop and retain the evidence; do not make a revised proposal or force an apply under this scope. |
| Refusal and recovery | Record exact missing record, foreign/different repository or pipeline, stale preview and conflicting destination controls; preserve pre-refusal bytes. Existing partial-effect recovery fixture checks completed/failed/uncertain, fresh preview, later foreign edit refusal and repeat. Distinguish recovery from rollback: if the observed real-snapshot rehearsal had zero effects, no rollback of it is required; the fixture still witnesses safe failure behavior when actually run. Never infer atomic rollback or external board reversals. |
| Changed common guidance | Existing `test_starter_upgrade.py::StarterUpgradeTests.test_existing_workspace_changes_only_installed_pin` constructs a synthetic old package, compares wheel and source hashes and imported resource origins, and isolates generation/validation using an empty-package fixture. It is not a historical old-release comparison or full inherited publication. Pair it with `tests/skills/test_inherited_guidance.py` clean-wheel reader and the installed full-document list/show plus digest and generated provenance at the actual candidate. Record exactly what changed and which authored bytes remained unchanged; if a real old-vs-new installed provenance comparison cannot run, retain that claim. |
| Replacement and proof owner | The current replacement has an addressed GO/STATUS and exact custody reconciliation on #61, but used the bootstrap/connector route. It does not prove an installed, inherited-only journey. The deterministic setup reader replacement control does not execute a real host or prove wake. Keep the supported manual route and identify the remaining cold-read/host/proof owner claim; no model/actor/judge run. |

After manager receipts, recapture current main, actual custody, accepted foundation/contribution/validation heads and merge identity. Build a fresh joined artifact and refresh affected installed proof, source map, preview and preservation results; compare new inputs against the earlier exact receipts, preserving any failures and scope dispositions. R reviews that refreshed candidate and the proposed delta. No real migration, publication, actor/judge or Gate C change is authorized by this continuation.

## Manager-venue native installed and scratch receipts (2026-12-04)

These later observations supersede the earlier “NOT RUN” statements above only for the specific installed-reader, focused-suite, and disposable-clone controls listed here. This is manager-executed proof, not an author claim, project join, Gate A/B closure, real transfer, or release qualification. No checklist gate was ticked.

### Exact candidate and installed package

- Rechecked live refs before this run: task branch `task/release-lane-delivery/RD-6` at `48f16ade9bb17e5d0428964101570274888bf906`; Otto `main` at `7624c04e367fdbc53da4b706601a7c7895ec4b8c`. Candidate tree is `3349c291369519bd83c1aa131a4d78be393bd704`. The task candidate is two commits ahead of GO base `b9ca15f77e54d6d8d359c6dc0cc0e88022dacfb3`; both candidate commits change only the reserved rehearsal evidence and transfer checklist. No implementation/package source changed from the adopted source candidate.
- Built and installed `banodoco-otto 0.3.0` from the exact candidate into a fresh Python 3.14.3 venv. Wheel: `banodoco_otto-0.3.0-py3-none-any.whl`, SHA-256 `74e11da9d0e6b8f7b4b7b6e9e24a09bfcf1f592ad95a1b4fc04ccd522775f1d0`. Installed `otto` import: `/private/tmp/rd6-installed-proof.YVfBWt/final/venv/lib/python3.14/site-packages/otto/__init__.py`; installed `RECORD` SHA-256 `b031f0fa5686298b028e7ce11ae5d3188f4d32a8ec82933293610a27db5c9e28`. `direct_url.json` binds the local wheel and the same archive digest. The package reports version `0.3.0`; its declared `v0.3.0` pin and independently observed tag commit are `2c444949cf8a691431345c2199ca7df08ca8b65c`. The installed distribution has no VCS commit metadata; the API provenance fields `source_checkout`, `installed_vcs_commit`, and `artifact_sha256` are null. The wheel digest above is the manager's build receipt, not a claim that the declared tag was installed. API qualification remains `candidate`.
- Installed `guidance list --json` returned 33 entries (30 packaged and 3 local). Full installed `guidance show --json` succeeded for the 15 saved resources: operating-contract; settings; roles/leader, manager, orchestrator, worker; and workstreams/boards, coordination, green, hand-over, release-lane-delivery, release-qualification, review, start-session, workspace-setup. Installed workstreams search and output were also captured. Installed `pipeline show delivery` returned the five canonical projects: complete-workspace-foundation, release-lane-delivery, contribution-automation, change-aware-validation, astrid-dev-adoption. These are installed reader observations from the candidate venv, not claims about another host's setup.

### Populated-current-main dry rehearsal

- Created a clean scratch clone at current main `7624c04e367fdbc53da4b706601a7c7895ec4b8c`, tree `02596d29b81f1ec0645c54fa505a0ccb5ee2088d`, `dev` subtree `0814e7c6974361f0df750422851c80546e310111`. The `dev/otto.toml` blob is `3e9b860387b9feffdba9e2c5bcd2a454bd7d8adb`; the clone started with clean status. The installed API `otto.delivery.delivery_setup` was run with release/lane `workspace-delivery`, the five canonical projects above, owner `README.md#owner-and-authority`, intake `agent/triage.md`, `candidate=True`, `create_records=False`, and explicit scratch-only/no-real-transfer context. Installed pipeline selection and API preflight agreed on all five projects.
- Preview `274655970511d0c1f521259f2d8c32ed96e948918f7e063767674307f320d292` reported zero effects, zero refusals, zero planned directories, 210 preserved path entries, and no unobserved protected paths in this fixture. It retained claims that owner GO/custody need their governing decision, no live installation/publication/enrollment/external setting was effected, release qualification/full artifact digest are unestablished, and protected-path bytes/remote custody are not verified. Zero composer effects are not a cutover or retirement receipt.
- Apply returned `no-op`, with completed/failed/uncertain/unattempted all empty. Fresh repeat preview returned the same preview ID and zero effects/refusals; repeat apply also returned `no-op`. The four scratch snapshots (before, after preview, after apply, after repeat) were byte-identical JSON (SHA-256 `b96a393b215a96951ab3fdc940f2beb4c9030390f690868750a7b5b2ef4668ba`): same head/tree, clean status, empty index/worktree diffs. The scratch clone remained unchanged.
- In a separate disposable clone, changed a test-only delivery input after preview, then submitted the stale preview to the installed API. It returned `refused`, reason `stale or refused preview; inspect and preview again`, with no completed, failed, uncertain, or unattempted effects. Restored the test marker; that clone's Git status was clean. This proves this stale-preview refusal control only, not rollback or external side-effect recovery.

### Focused candidate suites

All commands ran against the exact `48f16ade9bb17e5d0428964101570274888bf906` checkout and exited 0:

| Suite | Result |
| --- | ---: |
| `test_delivery_setup.py` | 4/4 |
| `test_foundation_acceptance.py` | 1/1 |
| `test_starter_upgrade.py` | 2/2 |
| `skills.test_inherited_guidance` | 10/10 |
| `test_setup.py` | 11/11 |
| `test_delivery_guards.py` | 10/10 |
| `test_delivery_qualification.py` | 8/8 |
| `test_release_version.py` | 3/3 |
| `test_builtin_templates.py` | 9/9 |
| `test_starter_wheel.py` | 1/1 |
| `test_packaging.py` | 2/2 |
| **Total** | **61/61** |

The starter upgrade checks use a synthetic populated fixture: its authored bytes stayed identical while installed guidance/role behavior changed, and the fixture's reviewed setup converged. The populated-current-main rehearsal above had zero structural effects because the canonical relationships and packaged/local pipeline were already present. Neither result is an actual workspace transfer, real actor/judge run, changed-common-source migration, protected-path byte verification, board custody proof, or RD-7 adoption. Foundation, contribution, validation, and adoption joins remain owned by their managers. Per the release evidence contract, refresh the installed hierarchy, qualification, rehearsal, preservation, and check census on the exact integrated candidate after all three project joins; keep Gate A/B and final completion open until then.
