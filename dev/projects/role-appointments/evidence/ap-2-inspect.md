# AP-2 · Inspect without writing — the read-only appointment projection

Card `AP-2`, project [role-appointments](../tasks.md), holder `ap2-inspect-worker`. Base
`origin/main` = `535db43b251193147761d8377f376da4a8bb864b`. Two commits on
`task/role-appointments/AP-2` — the projection, then the cleared CLI wiring; its SHA is carried by the task-event receipt
(`otto task-events emit --plan role-appointments --task AP-2 --kind evidence --commit <sha>`) and is
`git rev-parse task/role-appointments/AP-2` in the worktree `/home/ec2-user/wt/ap-2`. Nothing was
pushed — the orchestrator pushes.

## What landed

| File | Lines | What it is |
| --- | --- | --- |
| `otto/runtime/appointments.py` | 1221 | The one read-only projection: the join, the opaque-reference and redaction pass, the typed refusal, and the injected host-observation seam (offline default + RT-2's paginated adapter). |
| `otto/cli/appointments.py` | 77 | The thin door: `run(args, *, out=print, projection)` in the `otto/cli/schedule.py` mould. Imports nothing from `otto`; the projection arrives as an injected port. |
| `tests/test_role_appointments_inspect.py` | 760 | The focused proof: 45 tests (shapes, null appointment, redaction, typed refusal, zero writes, zero provider calls, incomplete page → `unknown`, the CLI surface). |
| `dev/projects/role-appointments/evidence/ap-2-inspect.md` | this file | Evidence, commands, the wiring patch and the reservation note. |

### The projection's contract

```python
list_appointments(*, state_dir=None, workspace=None, workspace_name=None, declared=(),
                  observations=None, records=None, transport=None, live=False, now=None) -> dict
inspect_appointment(reference, *, …same…, ) -> dict
render_list(payload) -> str ; render_inspect(payload) -> str ; appointments_json(payload) -> str
AppointmentsRefused(ValueError)            # malformed state, and a reference naming nothing
HostObservations / NoObservations          # the injected seam; the offline default
ProviderInventory(transport, page_limit)   # this revision's injected live seam — NOT yet RT-2's contract (see RS1.4)
opaque_reference(prefix, value)            # a digest, never the identity
```

One row keeps five identities apart, as the card requires: `assignment` (workspace, canonical role,
scope, revision, binding), `custody` (the monotonic **generation**, holder, receipt), `session`,
`host`, `attempt` — beside `appointment`/`appointment_id`/`operation_id`, `permission`, `first_status`,
`board`, `lease`, `next_wake`, `cleanup`, `project`, `state`, `reason`, `blocker` and `next_action`.
Every timestamp is `YYYY-MM-DDTHH:MM:SSZ`. A machine is named `host-<sha256[:12]>`; the frozen
allocation decision is carried as `alloc-<sha256[:12]>`, never as its payload; only allow-listed
fields are ever published, so an extra key in the state cannot leak a prompt, transcript or binding.

* **Before a role exists** — `declared=["manager@project:demo-role"]` renders the project **owner**,
  the **pending PR**, the **run state** and `appointment: null`, with `reason: declared-unbound` and
  the blocker ("no binding holds it") instead of an empty holder.
* **Once it exists** — a pending appointment is `unredeemed` (its next action is the exact
  `otto claim --appointment <id>`), a redeemed one is `ok` only while custody still names its
  appointment and receipt at `expected_epoch + 1`, and a successor makes the predecessor
  `superseded`. Reasons reuse the launcher's own vocabulary (`expired`, `stale_epoch`,
  `receipt_mismatch`, `superseded`).
* **Live seam** — `live=True` plus an injected transport is the *only* path that reaches a provider,
  and it is not exercised offline. The walk below is this revision's own injected `fetch_page` seam,
  not yet RT-2's contract — RS1.4 replaces it through the agreed port. A complete walk reconciles both
  ways (forward over the pages, back over the boundary page); an incomplete page, a repeated cursor, a
  walk past the page limit or a listing that moved render `unknown` with the reason, and no retry
  leaves the process. Provider-only
  machines are shown only from a *complete* listing; a completed job on a still-running host is
  `cleanup: pending`; a record that declares no wake is `next_wake: absent` with its reason — never
  confused with `unknown` (a source that could not be read).

## Commands, and what they printed

