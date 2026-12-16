// End-to-end acceptance for the required Astrid Dev → Otto → OMP path.
//
// One command proves the whole chain: a *real* Astrid Dev plan-claim fixture
// (run under the pinned venv Python) produces a genuine board; the production
// Astrid launcher (`integrations/astrid/launch.mjs`) builds the private
// `OMP_ISSUE_CONFIG` from that assignment; the extension's `otto` transport
// dynamically imports the *current* Otto checkout (adapters/omp/otto) and
// watches the board; a board REQUEST reaches the correct native OMP session and
// spends exactly one model turn against the deterministic loopback provider.
// Non-addressed, wrong-author/-run/-role/-session and STATUS traffic spends zero.
//
// The OMP host is real (isolated HOME/agent dir, loopback provider, fake gh);
// only GitHub and the model endpoint are simulated. Every path comes from the
// environment (see tests/astrid-otto/setup.mjs); when a prerequisite is absent
// the cases report as BLOCKED rather than passing vacuously.
//
//   OMP_BIN=... tests/omp-e2e/run.sh otto
import { test, before, after } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createHarness, extensionEntry, waitFor } from './lib/harness.mjs'
import { IssueDriver } from './lib/issue-driver.mjs'
import { buildLaunch } from '../../integrations/astrid/launch.mjs'
import {
  FIXTURE, OTTO_CURRENT, blockedReason, boardUrl, createFixture, currentPython, gate, watcherEnv,
} from '../astrid-otto/setup.mjs'

const ENTRY = extensionEntry()
const T = 120_000
// Rollover cases each build a fresh fixture and restart a real host, so they
// get a larger budget than the single-host cases.
const TR = 240_000
const BLOCKED = !ENTRY ? 'BLOCKED: adapters/omp/index.ts is not present' : blockedReason()

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

let fx
let tmpRoot

before(async () => {
  if (BLOCKED) return
  tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-e2e-otto-'))
  fx = await createFixture(tmpRoot)
})

after(() => {
  if (tmpRoot) fs.rmSync(tmpRoot, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 })
})

/**
 * The private `OMP_ISSUE_CONFIG` the production Astrid launcher writes for a
 * board. `buildLaunch` is the launcher's own resolver (no test-only config
 * literal); the fake `gh` is the only thing added here, and it stays a fixture
 * concern — never a production credential.
 */
function launchConfigFor(fixture, overrides = {}) {
  const assignment = {
    board: boardUrl(fixture),
    name: 'manager', run: fixture.run, session: fixture.manager,
    trusted: ['alice'], pollSeconds: 1,
    python: currentPython(), ottoPath: OTTO_CURRENT, workspace: fixture.workspaceRoot,
    ...overrides,
  }
  const home = path.join(fixture.tmpRoot, 'launch-home')
  const plan = buildLaunch({
    board: assignment.board, name: assignment.name, transport: 'otto', mode: 'board',
    trusted: assignment.trusted, pollSeconds: assignment.pollSeconds,
    python: assignment.python, ottoPath: assignment.ottoPath, workspace: assignment.workspace,
    run: assignment.run, session: assignment.session,
    ext: ENTRY, home, configOut: path.join(home, 'omp-issue-config.json'),
  }, { env: process.env })
  return { ...plan.config, pathPrepend: [FIXTURE], env: watcherEnv(fixture) }
}

function launchConfig(overrides = {}) {
  return launchConfigFor(fx, overrides)
}

async function startHost(config = launchConfig(), harnessOptions = {}) {
  const hs = await createHarness(harnessOptions)
  const driver = new IssueDriver(hs, { config, extension: ENTRY })
  driver.start()
  await driver.session.ready()
  return { hs, driver }
}

/** One issue's body from the fixture's fake-GitHub state. */
function issueBody(stateFile, number) {
  const state = JSON.parse(fs.readFileSync(stateFile, 'utf8'))
  return (state.issues ?? []).find((issue) => issue.number === number)?.body ?? ''
}

// Otto verifies a board rollover with exact issue-body markers (its own
// `resolve_segments`); the fixture writes the same literal lines Otto's board
// tests use. The extension must never infer a root from these — it binds to the
// configured root and only carries the verified segment URL in the wake.
const successorMarker = (fixture, segment, board) =>
  `otto-board-continuation: successor=${fixture.repository}#${segment} board=${board} run=${fixture.run}`
