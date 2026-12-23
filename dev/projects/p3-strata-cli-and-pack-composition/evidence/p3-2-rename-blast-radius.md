# P3-2 — collapse plan for the four CLI synonym clusters

**Card:** P3-2 (Dismantle `otto/cli.py` into thin per-noun `cli/` modules; CLI standardization & flag allowlist).
**Slice:** 2 of P3-2 — the recorded **collapse plan** that the card orders *after* its
per-verb mapping table (slice 1, `p3-2-flag-map.md`) and *before* any rename.
**Base:** `origin/main@11fb4705` (`fix/routing: sync-omp mirrors OMP subagent role aliases`).

This document is the rename plan the card names: *"then collapse the synonym clusters
to one convention each"*. It is **evidence only** — it changes no parser and removes no
capability. The convention each cluster collapses to is **proposed here and ratified by
the Lead** before the code change lands; the measured blast radius below is what makes
that ratification cheap.

> **Proposed and pending ratification.** No flag is removed by this slice. The
> collapse itself (the code change) is the card's next slice, gated on the Lead's
> ratification of the four conventions in §1 and of the compatibility plan in §2.

## 1. Proposed conventions

| Cluster | Spellings today | Proposed canonical | Rationale | Other spelling becomes |
| --- | --- | --- | --- | --- |
| output | `--json` (67 verbs), `--format` (3) | **`--json`** | Already the dominant spelling; on the shared `output` parent both write `format` (`otto/cli.py:111-112`), so `--format json` is already `--json` | hidden deprecated alias for the three `--format` verbs |
| path | `--out` (11), `--destination` (1) | **`--out`** | 11:1; the one outlier is `skills install` | hidden alias on `skills install` |
| state | `--state-dir` (25), `--state` (8) | **`--state-dir`** | 25:8; `--state` is the routing/comms store, `--state-dir` the host/launch store — one state flag, one name | hidden alias on the eight `--state` verbs |
| recipient | `--to` (5), `--to-session` (3) | **`--to`** | the card's own order; `--actor-session` stays distinct (§3) | hidden alias on the three `--to-session` verbs |

The three cohorts are disjoint except where a verb already carries both spellings of its
cluster, and no two clusters touch the same flag.

## 2. Compatibility and refusal plan

The card's completion bar is *"every pinned consumer CLI invocation replays unchanged or
refuses before any effect with an actionable diagnostic."* The folded spellings are
**not pure aliases today** — several bind a different `dest` (`--to` → `recipient_role`
vs `--to-session` → `to_session`; `--state` vs `--state-dir`; `--out` single path vs
`--destination` append). So the collapse is:

1. **Repoint the folded spelling** to the canonical flag's `dest`, and mark it
   `help=argparse.SUPPRESS` so it stops appearing in `--help` (the "one convention" is
   the *public* surface).
2. **Keep it accepted** so the pinned invocations in §4 replay byte-for-byte; the
   in-repo callers (14 `--destination`, 19 `--state`, 8 `--to-session`, 2 real
   `--format`) are the exact replay set.
3. **Teach the allowlist test** (`tests/test_cli_flag_allowlist.py`) to exclude
   `SUPPRESS`ed aliases from the public set, so a *new* public flag still fails.
4. **Retire the aliases** in a later slice once §4's replay set is empty; that removal
   is the point at which a stale invocation refuses *before any effect*.

## 3. Kept distinct

`--actor-session` is deliberately outside the recipient cluster: the card keeps it
distinct wherever actor ≠ recipient (`board post`, `comms send`).

## 4. Blast radius (generated)

<!-- BEGIN GENERATED: p3-2-rename-blast-radius.py -->

## output cluster → `--json`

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


## path cluster → `--out`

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


## state cluster → `--state-dir`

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


## recipient cluster → `--to`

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

- `--actor-session` — 4 verb(s): `board post`, `comms check-in`, `comms dive-record`, `comms send`

## Consumer replay surface (invocation-context hits)

Occurrences of the soon-to-collapse spellings outside the parser, by directory.

### `--format` — 4 invocation-context hit(s)

| File | Line | Text |
| --- | --- | --- |
| `tests/test_comms_schedule.py` | 270 | `"--format", "relay", "--out", str(out)])` |
| `tests/test_comms_schedule.py` | 290 | `"--format", "relay"])` |
| `tests/test_calibration_providers.py` | 933 | `["/usr/bin/docker", "network", "inspect", "--format", "{{.Internal}}", "calibration-isolated"],` |
| `tests/test_workstreams.py` | 111 | `"--all", "--search", "review", "--format", "xml"])` |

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
