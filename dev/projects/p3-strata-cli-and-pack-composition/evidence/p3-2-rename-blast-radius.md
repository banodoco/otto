# P3-2 — collapse plan for the four CLI synonym clusters

**Card:** P3-2 (Dismantle `otto/cli.py` into thin per-noun `cli/` modules; CLI standardization & flag allowlist).
**Slice:** 2 of P3-2 — the recorded **collapse plan** that the card orders *after* its
per-verb mapping table (slice 1, `p3-2-flag-map.md`) and *before* any rename.
**Base:** `origin/main@11fb4705` (`fix/routing: sync-omp mirrors OMP subagent role aliases`).

This document is the rename plan the card names: *"then collapse the synonym clusters
to one convention each"*. It is **evidence only** — it changes no parser and removes no
capability.

The Lead ruled on the four clusters on 23 December 2026 (`#175/7995872148`): **one**
cluster is ratified, **one** is split, and **two** are rejected as false synonyms. The
rulings and the measured blast radius that follows are what make each collapse cheap to
ratify and safe to land.

## 1. Rulings

| Cluster | Spellings today | Ruling | Canonical | Other spelling becomes | Why |
| --- | --- | --- | --- | --- | --- |
| path | `--out` (11), `--destination` (1) | **RATIFIED** | `--out` | hidden alias with the same `dest`, on `skills install` | 11:1; the one outlier is a false synonym |
| state | `--state-dir` (25), `--state` (8) | **SPLIT** | `--state-dir` | hidden compat `--state` (file path), on `routing *` only | `routing * --state` is a JSON *file*; `comms check-in --state` is a status enum, not a path |
| output | `--json` (67), `--format` (3) | **REJECTED** | — | both kept | all three `--format` verbs carry non-JSON choices (`text\|xml\|json`, `relay`, `card\|run-sheet`), and two already expose `--json` |
| recipient | `--to` (5), `--to-session` (3) | **REJECTED** | — | both kept | `--to` and `--to-session` co-occur on the same invocation (`board read\|watch\|outstanding`) |

Only the **path** cluster and the **state** cluster (routing verbs only) are collapsed.
The output and recipient clusters are **not synonyms** and are pinned as-is so no later
slice can silently fold them.

## 2. Compatibility and refusal plan

The card's completion bar is *"every pinned consumer CLI invocation replays unchanged or
refuses before any effect with an actionable diagnostic."* The folded spellings are
**not pure aliases today** — one binds a different `dest`, another a different type. So
each ratified collapse is:

1. **Adopt the canonical spelling** as the public flag on that verb.
2. **Repoint the folded spelling** to the canonical flag's `dest`/type and mark it
   `help=argparse.SUPPRESS`, so it stops appearing in `--help` while every pinned
   invocation replays byte-for-byte.
3. **Refuse an ambiguous combination before any effect:** `routing *` puts `--state-dir`
   and `--state` in one mutual-exclusion group, so passing both exits 2 with a usage
   error rather than silently picking one.
4. **Teach the allowlist test** (`tests/test_cli_flag_allowlist.py`) the post-collapse
   surface — the canonical flag is added, and the suppressed alias stays in the pinned
   set — so a *new* public flag still fails.
5. **Retire the aliases** in a later slice once §4's replay set is empty; that removal is
   the point at which a stale invocation refuses *before any effect*.

The same slice lands the two ratified collapses: `skills install --out` (with hidden
`--destination`) and `routing * --state-dir` (with hidden compat `--state`).

## 3. Kept distinct

- `--actor-session` — outside the recipient cluster: the card keeps it distinct wherever
  actor ≠ recipient (`board post`, `comms send`).
- `--format` — **not** a synonym of `--json`: `workstreams` (`text|xml|json`),
  `schedules` (`relay`) and `calibrate card` (`card|run-sheet`) each carry non-JSON
  choices, and `workstreams`/`schedules` already expose `--json` beside it.
- `--to-session` — **not** a synonym of `--to`: the two co-occur on `board read`,
  `board watch` and `board outstanding`, so folding one onto the other corrupts every
  combined invocation.
- `comms check-in --state` — a **status enum** (`ok | idle | blocked | failed`), not a
  filesystem path; it is moved out of the state cluster and kept distinct.

