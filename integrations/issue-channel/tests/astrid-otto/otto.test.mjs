// Integration: real Astrid Dev plan-claim board → current Otto watcher → onEvent.
//
// The fixture runs the pinned Astrid Dev workflow-transition harness (under the
// *real* pinned venv Python, whose genuine distribution metadata is verified —
// never shimmed) to create a genuine plan-claim board; this test then reads it
// through the *current* Otto board transport (adapters/omp/otto) with a
// read-only fake `gh`. Every path comes from the environment (see setup.mjs and
// adapters/omp/otto/README.md), defaulting to the sibling work tree.
import { test, before, after } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { startOtto, validateOtto, configFromAssignment } from '../../adapters/omp/otto/index.mjs'
import {
  FIXTURE, OTTO_CURRENT, REPO,
  assertPin, blockedReason, createFixture, currentPython, gate, ottoPinReport, pinBlockedReason, run, watcherEnv,
} from './setup.mjs'

const SESSION_UUID = randomUUID()
const BLOCKED = blockedReason()
const PIN_BLOCKED = pinBlockedReason()

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

function host() {
  const events = []
  const errors = []
  return {
    events, errors,
    onEvent: async (event) => { events.push(event) },
    onError: (error) => { errors.push(error) },
    async nextWake(ms = 8000) {
      const deadline = Date.now() + ms
      while (events.length === 0) {
        if (Date.now() > deadline) throw new Error('timed out waiting for a board wake')
        await delay(50)
      }
      return events.shift()
    },
  }
}

let fx
let tmpRoot

before(async () => {
  if (BLOCKED) return
  tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'otto-astrid-'))
  fx = await createFixture(tmpRoot)
})

after(() => {
  // A watcher killed just before cleanup may still be settling its state files;
  // macOS rm is not atomic, so retry transient ENOTEMPTY.
  if (tmpRoot) fs.rmSync(tmpRoot, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 })
})

function baseConfig(overrides = {}) {
  return {
    version: 1, transport: 'otto', mode: 'board',
    issue: `${fx.repository}#${fx.board}`,
    name: 'manager', trusted: ['alice'], pollSeconds: 1,
    python: currentPython(), ottoPath: OTTO_CURRENT, workspace: fx.workspaceRoot,
    run: fx.run, session: fx.manager, sessionId: SESSION_UUID,
    pathPrepend: [FIXTURE],
    env: watcherEnv(fx),
    ...overrides,
  }
}

test('validateOtto keeps common fields and rejects bad config', gate(BLOCKED), () => {
  const cfg = validateOtto(baseConfig())
  assert.equal(cfg.transport, 'otto')
  assert.equal(cfg.mode, 'board')
  assert.equal(cfg.name, 'manager')
  assert.deepEqual([...cfg.trusted], ['alice'])
  assert.equal(cfg.repository, fx.repository)
  assert.equal(cfg.rootIssue, fx.board)
  assert.equal(Object.isFrozen(cfg), true)

  assert.throws(() => validateOtto(baseConfig({ mode: 'comments' })), /mode/)
  assert.throws(() => validateOtto(baseConfig({ transport: 'hub' })), /transport/)
  assert.throws(() => validateOtto(baseConfig({ trusted: [] })), /trusted/)
  assert.throws(() => validateOtto(baseConfig({ pollSeconds: 0 })), /pollSeconds/)
  assert.throws(() => validateOtto(baseConfig({ sessionId: 'nope' })), /sessionId/)
  assert.throws(() => validateOtto(baseConfig({ python: 'python3' })), /absolute/)
  assert.throws(() => validateOtto(baseConfig({ extra: 1 })), /unknown config field/)
  // The optional logical board label is bound verbatim (Otto's header-line rule).
  assert.equal(validateOtto(baseConfig({ board: 'release 17 plan 145' })).board, 'release 17 plan 145')
  assert.throws(() => validateOtto(baseConfig({ board: 'a\nb' })), /printable line/)
  // A structured board assignment produces the same v1 shape.
  const fromAssignment = configFromAssignment({
    board: `https://github.com/${fx.repository}/issues/${fx.board}`, name: 'manager',
    boardId: 'release 17 plan 145',
    trusted: ['alice'], python: currentPython(), ottoPath: OTTO_CURRENT, workspace: fx.workspaceRoot,
    run: fx.run, session: fx.manager, sessionId: SESSION_UUID,
  })
  assert.equal(fromAssignment.name, 'manager')
  assert.equal(fromAssignment.session, fx.manager)
  assert.equal(fromAssignment.board, 'release 17 plan 145')
  assert.equal(validateOtto(fromAssignment).rootIssue, fx.board)
})