```
$ cd /home/ec2-user/wt/ap-2
$ python3 -m unittest tests.test_role_appointments_inspect -q
Ran 45 tests in 0.756s

OK

$ PYTHONPATH=. uvx pytest tests/test_role_appointments_inspect.py -q
45 passed in 1.13s

$ python3 tests/test_strata_dag.py            # my two new modules must classify and add no edge
Ran 24 tests in 7.952s

OK

$ python3 -m unittest tests.test_launch_and_claim
Ran 75 tests in 2.329s

OK

$ uvx ruff check --select F otto/runtime/appointments.py otto/cli/appointments.py \
      tests/test_role_appointments_inspect.py
All checks passed!

$ uvx ruff check otto/runtime/appointments.py otto/cli/appointments.py tests/test_role_appointments_inspect.py
Found 8 errors.   # UP017/UP035/C408 only: the same style rules otto/runtime/launch.py and the
                 # other baseline modules already carry (28 findings across those three files).
                 # Nothing in .github/workflows runs ruff; pyproject.toml configures it only.
```

`pytest` is **not installed on this host** (`python3 -m pytest --version` → `No module named pytest`);
the acceptance command was run through `uvx pytest` with `PYTHONPATH=.`, and the same 45 tests pass
under `python3 -m unittest`. `python3 -m unittest tests.test_cli` fails at import in this environment
(`ModuleNotFoundError: No module named 'skills.empty_package'`, a pre-existing path assumption in
`tests/test_cli.py:11`); the import failure is unrelated to this change, whose own parser entry and
dispatch line are the cleared `otto/cli/__init__.py` exception described under **The CLI wiring**
below. `tests/test_cli.py` never reaches them, and the focused proofs drive the handler directly
rather than through the console parser.

### The proofs inside the test file

| Test (class) | What it pins |
| --- | --- |
| `test_a_redeemed_appointment_carries_every_field_the_card_names` | every card field, the exact row/ap appointment/machine key sets, five identities separated |
| `test_before_a_role_exists_the_row_names_the_owner_and_a_null_appointment` | owner, pending PR, run state, **null** appointment, blocker, `no_appointment` |
| `test_a_pending_appointment_is_not_yet_permission_to_act` | a pending appointment grants nothing; the next action is the exact claim |
| `test_a_superseded_holder_loses_the_permission_to_act` | an old receipt alone confers no permission |
| `test_a_scheduled_wake_and_a_cleanup_pending_host_are_reported` | completed job on a running host → `cleanup: pending`; the machine identity never appears |
| `RedactionTests` (3) | a credential-shaped string in `appointments.json`, in `custody/hosts.json` and in a workspace record never reaches list/inspect/JSON/text; machines are digests |
| `RefusalTests` (12) | non-JSON, another schema, a non-object section, a missing required field, a key/id disagreement, a bad epoch, an unknown state, an unreadable authority timestamp, a non-integer custody epoch, an unknown reference: each a typed `AppointmentsRefused`; the CLI turns one into status 1 |
| `ZeroWriteTests` (3) | the state directory is mtime- and byte-identical after list + inspect + CLI; a missing state directory is not created; no file is added |
| `OfflineTests` (5) | a counting transport records **zero** calls; the CLI never constructs the adapter; a patched `socket.socket` proves no connection; the transport is reached only with `live=True`; provider-only machines appear, an incomplete listing publishes none and says why |
| `ProviderInventoryTests` (7) | both directions; incomplete page, moved listing, page limit, repeated cursor → `unknown`; a non-object page → typed refusal; the adapter satisfies the seam |
| `CliTests` (6) | text and `--json` for list and inspect, refusals (parseable JSON, status 1), the declared-project rendering, and that the handler imports nothing from `otto` |

## The CLI wiring — cleared by the Lead and landed

`otto/cli/__init__.py` is held by `#1222`. The Lead cleared the two disjoint lines on `#175`
(`AP-2`'s import and dispatch sites are separate from `#1222`'s `with_board_receipts` import and
`_schedule_command`), so `otto appointments` **is** reachable from the console script. Three pieces
of plumbing, nothing else touched:

**(1) `otto/bootstrap/ports.py`** — the port the `cli` stratum may reach a pack through (beside
`hosts_linux_scheduler()`, `adherence()`, …):

```python
def runtime_appointments():
    """AP-2: the runtime pack's read-only appointment projection."""
    from ..runtime import appointments as module
    return module
```

**(2) `otto/bootstrap/command_tree.py`** — the parser entry, beside the `launch`/`claim` blocks
(~line 1000):

