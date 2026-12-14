# DS-7 evidence

## Exact identities

- Original task base: `94e6bd2b2780baf7c6890053647cafa85f250d44`.
- Reviewed task head: `915dca82bdf81a0052b41306146b2d40be0d9999` (`task/declared-workspace-shapes/DS-7`).
- Merged project head: `a6cd49048856c8fd5917913dd28f86cfe9c649a5` (`project/declared-workspace-shapes`), with parents `a4f68c26b7752e2bf370bde3b8d4072d8545ecbd` and `915dca82bdf81a0052b41306146b2d40be0d9999`.
- Changed product/test scope: `otto/milestones.py`, `tests/test_milestones.py`, `tests/skills/test_inherited_guidance.py`, `docs/contract.md`, `guidance/workstreams/milestones.md`, and `templates/project/milestones.md`.
- Fresh cumulative-review approval and task qualification: https://github.com/banodoco/otto/issues/130#issuecomment-7597888053.
- Merged proof record: https://github.com/banodoco/otto/issues/130#issuecomment-7598165009.

## Task-head proof

At `915dca82bdf81a0052b41306146b2d40be0d9999`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1086 tests, OK (skipped=1), 882.869 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, no failures, errors or skips, 85.428 seconds.
- `git diff --check 94e6bd2b2780baf7c6890053647cafa85f250d44...915dca82bdf81a0052b41306146b2d40be0d9999`: clean.

## Merged-head proof

At `a6cd49048856c8fd5917913dd28f86cfe9c649a5`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest tests.test_milestones tests.skills.test_inherited_guidance`: 41 tests, OK, 10.576 seconds.
- Generated skills build and `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m otto.cli --root dev check`: exit 0.
- `git diff --check a4f68c26b7752e2bf370bde3b8d4072d8545ecbd...a6cd49048856c8fd5917913dd28f86cfe9c649a5`: clean.
- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1107 tests, OK (skipped=1), 594.434 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, no failures, errors or skips, 97.905 seconds.

## Qualification boundary

This proves the exact task and project-merge source heads and their installed nested guards. It does not claim DS-8 clean-wheel/populated-upgrade qualification or production deployment.
