# TD-6a — known-red register evidence

Base: `efae1f2786da23286396f63dcd3f17d8654e1b8a` (branch
`task/task-dispatch-and-flow/TD-6a`). Worker
`transitions-dispatch-TD-6a-e1`, dispatched by `transitions-dispatch-manager`.
Card: [cards.md](../cards.md) TD-6a. This card records no actual waiver and
does not implement TD-3 or TD-6b.

## Delivered

- `otto/dispatch_known_red.py`: canonical entry schema (`KnownRedEntry`,
  `KnownRedBinding`, `parse_register`), exact matcher
  (`evaluate_known_red` over `KnownRedObservation`), validity findings
  (`validity_findings`) and the `known-red` decision reader
  (`known_red_decision`, DT-2 `DecisionEvidence`/`MissingDecision` shape).
  Bindings are exact `(TaskRef, gate, candidate_sha or run+attempt)`; no
  wildcards. A satisfying result returns entry IDs with `test_result` still
  `red`. Expired entries open one repair-owner finding; unowned,
  malformed-owner, unauthorized and conflicting-duplicate entries open one
  register-steward finding. Conflicting duplicate IDs fail closed; identical
  duplicates deduplicate. `authority_verified` is the trusted register
  reader's verification result, composed with an optional authorized-decider
  set by the matcher.
- `otto/dispatch_config.py`: `parse_known_red` (closed
  `source`/`record_binding`/`steward`/`matcher`, steward must be a canonical
  actor or role ref, located errors) and the manifest binding:
  `DispatchManifest.known_red` holds the declaration, and if a `known-red`
  decision kind is declared the matcher must bind its resolver.
- `docs/contract.md`: new `Known-red register` subsection under Task dispatch
  and flow.
- Tests/fixtures: `tests/test_dispatch_known_red.py` (K01–K06 plus parse,
  run-binding, conflict and reader cases),
  `tests/fixtures/task_dispatch/td-6a/known_red.json`, and known-red cases in
  `tests/test_dispatch_config.py`.

## Focused proof (K01–K06)

| Case | Result |
| --- | --- |
| K01 | 11:59 satisfies KR-1 only (`test_result` stays `red`); at exact 12:00 expiry refused, one `known-red-expired` finding owned by `role:build-owner` |
| K02 | Null repair owner never satisfies; one `known-red-unowned` finding owned by the steward actor |
| K03 | Different candidate SHA, task, gate or repository each refuse |
| K04 | `test_install_old` covered, `test_new` refused, acceptance false |
| K05 | Revoked refused; same-id different signature is one steward `known-red-conflict` and neither entry satisfies; unverified authority refused; `unknown-role` owner is unowned |
| K06 | `missing-run`, `owner-permission`, `custody`, `unknown-send` gates refused; incomplete run refused with `known-red-missing-run` |

## Commands run, with exit codes

| Command | Exit |
| --- | --- |
| `python3 -m unittest discover -s tests -p test_dispatch_known_red.py` (13 tests, OK) | 0 |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` (8 tests, OK) | 0 |
| `python3 -m unittest discover -s tests -p test_config.py` (26 tests, OK; extra seam check) | 0 |
| `python3 -m unittest discover -s tests -p test_dispatch_events.py` (9 tests, OK; extra seam check) | 0 |
| `python3 -m unittest discover -s tests -p test_dispatch_state.py` (11 tests, OK; extra seam check) | 0 |
| `python3 -m venv /tmp/td6a-venv && /tmp/td6a-venv/bin/pip install -e .` | 0 |
| `otto skills build` in `dev/` (source-built venv) | 0 |
| `otto check` in `dev/` (source-built venv, `/tmp/td6a-venv/bin/otto`) | 0 |

Pinned check, run and recorded exactly as instructed, not chased: a separate
venv installed from the pinned commit
`6587318bf07f201d215f6ca859b29c3777e3d076` (v0.4.0) fails by construction on
this base. `otto skills build` exits 1 and `otto check` in `dev/` exits 1,
both with:

```
ERROR skill-packages-current: /Users/peteromalley/ember/worktrees/otto-TD-6a-efae1f2/dev/.generated/skills/otto-find-workstream: expected canonical repo link
```

The skills were then rebuilt with the source-built Otto and the source check
above re-run green (exit 0). No pin was edited.

## Remaining claims

- TD-3 accept composition and TD-6b queue routing of these findings are not
  implemented here; they are R's join proof.
- `known_red_decision` is supplied as the register's decision reader for a
  workspace to register under its declared resolver name; no port or runner
  wiring changed in this card.
- No live register entry or waiver exists; ID, reason, owner and expiry are
  proven only on fixture entries.