## 4. Blast radius (generated)

<!-- BEGIN GENERATED: p3-2-rename-blast-radius.py -->

Verbs walked: **135** (root included). Parser: `otto/cli.py`.

Generated mechanically by `p3-2-rename-blast-radius.py`; do not hand-edit.

## Rulings

| Cluster | Ruling | Canonical | Other spelling |
| --- | --- | --- | --- |
| path | **RATIFIED** | `--out` | `--destination` → hidden alias of `--out` |
| state | **SPLIT** | `--state-dir` | `--state` → hidden alias of `--state-dir` (routing only) |
| output | **REJECTED** | `--json` | `--format` → kept distinct (false synonym) |
| recipient | **REJECTED** | `--to` | `--to-session` → kept distinct (false synonym) |

## path cluster → `--out` (RATIFIED)

`--destination` is a false synonym on one verb (`skills install`); it folds onto `--out` and stays accepted as a hidden alias of the same `dest`.

### `--out` — 11 verb(s)

| Verb |
| --- |
| `broker schema` |
| `calibrate calibrate` |
| `calibrate card` |
| `calibrate judge` |
| `calibrate probe` |
| `calibrate review` |
| `calibrate run` |
| `calibrate synthesize` |
| `chat directory` |
| `graph capture` |
| `schedules` |

Declared at:

- `otto/cli.py:169` — `graph_capture.add_argument("--out", type=Path,`
- `otto/cli.py:196` — `broker_schema.add_argument("--out", type=Path,`
- `otto/cli.py:826` — `schedules.add_argument("--out", type=Path, default=None, metavar="PATH",`
- `otto/cli.py:954` — `directory.add_argument("--out", type=Path, help="write the directory JSON here")`

### `--destination` — 1 verb(s)

| Verb |
| --- |
| `skills install` |

Declared at:

- `otto/cli.py:868` — `command.add_argument("--destination", type=Path, action="append")`


## state cluster → `--state-dir` (SPLIT)

Only `routing *` folds: the canonical `--state-dir` resolves `<dir>/state.json` and the hidden compat `--state` still names the file. `comms check-in --state` is a status enum and stays distinct (see Kept distinct).

### `--state-dir` — 25 verb(s)

| Verb |
| --- |
| `board watch` |
| `calibrate ec2` |
| `claim` |
| `comms ack` |
| `comms resolve` |
| `host artifacts` |
| `host capabilities` |
| `host controller-serve` |
| `host controller-shutdown` |
| `host deliver` |
| `host heartbeat` |
| `host observe` |
| `host reconcile` |
| `host restart` |
| `host schedule` |
| `host start` |
| `host stop` |
| `launch` |
| `schedule add` |
| `schedule disable` |
| `schedule doctor` |
| `schedule enable` |
| `schedule list` |
| `schedule remove` |
| `wake-role` |

Declared at:

- `otto/cli.py:249` — `board_watch.add_argument("--state-dir", type=Path, required=True,`
- `otto/cli.py:456` — `parser.add_argument("--state-dir", type=Path,`
- `otto/cli.py:494` — `controller_serve.add_argument("--state-dir", type=Path, required=True)`
- `otto/cli.py:498` — `controller_shutdown.add_argument("--state-dir", type=Path, required=True)`
- `otto/cli.py:561` — `parser.add_argument("--state-dir", type=Path,`
- `otto/cli.py:625` — `launch.add_argument("--state-dir", type=Path, default=None,`
- `otto/cli.py:674` — `claim.add_argument("--state-dir", type=Path, default=None,`
- `otto/cli.py:3101` — `parser.add_argument("--state-dir", type=Path, required=True,`

### `--state` — 8 verb(s)

| Verb |
| --- |
| `comms check-in` |
| `routing clear` |
| `routing override` |
| `routing pause` |
| `routing prefer` |
| `routing record-outcome` |
| `routing resume` |
| `routing status` |

Declared at:

- `otto/cli.py:394` — `comms_check_in.add_argument("--state", required=True,`
- `otto/cli.py:1109` — `parser.add_argument("--state", type=Path, default=None,`


## output cluster → `--json` (REJECTED)

`--format` carries non-JSON choices on all three of its verbs, and two of them already expose `--json`; folding would corrupt them. Kept distinct.

