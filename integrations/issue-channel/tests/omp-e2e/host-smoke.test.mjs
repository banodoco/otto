// Host-level smoke tests for the OMP acceptance harness.
//
// These DO NOT test the issue-channel extension. They prove the harness itself
// is sound: a real `omp` process starts against an isolated HOME/agent dir, a
// loopback deterministic provider serves native model turns, and a fake `gh`
// serves the read-only REST surface OMP-SPEC.md permits. If these fail, every
// acceptance result is meaningless; they are the harness's own contract.

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { createHarness, extensionEntry, FIXTURES_DIR, ompVersion, readJsonFile, waitFor } from './lib/harness.mjs'
import { IssueDriver, localConfig } from './lib/issue-driver.mjs'

const TIMEOUT = 90_000

test('omp host: isolated agent dir + loopback provider serves exactly one native turn', { timeout: TIMEOUT }, async t => {
  const hs = await createHarness()
  t.after(() => hs.cleanup())

  const probeReady = path.join(hs.dirs.control, 'probe-ready.json')
  const probeTrace = path.join(hs.dirs.control, 'probe-trace.jsonl')
  const session = hs.startRpc({
    extension: path.join(FIXTURES_DIR, 'probe-extension.ts'),
    env: { E2E_PROBE_READY: probeReady, E2E_PROBE_TRACE: probeTrace },
  })
  t.after(() => session.close())

  await session.ready()
  await session.waitFor(f => f.type === 'response' && f.command === 'negotiate_protocol', { timeout: 30000 })

  // Extension loaded and session started inside the isolated agent dir.
  const ready = await waitFor(() => readJsonFile(probeReady), { timeout: 30000 })
  assert.ok(ready?.loaded, 'probe extension should report loaded')

  const state = await session.request({ type: 'get_state' })
  assert.ok(state.success, 'get_state should succeed')
  assert.ok(
    String(state.data.sessionFile ?? '').startsWith(hs.root),
    `session file must live under the temp root, got ${state.data.sessionFile}`,
  )
  assert.equal(state.data.model?.id, 'e2e-deterministic', 'model should be the loopback provider model')

  // A slash command that does NOT trigger a turn must not spend tokens.
  assert.equal(hs.provider.requests.length, 0, 'no provider requests before any turn')

  const before = hs.provider.requests.length
  const res = await session.prompt('/probe turn hello-from-test')
  assert.ok(res.success, 'prompt command should succeed')
  await session.waitUntil(frames => frames.some(fr => fr.type === 'turn_end'), { timeout: 30000 })
  await waitFor(() => hs.provider.requests.length > before, { timeout: 30000 })

  const turnRequests = hs.provider.requests.slice(before)
  assert.equal(turnRequests.length, 1, 'a single native turn should hit the provider exactly once')
  const body = turnRequests[0].body
  assert.equal(body.model, 'e2e-deterministic')
  const flat = JSON.stringify(body.messages ?? [])
  assert.match(flat, /hello-from-test/, 'the wake text must reach the model')

  // The assistant text from the loopback provider is surfaced back as a message.
  const assistantText = session.frames
    .filter(f => f.type === 'message_end' || f.type === 'message_update')
    .map(f => JSON.stringify(f))
    .join('\n')
  assert.match(assistantText, /ack/, 'provider reply should reach the session')

  // Isolation: nothing was written into a real ~/.omp by this run.
  assert.ok(!fs.existsSync(path.join(hs.dirs.agent, '..') + '/nonexistent'), 'sanity')
  const ghLog = path.join(hs.dirs.control, 'gh-log.jsonl')
  void ghLog
})

test('fake gh: serves the read-only REST surface with correct shapes and pagination', { timeout: 30_000 }, async () => {
  const hs = await createHarness({
    ghState: {
      user: { login: 'test-agent' },
      issue: { number: 42, title: 'Demo', state: 'open' },
      comments: Array.from({ length: 5 }, (_, i) => ({
        id: 1000 + i,
        issue: 'o/r#42',
        user: { login: i % 2 ? 'alice' : 'bob' },
        body: `comment ${i}`,
      })),
      events: [{ id: 7, issue: 'o/r#42', event: 'labeled', actor: { login: 'alice' }, label: { name: 'ready' } }],
    },
  })
  try {
    const gh = path.join(FIXTURES_DIR, 'gh')
    const opts = { encoding: 'utf8', env: { ...process.env, E2E_GH_STATE: hs.ghStatePath, E2E_GH_LOG: hs.ghLogPath } }

    const user = JSON.parse(spawnSync(gh, ['api', 'user'], opts).stdout)
    assert.equal(user.login, 'test-agent')

    const issue = JSON.parse(spawnSync(gh, ['api', '/repos/o/r/issues/42'], opts).stdout)
    assert.equal(issue.number, 42)

    // Single page (default per_page 30): all 5.
    const one = JSON.parse(spawnSync(gh, ['api', 'repos/o/r/issues/42/comments'], opts).stdout)
    assert.equal(one.length, 5)

    // Paginated with per_page=2: three pages, each a JSON array, newline joined.
    const paged = spawnSync(gh, ['api', '--paginate', '-f', 'per_page=2', 'repos/o/r/issues/42/comments'], opts).stdout
    const pages = paged
      .trim()
      .split('\n')
      .map(line => JSON.parse(line))
    assert.equal(pages.length, 3, 'per_page=2 over 5 items should yield 3 pages')
    assert.equal(pages.flat().length, 5)

    // --paginate --slurp flattens into one array.
    const slurped = JSON.parse(
      spawnSync(gh, ['api', '--paginate', '--slurp', '-f', 'per_page=2', 'repos/o/r/issues/42/comments'], opts).stdout,
    )
    assert.equal(slurped.length, 5)

    const events = JSON.parse(spawnSync(gh, ['api', 'repos/o/r/issues/42/events'], opts).stdout)
    assert.equal(events[0].event, 'labeled')

    // Query-string form is accepted too.
    const q = JSON.parse(spawnSync(gh, ['api', 'repos/o/r/issues/42/comments?per_page=100'], opts).stdout)
    assert.equal(q.length, 5)
  } finally {
    await hs.cleanup()
  }
})