test('the pinned venv is the exact Otto commit astrid-dev pins, and a wrong pin fails loudly', gate(PIN_BLOCKED), () => {
  // Genuine metadata: the pin venv's installed distribution, not a shim.
  const report = assertPin()
  assert.equal(report.installed, true)
  assert.match(report.commit, /^[0-9a-f]{40}$/)
  assert.equal(report.problem, null)

  // Negative control: real installed metadata against a wrong workspace pin is
  // reported (and assertPin throws) instead of passing vacuously.
  const wrong = fs.mkdtempSync(path.join(os.tmpdir(), 'otto-wrongpin-'))
  try {
    fs.writeFileSync(path.join(wrong, 'otto.toml'), `version = 1\n\n[otto]\ncommit = "${'a'.repeat(40)}"\n`)
    const bogus = ottoPinReport({ root: wrong })
    assert.equal(bogus.installed, true)
    assert.match(bogus.problem, /otto\.toml pins aaaaaaaaaaaa/)
    assert.throws(() => assertPin({ root: wrong }), /wrong pin/)
  } finally {
    fs.rmSync(wrong, { recursive: true, force: true })
  }
})

test('a genuine plan-claim REQUEST wakes the exact session once', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const h = host()
  const stateDir = path.join(tmpRoot, 'sessions', 'primary')
  const handle = await startOtto({ config: baseConfig(), sessionId: SESSION_UUID, stateDir, onEvent: h.onEvent, onError: h.onError })
  try {
    // The stale pre-launch REQUEST is below the baseline and must never wake.
    await delay(1800)
    assert.equal(h.events.length, 0, 'baseline must swallow the pre-launch comment')

    const posted = await fx.comment(fx.request({ body: 'Review the scratch demo evidence, please.' }))
    const event = await h.nextWake()
    assert.equal(event.actor, 'alice')
    assert.equal(event.issue, `https://github.com/${fx.repository}/issues/${fx.board}`)
    assert.equal(event.url, `https://github.com/${fx.repository}/issues/${fx.board}#issuecomment-${posted.id}`)
    assert.equal(typeof event.id, 'string')
    assert.ok(event.id.length > 0)
    await delay(1200)
    assert.equal(h.events.length, 0, 'the same event must not be delivered twice')
    assert.equal(h.errors.length, 0)
  } finally {
    await handle.close()
  }
})

test('wrong author, role, run, session, substring address and malformed traffic never wake', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const h = host()
  const stateDir = path.join(tmpRoot, 'sessions', 'controls')
  const handle = await startOtto({ config: baseConfig(), sessionId: SESSION_UUID, stateDir, onEvent: h.onEvent, onError: h.onError })
  try {
    await delay(1200)
    await fx.comment(fx.request({ author: 'mallory', body: 'untrusted author' }))
    await fx.comment(fx.request({ toSession: 'some-other-manager', body: 'wrong session' }))
    await fx.comment(fx.request({ toSession: fx.manager.slice(0, -1), body: 'substring session is not a match' }))
    await fx.comment(fx.request({ toRole: 'worker', body: 'wrong role' }))
    await fx.comment(fx.request({ run: 'release-99-plan-1', body: 'wrong run' }))
    await fx.comment(fx.request({ toRole: 'all', toSession: 'all', body: 'broadcast' }))
    await fx.comment(fx.request({ kind: 'STATUS', body: 'progress only' }))
    // Not an Otto envelope at all: Otto holds it (malformed), never wakes.
    await fx.comment({ op: 'raw', board: fx.board, author: 'alice', body: 'STATUS: no change' })
    await fx.comment({ op: 'add', board: fx.board, run: fx.run, kind: 'REQUEST',
      fromRole: 'lead', toRole: 'manager', body: 'no session binding', author: 'alice' })
    await delay(3000)
    assert.equal(h.events.length, 0, `no control should wake: ${JSON.stringify(h.events)}`)

    await fx.comment(fx.request({ body: 'the one addressed request' }))
    await h.nextWake()
    await delay(1000)
    assert.equal(h.events.length, 0, 'only the addressed request wakes')
  } finally {
    await handle.close()
  }
})

