# OC-3 · Show outstanding mail for an assignment

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Source comparison](coverage.md) · [First turn](../first-turn.md)

**20 December 2026.** Implements the read-only reader of [OC-3](../tasks.md): one
assignment-scoped list of outstanding correspondence, composed from the existing
board and health readers and an optional dispatch snapshot, at the board command
boundary. No effects.

## What landed

- `otto/correspondence.py` — `outstanding(observations, settings, *, role,
  session, run, board, now, snapshot, sources, missing_sources)` returns one
  grouped, deduplicated report; `render_outstanding` and `run_outstanding_command`
  render it. Nothing is posted.
- `otto/health.py` — `ask_threads` (with `AskThread`) joins every declared ask to
  its declared answer and supersession using the existing `_answered_by` /
  `_superseded_by` predicates, so ordinary answer matching stays in one place.
- `otto/cli.py` — the `board outstanding` subcommand of the existing board
  command family, offline (`--fixture`) or live (`--repo/--issue/--run`).

Groups follow the contract: **needs-reply** (asks addressed to the role),
**waiting** (the role's own unanswered outgoing requests), then **reports**
(subscribed non-ask messages). Rows are ordered exceptions first, then oldest
open, then stable identity, and carry the original native link (`root_ref`).

## Focused proof (from [tasks.md](../tasks.md#when-to-stop))

| Case | Result |
| --- | --- |
| Same root seen from two subscriptions counts once | Dedup by `(run, message_id)` before grouping |
| An old open question survives rollover | An ask on segment 90 is reported though later segments exist |
| Missing page prevents a false all-clear | `missing_sources` ⇒ coverage `partial`, `all_clear` false |
| Wrong run prevents a false all-clear | No observation for the assignment run ⇒ `partial` |
| Changed author evidence prevents a false all-clear | An unverifiable author ⇒ row `verified: false`, `partial` |
| Rejected guarded reply prevents a false all-clear | Health reads an answer but dispatch leaves the thread open ⇒ discrepancy recorded and the ask stays open |

Guarded threads keep the dispatch result authoritative: a supplied snapshot
(`DispatchSnapshot` object or its JSON projection) resolves an ask that health
still reads as open, and a health answer on an unresolved guarded thread is
surfaced as a discrepancy rather than cleared. `correspondence.py` imports no
dispatcher and makes no network read.

## Reproduce

~~~sh
python3 -m otto.cli --root dev board outstanding \
  --fixture dev/projects/organisational-communication/evidence/delivery.json \
  --run delivery --to lead --now 2026-12-19T12:00:00Z
python3 -m otto.cli --root dev board outstanding \
  --fixture dev/projects/organisational-communication/evidence/campaign.json \
  --run campaign --to approver --now 2026-12-19T12:00:00Z
python3 -m unittest tests.test_correspondence
~~~

The delivery read exits `1` and names `delivery-1`; the campaign read exits `0`
with `all clear`. Cases live in `tests/test_correspondence.py`.

## Limits

This is a read-only pilot over one normalised observation set. It does not
authenticate a sender, fetch a missing parent itself, install a workspace
template, run the dispatcher, or grant a send. Coverage is only as complete as
the caller's supplied `sources`/`missing_sources`; the reader never infers a
clear from an unread board.
