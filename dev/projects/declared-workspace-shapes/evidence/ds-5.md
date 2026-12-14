# DS-5 evidence

## Exact identities

- Project base: `9603c7bf0cac4b33e65a4e7882e960ed6b15f57f`.
- Reviewed task head: `20c6bd1700f09852a730f4021366b88d25dd59c31` (`task/declared-workspace-shapes/DS-5`).
- Merged project head: `94e6bd2b2780baf7c6890053647cafa85f250d44` (`project/declared-workspace-shapes`), with parents `9603c7bf0cac4b33e65a4e7882e960ed6b15f57f` and `20c6bd1700f09852a730f4021366b88d25dd59c31`.
- Changed product scope: `otto/views.py` and the projections/Now section of `docs/contract.md`.
- Fresh cumulative-review approval: https://github.com/banodoco/otto/issues/130#issuecomment-7590844439.

## Task-head proof

At `20c6bd1700f09852a730f4021366b88d25dd59c31`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest tests.test_views`: 24 tests, OK.
- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1055 tests, OK (skipped=1), 528.948 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, no failures, errors or skips.
- `git diff --check 9603c7bf0cac4b33e65a4e7882e960ed6b15f57f...20c6bd1700f09852a730f4021366b88d25dd59c31`: clean.

## Merged-head proof

At `94e6bd2b2780baf7c6890053647cafa85f250d44`:

- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m otto.cli --root dev check`: 24 tests, OK.
- `git diff --check 9603c7bf0cac4b33e65a4e7882e960ed6b15f57f...HEAD`: clean.
- `PYTHONPATH=.:tests /Users/peteromalley/ember/proof-venv/bin/python -m unittest discover -s tests`: 1055 tests, OK (skipped=1), 474.475 seconds.
- Nested installed `DeliveryGuardsTests`: 20/20 passed, 68.652 seconds.
- Exact full-suite terminal counts are recorded in the DS-5 MERGED record on project board #130.

## Qualification boundary

This proves the exact task and project-merge source heads and their installed nested guards. It does not claim DS-8 clean-wheel/populated-upgrade qualification or production deployment.
