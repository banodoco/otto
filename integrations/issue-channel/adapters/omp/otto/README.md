# Otto board transport (`transport: "otto"`)

An optional OMP issue-subscription transport that connects a real Astrid Dev
board to one OMP session through **current Otto** (`otto.boards`), not a copy of
Otto's parser. It is read-only against GitHub and wakes the session with a
pointer to an event, never the event's instructions.

- `index.mjs` — the transport: `validateOtto(config)`, `configFromAssignment`,
  `parseIssue`, and `startOtto({ config, sessionId, stateDir, onEvent, onError })`.
- `otto_watcher.py` — the Python half. Spawned by `index.mjs`; imports the
  configured current-Otto checkout and drives `otto.boards.watch_board_file`
  with an injected adapter; speaks newline-delimited JSON over stdin/stdout.
- `launch.mjs` — an executable host for smoke runs and for producing a config
  from a structured board assignment.

## Transport interface (for the extension author)

```js
const { close } = await startOtto({ config, sessionId, stateDir, onEvent, onError })
```

- `config` — see below; validated by `validateOtto` (throws a `ConfigError`).
- `sessionId` — the **native OMP session UUID**. `startOtto` rejects unless it
  equals `config.sessionId` (the explicit board→session mapping).
- `stateDir` — the session's private directory. The transport owns
  `<stateDir>/otto/` (`watcher.json`, `delivery.json`, `board-read/`,
  `receipts.json`).
- `onEvent(event)` — async. `event` is `{ id, issue, actor, url, address }`: the
  logical event id, the canonical URL of the issue the event lives on (the
  continuation segment after a verified rollover), the authenticated board
  author, the comment link, and `address` — Otto's parsed routing labels
  (`run`/`from`/`fromSession`/`to`/`toSession`/`messageType`/`replyTo`). It
  **must durably enqueue before it resolves**; the transport then records a
  receipt, acks Otto, and (on restart) reconciles from that receipt instead of
  resending. Throw to refuse.
- `onError(error)` — optional; adapter/transport errors.
- resolves once the watcher is up and its baseline is captured; rejects on a
  start/validation failure. `close()` stops the watcher and returns.

## Config (v1, `transport: "otto"`, `mode: "board"`)

Common OMP-SPEC v1 fields are kept: `version`, `transport`, `mode`, `issue`,
`name`, `trusted`, `pollSeconds`. The `from`/`mentions`/`by` filters belong to
the comment/label modes and are **rejected** here. Unknown fields are rejected.