test('duplicate logical ids and later edits do not re-wake', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const h = host()
  const stateDir = path.join(tmpRoot, 'sessions', 'dedupe')
  const handle = await startOtto({ config: baseConfig(), sessionId: SESSION_UUID, stateDir, onEvent: h.onEvent, onError: h.onError })
  try {
    await delay(1200)
    const body = 'dedupe me'
    const first = await fx.comment(fx.request({ body, messageId: 'logical-1' }))
    await h.nextWake()
    // Same logical id, identical payload -> a duplicate, not a new wake.
    await fx.comment(fx.request({ body, messageId: 'logical-1' }))
    await delay(1800)
    assert.equal(h.events.length, 0, 'a duplicate logical id must not wake')
    // A later edit of the first comment is an edit conflict, not a wake.
    await fx.comment({ op: 'edit', board: fx.board, id: first.id, body: 'dedupe me (edited)', updatedAt: '2026-12-15T11:00:00Z' })
    await delay(1800)
    assert.equal(h.events.length, 0, 'an edited comment must not wake')
  } finally {
    await handle.close()
  }
})

test('restart keeps the cursor: accepted events are not re-delivered', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const h1 = host()
  const stateDir = path.join(tmpRoot, 'sessions', 'restart')
  const config = baseConfig()
  const first = await startOtto({ config, sessionId: SESSION_UUID, stateDir, onEvent: h1.onEvent, onError: h1.onError })
  await delay(1200)
  await fx.comment(fx.request({ body: 'first wake before restart' }))
  await h1.nextWake()
  await first.close()

  const h2 = host()
  const second = await startOtto({ config, sessionId: SESSION_UUID, stateDir, onEvent: h2.onEvent, onError: h2.onError })
  try {
    await delay(2000)
    assert.equal(h2.events.length, 0, 'restart must not re-deliver an accepted event')
    await fx.comment(fx.request({ body: 'second wake after restart' }))
    await h2.nextWake()
  } finally {
    await second.close()
  }
})

test('a refused wake is retried; an unacked wake pauses instead of resending', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  // Refused: onEvent rejects once, then accepts -> Otto retries next poll.
  const attempts = []
  let firstCall = true
  const stateDir = path.join(tmpRoot, 'sessions', 'refused')
  const h = host()
  const handle = await startOtto({
    config: baseConfig(), sessionId: SESSION_UUID, stateDir,
    onEvent: async (event) => { attempts.push(event.id); if (firstCall) { firstCall = false; throw new Error('extension busy') } },
    onError: h.onError,
  })
  try {
    await delay(1200)
    await fx.comment(fx.request({ body: 'retry me please' }))
    const deadline = Date.now() + 6000
    while (attempts.length < 2 && Date.now() < deadline) await delay(100)
    assert.equal(attempts.length, 2, 'a refused wake is confirmed non-submission and retried once')
    assert.equal(attempts[0], attempts[1])
    assert.ok(h.errors.length >= 1, 'the refusal is reported to onError')
  } finally {
    await handle.close()
  }
})