### `--json` — 67 verb(s)

| Verb |
| --- |
| `adherence` |
| `board ensure` |
| `board health` |
| `board outstanding` |
| `board post` |
| `board read` |
| `board watch` |
| `board watermark` |
| `broker verify` |
| `chat attach` |
| `chat directory` |
| `chat next` |
| `chat start` |
| `chat take-over` |
| `claim` |
| `comms ack` |
| `comms check-in` |
| `comms dive-brief` |
| `comms dive-record` |
| `comms lines` |
| `comms resolve` |
| `comms send` |
| `comms show` |
| `contract verify` |
| `gh checks` |
| `graph resolve` |
| `guidance list` |
| `guidance show` |
| `host artifacts` |
| `host capabilities` |
| `host deliver` |
| `host heartbeat` |
| `host observe` |
| `host reconcile` |
| `host restart` |
| `host schedule` |
| `host start` |
| `host stop` |
| `host-profile resolve` |
| `lanes` |
| `launch` |
| `routing clear` |
| `routing override` |
| `routing pause` |
| `routing prefer` |
| `routing record-outcome` |
| `routing resume` |
| `routing status` |
| `run check-start` |
| `run prepare` |
| `schedule add` |
| `schedule disable` |
| `schedule doctor` |
| `schedule enable` |
| `schedule list` |
| `schedule remove` |
| `schedules` |
| `session history` |
| `session tree` |
| `task flow` |
| `task pulse` |
| `task queue` |
| `task ready` |
| `usage record` |
| `usage summary` |
| `wake-role` |
| `workstreams` |

Declared at:

- `otto/cli.py:99` — `guide_list.add_argument("--json", action="store_true")`
- `otto/cli.py:102` — `guide_show.add_argument("--json", action="store_true")`
- `otto/cli.py:112` — `output.add_argument("--json", dest="format", action="store_const", const="json")`
- `otto/cli.py:150` — `gh_checks.add_argument("--json", action="store_true", help="print the rollup as JSON")`
- `otto/cli.py:160` — `graph_resolve.add_argument("--json", action="store_true", help="print the resolution as JSON")`
- `otto/cli.py:178` — `contract_verify.add_argument("--json", action="store_true",`
- `otto/cli.py:202` — `broker_verify.add_argument("--json", action="store_true",`
- `otto/cli.py:237` — `board_read.add_argument("--json", action="store_true")`
- `otto/cli.py:260` — `board_watch.add_argument("--json", action="store_true")`
- `otto/cli.py:269` — `board_mark.add_argument("--json", action="store_true")`
- `otto/cli.py:289` — `board_post.add_argument("--json", action="store_true", help="print verified provider result")`
- `otto/cli.py:315` — `board_ensure.add_argument("--json", action="store_true")`
- `otto/cli.py:335` — `comms_lines.add_argument("--json", action="store_true")`
- `otto/cli.py:347` — `comms_show.add_argument("--json", action="store_true")`
- `otto/cli.py:365` — `comms_send.add_argument("--json", action="store_true")`
- `otto/cli.py:410` — `comms_check_in.add_argument("--json", action="store_true")`
- `otto/cli.py:424` — `comms_dive_brief.add_argument("--json", action="store_true")`
- `otto/cli.py:441` — `comms_dive_record.add_argument("--json", action="store_true")`
- `otto/cli.py:471` — `host_cap.add_argument("--json", action="store_true")`
- `otto/cli.py:491` — `host_start.add_argument("--json", action="store_true")`
- `otto/cli.py:510` — `host_deliver.add_argument("--json", action="store_true")`
- `otto/cli.py:517` — `host_rec.add_argument("--json", action="store_true")`
- `otto/cli.py:526` — `sub.add_argument("--json", action="store_true")`
- `otto/cli.py:536` — `host_restart.add_argument("--json", action="store_true")`
- `otto/cli.py:546` — `host_schedule.add_argument("--json", action="store_true")`
- `otto/cli.py:568` — `parser.add_argument("--json", action="store_true")`
- `otto/cli.py:663` — `launch.add_argument("--json", action="store_true")`
- `otto/cli.py:678` — `claim.add_argument("--json", action="store_true")`
- `otto/cli.py:765` — `session_history.add_argument("--json", action="store_true")`
- `otto/cli.py:780` — `session_tree.add_argument("--json", action="store_true")`
- `otto/cli.py:821` — `schedules.add_argument("--json", action="store_true")`
- `otto/cli.py:853` — `adherence.add_argument("--json", action="store_true")`
- `otto/cli.py:913` — `start.add_argument("--json", action="store_true")`
- `otto/cli.py:922` — `attach.add_argument("--json", action="store_true")`
- `otto/cli.py:937` — `nxt.add_argument("--json", action="store_true")`
- `otto/cli.py:946` — `take.add_argument("--json", action="store_true")`
- `otto/cli.py:955` — `directory.add_argument("--json", action="store_true")`
- `otto/cli.py:1111` — `parser.add_argument("--json", action="store_true")`
- `otto/cli.py:1146` — `sub.add_argument("--json", action="store_true", help="print structured JSON")`
- `otto/cli.py:1187` — `queue.add_argument("--json", action="store_true", help="print structured JSON")`
- `otto/cli.py:3103` — `parser.add_argument("--json", action="store_true")`

