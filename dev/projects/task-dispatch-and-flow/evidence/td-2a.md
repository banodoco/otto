# TD-2a evidence — holder states and cadence as configuration

Branch `task/task-dispatch-and-flow/TD-2a`, cut from
`project/task-dispatch-and-flow` at `6f3ad90be18c57196e71a981975c7d451901e681`
(HB-3 host adapter present). Worker: `transitions-dispatch-TD-2a-e1`.

## Delivered

- New `otto/dispatch_holders.py`: holder projections over the TD-7 snapshot
  (holder as custody vs `next_mover`, RS1.6 released-state split: open
  released task keeps dispatcher or explicit gate owner at charge 0, only
  terminal done has no mover), owner-only and chatless zero charges,
  possible-writer unknown charge, configured-threshold stale classification
  with recorded-repository push evidence, pool-local lane/start lookups,
  held-until route admission, served-limited streak with custody-confirmed
  compatible fallback, and the RS1.8 counters kept apart
  (`elapsed_opportunities` vs `served_slots`).
- `otto/dispatch_config.py`: new `parse_routes`, `parse_pools` and
  `parse_cadence_reference` with closed schemas, wired into
  `parse_manifest`. The RS1.5 topology validator refuses: a route in two
  pools; routes of one canonical account in different pools
  (`overlapping-capacity-pools`); a dispatchable route in no pool; a pool
  naming an undeclared route; a lane missing from either pool-local
  `lane_limits`/`new_starts_per_slot` map or aliased-duplicate lane keys; a
  shared capacity store; split `custody_lock_dir` values. The closed schema
  admits no global limit, so no limit is shared across independent pools.
- `otto/dispatch_ports.py`: `HostSchedulePort` protocol and `HB3SchedulePort`
  binding landed HB-3 `otto/hosts/schedule.py:plan_schedule` unchanged by
  reference (no second schedule, no copied minutes, nothing installed).
  Slot occurrences are enumerated from the plan's declared due minutes.
- `docs/contract.md`: new `Holder states and cadence` subsection only.
- Proof H01–H05 plus the seven TD-2a source cases (`ImportedBehaviorTests`)
  in `tests/test_dispatch_holders.py`; route/pool/cadence config cases in
  `tests/test_dispatch_config.py`; fixtures under
  `tests/fixtures/task_dispatch/td-2a/`.

## HB-3 gap recorded (not copied around)

Landed HB-3 (`otto/hosts/schedule.py`) provides due minutes, timezone,
schedule-version digest and launch prompt via `plan_schedule`, but ships no
measured expected-delay API and no slot-occurrence enumeration. The port
therefore enumerates occurrences from the plan by reference and leaves
`latest_expected` unknown (`None`) unless the caller supplies the measured
delay; `elapsed_opportunities` then returns unknown, never zero-as-healthy.
H04/H05 are proven with an explicit measured delay supplied through the
port. No upstream code was copied and no second schedule was authored.

## Commands and exit codes

| Command | Exit | Result |
| --- | --- | --- |
| `python3 -m unittest discover -s tests -p test_dispatch_holders.py` | 0 | 15 tests OK (H01–H05 + 7 source cases) |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | 0 | 18 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_events.py` | 0 | 9 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_state.py` | 0 | 11 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_views.py` | 0 | 17 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_queues.py` | 0 | 11 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_known_red.py` | 0 | 13 tests OK |
| `python3 -m unittest discover -s tests -p test_dispatch_join.py` | 0 | 5 tests OK (2 skipped, R-owned) |
| `python3 -m venv /tmp/td2a-venv && /tmp/td2a-venv/bin/pip install -q -e .` | 0 | source install |
| `otto skills build` (in `dev/`, source venv) | 0 | skill packages built; no tracked diff |
| `otto check` (in `dev/`, source-built venv) | 0 | pass |
| `otto check` (in `dev/`, installed pinned binary) | 1 | FAILS BY CONSTRUCTION, recorded exactly: `otto 0.3.1` reports `otto.toml:97: unknown key 'delivery' in otto.toml` and exits 1, because this base contains DT-4's guidance page unknown to the published pin. Not chased; source-built check above is the proof. |

The first source `otto check` before `skills build` exited 1 with
`ERROR skill-packages-current: generated skill packages are missing`;
after the build it exits 0.

## Boundaries held

No file under `otto/hosts/` touched; no admission ordering or commit logic
(TD-2b); no event-reduction change (TD-7). H06/E14 possible-writer behaviour
was already reduced by TD-7 and is only projected here. Live schedule
installation and HB-3 host qualification are not claimed.
