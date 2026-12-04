# RD-6 — installed journey and existing-workspace adoption rehearsal

**BLOCKED — partial source inventory and executable handoff only.** No installed journey, replacement, adoption preview/apply, rollback, repeat, or actual transfer is claimed. Gate A/B remain unchecked.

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
