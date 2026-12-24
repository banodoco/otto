<!-- Generated mechanically from the source tree at the stated base;
     regenerate with dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-exit-and-emitter-map.py.
     Do not hand-edit. -->

# P3-2 — exit-code and output-emitter map (CLI standardization, slice 3)

**Card:** P3-2 (CLI standardization & flag allowlist). This is the card's **third**
recorded artefact. Slice 1 (`p3-2-flag-map.md`) records the per-verb flag table;
slice 2 (`p3-2-rename-blast-radius.md`) records the synonym collapse. This slice
records the remaining two owner-ordered mechanical steps — **one exit helper**
(no mixed `sys.exit` / `return 1` / `argparse.error`) and **one output emitter**
(no bare `print()`) — before any code moves.

**Base:** `f21866b1e38fe484d77746015a9770286cb8e5e3`. **Modules scanned:** 143.

## 1. Exit-path inventory

`sys.exit(...)` call sites: **4**. `raise SystemExit(...)` sites: **5**.
The 7 epilogue sites already share the `... (main())`
shape but are **mixed** between `sys.exit(main())` and `raise SystemExit(main())`;
the remaining 2 are inline usage refusals in `otto/calibration/_ns_proxy_bridge.py`.
No single helper owns the process status today.

| Module | `sys.exit` sites | `raise SystemExit` sites |
| --- | --- | --- |
| `otto/calibration/_ns_proxy_bridge.py` | 1 | 2 |
| `otto/cli.py` | 1 | 0 |
| `otto/contribution_auto_merge.py` | 0 | 1 |
| `otto/permissions.py` | 1 | 0 |
| `otto/policies.py` | 1 | 0 |
| `otto/runtime/allocation.py` | 0 | 1 |
| `otto/runtime/routing.py` | 0 | 1 |

### Sites

**`otto/calibration/_ns_proxy_bridge.py`**
- otto/calibration/_ns_proxy_bridge.py:139 — `sys.exit(main(sys.argv[1:]))`
- otto/calibration/_ns_proxy_bridge.py:89 — `raise SystemExit("usage: _ns_proxy_bridge.py <unix_sock> -- <command...>")`
- otto/calibration/_ns_proxy_bridge.py:94 — `raise SystemExit("usage: _ns_proxy_bridge.py <unix_sock> -- <command...>")`

**`otto/cli.py`**
- otto/cli.py:4221 — `sys.exit(main())`

**`otto/contribution_auto_merge.py`**
- otto/contribution_auto_merge.py:466 — `raise SystemExit(workflow_main())`

**`otto/permissions.py`**
- otto/permissions.py:955 — `sys.exit(main())`

**`otto/policies.py`**
- otto/policies.py:364 — `sys.exit(main())`

**`otto/runtime/allocation.py`**
- otto/runtime/allocation.py:1583 — `raise SystemExit(main())`

**`otto/runtime/routing.py`**
- otto/runtime/routing.py:1154 — `raise SystemExit(main())`

## 2. Handler return codes (`otto/cli.py`)

`otto/cli.py` returns an integer literal from **74** sites, spread
across its command handlers. The literals in use are **0, 1, 2, 3**
— note `2`/`3`, not only `0`/`1` — so the values are unnamed and have no single
chokepoint, which is the state the card's “no mixed `sys.exit`/`return 1`/
`argparse.error`” clause names. (Bools are excluded: `bool` subclasses `int`.)

## 3. Argparse refusal sites

`parser.error(...)` calls: **5**, in **4** modules — not
only `otto/cli.py`. Argparse prints usage to stderr and exits **2** on its own,
bypassing both `main()`'s return and the helper.

- otto/checks.py:2489 — `parser.error("--base and one of --event or --body-file must be supplied together")`
- otto/cli.py:4098 — `parser.error("a command is required")`
- otto/cli.py:4100 — `parser.error("--base and one of --event or --body-file must be supplied together")`
- otto/managed_models.py:561 — `parser.error(str(exc))`
- otto/time_snapshot.py:221 — `parser.error(str(exc))`

## 4. Output surface (bare `print()`)

`print(...)` call sites under `otto/`: **232**, in **21** modules.
The migrated verbs must route through one emitter; the largest surfaces are the
CLI modules the per-noun split will move.

| Module | `print()` sites |
| --- | --- |
| `otto/cli.py` | 159 |
| `otto/agent_tests.py` | 12 |
| `otto/runtime/routing.py` | 10 |
| `otto/permissions.py` | 7 |
| `otto/wake.py` | 6 |
| `otto/usage.py` | 5 |
| `otto/host_profile.py` | 4 |
| `otto/lanes.py` | 4 |
| `otto/runtime/allocation.py` | 4 |
| `otto/contribution_auto_merge.py` | 3 |
| `otto/health.py` | 3 |
| `otto/calibration/cli.py` | 2 |
| `otto/checks.py` | 2 |
| `otto/correspondence.py` | 2 |
| `otto/hosts/session_index.py` | 2 |
| `otto/runs.py` | 2 |
| `otto/gh.py` | 1 |
| `otto/impact.py` | 1 |
| `otto/managed_models.py` | 1 |
| `otto/policies.py` | 1 |
| `otto/time_snapshot.py` | 1 |

## 5. Proposed single helper (for ratification — no code moves until then)

A new `otto/exits.py` owns every process exit:

```python
"""The single process-exit helper (P3-2)."""
from __future__ import annotations

import sys
from typing import NoReturn

OK = 0  # the command completed
FAILURE = 1  # a check, refusal or refusal-with-location failed
USAGE = 2  # the invocation itself was malformed (argparse's default)

def run(main) -> NoReturn:
    """Run a command `main()` callable and exit with its status."""
    raise SystemExit(main())

def refuse(message: str, *, code: int = USAGE) -> NoReturn:
    """Print one actionable refusal to stderr and exit through the helper."""
    print(f"otto: {message}", file=sys.stderr)
    raise SystemExit(code)
```

Then each module epilogue becomes `exits.run(main)`, `otto/cli.py`'s two
`parser.error(...)` calls become `exits.refuse(...)`, and the `return 0`/`return 1`
sites name `exits.OK`/`exits.FAILURE` so the codes have one home.

## 6. Mechanical proof (test design)

One new test module asserts the surface rather than the behaviour:

1. no module under `otto/` except `otto/exits.py` refers to `sys.exit` or `SystemExit`
   (AST walk, so strings and comments never count);
2. `otto/cli.py` reaches no `parser.error(...)`;
3. every integer-literal `return` in `otto/cli.py` is one of the canonical codes.

| Module (entry points) | `def main` at |
| --- | --- |
| `otto/calibration/_ns_proxy_bridge.py` | 98 |
| `otto/checks.py` | 2475 |
| `otto/cli.py` | 4090 |
| `otto/managed_models.py` | 541 |
| `otto/permissions.py` | 908 |
| `otto/policies.py` | 349 |
| `otto/runtime/allocation.py` | 1558 |
| `otto/runtime/routing.py` | 1124 |
| `otto/time_snapshot.py` | 198 |

## 7. Reproduction

```sh
python3 dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-exit-and-emitter-map.py
```
