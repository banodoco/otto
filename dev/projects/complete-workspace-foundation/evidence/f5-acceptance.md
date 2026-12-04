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

Executed by the manager in a clean detached checkout from the remote task head. Exact checkout `b2e3e9c972162e219c9b8fad1aa2bf1725915722`, tree `71694f44a0f0b11281c8afc8b9852c3a9c2941b5`; Python 3.14.3.

The focused candidate-wheel test printed these source-input and artifact identities while building from tracked HEAD and using scratch fixtures only:

| Artifact | Source-input SHA-256 | Wheel SHA-256 |
| --- | --- | --- |
| Candidate `0.3.0` | `9016ad15ec9c675e08633df774e14fa48d88798fae8188754e4e1856c0737605` | `df31f34b5ae892c1f0fe5e550cc60991b2cfefdf69ceada2f57ea4038c560881` |
| Synthetic older control `0.0.0.dev5` | `16ec81471baa87c66d11fbb642d84effd44b1a710f00a22e2a02476a36107b9f` | `39f43adc6111fd736284310a0a379ffbde13f4bfa5cf1a0276f3146ab444b4f` |

Exact-head results:

| Command | Result |
| --- | --- |
| `python3 -m unittest discover -s tests -p test_foundation_acceptance.py -v` | exit 0; 1 test passed in 37.343 seconds |
| `python3 -m unittest discover -s tests -p test_agent_tests.py -v` | exit 0; 60 tests passed in 8.071 seconds |
| `python3 -m unittest discover -s tests` | exit 0; 665 tests passed in 111.549 seconds |
| `python3 -m otto.cli --root dev skills build` | exit 0 |
| `python3 -m otto.cli --root dev views generate` | exit 0 |
| `python3 -m otto.cli --root dev check` | exit 0 |
| `python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery` | exit 0; all five project identities resolved through the lane |
| `git diff --check` and `git diff --check ae89f1c6344a4b690b576185c466bfc6dc5bd05f..HEAD` | both exit 0 |

The test reported source/wheel inventory parity: 31 rows in Dev-shaped engineering, 33 in the synthetic Engineering contrast, 31 in notes, and 30 in Marketing-shaped fixtures. It verified clean hash-pinned scratch installation, nested Otto dev, different shapes, negative cases, and a populated same-venv upgrade with authored bytes preserved, owned skill links intact and generation converged. The synthetic earlier wheel is not a historical-release compatibility claim. No actor/judge or real handoff was run. The complete raw stdout was not separately archived; the exact digests, environment, command counts and relevant outcomes are retained here and in the board receipt. No task-push CI run exists; the existing source workflow discovers the new test through full unittest discovery, but no candidate CI run ID is claimed.

## Remaining claims and boundaries

The exact-head deterministic and scratch wheel/upgrade proofs passed as recorded above. Actual actor/judge records for the four cases, artifact-bound verdict freshness, real worker handoff, and owner review remain. No live/user workspace installation, publication or consumer pin change was run. This does not close RD-7 delivery workflow re-import/bootstrap retirement or qualify Astrid-dev/Marketing adoption.