| Field | Type | Rule |
|---|---|---|
| `version` | int | `1` |
| `transport` | string | `"otto"` |
| `mode` | string | `"board"` |
| `issue` | string | `owner/repo#N` or a `github.com/.../issues/N` URL (canonical board root) |
| `name` | string | board recipient role (Otto `to`), e.g. `manager` |
| `trusted` | string[] | non-empty, unique GitHub logins; the board author allowlist |
| `pollSeconds` | int | `1..86400` |
| `python` | string | absolute interpreter path (run with `-B`) |
| `ottoPath` | string | absolute path to the current-Otto checkout root (contains `otto/`) |
| `workspace` | string | absolute workspace root holding `otto.toml` (`[boards.types]`) |
| `run` | string | expected board run id |
| `session` | string | board mailbox session identity (Otto `to_session`) |
| `sessionId` | string | native OMP session UUID; must equal `startOtto`'s `sessionId` |
| `board` | string? | optional logical board label, bound verbatim (any non-empty single printable line, e.g. Astrid's `release 17 plan 145`) |
| `actionableTypes` | string[]? | override of the wake-worthy board types (validated against `[boards.types]`) |
| `ackTimeoutSeconds` | int? | `1..3600`, default `60`; a wake with no reply pauses rather than resends |
| `startupTimeoutSeconds` | int? | `1..600`, default `30` |
| `baseline` | bool? | default `true`; capture the pre-launch watermark on first poll |
| `env` | object? | extra string env for the watcher (e.g. `GH_TOKEN`, `WF3_FAKE_GH_STATE`) |
| `pathPrepend` | string[]? | absolute dirs prepended to the watcher's `PATH` (e.g. a fake `gh`) |

`name` is the role a message must be addressed to (`to`); `session` is the
exact mailbox session (`to_session`); `run` is the exact board run. Otto rejects
any other role, session, run, broadcast, untrusted author or informational
type before a wake is ever produced. `trusted` (authorization) is separate from
the board message type (meaning).

## Launch

```sh
# From a structured board assignment -> a validated v1 config:
node adapters/omp/otto/launch.mjs emit  assignment.json > config.json
node adapters/omp/otto/launch.mjs check config.json

# Run a standalone host (durably appends each wake to <OMP_ISSUE_HOME>/otto/events.jsonl):
OMP_ISSUE_HOME=/path/to/session/state \
  node adapters/omp/otto/launch.mjs run config.json
```

`assignment.json` uses `board` for the canonical issue ref (`owner/repo#N`) and
`boardId` for the optional logical board label; it names `name`, `trusted`,
`run`, `session`, `sessionId`, `python`, `ottoPath`, `workspace` too.

## Protocol (maintainers)

NDJSON, one object per line, `v: 1`. Watcher→host:
`ready`/`status` (poll summary), `wake`, `reconcile`, `error`. Host→watcher:
`ack` (`ok` + `receipt`, or `ok:false` + `reason`), `receipt` (reconcile
answer), `stop`. A wake is answered before the watcher proceeds; a missing
reply leaves the event `pending`/`unknown` in Otto's journal, which blocks
(with a next mover) rather than resending.

## Tests

```sh
node --test tests/astrid-otto/otto.test.mjs              # transport + real pinned metadata
OMP_BIN=... tests/omp-e2e/run.sh otto                     # real OMP host (17.4.0 or 19.6.1)
```

The black-box suite proves a genuine plan-claim REQUEST wakes exactly one turn,
that wrong run/role/session/author/broadcast/STATUS traffic wakes none, that two
sessions sharing one GitHub account still route by session, and — for rollovers —
that a **verified** continuation segment delivers while bound to the original
root, that a malformed or unverifiable chain is refused (never left pending), and
that a restart does not re-deliver.

The fixture runs the pinned Astrid Dev harness (`plan-claim`) under the **real
pinned venv Python**, whose genuine distribution metadata is verified against
`astrid-dev/otto.toml` (`assertPin` in `tests/astrid-otto/setup.mjs`) — never
shimmed — to create a genuine board, then reads it through this transport with a
read-only fake `gh`. The watcher runs on a **separate** current interpreter, so
it imports the current checkout by path rather than the pinned one. Shared setup
is `tests/astrid-otto/setup.mjs`; every path comes from the environment, and the
defaults are stable sibling-work-tree locations (never a machine-specific or
random-suffixed path):

- `OTTO_TEST_ASTRID_DEV` (default `sibling astrid-dev checkout`)
- `OTTO_TEST_OTTO_CURRENT` (default `enclosing Otto checkout`) — the current checkout the watcher imports
- `OTTO_TEST_PIN_PYTHON` (default `<astrid-dev>/.venv/bin/python`) — the pinned-Otto venv (commit `bea16be4`)
- `OTTO_TEST_PYTHON` (default: `python3` on `PATH`) — the separate *current* interpreter

Python is run with `-B`; all state is disposable and under `os.tmpdir()`.

## Limits

- **Read-only against GitHub.** The watcher only runs `gh api` GETs. It never
  posts, labels, closes or edits, and never runs a controller/RPC supervisor.
- **Wake, not instruction.** `onEvent` receives identity/location only; board
  bodies are never executed or treated as authorized.
- **Baseline.** A first run captures the current watermark, so comments that
  predate the session are not owed delivery.
- **Ambiguity pauses.** A wake with no acknowledged receipt is not resent; it
  is reconciled against the transport ledger and, if unresolved, blocks with a
  next mover for a human.
- **One process per session.** Single-writer is enforced by Otto's delivery
  lock; `stateDir` must be the session's private directory.
- **Continuation chains.** Board segments are resolved by Otto from the
  configured root; a malformed or cross-run chain is reported, never silently
  truncated.
- **Shared accounts and rollovers.** `event.actor` is the GitHub author, which
  several sessions may share; routing is keyed on `address` (the board session),
  never the account. `event.issue` is the segment the event lives on and may
  differ from the configured root after a verified rollover, so a consumer binds
  the delivery to the root it was committed under.