### `--format` — 3 verb(s)

| Verb |
| --- |
| `calibrate card` |
| `schedules` |
| `workstreams` |

Declared at:

- `otto/cli.py:111` — `output.add_argument("--format", choices=("text", "xml", "json"), default="text")`
- `otto/cli.py:824` — `schedules.add_argument("--format", choices=("relay",), default=None,`


## recipient cluster → `--to` (REJECTED)

`--to` and `--to-session` co-occur on the same invocation; folding the second onto the first corrupts every combined call. Kept distinct.

### `--to` — 5 verb(s)

| Verb |
| --- |
| `board outstanding` |
| `board read` |
| `board watch` |
| `comms check-in` |
| `comms dive-record` |

Declared at:

- `otto/cli.py:219` — `parser.add_argument("--to", required=True, dest="recipient_role",`
- `otto/cli.py:404` — `comms_check_in.add_argument("--to", default="self", help="the declared recipient role")`
- `otto/cli.py:440` — `comms_dive_record.add_argument("--to", default="self", help="the declared recipient role")`

### `--to-session` — 3 verb(s)

| Verb |
| --- |
| `board outstanding` |
| `board read` |
| `board watch` |

Declared at:

- `otto/cli.py:221` — `parser.add_argument("--to-session", help="exact recipient session, when bound")`


## Kept distinct

- `--actor-session` — 4 verb(s) (actor session, never the recipient; `board post`, `comms send`): `board post`, `comms check-in`, `comms dive-record`, `comms send`
- `--format` — 3 verb(s) (non-JSON choices on `workstreams`, `schedules`, `calibrate card`): `calibrate card`, `schedules`, `workstreams`
- `--to-session` — 3 verb(s) (exact recipient session; co-occurs with `--to`): `board outstanding`, `board read`, `board watch`
- `--state` — 8 verb(s) (status enum on `comms check-in` (`ok|idle|blocked|failed`)): `comms check-in`, `routing clear`, `routing override`, `routing pause`, `routing prefer`, `routing record-outcome`, `routing resume`, `routing status`

## Consumer replay surface (invocation-context hits)

Occurrences of each cluster's non-canonical spelling outside the parser, by directory. For a RATIFIED/SPLIT cluster this is the alias's replay set; for a REJECTED cluster it records the spelling a fold would have broken.

### `--destination` — 14 invocation-context hit(s)

