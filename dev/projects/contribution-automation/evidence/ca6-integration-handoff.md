# CA-6 — Integrated contribution proof and adoption handoff

## Authority and identity

- Task: CA-6, integrated proof and adoption handoff; Route X, Extra High as dispatched. Actual selector UI not independently observable by this author.
- [GO](https://github.com/banodoco/otto/issues/59#issuecomment-7417051174), [condition fulfilled](https://github.com/banodoco/otto/issues/59#issuecomment-7420260053), [reservation](https://github.com/banodoco/otto/issues/59#issuecomment-7418741926), [disjoint cross-check](https://github.com/banodoco/otto/issues/59#issuecomment-7419303251), [early STATUS](https://github.com/banodoco/otto/issues/59#issuecomment-7420319939).
- Exact base `c469771a67b1206255450c147b1ded5d9959c000`, tree `a17c76aa7a5b4d6eccfc72f2c0b9f4fbc73afb65`; task branch `task/contribution-automation/CA-6`. Git commit endpoint and branch compare independently agree, zero ahead/behind before edits. Candidate commit/tree are in the signed READY-PROOF receipt on [board #59](https://github.com/banodoco/otto/issues/59); candidate identity is not a package release or publication decision.
- Only this receipt and `tests/test_contribution_integration.py` are additions. No existing files, assertions, configuration, policy, workflow, pin or progress changed.

## Evidence boundary — author venue blocked

**No native tests, build, install or adoption have run in this author chat.** Local `git ls-remote https://github.com/banodoco/otto.git HEAD` failed with `Could not resolve host: github.com`; there is no actual checkout in the author runtime. Connector tree/file reads are static evidence only; task pushes do not dispatch a hosted proof. Manager owns native exact-head and merged-head runs. In particular this receipt does not claim that a real clone, preservation comparison, wheel digest, successful test collection, second-run no-op, rollback or consumer adoption exists yet. The integration test is a runnable proof obligation, not a result.

## Test identity comparison

At the exact base the untruncated Git tree contains 50 existing test modules under tests/ and tests/skills/ matching test_*.py. All existing paths and blobs are retained. The five contribution selectors below were read by pinned connector; counts are static top-level class/method declarations, not collected or passing tests. Existing test IDs are unchanged because the files are byte-identical; exact run-time IDs must be emitted by the installed unittest runner. See [CA-1 baseline](ca1-baseline.json), [CA-1 source test map](ca1-source-test-map.md), [CA-3 map](ca3-test-map.md) and [manager's CA-3 acceptance](https://github.com/banodoco/otto/issues/59#issuecomment-7420260053). Donor assertions remain at the pinned Astrid source; no local workflow equivalence or literal assertion replacement is asserted.

| Existing module | Git blob (before = after) | Static test methods |
| --- | --- | ---: |
| test_contribution.py | b8ddb84238b03969198e911751f45ec87dbc07fe | 19 |
| test_contribution_legacy_controls.py | f18cbbf0020df0282d2bf6539dba0fe2dd792518 | 37 |
| test_contribution_intake.py | 0cfba64f6543bf131e4b5b4f9924f6e591ef3a1d | 51 |
| test_contribution_auto_merge.py | 38e7834b802b356e13785ab89d9dd4ef512f00fe | 19 |
| test_contribution_setup.py | fa893b7e38bf92b9b28dc3004e2cca30f5acc7a1 | 10 |
| Total | No old blob edits | 136 |

New IDs (no old ID removed or replaced):

- `tests/test_contribution_integration.py::InstalledContributionTests::test_installed_contribution_and_clean_upgrade`
- `tests/test_contribution_integration.py::InstalledContributionTests::test_current_dev_scratch_adoption`

The first ID runs the five existing modules with an isolated installed interpreter, prints their full collected ID list and fails on duplicates, failures or skips. It also checks two distinct scratch repository/workspace/branch shapes with separate transports, explicit scope, exact local Git base/head/tree/blob and trusted declaration/record projection, synthetic release observation and actual candidate provenance refusal, successful GET-only inventory of equal-numbered PRs, failed checks and permission drift isolated to one target, and refusal of write mode. Existing controls exercise the more detailed tree, pagination, request races, low-permission intake, legacy and workflow refusals. Otto dev and the committed marketing fixture are scratch exports for installed structural checks; the deliberately partial compact fixture exercises its two declared pipelines read-only rather than being asserted to satisfy a full project-pack check; actor/judge commands are not called. The synthetic earlier wheel changes only version and one shared guidance marker; it is not a historical release. The candidate wheel is built from exact Git archive inputs and installed by local wheel hash with network-free build dependencies already present.

## Current-dev preservation and adoption proposal

At author observation, actual upstream main was `60ba6834bf3e4ab02f94d7c8195b28170c6d766f`, tree `8c58f7667cb9e058589d357eae07a4e697564a63`, dev subtree `a110fa9d019e5b906694c4ab4c896861fc037342` (60 tracked dev blobs). This is a connector-observed source snapshot, not a clean clone receipt or a custody decision. Main may move; manager must fetch/verify actual current main and name it for the rehearsal, not substitute project base or a fabricated workspace. The known old local front-door blob is `dfd6b9f99b36a1b1ef3eb41826975e2f03ef7b86`; a drifted front door intentionally refuses the proposed edit pending fresh review. Existing dev pin `v0.3.0` / `2c444949cf8a691431345c2199ca7df08ca8b65c` is retained unchanged, not asserted as the candidate wheel identity.

The second ID requires both OTTO_CA6_ADOPTION_SOURCE (manager's local Git checkout after verifying upstream main) and OTTO_CA6_ADOPTION_HEAD (full current origin/main SHA). It creates a separate local clone without hardlinks, checks out that SHA, requires a clean working tree, emits the dev tracked-file manifest (mode/hash or link target) and compares all tracked files. In the clone only, upgrade the synthetic prior package to candidate and verify changed shared queue guidance through the installed reader while local records remain byte-identical. Use foundation's existing preview/apply for a **single proposed local front-door guidance-section update**, not the CA-4 contribution caller. Preview exact effect and no mutation; apply in scratch; verify only the reviewed path changes; second run no-op; restore only the intended bytes, compare original full manifest and clean status; run the existing agent-test list/coverage read-only. No automatic rollback of remote effects is claimed. This is an explicit bounded scratch proposal, not final delivery import or a real consumer change. If the opt-in source/head are absent, this test is skipped with a named reason: that is not adoption proof. If any real source/preview/apply defect needs an existing-file change, stop and return to manager for a revised exact reservation.

Preserve all existing release/lane/project paths and evidence; the manifest binds local authored records but does not independently establish external boards, active writers, uncommitted work, remote refs or review custody. RD-6/RD-7 own the joined current-workspace rehearsal refresh, Gate B custody and actual transfer. CA-6 must not fill or tick those records.

## Manager proof instructions (not executed by author)

Run from clean exact task head, then repeat against exact merged project head. Ensure the host already has Python 3.11+, setuptools and wheel tooling, and git; no new network/package-index access is used by this test. Refresh origin/main with manager's existing authorized read access before setting the two variables. Record exact head/tree and current main identity in the receipt. Example for the author-observed main only if it is still current:

~~~sh
git rev-parse HEAD HEAD^{tree}
git diff --check c469771a67b1206255450c147b1ded5d9959c000..HEAD
git rev-parse refs/remotes/origin/main
OTTO_CA6_ADOPTION_SOURCE="$PWD" OTTO_CA6_ADOPTION_HEAD="$(git rev-parse refs/remotes/origin/main)" python3 -m unittest discover -s tests -p test_contribution_integration.py -v
python3 -m unittest discover -s tests -v
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
python3 -m otto.cli --root dev agent-test list
python3 -m otto.cli --root dev agent-test coverage
python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery
~~~

Compare complete test-ID census at base/candidate and preserve the original source donor maps. For the dedicated integration selector, verify **two tests execute, zero skipped**, and retain printed exact wheel digests, test IDs, local-clone manifest, preview IDs/delta, applied/unchanged/rollback and guidance receipt. If the broad discovery reruns without the opt-in environment, its adoption skip is separately disclosed; do not claim a green suite alone proves adoption. The manager must inspect the authored harness and record actual commands/exits, not infer proof from the test names. No actor/judge, live credentials/settings or endpoint, actual pin/tag/publish, PR or activation is authorized.

## Proposed consumer handoff and remaining claims

- **AD-3 / Astrid-dev consumer owner:** after contribution R and an immutable released package containing the accepted work, propose separately reviewed exact released pin and repo-root caller/config delta, with repository ID, branch, workspace root, local owner/intake/review vocabulary, required checks and independent reviewer, read-only inventory first. Preserve existing local scripts/callers/test IDs and full required checks until an explicit reviewed equivalence/cutover. Keep optional self-claim and generated refresh local and deferred; no write enable/cancel, no bypass, no inherited approval. Astrid-marketing may independently propose the same read-only interface with its own record shape and scoped transport, not copy Dev policy.
- **Manager / R:** native exact-head and merged-head proof, wheel/source digest, complete old/new collection and preserved old assertions, actual current-dev clean clone rehearsal with no skip, and independent final security/simplicity review. Any implementation defect outside the reservation requires an exact revised reservation.
- **D2 / owner:** live provider/App/repository scope, actual settings/protected checks/reviews/no-bypass and live permission/race/effect evidence are not authorized. A fixture tag observation is not a verified release; candidate installation remains unqualified. RS1-F1 still disables planning writes and no currentness/atomic cancellation guarantee is inferred. Separate live intake/caller and optional claim/refresh equivalence remain unresolved.
- **Behavioral cases:** CA-5 guidance cases are only read/list/coverage controls until authorized actor/judge evidence on the current candidate. No actor/judge run is authorized.
- **Release lead / RD-6/RD-7:** joined release identity, accepted M2 publication, actual adoption, custody and bootstrap retirement remain distinct from this bounded proposal. No current consumer migrated or configured.

No task tick, merge or PR by this author.


## R-F4 — joined installed review-routing proof (additive author handoff)

- [R finding](https://github.com/banodoco/otto/issues/59#issuecomment-7424465572), [GO](https://github.com/banodoco/otto/issues/59#issuecomment-7424644667), [exact reservation](https://github.com/banodoco/otto/issues/59#issuecomment-7425953531), [early STATUS](https://github.com/banodoco/otto/issues/59#issuecomment-7426355371). Route X / Extra High as dispatched; the author cannot independently inspect the selector UI. R remains consumed 1 of 1.
- Exact base `d23c540dcaadb369f8f1ad5aa88b026858e1a5ff`, tree `40d941ef112390b7fef585c1b8e345ae7f664b8f`; branch `task/contribution-automation/R-F4`. R-F1/F2 and R-F3 are already merged at the base. Only the integration test and this additive receipt change; all existing test IDs and refusal assertions are retained.
- Existing `InstalledContributionTests.test_installed_contribution_and_clean_upgrade` now extends the installed JOINED subprocess: authoritative project fields in a committed nested workspace are resolved by the existing trusted target used for inventory; the scope, implementation and completion review routes use the actual base/project blob and an additional exact scratch Git candidate with a modified plan. The existing CA-3 transport simulates only queue label/comment effects; all synthetic read evidence is replaced by the existing exact Git-derived CA-6 responses. Assert the locally configured independent reviewer, precise candidate/base acknowledgement, healthy read-only retry, self-review refusal including an existing label, label-success/comment-failure incomplete retry, stale head/lane/reviewer acknowledgement refusal, candidate owner spoof refusal, wrong-repository event refusal before transport, and no approval or merge effect. The original documentation candidate is the stale-head alternative.
- The root workspace keeps its genuinely distinct single-file piece declaration: both missing-project-kind and non-pack piece review opt-ins must refuse; the disabled policy returns without transport. No manufactured project pack, no reuse of nested reviewer authority. Original GET-only inspection, source identity, gate/revocation isolation, provenance/activation and clean-scratch controls remain.
- **Author proof status: not executed.** Connector repository permissions/read and branch creation succeeded. Native `git ls-remote https://github.com/banodoco/otto.git refs/heads/project/contribution-automation` exited 128, `Could not resolve host: github.com`; there is no native checkout in this runtime. The focused command `python3 -m unittest discover -s tests -p test_contribution_integration.py -v` has no author exit or collected count. Task pushes do not dispatch the hosted workflow; no PR requested. The manager must run this selector at the exact clean task head and record source/tree, installed wheel digest, runtime IDs/count and JOINED receipts, including any optional current-dev adoption skip. No additional review round. A source change if required must be separately reserved.
- Remaining claims: exact-head and final merged-head installed proof, clean final-head broad proof (earlier disk-full attempt remains NO-RESULT), current-dev adoption proof remains separate, live provider/automation principal identity and atomicity, activation, real consumer caller/pin, behavior/actor-judge, package publication and release qualification are not established by this fixture.