const backLink = (fixture, predecessor, board) =>
  `otto-board-continuation: predecessor=${fixture.repository}#${predecessor} board=${board} run=${fixture.run}`

/** A self-contained fixture for rollover cases (its own state dir, cleaned up). */
async function rolloverFixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-e2e-otto-ro-'))
  t.after(() => fs.rmSync(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }))
  return createFixture(root, { verifyPin: false })
}

test('a real plan-claim assignment wakes exactly one native turn carrying the posted event id', gate(BLOCKED, { timeout: T }), async (t) => {
  // The production launcher produced exactly the claimed identity, flat as the
  // extension's own config reader expects (no nested `otto`).
  const config = launchConfig()
  assert.equal(config.transport, 'otto')
  assert.equal(config.mode, 'board')
  assert.equal(config.issue, `${fx.repository}#${fx.board}`)
  assert.equal(config.name, 'manager')
  assert.equal(config.run, fx.run)
  assert.equal(config.session, fx.manager)
  assert.equal('otto' in config, false, 'otto fields are flat, as the extension reads them')

  const { hs, driver } = await startHost(config)
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  const ready = await driver.waitReady({ timeout: 90000 })
  assert.equal(ready.transport, 'otto', 'readiness reports the otto transport')
  assert.equal(ready.issue, `${fx.repository}#${fx.board}`)
  assert.equal(driver.turnCount(), 0, 'attaching/watching alone never spends a turn; the pre-launch REQUEST is below baseline')

  // Mis-targeted / non-actionable traffic must not wake the session.
  await fx.comment(fx.request({ run: 'release-99-plan-1', body: 'wrong run' }))
  await fx.comment(fx.request({ toRole: 'worker', body: 'wrong role' }))
  await fx.comment(fx.request({ toSession: 'some-other-manager', body: 'wrong session' }))
  await fx.comment(fx.request({ author: 'mallory', body: 'untrusted author' }))
  await fx.comment(fx.request({ toRole: 'all', toSession: 'all', body: 'broadcast' }))
  await fx.comment(fx.request({ kind: 'STATUS', body: 'progress only' }))
  await delay(4000)
  assert.equal(driver.turnCount(), 0, 'no control traffic wakes the session')

  // The one addressed REQUEST wakes exactly one turn, carrying its event id.
  const posted = await fx.comment(fx.request({ body: 'Review the scratch demo evidence, please.' }))
  await driver.waitForTurns(1, { timeout: 60000 })
  await delay(2500)
  assert.equal(driver.turnCount(), 1, 'exactly one native turn for one addressed board REQUEST')
  const text = driver.allPromptText()
  assert.ok(text.includes(boardUrl(fx)), 'the wake carries the canonical board URL')
  assert.ok(text.includes(`#issuecomment-${posted.id}`), `the wake carries the posted event identifier (#issuecomment-${posted.id})`)
  assert.ok(text.includes('alice'), 'the wake names the board author')
})

test('an assignment for the wrong run never wakes this board', gate(BLOCKED, { timeout: T }), async (t) => {
  const { hs, driver } = await startHost(launchConfig({ run: 'release-99-plan-1' }))
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  await driver.waitReady({ timeout: 90000 })
  // A fully-formed, correctly addressed REQUEST for the board's real run.
  await fx.comment(fx.request({ body: 'the correct request for the real run' }))
  await delay(5000)
  assert.equal(driver.turnCount(), 0, 'a session bound to the wrong run never wakes')
})

test('two sessions on one GitHub account: a cross-session REQUEST still wakes exactly once', gate(BLOCKED, { timeout: T }), async (t) => {
  // The OMP-authenticated account is the same login as the board author (a
  // shared team account). Routing is keyed on the session, never the account,
  // so a correctly addressed cross-session REQUEST must still wake this session.
  const { hs, driver } = await startHost(launchConfig(), {
    ghState: { user: { login: 'alice' }, comments: [], events: [] },
  })
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  await driver.waitReady({ timeout: 90000 })
  assert.equal(driver.turnCount(), 0, 'attaching/watching alone never spends a turn')

  // This session's own post (its own from_session) never wakes, whatever account it uses.
  await fx.comment(fx.request({ fromSession: fx.manager, toSession: fx.manager, body: 'own-session echo' }))
  await delay(4000)
  assert.equal(driver.turnCount(), 0, 'an own-session echo never wakes')

  // Another session on the same account, addressed to this session, must wake.
  const posted = await fx.comment(fx.request({ body: 'cross-session request on the shared account' }))
  await driver.waitForTurns(1, { timeout: 60000 })
  await delay(2500)
  assert.equal(driver.turnCount(), 1, 'exactly one turn for a cross-session REQUEST on a shared account')
  const text = driver.allPromptText()
  assert.ok(text.includes(`#issuecomment-${posted.id}`), 'the wake carries the event identifier')
  assert.ok(text.includes('alice'), 'the wake names the (shared-account) author')
})

