// OMP issue-channel hub transport.
//
// The optional hosted path: instead of the OMP adapter polling GitHub with `gh`, this module long-polls
// the existing issue-channel server (the Cloudflare Worker / Node server in server/) over its key-protected
// HTTP API and turns approved-author events into short "wakes" for the adapter.
//
// Scope: transport and authentication only. It reads the hosted event log, enforces the configured
// approved-author allowlist and the `bot`/`updates` mode at the transport boundary, keeps a durable cursor
// so a restart catches up, reconnects with backoff, aborts cleanly, and NEVER writes to GitHub (it shells
// out to nothing). Routing, readiness reporting, trust policy UX and turn delivery stay in the adapter.
//
// Interface (see integrations/astrid/README.md and adapters/omp/README.md):
//   const hub = await startHub({ config, sessionId, stateDir, onEvent, onError })
//   await hub.close()
//
//   startHub({ config, sessionId, stateDir, onEvent, onError, env?, fetchImpl?, now?, limit? })
//     config     parsed OMP_ISSUE_CONFIG for transport "hub" (see parseHubConfig)
//     sessionId  the OMP session identity (safe token; keys the durable cursor file)
//     stateDir   a private per-session directory (absolute); the cursor is stored here
//     onEvent    async ({ id, issue, actor, url, ... }) -> void; resolves after a durable local enqueue,
//                rejects on failure. The hub then retries that event and does not advance its cursor.
//     onError    (Error) -> void; transport/poll/delivery failures
//   returns { close, getStatus }
//
// Node builtins only.
import fs from 'node:fs'
import path from 'node:path'
import { DATA_DIR, readEnvFile } from '../../../core/config.mjs'
import { BOT_MARKER, LINEAR_MARKER, parseTrigger, isForSession } from '../../../core/lib.mjs'