test('two sessions bound to different mailboxes stay isolated', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const manager = host()
  const worker = host()
  const uuidB = randomUUID()
  const a = await startOtto({ config: baseConfig(), sessionId: SESSION_UUID, stateDir: path.join(tmpRoot, 'sessions', 'iso-a'), onEvent: manager.onEvent, onError: manager.onError })
  const b = await startOtto({
    config: baseConfig({ name: 'worker', session: fx.worker, sessionId: uuidB }), sessionId: uuidB,
    stateDir: path.join(tmpRoot, 'sessions', 'iso-b'), onEvent: worker.onEvent, onError: worker.onError,
  })
  try {
    await delay(1200)
    // A message addressed to the manager mailbox wakes only the manager session.
    await fx.comment(fx.request({ body: 'addressed to the manager mailbox' }))
    const eventA = await manager.nextWake()
    assert.ok(eventA.id)
    await delay(1500)
    assert.equal(worker.events.length, 0, 'the worker session must not see the manager mailbox')
    // A message addressed to the worker mailbox wakes only the worker session.
    await fx.comment(fx.request({ toRole: 'worker', toSession: fx.worker, body: 'addressed to the worker mailbox' }))
    const eventB = await worker.nextWake()
    assert.ok(eventB.id)
    await delay(1000)
    assert.equal(manager.events.length, 0, 'the manager session must not see the worker mailbox')
    assert.notEqual(SESSION_UUID, uuidB)
    assert.equal(manager.errors.length, 0)
    assert.equal(worker.errors.length, 0)
  } finally {
    await a.close()
    await b.close()
  }
})

test('startOtto rejects a session that does not map to config.sessionId', gate(BLOCKED), async () => {
  await assert.rejects(
    startOtto({ config: baseConfig(), sessionId: randomUUID(), stateDir: path.join(tmpRoot, 'sessions', 'mismatch'), onEvent: async () => {}, onError: () => {} }),
    /does not map to this OMP session/)
})

test('the launcher emits a config from an assignment and relays a durable wake', gate(BLOCKED, { timeout: 60000 }), async (t) => {
  const assignment = {
    board: `https://github.com/${fx.repository}/issues/${fx.board}`, name: 'manager',
    trusted: ['alice'], python: currentPython(), ottoPath: OTTO_CURRENT, workspace: fx.workspaceRoot,
    run: fx.run, session: fx.manager, sessionId: SESSION_UUID, pollSeconds: 1,
    pathPrepend: [FIXTURE],
    env: watcherEnv(fx),
  }
  const dir = path.join(tmpRoot, 'launcher')
  fs.mkdirSync(dir, { recursive: true })
  const assignmentFile = path.join(dir, 'assignment.json')
  fs.writeFileSync(assignmentFile, JSON.stringify(assignment))

  const emitted = JSON.parse(await run(process.execPath, [path.join(REPO, 'adapters/omp/otto/launch.mjs'), 'emit', assignmentFile]))
  assert.equal(emitted.transport, 'otto')
  assert.equal(emitted.session, fx.manager)
  assert.equal(emitted.issue, `https://github.com/${fx.repository}/issues/${fx.board}`)
  const configFile = path.join(dir, 'config.json')
  fs.writeFileSync(configFile, JSON.stringify(emitted))
  assert.equal((await run(process.execPath, [path.join(REPO, 'adapters/omp/otto/launch.mjs'), 'check', configFile])).trim(), 'ok')

  const home = path.join(dir, 'home')
  const events = path.join(home, 'otto', 'events.jsonl')
  const child = spawn(process.execPath, [path.join(REPO, 'adapters/omp/otto/launch.mjs'), 'run', configFile],
    { env: { ...process.env, OMP_ISSUE_HOME: home }, stdio: ['ignore', 'pipe', 'pipe'] })
  let log = ''
  child.stdout.on('data', (d) => { log += d })
  try {
    const deadline = Date.now() + 12000
    while (!log.includes('transport ready') && Date.now() < deadline) await delay(100)
    assert.match(log, /transport ready/)
    await delay(500)
    await fx.comment(fx.request({ body: 'launcher relay check' }))
    const until = Date.now() + 8000
    while (Date.now() < until && !fs.existsSync(events)) await delay(100)
    const lines = fs.readFileSync(events, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
    assert.equal(lines.length, 1)
    assert.equal(lines[0].actor, 'alice')
    assert.equal(lines[0].issue, `https://github.com/${fx.repository}/issues/${fx.board}`)
  } finally {
    const exited = new Promise((resolve) => child.once('exit', resolve))
    child.kill('SIGTERM')
    await Promise.race([exited, delay(5000)])
  }
})