test('a verified board rollover delivers on the continuation segment while bound to the original root', gate(BLOCKED, { timeout: TR }), async (t) => {
  const ro = await rolloverFixture(t)
  const root = ro.board
  const segment = root + 1
  const board = `board-${root}`
  // A real reciprocal chain in the issue bodies: the root names the successor,
  // the segment names the root back. The watcher verifies it before routing.
  await ro.setIssueBody(root, `${issueBody(ro.stateFile, root)}\n\n${successorMarker(ro, segment, board)}`)
  await ro.addIssue({ number: segment, title: `Board continuation after #${root}`, body: backLink(ro, root, board) })

  const { hs, driver } = await startHost(launchConfigFor(ro))
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  const ready = await driver.waitReady({ timeout: 90000 })
  assert.equal(ready.issue, `${ro.repository}#${root}`, 'the session is bound to the original root')
  assert.equal(driver.turnCount(), 0)

  // A REQUEST on the rolled-over segment, posted after the baseline.
  const posted = await ro.comment(ro.request({ board: segment, body: 'request on the continuation segment' }))
  await driver.waitForTurns(1, { timeout: 60000 })
  // The wake points at the segment (where the event actually lives), not the root.
  const text = driver.allPromptText()
  assert.ok(text.includes(`/issues/${segment}`), 'the wake names the continuation segment')
  assert.ok(text.includes(`#issuecomment-${posted.id}`), 'the wake carries the posted event identifier')
  await delay(2500)

  // Replay: restart against the same private state; the durable ledger
  // reconciles the identity, so the event is never re-delivered.
  await driver.stop()
  driver.start()
  await driver.waitReady({ timeout: 90000 })
  await delay(4000)
  assert.equal(driver.turnCount(), 1, 'a restart does not re-deliver the rollover event')
})

test('a malformed continuation marker on the root is refused, never left pending', gate(BLOCKED, { timeout: TR }), async (t) => {
  const ro = await rolloverFixture(t)
  const root = ro.board
  // Missing the run= field: Otto rejects the marker form outright.
  await ro.setIssueBody(root, `${issueBody(ro.stateFile, root)}\n\notto-board-continuation: successor=${ro.repository}#${root + 1} board=b`)
  const { hs, driver } = await startHost(launchConfigFor(ro))
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  const bad = await waitFor(() => {
    const record = driver.readReady()
    return record && record.ready === false ? record : null
  }, { timeout: 60000 })
  assert.match(String(bad.error ?? ''), /malformed continuation marker/)
  assert.equal(driver.turnCount(), 0, 'a refused chain spends no turn')
})

test('a continuation segment whose back-link does not verify is refused', gate(BLOCKED, { timeout: TR }), async (t) => {
  const ro = await rolloverFixture(t)
  const root = ro.board
  const segment = root + 1
  const board = `board-${root}`
  await ro.setIssueBody(root, `${issueBody(ro.stateFile, root)}\n\n${successorMarker(ro, segment, board)}`)
  // The segment names a different predecessor: a cross-issue jump, not a chain.
  await ro.addIssue({ number: segment, title: `Board continuation after #${root}`, body: backLink(ro, root + 7, board) })
  const { hs, driver } = await startHost(launchConfigFor(ro))
  t.after(async () => { await driver.stop(); await hs.cleanup() })
  const bad = await waitFor(() => {
    const record = driver.readReady()
    return record && record.ready === false ? record : null
  }, { timeout: 60000 })
  assert.match(String(bad.error ?? ''), /back-link does not verify/)
  assert.equal(driver.turnCount(), 0, 'an unverifiable chain spends no turn')
})
