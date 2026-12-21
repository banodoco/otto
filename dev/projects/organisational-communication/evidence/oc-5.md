# OC-5 · Make a safe response easy

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Reader](oc-3.md) · [Resolver](oc-4.md) · [Source comparison](coverage.md)

**21 December 2026.** Links the OC-3 read view from the existing brief and the
check-in procedure and **adds no command**: the send stays the existing checked
post, whose own rule already refuses the unsafe retry. This is the OC-5 stop
condition — *"prefer a deep link and the existing form … omit a new command"*
([tasks.md](../tasks.md#when-to-stop)).

## What landed

- `otto/runtime/brief.py` — `DEFAULT_COMMANDS["outstanding"]` and one line in the
  runtime envelope ("Your outstanding mail (read-only)"). Every role's brief now
  links its own assignment-scoped read view, overridable like every other
  command spelling. No new command, no repository name baked into core.
- `dev/agent/shared/workstreams/check-in.md` — procedure step 5, linking
  `otto board outstanding` and the existing checked post's rule: one stable
  `message_id`, `--reply-to` the original, never a fresh `message_id` to retry an
  unknown outcome.
- `tests/test_correspondence.py::CheckedPostTests` — the checked post driven
  over a fake GitHub REST transport and a durable send store: this is the real
  send proof below, not a `--help` text check.
- `tests/test_correspondence.py::SafeResponseTests` — the read-view proof.

## Why no composer

Plan §Simplify: *"Add composition only when the agent cannot safely form a reply
using current tools. Never grant a send through discovery."* The reader already
returns, per row, the original's stable id and native link (`root_ref`), the
accountable `next_actor` and a custody note; the existing `otto board post` form
already requires `--reply-to`, a stable `--message-id` and `--reconcile`, and
states the unknown-outcome rule in its own `--help`. A draft composed from those
two is therefore already safe, so OC-5 ships the link and the proof, not a
command.

## Focused proof (from [tasks.md](../tasks.md#when-to-stop))

| Case | Result |
| --- | --- |
| A draft references the original | The needs-reply row carries the original `message_id`, its `root_ref` link and the accountable `next_actor`; the post form requires `--reply-to` that id |
| A draft flags stale custody | A row whose exact session no longer holds custody names the old session and "confirm handoff" instead of retargeting silently |
| A draft refuses an unknown outcome retry | `CheckedPostTests`: an unknown outcome (the provider created the comment, the reply was lost) is refused a retry under a changed payload — `operation-collision`, with no network call — and `reconcile` recovers the exact original without a second post |
| The summary is linked from the brief | The runtime envelope renders `otto board outstanding <board>`; `DEFAULT_COMMANDS["outstanding"]` names the read view |
| A repeated fault creates no second escalation | `SafeResponseTests.test_a_repeated_fault_creates_no_second_escalation`: one guarded fault — one run plus its opening message id — observed on two segments yields one row, one guard and one count, never a mirrored second escalation; a guarded thread keeps the dispatch result authoritative (OC-3) |

Cases live in `tests/test_correspondence.py`: `CheckedPostTests` drives the real
checked post over the fake transport; `SafeResponseTests` proves the read view
and the repeated fault; the reader itself is proved by the OC-3 cases in the
same file.

## Reproduce

~~~sh
python3 -m unittest tests.test_correspondence.CheckedPostTests  # the real checked post
python3 -m unittest tests.test_correspondence
python3 -m otto.cli --root dev board outstanding \
  --fixture dev/projects/organisational-communication/evidence/delivery.json \
  --run delivery --to lead --now 2026-12-19T12:00:00Z
~~~

## Limits

This adds no authentication, no transport and no send. The send proof runs
against a fake GitHub REST transport and a temporary durable send store, so it
exercises the real routing and safe-send code without a network or a live board.
It links the read view and the proof; a caller still reads relationship and
template sources and checks permission. Removing the two link lines restores the
prior brief and procedure with no other change.