| File | Line | Text |
| --- | --- | --- |
| `tests/test_cli.py` | 60 | `self.assertEqual(self.in_workspace(root, "skills", "install", "--destination",` |
| `tests/test_foundation_acceptance.py` | 382 | `engineering, "skills", "install", "--dry-run", "--destination", destination).stdout)` |
| `tests/test_foundation_acceptance.py` | 384 | `installed(engineering, "skills", "install", "--destination", destination)` |
| `tests/test_foundation_acceptance.py` | 390 | `"--destination", destination, code=1)` |
| `tests/test_foundation_acceptance.py` | 415 | `installed(populated, "skills", "install", "--destination", old_destination)` |
| `tests/test_foundation_acceptance.py` | 433 | `installed(populated, "skills", "install", "--destination", old_destination)` |
| `tests/test_assembly.py` | 225 | `self.assertEqual(self.invoke("skills", "install", "--destination", str(destination), "--dry-run"),` |
| `tests/test_assembly.py` | 228 | `self.assertEqual(self.invoke("skills", "install", "--destination", str(destination)),` |
| `tests/test_skill_config.py` | 394 | `status, _, error = self.invoke("skills", "install", "--destination",` |
| `tests/test_skill_config.py` | 404 | `status, _, error = self.invoke("skills", "install", "--destination", str(self.destination))` |
| `tests/test_skill_config.py` | 411 | `status, actions, error = self.invoke("skills", "install", "--destination",` |
| `tests/test_skill_config.py` | 417 | `status, actions, error = self.invoke("skills", "install", "--destination", str(self.destination))` |
| `tests/test_skill_config.py` | 441 | `status, _, error = self.invoke("skills", "install", "--destination", str(self.destination))` |
| `tests/skills/test_inherited_guidance.py` | 525 | `dry_run = run(otto, "skills", "install", "--dry-run", "--destination", destination, cwd=workspace)` |

### `--state` — 19 invocation-context hit(s)

| File | Line | Text |
| --- | --- | --- |
| `tests/test_boards.py` | 671 | `"--cache-dir", str(self.cache), "--state", str(state_path), "--json"])` |
| `tests/test_routing_cli_and_launch.py` | 171 | `"--state", str(self.state))` |
| `tests/test_routing_cli_and_launch.py` | 235 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 251 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 260 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 270 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 285 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 294 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 301 | `"--reason", "quota", "--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 313 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 321 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 340 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 375 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 385 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 397 | `"--state", str(self.state), "--json")` |
| `tests/test_routing_cli_and_launch.py` | 403 | `*extra, "--state", str(self.state), "--json")` |
| `tests/aws/test_ec2_fleet_transport.py` | 912 | `"--interval", "0", "--timeout", "0", "--state", str(self.state)],` |
| `tests/aws/test_ec2_fleet_transport.py` | 949 | `"--interval", "0", "--timeout", "0", "--state", str(self.state)],` |
| `tests/test_model_allocation.py` | 883 | `"--state", str(self.state), "--target", "ec2"]` |

### `--format` — 4 invocation-context hit(s)

| File | Line | Text |
| --- | --- | --- |
| `tests/test_comms_schedule.py` | 270 | `"--format", "relay", "--out", str(out)])` |
| `tests/test_comms_schedule.py` | 290 | `"--format", "relay"])` |
| `tests/test_calibration_providers.py` | 933 | `["/usr/bin/docker", "network", "inspect", "--format", "{{.Internal}}", "calibration-isolated"],` |
| `tests/test_workstreams.py` | 111 | `"--all", "--search", "review", "--format", "xml"])` |

### `--to-session` — 8 invocation-context hit(s)

| File | Line | Text |
| --- | --- | --- |
| `tests/test_boards.py` | 338 | `"--run", "run-1", "--to", "manager", "--to-session", "mgr-1",` |
| `tests/test_boards.py` | 658 | `"--run", "run-1", "--to", "manager", "--to-session", "mgr-1",` |
| `tests/test_boards.py` | 670 | `"--run", "run-1", "--to", "manager", "--to-session", "mgr-1",` |
| `tests/test_boards.py` | 948 | `"--to-session", "mgr-1", "--cache-dir", str(self.cache),` |
| `tests/test_boards.py` | 1137 | `"--to-session", "mgr-1", "--trusted-author", "sender",` |
| `tests/test_boards.py` | 1857 | `"--to-session", "mgr-1", "--cache-dir", str(self.cache), "--json"])` |
| `tests/test_boards.py` | 2249 | `"--to", "manager", "--to-session", "mgr-1", "--cache-dir", str(self.cache),` |
| `tests/test_repo_registry.py` | 216 | `"--run", "run-1", "--to", "manager", "--to-session", "mgr-1",` |


<!-- END GENERATED -->

The block above is reproduced by
`python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-rename-blast-radius.py`
from the shipped parser (`otto.cli._parser()`); do not hand-edit it.
