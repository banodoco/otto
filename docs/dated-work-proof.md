# Dated work qualification

Run from the root of the candidate checkout. Match the Git commit and tree
to the [project board](https://github.com/banodoco/otto/issues/977).
The board records the tested range, package receipt, independent findings
and their dispositions. This page contains only synthetic data.

~~~sh
git rev-parse HEAD 'HEAD^{tree}'
python3 -B -m unittest discover -s tests -p 'test_dated*.py'
python3 -B -m unittest discover -s tests -p 'test_record_timing*.py'
python3 -B -m unittest discover -s tests -p test_strata_dag.py
python3 -B -m unittest discover -s tests -p test_cli_flag_allowlist.py
python3 -B -m unittest discover -s tests -p test_task_rows.py
python3 -B -m unittest discover -s tests -p test_time_snapshot.py
python3 -B -m otto.cli --root examples/dated-work check
python3 -B -m otto.cli --root dev skills build
python3 -B -m otto.cli --root dev check
git diff --check
~~~

## What to challenge

| Boundary | Reproducible check | Expected result |
| --- | --- | --- |
| Identity and admission | [Source cases](../tests/test_dated_source.py) and [inventory cases](../tests/test_dated_inventory_edges.py) | A project maps every row. A brief can also have timed outcomes. Broken headers, orphaned rows, remote members and cycles fail. Prose waits and rejected proof never release the next action. |
| Project timing | [Source](../tests/test_record_timing_source.py), [work](../tests/test_record_timing_work.py), [edits](../tests/test_record_timing_edit.py) and [consumers](../tests/test_record_timing_consumers.py) | A project, its task and a new block retain independent timestamps. Moving the project preserves receipts and handoffs. Parent visibility needs a separate grant. |
| Human and agent views | [CLI](../tests/test_dated_cli.py) and [presentation](../tests/test_dated_presentation_edges.py) | The same key and effective gates drive both outputs. A source day crossing a display boundary and a block start use the same instant in a day and week. |
| Input, fan-out and return | [Receipt tests](../tests/test_dated_work.py) and [reviewed patch rehearsal](../tests/test_dated_roundtrip.py) | A releases C and V together. A required print check changes both role views and the eligible set. One member releases E. Both trigger a single review D. Reopening the other member preserves E. |
| Writer and interruption | [Edit](../tests/test_dated_edit.py), [insertion](../tests/test_dated_insert.py) and [recovery](../tests/test_dated_recovery_edges.py) | A stale token or an incompatible holder fails before writing. Retrying an accepted event has one effect. An obsolete proof cannot complete a later version. A reviewed insertion changes both files together in the disposable copy. |
| Parent and time | [Portfolio](../tests/test_dated_portfolio.py) and [calendar](../tests/test_dated_calendar.py) | A revoked or changed source leaves other permitted rows intact. A hidden timestamp cannot be probed by the caller’s date. Only explicitly permitted dates contribute flags. A legacy calendar with unknown scope stays unknown. |
| Rollback and limits | [Five simulated days](../tests/test_dated_rehearsal.py) | A block moves and returns without changing its members. Only the affected chain reopens. Discarding the entire synthetic copy restores its initial snapshot. No elapsed trial, external worker or notification is implied. |

### Negative case

~~~sh
python3 -B -m otto.cli --root examples/dated-work today --source projects/launch/commitments.toml
~~~

Expect a nonzero exit naming the missing local prerequisite. Add
`--source documents/commitments.toml` to include the opening decision.
The report must show both records, all six proposed items and no dispatch.
The [command guide](dated-work.md) gives the next steps.

## Operational boundary

Use a fresh virtual environment, build a candidate wheel and run its `otto`
from outside the checkout. Compare its installed guidance and both read
formats with the archived source. Keep a working older pin for its original
checks. A successful local read cannot certify a workspace catalogue, a
published release, the provenance of a deployment or another organisation's
permission. A parent relationship alone adds no visible records.

Keep the exact selected source revisions and source-specific output in their
own private domain. Check the real producer and both consumer shapes. Reconcile
every selected key and dependency with the local source and test withdrawal
in a disposable copy. Compare source-first and agenda-first readings. For a
change in custody, refusal, stale proof or an ambiguous write, stop the
affected handoff and reconcile its recorded identity at source. Keep
independent work moving. Reverting the tool does not delete source decisions
or restore revoked grants. Recheck appointments, source protections and any
prior execution before resuming.