export const HUB_MODES = ['bot', 'updates']
// Cloudflare closes a proxied request that sends no response for ~100 s; the server itself caps waits at 90 s.
const POLL_MAX_S = 50
const POLL_MIN_S = 1
const DEFAULT_POLL_S = 30
const PAGE_LIMIT = 200
const HEARTBEAT_MS = 5 * 60 * 1000
const SESSIONS_TTL_MS = 5 * 1000
const BACKOFF_START_MS = 1000
const BACKOFF_MAX_MS = 30_000
// Unregistering is shutdown-critical: a 500 ms budget loses the request under
// load (the subscription then strands), so give the DELETE real headroom.
const UNREGISTER_TIMEOUT_MS = 10_000
const SESSION_RE = /^[A-Za-z0-9_.-]+$/
const GITHUB_REF_RE = /^([\w.-]+\/[\w.-]+)#([1-9]\d*)$/
const GITHUB_URL_RE = /^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/([1-9]\d*)(?:[/?#].*)?$/

const isBotBody = body => (body ?? '').includes(BOT_MARKER) || (body ?? '').includes(LINEAR_MARKER)

// owner/repo#42 or https://github.com/owner/repo/issues/42 -> { repo, issue }
export function parseHubRef(text) {
  const t = String(text ?? '').trim()
  const m = t.match(GITHUB_REF_RE) ?? t.match(GITHUB_URL_RE)
  if (!m) throw new Error(`invalid hub issue ref ${JSON.stringify(t)}: use owner/repo#42 or a GitHub issue URL`)
  return { repo: m[1], issue: Number(m[2]) }
}

const canonicalIssue = ({ repo, issue }) => `${repo}#${issue}`

// Validate and normalize a hub-transport config (the OMP_ISSUE_CONFIG JSON subset). Throws on anything a
// caller must fix, so an unavailable hub fails visibly instead of silently attaching to the wrong board.
export function parseHubConfig(raw, { env = process.env, envFile } = {}) {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('hub config must be a JSON object')
  if (raw.version !== 1) throw new Error('hub config version must be 1')
  if (raw.transport !== 'hub') throw new Error(`hub transport must be "hub", got ${JSON.stringify(raw.transport)}`)
  const { repo, issue } = parseHubRef(raw.issue)
  if (typeof raw.name !== 'string' || !SESSION_RE.test(raw.name)) throw new Error('hub config name must match [A-Za-z0-9_.-]+')
  const mode = raw.mode ?? 'bot'
  if (!HUB_MODES.includes(mode)) throw new Error(`hub config mode must be one of ${HUB_MODES.join(', ')}`)
  if (!Array.isArray(raw.trusted) || raw.trusted.length === 0) throw new Error('hub config needs a non-empty trusted array of GitHub logins')
  if (raw.trusted.some(a => typeof a !== 'string' || !a.trim())) throw new Error('hub config trusted entries must be non-empty GitHub logins')
  // Keep the canonical case for the server-side filter; dedupe and match case-insensitively (GitHub logins are).
  const dedup = new Map()
  for (const a of raw.trusted) dedup.set(a.trim().toLowerCase(), a.trim())
  const trusted = [...dedup.values()]
  let pollSeconds = raw.pollSeconds ?? DEFAULT_POLL_S
  if (!Number.isInteger(pollSeconds) || pollSeconds < 1 || pollSeconds > 86400) throw new Error('hub config pollSeconds must be an integer 1..86400')
  pollSeconds = Math.min(Math.max(pollSeconds, POLL_MIN_S), POLL_MAX_S)
  const url = env.ISSUECHAN_URL ?? envFile?.ISSUECHAN_URL ?? 'http://127.0.0.1:8787'
  const tokenOnly = env.ISSUECHAN_API_KEY ?? envFile?.API_KEY
  if (typeof tokenOnly !== 'string' || !tokenOnly) {
    throw new Error(`no hub API key: set ISSUECHAN_API_KEY or API_KEY in ${env.ISSUECHAN_ENV_FILE ?? path.join(DATA_DIR, '.env')}`)
  }
  return { version: 1, transport: 'hub', repo, issue, name: raw.name, mode, trusted, pollSeconds, baseUrl: String(url).replace(/\/+$/, ''), apiKey: tokenOnly }
}

const clamp = (n, lo, hi) => Math.min(Math.max(n, lo), hi)

export async function startHub({ config, sessionId, stateDir, onEvent, onError, env = process.env, fetchImpl, now = Date.now, limit = PAGE_LIMIT } = {}) {
  if (typeof onEvent !== 'function') throw new Error('startHub requires an onEvent callback')
  if (typeof sessionId !== 'string' || !SESSION_RE.test(sessionId)) throw new Error('startHub requires a safe sessionId')
  if (typeof stateDir !== 'string' || !path.isAbsolute(stateDir)) throw new Error('startHub requires an absolute stateDir')
  const envFile = readEnvFile(env.ISSUECHAN_ENV_FILE ?? path.join(DATA_DIR, '.env'))
  const cfg = parseHubConfig(config, { env, envFile })
  const doFetch = fetchImpl ?? globalThis.fetch
  const report = err => { try { onError?.(err instanceof Error ? err : new Error(String(err))) } catch { /* an error reporter must not tear down the loop */ } }

  fs.mkdirSync(stateDir, { recursive: true, mode: 0o700 })
  const cursorFile = path.join(stateDir, `hub-${sessionId}.json`)
  const key = canonicalIssue(cfg)
  const abort = new AbortController()
  let closed = false, connected = false, registered = false, seq = 0, backoff = BACKOFF_START_MS, lastHeartbeat = 0
  let registered_session = cfg.name

  function readCursor() {
    let state
    try { state = JSON.parse(fs.readFileSync(cursorFile, 'utf8')) } catch (e) { if (e.code === 'ENOENT') return null; throw new Error(`unreadable hub cursor ${cursorFile}: ${e.message}`) }
    // Never resume a different session's, board's or mode's cursor: a switched/forked session starts fresh.
    if (!state || state.sessionId !== sessionId || state.issue !== key || state.name !== cfg.name || state.mode !== cfg.mode) return null
    if (!Number.isSafeInteger(state.seq) || state.seq < 0) throw new Error(`invalid hub cursor ${cursorFile}`)
    return state.seq
  }
  function writeCursor() {
    const tmp = `${cursorFile}.${process.pid}.${Math.random().toString(16).slice(2)}.tmp`
    try {
      fs.writeFileSync(tmp, JSON.stringify({ version: 1, sessionId, issue: key, name: cfg.name, mode: cfg.mode, seq, updatedAt: new Date(now()).toISOString() }, null, 2), { mode: 0o600, flag: 'wx' })
      fs.renameSync(tmp, cursorFile)
    } finally { fs.rmSync(tmp, { force: true }) }
  }

  async function api(method, p, body, signal) {
    const timeout = AbortSignal.timeout((cfg.pollSeconds + 30) * 1000)
    const combined = signal ? AbortSignal.any([signal, timeout]) : timeout
    const res = await doFetch(`${cfg.baseUrl}${p}`, {
      method, headers: { authorization: `Bearer ${cfg.apiKey}`, 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body), signal: combined,
    })
    const json = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(`${method} ${p} -> ${res.status}${json && json.error ? ` ${json.error}` : ''}`)
    return json
  }

  async function register() {
    await api('PUT', '/api/subscriptions', { repo: cfg.repo, issue: cfg.issue, session: cfg.name }, abort.signal)
    registered = true
    registered_session = cfg.name
    lastHeartbeat = now()
  }
  async function unregister() {
    if (!registered) return
    try {
      await api('DELETE', '/api/subscriptions', { repo: cfg.repo, issue: cfg.issue, session: registered_session }, AbortSignal.timeout(UNREGISTER_TIMEOUT_MS))
    } catch (e) {
      // A failed DELETE strands a live subscription; surface it rather than
      // swallowing it silently. Reporting is safe during shutdown (no throw).
      report(new Error(`failed to unregister hub session ${registered_session}: ${e.message}`))
    } finally {
      registered = false
    }
  }

  // Turn one stored event into a wake, or null when it is not for this session. Filtering is intentional at
  // this boundary: only approved authors are surfaced, bot-marked bodies are dropped (loop guard), and mode
  // "bot" keeps only newly created /bot comments. Nothing here writes to GitHub.
  function toWake(ev) {
    if (ev.author == null || !cfg.trusted.some(t => t.toLowerCase() === String(ev.author).toLowerCase())) return null
    if (ev.bot_actor) return null
    if (isBotBody(ev.body)) return null
    if (ev.event !== 'issue_comment' && ev.event !== 'issues') return null
    let trigger = false
    let target = null
    if (cfg.mode === 'bot') {
      if (ev.event !== 'issue_comment' || ev.action !== 'created') return null
      const trig = parseTrigger(ev.body)
      if (!trig) return null
      trigger = true
      target = trig.target ?? null
    } else if (ev.event === 'issue_comment' && ev.action === 'deleted') {
      // A deletion carries no body and cannot be addressed; report it so the adapter can reconcile.
      trigger = false
    }
    const url = ev.event === 'issue_comment' && ev.comment_id != null
      ? `https://github.com/${cfg.repo}/issues/${cfg.issue}#issuecomment-${ev.comment_id}`
      : `https://github.com/${cfg.repo}/issues/${cfg.issue}`
    return { id: String(ev.delivery_id ?? `seq:${ev.seq}`), issue: key, actor: String(ev.author), url,
      event: ev.event, action: ev.action ?? null, comment_id: ev.comment_id ?? null, seq: ev.seq, trigger, target }
  }

  // "/bot <name>" targeting: wake this session only when the comment names it, is untargeted, or names a
  // session not currently active on the board (the local transport's isForSession rule). Cached briefly.
  let sessionsCache = { at: 0, names: [] }
  async function activeSessions() {
    if (now() - sessionsCache.at < SESSIONS_TTL_MS) return sessionsCache.names
    try {
      const res = await api('GET', `/api/subscriptions?repo=${encodeURIComponent(cfg.repo)}&issue=${cfg.issue}`, undefined, abort.signal)
      const names = Array.isArray(res?.subscriptions) ? res.subscriptions.map(s => s.session).filter(n => typeof n === 'string') : []
      sessionsCache = { at: now(), names }
    } catch { /* keep the last known set on a transient failure */ }
    return sessionsCache.names
  }

  async function resolveWake(ev) {
    const wake = toWake(ev)
    if (!wake || !wake.target || wake.target === cfg.name) return wake
    const sessions = await activeSessions()
    return isForSession({ target: wake.target }, cfg.name, sessions) ? wake : null
  }

  async function query(since, timeout) {
    // Fetch every comment/issue event for this board; the allowlist is enforced in toWake (case-insensitively),
    // so a mixed-case or runtime-changed login is never lost to a server-side exact-match filter.
    const { events, next } = await api('POST', '/api/events/query', {
      since, timeout, limit,
      filter: { repo: cfg.repo, issue: cfg.issue, event: ['issue_comment', 'issues'] },
    }, abort.signal)
    if (!Array.isArray(events) || !Number.isSafeInteger(next) || next < since || events.some(e => !Number.isSafeInteger(e.seq) || e.seq > next)) {
      throw new Error('invalid hub events response')
    }
    return { events, next }
  }

  const sleep = ms => new Promise(resolve => {
    if (abort.signal.aborted) return resolve()
    const t = setTimeout(done, ms)
    function done() { clearTimeout(t); abort.signal.removeEventListener('abort', done); resolve() }
    abort.signal.addEventListener('abort', done, { once: true })
  })

  async function loop() {
    while (!closed) {
      try {
        if (!registered || now() - lastHeartbeat > HEARTBEAT_MS) await register()
        const { events, next } = await query(seq, cfg.pollSeconds)
        for (const ev of events) {
          if (closed) return
          if (ev.seq <= seq) continue
          const wake = await resolveWake(ev)
          if (wake) await onEvent(wake) // rejects -> caught below; cursor stays so this event is retried
          seq = ev.seq
          writeCursor()
        }
        if (next > seq) { seq = next; writeCursor() }
        connected = true
        backoff = BACKOFF_START_MS
        if (!events.length) await sleep(25) // guard a non-long-polling server spinning on empty queries
      } catch (e) {
        if (closed) return
        connected = false
        report(e)
        await sleep(backoff)
        backoff = clamp(backoff * 2, BACKOFF_START_MS, BACKOFF_MAX_MS)
      }
    }
  }

  // Baseline: with no resumable cursor, start from the server's current cursor so old events are never
  // replayed as new work. A resumed session (same id/board/mode) keeps its cursor and catches up.
  const resumed = readCursor()
  seq = resumed ?? (await api('GET', '/api/cursor')).seq
  if (!Number.isSafeInteger(seq) || seq < 0) throw new Error('invalid hub baseline cursor')
  writeCursor() // pin the baseline before the first poll, so a crash cannot replay history

  let loopPromise = loop()
  const settled = () => loopPromise.catch(() => {})

  return {
    async close() {
      if (closed) return settled()
      closed = true
      abort.abort()
      await settled()
      await unregister()
    },
    getStatus() {
      return { transport: 'hub', issue: key, name: cfg.name, mode: cfg.mode, connected, registered, cursor: seq }
    },
  }
}