```python
    appointments = commands.add_parser(
        "appointments",
        help="inspect role appointments: holder, custody, host and the next safe action",
        epilog=("Read-only. Joins the appointment records, the custody generation and independent "
                "host observations into one projection. Writes nothing, and makes no provider call "
                "unless --live is passed with an injected transport."))
    appointments_commands = appointments.add_subparsers(dest="appointments_command", required=True)

    def _appointments_args(parser):
        parser.add_argument("--state-dir", type=Path,
                            help="appointments and custody (default: ~/.otto/launch)")
        parser.add_argument("--workspace", type=Path,
                            help="workspace root holding the project records")
        parser.add_argument("--workspace-name",
                            help="the workspace name a launch would record (default: the directory name)")
        parser.add_argument("--project", action="append", default=[], metavar="ROLE@KIND:NAME",
                            help="repeatable: a declared role to show even with no appointment")
        parser.add_argument("--live", action="store_true",
                            help="read the provider inventory (default: offline, zero calls)")
        parser.add_argument("--json", action="store_true")
        return parser

    _appointments_args(appointments_commands.add_parser(
        "list", help="every appointment, plus any declared role"))
    _appointments_args(appointments_commands.add_parser(
        "inspect", help="one appointment, slot or declared role")).add_argument(
        "appointment", help="an appointment id, a slot (workspace::role::scope) or role@kind:name")
```

**(3) `otto/cli/__init__.py`** — the two lines the Lead cleared (`#1222` custody):

```python
from . import appointments as appointments_handler          # beside `from . import schedule as ...`
...
        if args.command == "appointments":
            return appointments_handler.run(args, out=emitter.out,
                                            projection=ports.runtime_appointments())
```

Exit status is `0` read, `1` refused, matching `otto schedule`'s literal-status convention (the handler
carries no `otto` import, so it cannot import `otto.exits` — the §2 `cli` stratum may import
`application` and `bootstrap` only, and every sibling handler in `otto/cli/` obeys the same rule).

## Path reservations — what this branch did not touch

`otto/runtime/quick_chat.py`, `otto/wake.py` and `tests/test_unified_thread_contract.py` (`#1222`)
stay untouched; `otto/cli/__init__.py` is the one explicitly cleared, limited exception — the Lead
cleared AP-2's two disjoint lines on `#175` (the handler import and the `appointments` dispatch
branch, separate from `#1222`'s `with_board_receipts` import and `_schedule_command`), so this
revision does land the top-level `otto appointments` parser entry and dispatch line described under
**The CLI wiring** above. RS1 Finding 8 (`RS1.8`) subsequently rules that this family migrates under
`otto role list` / `otto role inspect` in the serialized `AP-3a` change; this record keeps the
historical merged `appointments` wiring and does not claim an `otto role` surface already exists. The
other reservations stay genuinely untouched: `otto/config.py`, `otto/checks.py`, `otto/__init__.py`
and `tests/test_strata_dag.py` (`P3-F1o`); everything under `deploy/aws/**` (`#422`);
`otto/runtime/schedules.py` and `otto/wake.py` (`#590` / `HC-4b.5`). This branch adds no second
declaration, schedule, board or appointment store: it reads `appointments.json`, `custody/hosts.json`
and the workspace records, and writes nothing at all.

## Gaps and limits

* **`otto appointments` is reachable** — the cleared wiring above is on this branch; `list` and
  `inspect` answer from the console script with exit `0` read / `1` refused.
* **The live half is proved only against a fake transport.** No provider was called from this host:
  `ProviderInventory` and its `fetch_page` walk are this revision's **own injected seam**, not yet
  RT-2's approved read-only inventory/readback contract — RS1 Finding 4 (`RS1.4`) replaces them
  through the agreed port. The counting transport proves only the seam's own behaviour, and no AWS
  qualification is implied. The `t3.medium` AP-D1 host and every paid gate stay where the project
  put them.
* **Next wake, session, attempt, first STATUS, board delivery, lease and cleanup** are read from the
  workspace record's own `**Field:**` lines (or an injected `records` mapping). The schedule
  (`refs/otto/coordination/schedules`), wake-lease and Fleet allocation authorities are joined by
  reference later — AP-7 owns that join — so a missing record renders `unknown`/`absent`, never a
  guess.
* **`pytest` is absent on the host**, so the acceptance command ran through `uvx pytest` (45 passed)
  and `python3 -m unittest` (45 tests, OK).
