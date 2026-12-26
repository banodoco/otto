# Compare calendar milestones with dated work

Use this private check to see which selected records also have calendar milestones. A project can have a screening date on its plan and a separate draft deadline on a task. The result lists calendar observations once per owning record. It leaves tasks, decisions, dependencies, permissions and all dates unchanged.

## Try the fictional studio

Run both commands from the Otto checkout. This exercise uses a fictional Git revision for both reads. The example contains six proposed items and two records with no timed outcomes. The expected comparison lists each record once. No export file is needed.

~~~sh
revision=abababababababababababababababababababab
python3 -B -m otto.time_snapshot --root examples/dated-work --workspace studio \
  --revision "$revision" --as-of 2027-01-11 --kind project --kind document --stale-days 3 |
python3 -B -m otto.cli --root examples/dated-work work calendar - \
  --revision "$revision" --kind project --kind document --stale-days 3 \
  --at 2027-01-11T09:00:00Z --zone UTC
~~~

For an existing, trusted private feed, use `work calendar @feed.json` with the same options. Add `--json` for the structured result. Repeat `--source` to select dated-work companions. Each `--kind` describes the **calendar** reader's expected owner kinds. Include every kind the producer selected, even if it returned no rows of that kind.

## Establish a comparable read

- Verify that both reads belong to the same trusted workspace and clean source commit. Supply its full Git revision independently. The [time producer](time-snapshots.md) records the revision it receives. Neither reader authenticates Git history. A `working-tree` label or abbreviated revision cannot establish a match.
- Keep the dated-work input digest separate. It covers the selected files and can stay the same when a milestone in a different file changes. The report calls this value `input_revision` and reserves `revision` for the Git commit.
- Use the same civil day as the dated view in its display zone. A calendar observation describes a day and cannot establish when a decision happened during that day. Use the same owner kinds and progress threshold (`stale_days`) as the producer.
- Generate feeds only in trusted workspaces. The time producer can load local adapters. The comparison reads supplied data. Keep inputs and results local to their authorised audience.

## Read the result

| Coverage | Meaning |
| --- | --- |
| `matched` | At least one milestone names the exact typed record, such as `project:launch`. An undated milestone still counts. |
| `no_milestones` | The producer explicitly listed this record in `undated_records` and supplied no milestone rows for it. The project may still have tasks. |
| `unknown` | The record is missing, its kind was outside scope, or the observation is incompatible. The result is partial. Check the source before drawing conclusions. |

A record absent from both lists stays unknown. An empty array alone establishes nothing. A legacy feed without `read_parameters`, conflicting inventory, duplicate identities or a mismatched revision, workspace, day or scope cannot certify emptiness. The comparison reports only records selected by the private dated view. It never joins on a bare ID, a shared title or a date.

## Use from Python

Pass a full local [dated-work snapshot](dated-work-contract.md), the unfiltered `otto.time.v1` feed, an independently verified Git revision and the expected read parameters.

~~~python
from otto.dated_calendar import compare_calendar, render_calendar

report = compare_calendar(
    view, feed, revision=verified_commit,
    scope={"kinds": ["project", "document"], "stale_days": 3},
)
print(render_calendar(report))
~~~

The private `otto.dated-calendar.v1` report groups `matches` by record and gives a reason for each `unmatched` record. Its milestone rows include the calendar ID, type, location and timing fields. They carry no evidence, assignments or task eligibility. Use `python3 -B -m unittest discover -s tests -p test_dated_calendar.py` to rehearse a source change, a same-key collision across kinds, a date crossing midnight and missing coverage with the real in-process producer.
