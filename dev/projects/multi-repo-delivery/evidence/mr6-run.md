# MR-6 — External non-Astrid graduation proof

**Date:** 2026-12-18 (UTC)
**Otto revision:** `b7b2c1a` (`banodoco/otto` `main`)
**Runner:** [`mr6-graduation-proof.py`](mr6-graduation-proof.py)
**Command:** `PYTHONPATH=. python3 dev/projects/multi-repo-delivery/evidence/mr6-graduation-proof.py`

## Fixture identities

Two unrelated, disposable local Git repositories created with deterministic author/committer identity (`2026-12-18T20:00:00Z`) and zero Astrid imports or checkout (`"astrid" not in sys.modules`):

| Fixture repository | Base SHA | Head SHA (coordinated change) | Drifted local SHA (test) |
| --- | --- | --- | --- |
| `lib-schema` | `cdc77a41cec341c5d4de40bb6351aef320a3b3e7` | `2f60bcc5a3a43c0f735dbf6871251c8dd9a77996` | `f7b2ef2c62915d8a3139ac610286aec254ca6d49` |
| `app-client` | `255149bcbfa8c8c2b8e3450b1f60b2b110aac08f` | `aa981f854f208c434f0e6c14a5eb022a0e9dc28a` | — |

## Verified claims

1. **MR-1 (`otto.snapshot`)**: Captured `snapshot.json` over both working copies (`clean: true`), detected drift when `lib-schema` moved to `f7b2ef2c`, reproduced the pinned heads via `checkout_plan`, and confirmed `SnapshotEnvironmentError.exit_code == 3` (`ENV_EXIT_CODE`) on a missing repository.
2. **MR-2 (`otto.release_graph`)**: Captured and resolved `train-1` against local remotes via `git ls-remote` (`resolved_ok: true`), preserved carried item `ACME-9`, and refused a locally forged `app-client` branch with `ForgedBranchError`.
3. **MR-3 (`otto.landing_scope`)**: Proved actual `git diff --name-only` paths (`lib-schema`: `schema/exports.json`; `app-client`: `client/reader.py`) in scope (`in_scope: true`), and refused an out-of-scope path (`app-client` `deploy/prod.yaml`) naming the repository and line.
4. **MR-4 (`otto.consumer_contract`)**: Proved compatible producer/consumer contract (`lib-schema` `exports.json` exporting `id, title, revision` against `app-client` reading `id, revision`), and refused publication when `revision` was dropped from exports.
5. **MR-5 (`otto.release_train` + `templates/release-train`)**: Froze canonical manifest (`167fa6585a058d7358f1e97935a87aab8705a7a90bec3d9c9d54310ad86b0800`), refused post-freeze tampering (`ManifestMutationError`), rejected a cyclic step graph (`CycleError`), refused publication without owner approval, published when all three gates (`release-graph`, `repo-scope`, `consumer-contract`) and owner approval passed, and confirmed a disposable workspace selecting `release-train` passes `pack-shape` (`otto check`) while a single-repo workspace selecting nothing remains unchanged without `manifest.md`.
6. **Focused suite**: `python3 -m unittest tests.test_snapshot tests.test_release_graph tests.test_landing_scope tests.test_consumer_contract tests.test_release_train` — `Ran 116 tests in 4.128s`, `OK`.

## Defect exposed during graduation

Calling `otto.release_train.publish(manifest_text, graph_text=graph_text, approval=approval, done=...)` **without** explicit `gates={...}` overrides currently refuses publication with:

- `repo-scope: gate 'repo-scope' is declared by the manifest but no implementation is installed`
- `consumer-contract: gate 'consumer-contract' is declared by the manifest but no implementation is installed`

Cause: `otto/release_train.py` resolves `PROVIDER_ATTRIBUTE = "release_train_gate"` on `otto.landing_scope` and `otto.consumer_contract`, neither of which exports `release_train_gate` yet (MR-5 merged before MR-4, and `tests/test_release_train.py` passed explicit lambdas). Graduation passed by supplying real unmocked gate callables wired directly to `landing_scope.prove_scope` and `consumer_contract.prove_contract`; default auto-discovery of `release_train_gate` remains an explicit follow-up defect.

## Limits

- Exercised on disposable local Git repositories, not hosted GitHub remotes or a production consumer repository; real consumer adoption remains a separate owner decision.
- Zero Astrid code or checkout was imported or consulted (`"astrid_imported": false`).
