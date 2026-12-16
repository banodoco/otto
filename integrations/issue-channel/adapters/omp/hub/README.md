# OMP hub transport

The optional hosted path for the OMP issue extension. Instead of polling GitHub with `gh` (local mode),
the adapter long-polls the existing issue-channel server — the upstream Cloudflare Worker or the Node
server in `server/` — over its key-protected HTTP API and turns approved-author events into short wakes.

Server, webhooks and deploy: [`../../../README.md`](../../../README.md). Shared contract: [`../../../OMP-SPEC.md`](../../../OMP-SPEC.md).

## Interface

```js
import { startHub } from './hub/index.mjs'

const hub = await startHub({ config, sessionId, stateDir, onEvent, onError })
await hub.close()
```

| Arg | Meaning |
|---|---|
| `config` | parsed `OMP_ISSUE_CONFIG` for `transport: "hub"` (see `parseHubConfig`) |
| `sessionId` | OMP session identity (safe token); names the durable cursor file |
| `stateDir` | absolute, private **per-session** directory; the cursor lives here |
| `onEvent` | `async ({ id, issue, actor, url, event, action, comment_id, seq, trigger }) => void`. Resolve **after** a durable local enqueue; **reject** on failure — the hub then retries that event and does not advance its cursor. |
| `onError` | `(Error) => void` for transport, poll and delivery failures |
| returns | `{ close(): Promise<void>, getStatus() }` |

`id` is the GitHub delivery id (stable per delivery); `issue` is canonical (`owner/repo#42`); `actor` is the
comment author or label actor login; `url` is the event's permalink. `event`/`action`/`comment_id`/`seq`/`trigger`
are advisory extras the adapter may use to avoid re-reading the issue.

## Scope and guarantees

This module owns **transport and authentication only**. It:

- **Approved authors only.** Every event for the board is fetched and the configured `trusted` logins are
  matched case-insensitively in `toWake`. Untrusted authors, bot-marked bodies (`<!-- issue-channel:bot -->`) and
  app actors never reach `onEvent`. (Filtering client-side, not by a server `author` filter, keeps mixed-case and
  runtime-changed logins working.)
- **Mode.** `bot` surfaces only newly created `/bot` comments that target this session (or name nobody active);
  `updates` surfaces every approved comment/edit/issue-body change. A `/bot <other-live-session>` is skipped.
- **Baseline.** With no resumable cursor it starts at the server's current cursor, so history is never replayed
  as new work. A resumed session (same id + board + name + mode) keeps its cursor and catches up.
- **Reconnection.** A transient failure calls `onError` and retries with exponential backoff (1 s → 30 s), and
  re-registers the session (`PUT /api/subscriptions`) on start and every 5 minutes.
- **Abort.** `close()` aborts in-flight polls, stops the loop, and `DELETE`s the registration. Idempotent.
- **No writes to GitHub.** It never shells out to `gh` and never posts; the hosted server is read-only too.

Routing, readiness reporting, trust policy UX and turn delivery belong to the adapter (`../index.ts`).

## Config

The hub subset of `OMP_ISSUE_CONFIG` (no secrets — the URL and key come from the environment / env file):

```json
{ "version": 1, "transport": "hub", "issue": "owner/repo#42", "name": "manager", "mode": "bot", "trusted": ["alice"], "pollSeconds": 30 }
```

- `mode`: `bot` or `updates`. `trusted`: non-empty array of GitHub logins. `pollSeconds`: integer 1..86400,
  clamped to the 50 s long-poll ceiling. Anything invalid makes `startHub` throw, so an unavailable hub fails
  visibly instead of silently attaching to the wrong board.
- Connection: `ISSUECHAN_URL` / `ISSUECHAN_API_KEY`, else `ISSUECHAN_URL`/`API_KEY` from
  `$ISSUECHAN_ENV_FILE` (default `~/.local/share/issue-channel/.env`), else `http://127.0.0.1:8787`.

## Hosted setup

For a hosted service, see the [upstream deployment tools](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62/deploy)
(`deploy/issue-channel.sh deploy <hostname>`, then `webhook-add <owner/repo>`), and give each client machine only
`ISSUECHAN_URL` and `API_KEY` (mode `0600`, never the webhook secret). Local development uses
`WEBHOOK_SECRET=… API_KEY=… node server/server.mjs`. The same `server/app.mjs` core runs on a Cloudflare Worker
or the Node server, so the hub needs no server-side change.

## Integration with the adapter

The extension loads this module lazily from `../src/hub.mjs`
(`import(new URL('../hub/index.mjs', …))`) and calls exactly `startHub({ config, sessionId, stateDir, onEvent, onError })`,
so the local transport never depends on it and a missing/broken hub fails visibly for hub mode only. `config` is
the adapter's normalized snapshot (`issue` is the canonical `owner/repo#42` string, `trusted` present for an
active mode); `stateDir` is `OMP_ISSUE_HOME` (absolute).

The adapter keeps its own mutable allowlist and re-checks every wake (`actor ∈ store.trusted`, excluding self),
so the hub's `config.trusted` gate and the adapter's gate intersect. The hub reads the allowlist from
`config.trusted`; `/issue trust <login>` extends the adapter's in-memory set but not the hub's, so **in hub mode
add a sender to `config.trusted` (`OMP_ISSUE_CONFIG`) and reload/restart the session** — the local transport has
no such constraint. Mode gating (`bot`/`updates`) is the hub's, since the adapter's hub path expects ready
`/bot` triggers.

## Tests

```sh
node --test adapters/omp/hub/index.test.mjs
```

They run against the real local upstream server (`server/`, in-memory SQLite) fed by signed fixture webhooks —
no external services, no real GitHub, disposable state.