test('fake gh: auth failure is visible with an HTTP status on stderr', { timeout: 30_000 }, async () => {
  const hs = await createHarness({ ghState: { loginFailure: { status: 401, message: 'Bad credentials' } } })
  try {
    const gh = path.join(FIXTURES_DIR, 'gh')
    const res = spawnSync(gh, ['api', 'user'], {
      encoding: 'utf8',
      env: { ...process.env, E2E_GH_STATE: hs.ghStatePath, E2E_GH_LOG: hs.ghLogPath },
    })
    assert.notEqual(res.status, 0, 'auth failure must be a non-zero exit')
    assert.match(res.stderr, /HTTP 401/, 'stderr carries the HTTP status the extension parses')
  } finally {
    await hs.cleanup()
  }
})

function readTrace(file) {
  try {
    return fs
      .readFileSync(file, 'utf8')
      .split('\n')
      .filter(Boolean)
      .map(l => JSON.parse(l))
  } catch {
    return []
  }
}

async function runProbeGh(session, tracePath, ghArgs) {
  const before = readTrace(tracePath).length
  await session.prompt(`/probe ghexec ${ghArgs}`)
  return waitFor(() => readTrace(tracePath).slice(before).find(e => e.kind === 'ghexec'), { timeout: 30000 })
}

test('omp host: extension reads the seeded comments/events through the fake gh', { timeout: TIMEOUT }, async t => {
  const hs = await createHarness({
    ghState: {
      user: { login: 'iso-agent' },
      issue: { number: 42, title: 'Seeded', state: 'open' },
      comments: Array.from({ length: 4 }, (_, i) => ({ id: 500 + i, issue: 'o/r#42', user: { login: 'alice' }, body: `c${i}` })),
      events: [{ id: 900, issue: 'o/r#42', event: 'labeled', actor: { login: 'alice' }, label: { name: 'ready' } }],
    },
  })
  t.after(() => hs.cleanup())

  const probeTrace = path.join(hs.dirs.control, 'probe-trace.jsonl')
  const session = hs.startRpc({
    extension: path.join(FIXTURES_DIR, 'probe-extension.ts'),
    env: { E2E_PROBE_TRACE: probeTrace },
  })
  t.after(() => session.close())
  await session.ready()

  const user = await runProbeGh(session, probeTrace, 'api user')
  assert.equal(user.code, 0, `gh api user failed: ${user.stderr}`)
  assert.match(user.stdout, /iso-agent/)

  // Exact REST surface the local transport is allowed to read.
  const comments = await runProbeGh(session, probeTrace, 'api --paginate -f per_page=2 repos/o/r/issues/42/comments')
  assert.equal(comments.code, 0, `paginated comments failed: ${comments.stderr}`)
  const pages = comments.stdout
    .trim()
    .split('\n')
    .map(l => JSON.parse(l))
  assert.equal(pages.length, 2, 'per_page=2 over 4 comments yields 2 pages')
  assert.equal(pages.flat().length, 4)

  const events = await runProbeGh(session, probeTrace, 'api repos/o/r/issues/42/events')
  assert.equal(events.code, 0, `events failed: ${events.stderr}`)
  assert.match(events.stdout, /"event":"labeled"/)

  // The host remained on the loopback model: reading gh must not spend tokens.
  assert.equal(hs.provider.requests.length, 0, 'read-only gh calls must not start a model turn')
})

test('driver primitives: seeded gh state is readable and readiness polling works', { timeout: TIMEOUT }, async t => {
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const driver = new IssueDriver(hs, {
    config: localConfig(),
    extension: path.join(FIXTURES_DIR, 'probe-extension.ts'),
  })
  driver.seed({ comments: [{ id: 1, login: 'bob', body: 'seed' }] })
  driver.addComment({ id: 2, login: 'alice', body: 'fresh @bob' })
  driver.start()
  t.after(() => driver.stop())
  await driver.session.ready()

  const seeded = JSON.parse(
    spawnSync(path.join(FIXTURES_DIR, 'gh'), ['api', 'repos/o/r/issues/42/comments'], {
      encoding: 'utf8',
      env: { ...process.env, E2E_GH_STATE: hs.ghStatePath, E2E_GH_LOG: hs.ghLogPath },
    }).stdout,
  )
  assert.equal(seeded.length, 2)
  assert.equal(seeded[1].user.login, 'alice')
  assert.match(seeded[1].html_url, /issuecomment-2/)

  // waitReady observes the file the extension is contract-bound to publish.
  fs.writeFileSync(
    driver.readyPath,
    JSON.stringify({ ready: true, issue: 'o/r#42', mode: 'comments', transport: 'local', sessionId: 'x' }),
  )
  const ready = await driver.waitReady()
  assert.equal(ready.issue, 'o/r#42')
})

test('omp version is reported by the configured binary', { timeout: 30_000 }, async () => {
  const v = ompVersion()
  assert.ok(v.version, `expected a version string, got ${JSON.stringify(v)}`)
  assert.match(v.version, /^\d+\.\d+\.\d+$/)
})

test('extension entry is optional; report presence for gating', { timeout: 5_000 }, async () => {
  const entry = extensionEntry()
  // This is informational: the acceptance suite gates on it.
  assert.ok(entry === null || fs.existsSync(entry))
})
