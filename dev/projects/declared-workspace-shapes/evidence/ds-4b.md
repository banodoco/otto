# DS-4b evidence

## Exact identities

- Original task base: `9603c7bf0cac4b33e65a4e7882e960ed6b15f57f`.
- Reviewed task head: `f05b8587d444eb3197b4f6274516bc075339f724` (`task/declared-workspace-shapes/DS-4b`).
- Merged project head: `a4f68c26b7752e2bf370bde3b8d4072d8545ecbd` (`project/declared-workspace-shapes`), with parents `94e6bd2b2780baf7c6890053647cafa85f250d44` and `f05b8587d444eb3197b4f6274516bc075339f724`.
- Changed product/test scope: `otto/checks.py` and `tests/test_grandfathering.py`.
- Fresh cumulative-review approval: https://github.com/banodoco/otto/issues/130#issuecomment-7592271015.
- Merged proof record: https://github.com/banodoco/otto/issues/130#issuecomment-7592955161.

## Task-head proof

At `f05b8587d444eb3197b4f6274516bc075339f724`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1076 tests, OK (skipped=1), 1060.291 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, no failures, errors or skips, 155.356 seconds.
- `git diff --check 9603c7bf0cac4b33e65a4e7882e960ed6b15f57f...f05b8587d444eb3197b4f6274516bc075339f724`: clean.

## Merged-head proof

At `a4f68c26b7752e2bf370bde3b8d4072d8545ecbd`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest tests.test_grandfathering`: 21 tests, OK, 12.056 seconds.
- Generated skills build and `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m otto.cli --root dev check`: exit 0.
- `git diff --check 94e6bd2b2780baf7c6890053647cafa85f250d44...a4f68c26b7752e2bf370bde3b8d4072d8545ecbd`: clean.
- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1076 tests, OK (skipped=1), 894.686 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, no failures, errors or skips, 142.014 seconds.

## Qualification boundary

This proves the exact task and project-merge source heads and their installed nested guards. It does not claim DS-8 clean-wheel/populated-upgrade qualification or production deployment.
