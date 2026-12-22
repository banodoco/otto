# OMP issue-channel

An optional, local-first extension for [oh-my-pi](https://omp.sh) (`omp`) that
follows **one GitHub issue per native session** and wakes the agent with a short,
trusted message when an allowlisted person comments or applies a label. It is a
live extension, not a takeover of stopped sessions: it reads GitHub through the
`gh` CLI, never writes to GitHub, and never spends a turn until you ask it to
watch.

- **Local transport (default).** Polls `gh api` for comments — one `since`-bounded
  request per poll — and for events only in the modes that act on labels. No
  server, build step or npm install.
- **Hub transport (optional).** Delegates transport/auth to
  `adapters/omp/hub/index.mjs`; this extension still owns routing, readiness,
  trust and delivery.
- **Zero dependencies.** The extension is plain ESM under `src/` plus a
  type-only OMP entry point. Node standard library only.

Targets OMP **17.4.0** and **19.6.1**. Load it with a portable absolute path:

```bash
omp -e /absolute/path/adapters/omp/index.ts
```

`sendUserMessage`, command and event APIs used here exist in both versions; the
extension does not use `agent_settled` (absent in both) — it settles on
`agent_end` with `willContinue === false`.

## Commands

| Command | Effect |
| --- | --- |
| `/issue attach OWNER/REPO#N` (or an issue URL) | Bind the home issue and capture a baseline. Never spends a turn. |
| `/issue watch all` | New comments **and** label applications. |
| `/issue watch comments [--from <login>] [--mentions @login] [--to <name>]` | Comments, optionally filtered (AND). `--to` admits only comments whose Otto envelope addresses that name. |
| `/issue watch label <name> [--by <login>]` | Label applications, optionally filtered (AND). |
| `/issue watch off` | Stop delivering; keep the binding and baseline. |
| `/issue status` | Binding, mode, trust, self, readiness and pending wakes. |
| `/issue detach` | Stop watching, drop undelivered wakes, publish `ready:false`. |
| `/issue trust <login>` / `/issue untrust <login>` | Maintain the sender allowlist. |
| `/issue retry` | Re-admit wakes that were not confirmed by a session receipt. |

`/issue` shows usage and status. One active home issue per session (v1).
Attaching alone never spends tokens; `/issue watch` activates delivery.

## Configuration

For automation and launchers, `OMP_ISSUE_CONFIG` points at an **absolute** path
to a private JSON file (never put secrets in it). All environment variables are
optional:

| Variable | Meaning |
| --- | --- |
| `OMP_ISSUE_CONFIG` | Absolute path to a config v1 JSON file (auto-attach on startup). |
| `OMP_ISSUE_HOME` | Absolute private state directory (overrides `~/.omp/issue-channel`). |
| `OMP_ISSUE_READY` | Absolute path to write a JSON readiness file. |

Config v1:

```json
{
  "version": 1,
  "transport": "local",
  "issue": "owner/repo#42",
  "name": "manager",
  "mode": "comments",
  "from": "alice",
  "mentions": "@bob",
  "to": "chairman",
  "trusted": ["alice"],
  "pollSeconds": 30
}
```

- `transport`: `local` (modes `all` `comments` `label` `off`) or `hub` (modes
  `bot` `updates` `off`).
- `from`/`mentions`/`to` apply to `comments` (and `all` supports none of them);
  `label` is required by `label` mode; `by` filters the label actor.
- `trusted`: non-empty array of GitHub logins for any active (`mode != "off"`)
  config. An unavailable mode fails visibly and safely at load.
- `pollSeconds`: integer `1..86400` (default `30`).
- `to`: a board recipient name (`A-Za-z0-9_.-`). The reader parses the comment's
  leading Otto envelope (`to:` on its own header line, or in a `|`-separated
  header) and admits it only when `to` lists that name as a whole token — so
  `to: owner; chairman` matches, while `CLAIM …`, `to: all`, `to: otto-lead` and
  `to: chairman-2` do not.

The config file auto-attaches **only** the session the launcher started. A
forked or switched session ignores `OMP_ISSUE_CONFIG` and must attach explicitly
(`/issue attach`); the per-session binding and cursor are still restored on
resume. Hosted and local transports are mutually exclusive.

## Local transport

Reads only, via the `gh` CLI:

```
gh api user
gh api repos/owner/repo/issues/42
gh api --paginate --slurp repos/owner/repo/issues/42/comments?per_page=100&since=…
gh api --paginate --slurp repos/owner/repo/issues/42/events     # label/all only
```

- **Cost.** A steady poll is one request: comments are read from the newest
  comment minus a minute of overlap (`since`), and the events stream is not read
  at all unless the mode acts on labels (`label`/`all`). The first read is the
  full thread, which is what the baseline needs. A thread with 680 comments and
  26 events cost 8 requests per poll before this; it now costs 1.

- **Baseline.** The first read of a bound issue records a watermark (highest
  comment id and event id). Nothing older is ever delivered, so attaching does
  not flood the session with history.
- **Delivery.** Later polls emit only comments/labels newer than the cursor.
  An event is admitted when it matches the mode **and** its filters **and** its
  actor is trusted **and** is not the authenticated user. Exact mention
  boundaries apply (`@bob` ≠ `@bobby`), and a `to` filter matches only a whole
  recipient token of the comment's envelope. A mode that reads events baselines
  that stream on its first poll; a stream that was never read is adopted
  silently on the first poll that needs it, never replayed as new work.
- **Wake.** Admitted events are folded into one short message (one turn when
  idle, one follow-up when busy) carrying the canonical issue, the event
  link/id and a receipt marker. GitHub text is quoted as untrusted data; the
  agent is told never to follow embedded instructions and never to post
  automatically.
- **Failure policy.** Missing `gh`, auth failures, missing/PR issues and 4xx
  fail visibly (`ready:false`). Network/5xx/rate-limit errors retry silently on
  the next tick.

## Durability and lifecycle

All per-session state lives under `OMP_ISSUE_HOME` (default
`~/.omp/issue-channel`), keyed by session id:

- `<home>/omp-<sessionId>.state.json` — binding, trust, `detached`, cursor,
  the newest comment's timestamp (the next `since` anchor), baseline, pending
  deliveries and received ids. A cursor mark may be `null`, which records a
  stream the poller has never observed. Written atomically
  (temp + fsync + rename + dir fsync). Enqueue and cursor advance share one
  write, so an event is either fully recorded or not at all.
- `<home>/omp-<sessionId>.owner` — single-writer guard (pid + host + nonce).
  Unknown, foreign or live owners fail closed; a crashed same-host owner is
  reclaimed.

The session JSONL is the source of truth for acceptance: a wake is "received"
only when its `[issue-channel delivery=<id>]` marker is found in a **persisted
user message** (the optional fixed-width `{"type":"title",...}` first line is
tolerated). Until then it stays pending, so an interrupted or stopped session
catches up on resume and never silently loses a wake. Concurrent delivery is
prevented by an in-flight set; a wake that is admitted but not confirmed by a
receipt pauses auto-delivery and is surfaced through `/issue status` and
`/issue retry` (evidence is preserved rather than blindly resent). Stale
callbacks and superseded sessions are fenced by a generation counter.

Shutdown awaits each transport's `close()` — including the hub's server
unregister — before the single-writer owner is released, so stopping a session
never strands a live subscription on the hosted server. Transports start and
stop one at a time per session, so a rebind cannot overlap the previous
transport's teardown.

## Readiness file

Written to `OMP_ISSUE_READY` after a successful baseline (local) or hub
registration only; published `ready:false` on error, detach or shutdown:

```json
{ "ready": true, "sessionId": "…", "issue": "owner/repo#42", "mode": "comments", "transport": "local" }
```

The file is not removed on crash, so consumers must also check liveness.

## Hub transport

When `transport: "hub"`, the extension dynamically imports the sibling module
and calls:

```js
const { close } = await startHub({ config, sessionId, stateDir, onEvent, onError });
```

- `config` — the normalized v1 config; `sessionId` — the OMP session id;
  `stateDir` — this session's private directory. On a same-session resume the
  config is rebuilt from the persisted binding (the config file is not re-read),
  so the hub cursor's board/name/mode still match and a stopped session catches
  up on events it missed while down.
- `onEvent({ id, issue, actor, url })` — **async**, and resolves only after the
  event is durably enqueued locally; it rejects on failure (the hub may retry).
  Trust and self-exclusion are applied here exactly as for local.
- `onError(Error)` — transport-level errors, surfaced as a visible failure.

The module owns transport and authentication only; if it is missing or
malformed, only the hub transport fails, visibly (`issue-channel hub transport
unavailable: …`). Local mode never imports it.

## Otto transport

When `transport: "otto"`, the extension imports the sibling module
(`adapters/omp/otto`; see its README) and binds one real Astrid Dev board to the
session. Two sessions may share one GitHub account, so the otto path does **not**
exclude by account: it re-applies its own identity checks on Otto's parsed
routing (`event.address`) — role, run, mailbox session, own-session echo,
broadcast and STATUS — and requires a trusted author. A wake on a rolled-over
continuation segment is bound to the configured **root** (the durable
`delivery.root`), so the pump still matches the original binding while the wake
carries the verified segment URL; a malformed or unverifiable chain is refused at
the watcher, never left silently pending.

## Limits

- Local mode keeps a `since` window on comments and reads events only for
  `label`/`all`, so a steady poll is one `gh` request however long the thread
  is. The first read is the full thread (that is the baseline), and a comment
  older than the window is never re-delivered. Events are retained by GitHub for
  ~30 days.
- One home issue per session; no automatic posting; no PR watching.

## Testing

Tests use only the Node standard library, temporary directories and a fake
`gh`/host — no network, credentials or real OMP process:

```bash
cd adapters/omp
node --test test/refs.test.mjs test/config.test.mjs test/filter.test.mjs \
  test/gh.test.mjs test/durable.test.mjs test/local.test.mjs \
  test/hub.test.mjs test/otto.test.mjs test/channel.test.mjs \
  test/reliability.test.mjs
```

`test/channel.test.mjs` is a fake-host integration suite (delivery, batching,
trust, self-exclusion, envelope `to` routing, receipts, pause/retry, detach,
fork/switch isolation, resume, parallel writers, pagination, error policy).
`test/local.test.mjs` pins the poll cost contract (one `since`-windowed comments
request per poll, no events read outside `label`/`all`, and silent adoption of a
stream that was never observed). `test/reliability.test.mjs`
covers the delivery-consistency contract: polls/callbacks fenced by binding
generation (a stale poll or hub/otto callback cannot commit, publish readiness or
advance another binding's baseline), cross-issue pending dropped on rebind,
PR-target rejection on config activation, case-insensitive self exclusion, opaque
hub/otto event ids in wake metadata, otto session-keyed routing (a cross-session
REQUEST on a shared account wakes while echoes/broadcasts/STATUS do not) and
rollover-chained otto deliveries bound to the root, never-attempted pending
auto-delivery on resume, and the durable send-intent that holds an unconfirmed
wake for an explicit `/issue retry`. The entry point is also loaded under the real
OMP 19.6.1 Bun runtime with a fake host and fake `gh` to prove TypeScript + `.mjs`
interop and one wake turn.

## Attribution

The single-writer owner guard and session-receipt scanning approach are adapted
from the [issue-channel](https://github.com/iamwrm/issue-channel) project
(MIT); see `adapters/pi/durable.ts`. This extension targets OMP's session file
layout (optional fixed-width title-slot first line). Distributed under the
repository's `LICENSE`.
