// Optional "otto" board transport for OMP issue subscriptions.
//
// startOtto({ config, sessionId, stateDir, onEvent, onError }) starts one
// real Otto board watcher (a separate Python process importing the configured
// current-Otto checkout) for exactly one native OMP session, relays each
// eligible board wake to onEvent, and returns { close }.
//
// Honest scope, by design:
//   - The watcher only READS GitHub through `gh api` GETs; this module never
//     writes to GitHub and never launches a controller or RPC supervisor.
//   - A board wake is a pointer to an event, not an instruction. onEvent
//     receives identity/location only; message bodies are never executed.
//   - onEvent MUST durably enqueue before it resolves. This module records the
//     receipt it is given, acks the watcher, and reconciles from that ledger on
//     restart; an unacked or ambiguous wake pauses (Otto reports a next mover)
//     instead of being blind-resent.
import { createHash, randomUUID } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { spawn } from 'node:child_process'
import readline from 'node:readline'

export const PROTOCOL_VERSION = 1
export const TRANSPORT = 'otto'
export const MODE = 'board'
export const WATCHER = fileURLToPath(new URL('./otto_watcher.py', import.meta.url))

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$/
const REPOSITORY = /^[A-Za-z0-9][A-Za-z0-9-]*\/[A-Za-z0-9_.-]+$/
const TOKEN = /^[^\s:#]+$/
// Otto validates a logical board label with ``_validate_header_value``: any
// non-empty single printable line, spaces allowed (Astrid writes e.g.
// "release 17 plan 145"). Matching that keeps the label bindable verbatim.
const LINE = /^[^\x00-\x1f\x7f]+$/

// Common config v1 fields this transport keeps, and the otto-specific fields
// it validates. Anything else is rejected so a misconfiguration fails loudly.
const COMMON = ['version', 'transport', 'mode', 'issue', 'name', 'trusted', 'pollSeconds']
const OTTO_FIELDS = ['python', 'ottoPath', 'workspace', 'run', 'session', 'sessionId', 'board',
  'actionableTypes', 'ackTimeoutSeconds', 'startupTimeoutSeconds', 'baseline', 'env', 'pathPrepend']
// `repository`/`rootIssue` are derived from `issue`; they are accepted back so
// a normalized config from validateOtto can be re-validated (idempotent).
const KNOWN = new Set([...COMMON, ...OTTO_FIELDS, 'repository', 'rootIssue'])

class ConfigError extends Error {}

function fail(message) { throw new ConfigError(message) }

function isPlainObject(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Parse an issue reference (owner/repo#N or a github.com issue URL) to its parts. */
export function parseIssue(value) {
  if (typeof value !== 'string') fail('issue must be a string')
  const text = value.trim()
  const gh = text.match(/^([\w.-]+\/[\w.-]+)#([1-9]\d*)$/) ??
    text.match(/^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/([1-9]\d*)(?:[/?#].*)?$/)
  if (!gh) fail(`issue ${JSON.stringify(value)} is neither owner/repo#N nor a github.com issue URL`)
  if (!REPOSITORY.test(gh[1])) fail(`issue repository ${gh[1]} is not owner/repo`)
  return { repository: gh[1], rootIssue: Number(gh[2]) }
}

function requireAbsolute(value, field) {
  if (typeof value !== 'string' || !value || value !== value.trim() || !path.isAbsolute(value)) {
    fail(`${field} must be a non-empty absolute path`)
  }
  return value
}

function requireToken(value, field) {
  if (typeof value !== 'string' || !value || value !== value.trim() || !TOKEN.test(value)) {
    fail(`${field} must be a non-empty single token without whitespace, ':' or '#'`)
  }
  return value
}

function requireLine(value, field) {
  if (typeof value !== 'string' || !value || value !== value.trim() || !LINE.test(value)) {
    fail(`${field} must be a non-empty single printable line`)
  }
  return value
}

function requireLogins(value) {
  if (!Array.isArray(value) || value.length === 0) fail('trusted must be a non-empty array of GitHub logins')
  const seen = new Set()
  for (const login of value) {
    if (typeof login !== 'string' || !LOGIN.test(login)) fail(`trusted entry ${JSON.stringify(login)} is not a GitHub login`)
    if (seen.has(login)) fail(`trusted entry ${login} is duplicated`)
    seen.add(login)
  }
  return Object.freeze([...value])
}

function requireInt(value, field, min, max, fallback) {
  const n = value === undefined ? fallback : value
  if (!Number.isInteger(n) || n < min || n > max) fail(`${field} must be an integer in ${min}..${max}`)
  return n
}

function requireStringMap(value, field) {
  if (value === undefined) return Object.freeze({})
  if (!isPlainObject(value)) fail(`${field} must be an object of string values`)
  const out = {}
  for (const [k, v] of Object.entries(value)) {
    if (typeof k !== 'string' || !k || typeof v !== 'string') fail(`${field} entries must map strings to strings`)
    out[k] = v
  }
  return Object.freeze(out)
}

/**
 * Validate and normalize an otto board config synchronously.
 * Throws ConfigError (a TypeError-like Error) on any invalid field and
 * returns a frozen object keeping the common OMP-SPEC v1 fields.
 */
export function validateOtto(config) {
  if (!isPlainObject(config)) fail('config must be a JSON object')
  for (const key of Object.keys(config)) {
    if (!KNOWN.has(key)) fail(`unknown config field ${JSON.stringify(key)}`)
  }
  if (config.version !== 1) fail('version must be the integer 1')
  if (config.transport !== TRANSPORT) fail(`transport must be ${JSON.stringify(TRANSPORT)}`)
  if (config.mode !== MODE) fail(`mode must be ${JSON.stringify(MODE)} for the otto transport`)
  const { repository, rootIssue } = parseIssue(config.issue)
  if (config.repository !== undefined && config.repository !== repository) {
    fail('repository does not match the issue reference')
  }
  if (config.rootIssue !== undefined && config.rootIssue !== rootIssue) {
    fail('rootIssue does not match the issue reference')
  }
  const name = requireToken(config.name, 'name')
  const run = requireToken(config.run, 'run')
  const session = requireToken(config.session, 'session')
  if (typeof config.sessionId !== 'string' || !UUID.test(config.sessionId)) {
    fail('sessionId must be the native OMP session UUID')
  }
  const trusted = requireLogins(config.trusted)
  const pollSeconds = requireInt(config.pollSeconds, 'pollSeconds', 1, 86400)
  const python = requireAbsolute(config.python, 'python')
  const ottoPath = requireAbsolute(config.ottoPath, 'ottoPath')
  const workspace = requireAbsolute(config.workspace, 'workspace')
  let board = null
  if (config.board != null) board = requireLine(config.board, 'board')
  let actionableTypes = null
  if (config.actionableTypes != null) {
    if (!Array.isArray(config.actionableTypes) || config.actionableTypes.length === 0) {
      fail('actionableTypes must be a non-empty array of board type names')
    }
    actionableTypes = Object.freeze(config.actionableTypes.map((t) => requireToken(t, 'actionableTypes entry')))
  }
  let pathPrepend = null
  if (config.pathPrepend != null) {
    if (!Array.isArray(config.pathPrepend)) fail('pathPrepend must be an array of absolute directories')
    pathPrepend = Object.freeze(config.pathPrepend.map((p) => requireAbsolute(p, 'pathPrepend entry')))
  }
  if (config.baseline != null && typeof config.baseline !== 'boolean') fail('baseline must be a boolean')
  const env = requireStringMap(config.env, 'env')
  if (env && Object.hasOwn(env, 'OTTO_BOARD_RECEIPTS')) {
    fail('OTTO_BOARD_RECEIPTS must be set by the watcher host')
  }

  return Object.freeze({
    version: 1,
    transport: TRANSPORT,
    mode: MODE,
    issue: config.issue,
    name,
    trusted,
    pollSeconds,
    repository,
    rootIssue,
    run,
    session,
    sessionId: config.sessionId,
    python,
    ottoPath,
    workspace,
    board,
    actionableTypes,
    pathPrepend,
    env,
    ackTimeoutSeconds: requireInt(config.ackTimeoutSeconds, 'ackTimeoutSeconds', 1, 3600, 60),
    startupTimeoutSeconds: requireInt(config.startupTimeoutSeconds, 'startupTimeoutSeconds', 1, 600, 30),
    baseline: config.baseline == null ? true : config.baseline,
  })
}

/**
 * Build a validated otto config from a structured board assignment.
 * An assignment names the canonical board and the exact run/role/session the
 * board addresses, plus the local interpreter/checkout. `assignment` may also
 * carry ready-made `actionableTypes`, `pollSeconds`, `env` and `pathPrepend`.
 */
export function configFromAssignment(assignment) {
  if (!isPlainObject(assignment)) fail('assignment must be a JSON object')
  const config = {
    version: 1,
    transport: TRANSPORT,
    mode: MODE,
    issue: assignment.board,
    name: assignment.name,
    trusted: assignment.trusted,
    pollSeconds: assignment.pollSeconds === undefined ? 30 : assignment.pollSeconds,
    python: assignment.python,
    ottoPath: assignment.ottoPath,
    workspace: assignment.workspace,
    run: assignment.run,
    session: assignment.session,
    sessionId: assignment.sessionId,
    board: assignment.boardId,
    actionableTypes: assignment.actionableTypes,
    ackTimeoutSeconds: assignment.ackTimeoutSeconds,
    startupTimeoutSeconds: assignment.startupTimeoutSeconds,
    baseline: assignment.baseline,
    env: assignment.env,
    pathPrepend: assignment.pathPrepend,
  }
  // Validate, then return the v1 config itself (not the normalized view), so
  // `emit` writes a file that `run`/`check` accept unchanged.
  validateOtto(config)
  return Object.freeze(config)
}

function atomicJson(file, value) {
  const temp = `${file}.${process.pid}.${randomUUID()}.tmp`
  const data = JSON.stringify(value, null, 2)
  let fd
  try {
    fd = fs.openSync(temp, 'w', 0o600)
    fs.writeFileSync(fd, data)
    fs.fsyncSync(fd)
    fs.closeSync(fd)
    fd = undefined
    fs.renameSync(temp, file)
    const dir = fs.openSync(path.dirname(file), 'r')
    try { fs.fsyncSync(dir) } finally { fs.closeSync(dir) }
  } finally {
    if (fd !== undefined) { try { fs.closeSync(fd) } catch { /* ignore */ } }
    try { fs.unlinkSync(temp) } catch { /* ignore */ }
  }
}

function eventReceipt(sessionId, id, digest) {
  return createHash('sha256').update(JSON.stringify([sessionId, id, digest])).digest('hex')
}

// The routing labels Otto parsed for a board message (its ``_classify`` output).
// The extension owns trust/eligibility and needs the exact run/role/session the
// message was addressed to — on a shared GitHub account the author is not a
// session identity. These are Otto's own parsed fields, relayed verbatim.
const ADDRESS_FIELDS = ['run', 'from', 'fromSession', 'to', 'toSession', 'messageType', 'replyTo']

function addressOf(meta) {
  if (!isPlainObject(meta)) return null
  const address = {}
  for (const field of ADDRESS_FIELDS) {
    address[field] = typeof meta[field] === 'string' ? meta[field] : null
  }
  return address
}

/** Durable per-session receipt/provenance ledger for the transport. */
class Ledger {
  constructor(file, sessionId) {
    this.file = file
    this.sessionId = sessionId
    this.entries = new Map()
    this.#load()
  }

  #load() {
    try {
      const parsed = JSON.parse(fs.readFileSync(this.file, 'utf8'))
      if (parsed.version !== 1 || parsed.sessionId !== this.sessionId || !isPlainObject(parsed.receipts)) {
        throw new Error('Invalid otto receipt ledger or session identity')
      }
      for (const [id, entry] of Object.entries(parsed.receipts)) {
        if (typeof id !== 'string' || !isPlainObject(entry) || typeof entry.receipt !== 'string') {
          throw new Error('Invalid otto receipt entry')
        }
        this.entries.set(id, entry)
      }
    } catch (e) {
      if (e.code !== 'ENOENT') throw new Error(`Cannot restore otto ledger ${this.file}: ${e.message}`)
      this.#save()
    }
  }

  #save() {
    atomicJson(this.file, { version: 1, sessionId: this.sessionId, receipts: Object.fromEntries(this.entries) })
  }

  get(id) { return this.entries.get(id) }

  record(id, entry) { this.entries.set(id, entry); this.#save() }
}

function exitWithin(child, ms) {
  return new Promise((resolve) => {
    let done = false
    const finish = () => { if (!done) { done = true; resolve() } }
    child.once('exit', finish)
    const timer = setTimeout(() => {
      try { child.kill('SIGKILL') } catch { /* already gone */ }
      finish()
    }, ms)
    timer.unref()
  })
}

/**
 * Start the otto board transport for one OMP session.
 *
 * @param {object} args
 * @param {object} args.config  validated with validateOtto
 * @param {string} args.sessionId  the native OMP session UUID this transport serves
 * @param {string} args.stateDir  the session's private directory
 * @param {(event: {id:string,issue:string,actor:string,url:string}) => Promise<void>} args.onEvent
 * @param {(error: Error) => void} [args.onError]
 * @returns {Promise<{close: () => Promise<void>}>}
 */
export async function startOtto({ config, sessionId, stateDir, onEvent, onError } = {}) {
  const cfg = validateOtto(config)
  if (Object.hasOwn(process.env, 'OTTO_BOARD_RECEIPTS') &&
      (Object.keys(cfg.env ?? {}).length || cfg.pathPrepend?.length)) {
    fail('Receipt-verifying watchers require the host environment and executable search path')
  }
  if (typeof sessionId !== 'string' || !UUID.test(sessionId)) {
    fail('sessionId must be the native OMP session UUID')
  }
  if (cfg.sessionId !== sessionId) {
    fail(`config.sessionId ${cfg.sessionId} does not map to this OMP session ${sessionId}`)
  }
  requireAbsolute(stateDir, 'stateDir')
  if (typeof onEvent !== 'function') fail('onEvent must be a function')
  const report = typeof onError === 'function' ? onError : () => {}

  const privateDir = path.join(stateDir, 'otto')
  fs.mkdirSync(privateDir, { recursive: true, mode: 0o700 })
  const configFile = path.join(privateDir, 'watcher.json')
  atomicJson(configFile, {
    repository: cfg.repository, rootIssue: cfg.rootIssue, run: cfg.run, name: cfg.name,
    session: cfg.session, sessionId: cfg.sessionId, board: cfg.board, workspace: cfg.workspace,
    ottoPath: cfg.ottoPath, trusted: cfg.trusted, pollSeconds: cfg.pollSeconds,
    actionableTypes: cfg.actionableTypes, ackTimeoutSeconds: cfg.ackTimeoutSeconds,
    baseline: cfg.baseline, stateDir: privateDir,
  })

  const ledger = new Ledger(path.join(privateDir, 'receipts.json'), cfg.sessionId)

  const env = { ...process.env, ...cfg.env, PYTHONDONTWRITEBYTECODE: '1', OTTO_OMP_CONFIG: configFile }
  if (cfg.pathPrepend) {
    env.PATH = [...cfg.pathPrepend, env.PATH ?? ''].join(path.delimiter)
  }
  const child = spawn(cfg.python, ['-B', WATCHER], {
    cwd: cfg.workspace, env, stdio: ['pipe', 'pipe', 'pipe'],
  })
  // A closed watcher pipe surfaces asynchronously; unsurprising EPIPE on
  // shutdown must not crash the host.
  child.stdin.on('error', () => {})
  child.stdout.on('error', () => {})
  child.on('error', () => {})

  let closed = false
  let startupSettled = false
  let settleReady = () => {}
  let stderrTail = ''
  let lastError = ''
  child.stderr.on('data', (chunk) => {
    stderrTail = (stderrTail + chunk.toString()).slice(-4000)
  })

  const diagnostics = () => lastError || stderrTail.trim()
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      startupSettled = true
      try { child.kill('SIGTERM') } catch { /* ignore */ }
      reject(new Error(`otto watcher did not become ready within ${cfg.startupTimeoutSeconds}s${diagnostics() ? `: ${diagnostics()}` : ''}`))
    }, cfg.startupTimeoutSeconds * 1000)
    timer.unref()
    const settle = (fn, arg) => { if (!startupSettled) { startupSettled = true; clearTimeout(timer); fn(arg) } }
    settleReady = () => settle(resolve)
    child.once('error', (err) => settle(reject, new Error(`otto watcher failed to spawn: ${err.message}`)))
    child.once('exit', (code, signal) => {
      if (!startupSettled) settle(reject, new Error(`otto watcher exited before ready (code ${code}, signal ${signal})${diagnostics() ? `: ${diagnostics()}` : ''}`))
    })
  })

  function reply(obj) {
    try { child.stdin.write(JSON.stringify({ v: PROTOCOL_VERSION, ...obj }) + '\n') } catch { /* pipe closed */ }
  }

  async function handleWake(message) {
    const event = message?.event
    if (!isPlainObject(event) || typeof event.id !== 'string' || !event.id) {
      report(new Error('otto watcher sent a malformed wake'))
      return
    }
    const digest = typeof message?.meta?.digest === 'string' ? message.meta.digest : ''
    const prior = ledger.get(event.id)
    if (prior) { reply({ op: 'ack', id: event.id, ok: true, receipt: prior.receipt }); return }
    try {
      await onEvent({ id: event.id, issue: event.issue, actor: event.actor, url: event.url, address: addressOf(message?.meta) })
    } catch (err) {
      report(err instanceof Error ? err : new Error(`onEvent rejected: ${String(err)}`))
      reply({ op: 'ack', id: event.id, ok: false, reason: 'extension rejected the wake' })
      return
    }
    const receipt = eventReceipt(cfg.sessionId, event.id, digest)
    ledger.record(event.id, { receipt, issue: event.issue, actor: event.actor, url: event.url, at: new Date().toISOString() })
    reply({ op: 'ack', id: event.id, ok: true, receipt })
  }

  function handleReconcile(message) {
    const id = message?.id
    const prior = typeof id === 'string' ? ledger.get(id) : undefined
    if (prior) reply({ op: 'receipt', id, status: 'woken', receipt: prior.receipt })
    else reply({ op: 'receipt', id, status: 'unknown', reason: 'no accepted receipt in the transport ledger' })
  }

  const rl = readline.createInterface({ input: child.stdout })
  const consuming = (async () => {
    for await (const line of rl) {
      const text = line.trim()
      if (!text) continue
      let message
      try { message = JSON.parse(text) } catch { report(new Error('otto watcher emitted non-JSON output')); continue }
      if (message.v !== PROTOCOL_VERSION) { report(new Error('otto watcher used an unknown protocol version')); continue }
      if (message.type === 'ready') settleReady()
      else if (message.type === 'status') { /* informational poll summary */ }
      else if (message.type === 'wake') await handleWake(message)
      else if (message.type === 'reconcile') handleReconcile(message)
      else if (message.type === 'error') {
        lastError = message.message || 'otto watcher error'
        const err = new Error(lastError)
        report(err)
        if (message.fatal && !startupSettled) { startupSettled = true; throw err }
      }
    }
  })().catch((err) => { report(err instanceof Error ? err : new Error(String(err))) })

  try {
    await ready
  } catch (err) {
    closed = true
    try { child.kill('SIGKILL') } catch { /* ignore */ }
    await consuming
    throw err
  }

  async function close() {
    if (closed) return
    closed = true
    try { child.stdin.write(JSON.stringify({ v: PROTOCOL_VERSION, op: 'stop' }) + '\n') } catch { /* ignore */ }
    try { child.stdin.end() } catch { /* ignore */ }
    // The reader loop may still be inside onEvent; closing must not wait on it,
    // only on the watcher process actually exiting.
    await Promise.race([exitWithin(child, 3000), consuming])
  }

  return { close }
}
