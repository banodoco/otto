# F-5 — integrated workspace acceptance

**Disposition: candidate prepared, native acceptance outstanding.** This is an author handoff, not a release or a passing test report. The authoritative candidate is the remote task branch `task/complete-workspace-foundation/F-5`, based on `ae89f1c6344a4b690b576185c466bfc6dc5bd05f`. The manager binds the final evidence to the exact remote head and tree in the board receipt.

## Scope and implementation

- `9d5d20432c716c983939542da44c5cc14af06daa`: use the existing guidance reader to validate inherited case identities and anchors; report inherited coverage by canonical identity. A workspace Git commit alone cannot establish that the same external wheel was used for a recorded case, so such verdicts remain stale rather than falsely current. No additional runner or receipt format.
- `3dd30ef551e3ba074a5c2a9acc24c90c8d5fdf91`: joined scratch proof in `tests/test_foundation_acceptance.py`, using the existing unittest runner and existing fixture and snapshot helpers.
- `3a3734b93ced93dd2ea9dbf2bbf18c612d2510f3`: regression for fail-closed inherited verdict freshness in the existing agent-test suite. Original assertions and fixture setup unchanged; no F-2 fixture exception used.

## Acceptance matrix

All controls below are executable assertions or case inputs, **not observed passing results**.

| Contract | Deterministic control |
| --- | --- |
| Exact candidate | Git archive of checked-out HEAD; record HEAD/tree, source input digest and wheel SHA-256; verify packaged guidance/template bytes, install with a hash requirement into a temporary venv, check module and asset origins. |
| Clean and nested workspace | New engineering workspace with standard and loop projects and an unfamiliar local role; nested vision-disabled studio with root intake and preserved caller-owned file; archived real nested Otto dev; committed synthetic Marketing fixture. The engineering workspace is a synthetic contrast, not an actual Astrid-dev consumer migration. |
| Inherited guidance | Source/wheel inventory, hashes, role bodies and role-filtered workstream selection compared; installed skill links resolve to packaged assets; local discovery must not rewrite authored files; dev pin untouched; dev delivery pipeline query. |
| Negative cases | Missing/ambiguous identity, unknown role, unknown template, missing required document, existing workspace refusal, missing inherited case source/anchor, dry-run and real foreign skill-link refusal. |
| Populated upgrade | A deliberately synthetic older wheel changes only version, shared stand-up text and common plan template. Upgrade to the exact candidate in the same scratch venv; compare full workspace snapshot immediately after installation and authored bytes after regeneration; detect stale skills, converge on repeat, preserve owned links and historical project bytes, create a new project from the updated template. This is not a historical released-wheel compatibility claim. |
| First handoff | Cold-read the installed role and linked workstream for lead check-in, worker handoff, owner-GO refusal and review-stop selection; deterministic board message round trip and existing runner list/status/coverage parity. No actor, judge or real handoff execution. |

Four case definitions live under `tests/fixtures/foundation/agent-tests/cases`, copied into the isolated candidate workspace rather than registered in the still-pinned live dev consumer. Their behavior and actual artifact-bound verdict records remain for owner authorization/review.

## Proof venue and actual author observations

GitHub connector read/write access to Otto and read access to pinned Astrid-dev procedure verified. Branch creation at the GO base and additive commits read back; the implementation comparison before this evidence commit was three ahead and zero behind the base. Removing the newly added regression method from the changed existing test file reproduced the original file exactly. No existing test oracle or fixture was changed.

Native checkout attempt:
`git ls-remote https://github.com/banodoco/otto.git refs/heads/project/complete-workspace-foundation` — exit 128, DNS failure (Could not resolve host: github.com). Consequently no native test, wheel hash, command exit, count or CI success is asserted here. The manager's earlier 663-pass baseline applies only to the GO base, not this candidate.

Existing source CI runs full unittest discovery for PR/main on Python 3.11 and 3.13, automatically including the added test. Existing dev-workspace source/pinned checks are unchanged. The lane ChatGPT option specifies no task-push CI and no author PR; no workflow change or dispatch is necessary to discover these tests.

## Exact-head proof for manager

Fetch and check out the remote task head in the authorized isolated native venue; record HEAD, tree, commands, exits, test counts, wheel input/artifact digests and any failures. The acceptance test must build from that clean tracked head, not an edited worktree.

```sh
git rev-parse HEAD HEAD^{tree}
python3 -m unittest discover -s tests -p test_foundation_acceptance.py -v
python3 -m unittest discover -s tests -p test_agent_tests.py -v
python3 -m unittest discover -s tests
python3 -m otto.cli --root dev skills build
python3 -m otto.cli --root dev views generate
python3 -m otto.cli --root dev check
python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery
git diff --check
git diff --check ae89f1c6344a4b690b576185c466bfc6dc5bd05f..HEAD
```

All commands above are pending native execution at the F-5 head. If an existing test fails, preserve its assertion bytes; only the authorized F-2 setup-only fixture class may be repaired and explicitly enumerated. Anything else needs a blocker report rather than a silent weakening. Source CI run ID is unavailable for a task branch without a triggered run; record a real run ID if one exists at subsequent authorized integration.

## Remaining claims and boundaries

Full deterministic suite and candidate-wheel controls are unverified until the manager's exact-head results. Actual actor/judge records for the four cases, artifact-bound verdict freshness, real worker handoff, and owner review remain. No live/user workspace installation, publication, consumer pin change, project task-record update, merge or PR. This does not close RD-7 delivery workflow re-import/bootstrap retirement or qualify Astrid-dev/Marketing adoption.
