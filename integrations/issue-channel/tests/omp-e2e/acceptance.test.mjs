// Black-box acceptance suite for the OMP issue-channel extension.
//
// Targets OMP-SPEC.md only: a real `omp` RPC host with the extension loaded via
// `-e`, an isolated temp HOME/agent dir, a loopback deterministic provider
// (native-turn counter) and a fake `gh` (read-only REST surface). It never
// imports or inspects the extension's own modules.
//
// Cases derived from the spec's "Release evidence": auth failure, old/duplicate
// events, wrong actor, substring mentions, replay, busy, restart, detach,
// fork/session isolation, pagination and errors — plus the shared-contract
// command and readiness surface.
//
// Every case is gated on the extension entry existing; until it does the suite
// reports each as skipped/BLOCKED rather than passing vacuously. Run
// host-smoke.test.mjs for the harness's own contract.

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHarness, extensionEntry } from './lib/harness.mjs'
import { IssueDriver, localConfig, pollKinds, READY_TIMEOUT_MS } from './lib/issue-driver.mjs'

const ENTRY = extensionEntry()
const BLOCKED = ENTRY ? false : 'BLOCKED: adapters/omp/index.ts is not present (extension not built yet)'
const T = 90_000
const sleep = ms => new Promise(r => setTimeout(r, ms))

async function withDriver(t, { config = localConfig(), seed, env, issueHome, extension = ENTRY, extraArgs } = {}) {
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const driver = new IssueDriver(hs, { config, extension, env, issueHome, extraArgs })
  if (seed) driver.seed(seed)
  driver.start()
  t.after(() => driver.stop())
  return driver
}

/**
 * Establish the case's precondition: the extension has read the issue and
 * committed its baseline watermark.
 *
 * The readiness record is published only after a successful baseline read, and
 * `waitForPolls` counts whole cycles of the streams the active mode reads, so an
 * event added afterwards is really new. Both gates are ASSERTED: this suite used
 * to ignore a timed-out readiness wait and then accept a single in-flight
 * subresource read as proof, so on a host slower than the gate a case could
 * inject its event into the very poll it was waiting on — the extension then
 * folded it into the baseline (per OMP-SPEC.md, "First poll captures baseline")
 * and the case reported a missing first delivery with nothing actually wrong.
 */
async function readyWithBaseline(driver, { polls = 1, timeout = READY_TIMEOUT_MS } = {}) {
  const ready = await driver.waitReady({ timeout })
  assert.ok(
    ready,
    `extension never published ready:true within ${timeout}ms; evidence=${JSON.stringify(driver.evidence())}`,
  )
  assert.ok(
    await driver.waitForPolls(polls),
    `no complete poll observed; evidence=${JSON.stringify(driver.evidence())}`,
  )
}

test('issue: /issue is registered and advertises the spec verbs', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { config: null, seed: { comments: [] } })
  await driver.session.ready()
  const commands = await driver.session.getAvailableCommands()
  const issue = commands.find(c => c.name === 'issue')
  assert.ok(issue, `expected an "issue" command, got: ${commands.map(c => c.name).join(', ')}`)
  assert.match(issue.description ?? '', /attach/, 'advertises attach')
  assert.match(issue.description ?? '', /watch/, 'advertises watch')
  assert.match(issue.description ?? '', /status/, 'advertises status')
  assert.match(issue.description ?? '', /detach/, 'advertises detach')
})

test('issue: attach alone never spends tokens', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { config: null, seed: { comments: [] } })
  await driver.session.ready()
  await driver.attach()
  await driver.waitForPolls(1)
  await sleep(2000)
  assert.equal(driver.turnCount(), 0, 'attaching must not start a model turn')
})

test('issue: command path (trust → attach → watch) delivers a trusted comment once', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { config: null, seed: { comments: [] } })
  await driver.session.ready()

  // Commands take effect asynchronously; gate each on the extension's own notice.
  await driver.trust('alice')
  assert.ok(await driver.waitForNotify(/Trusted alice/), 'trust is acknowledged')
  await driver.attach()
  assert.ok(await driver.waitForNotify(/Attached o\/r#42/), 'attach captures the baseline')
  await driver.waitForPolls(1)

  await driver.watch('comments --from alice --mentions @bob')
  assert.ok(
    await driver.waitForNotify(/watching mode "comments"/),
    'watch acknowledges the comments subscription',
  )
  assert.equal(driver.turnCount(), 0, 'watching alone must not spend tokens')

  driver.addComment({ id: 1, login: 'alice', body: 'review please @bob' })
  assert.ok(await driver.waitForTurns(1, { timeout: 45000 }), 'a trusted comment wakes one turn')
  await driver.waitForQuiet({ quiet: 1500, timeout: 8000 })
  assert.equal(driver.turnCount(), 1)
})

test('issue: config path captures baseline, then a trusted new comment wakes exactly one turn', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    seed: { comments: [{ id: 1, login: 'alice', body: 'pre-existing @bob' }], events: [] },
  })
  await readyWithBaseline(driver)
  assert.equal(driver.turnCount(), 0, 'baseline comments must not be delivered')

  driver.addComment({ id: 2, login: 'alice', body: 'fresh ping @bob' })
  assert.ok(await driver.waitForTurns(1), 'a trusted new comment must wake the agent')
  await driver.waitForQuiet({ quiet: 1500, timeout: 8000 })
  assert.equal(driver.turnCount(), 1, 'exactly one native turn for one comment')

  const text = driver.allPromptText()
  assert.match(text, /o\/r#42/, 'wake carries the canonical issue')
  assert.match(text, /(issuecomment-2|#2|\b2\b)/, 'wake carries the comment identifier/link')
})

test('issue: wrong author (untrusted) is ignored', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  await readyWithBaseline(driver)
  driver.addComment({ id: 10, login: 'mallory', body: 'hi @bob' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, 'untrusted authors must not be delivered')
})

test('issue: authenticated self is excluded even when trusted', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    config: localConfig({ from: undefined, mentions: undefined, trusted: ['test-agent', 'alice'] }),
    seed: { comments: [], user: { login: 'test-agent' } },
  })
  await readyWithBaseline(driver)

  driver.addComment({ id: 11, login: 'test-agent', body: 'self @bob' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, 'the authenticated user is excluded as self')

  driver.addComment({ id: 12, login: 'alice', body: 'other trusted author' })
  assert.ok(await driver.waitForTurns(1), 'a non-self trusted author is delivered')
})

test('issue: mention matches on exact boundaries only', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  await readyWithBaseline(driver)

  driver.addComment({ id: 20, login: 'alice', body: 'hey @bobby look' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, '@bobby must not match @bob')

  driver.addComment({ id: 21, login: 'alice', body: 'ok @bob please review' })
  assert.ok(await driver.waitForTurns(1), 'a real @bob mention must match')
})

test('issue: label mode delivers only when the configured actor applies the label', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    config: localConfig({ mode: 'label', from: undefined, mentions: undefined, label: 'ready', by: 'alice', trusted: ['alice'] }),
    seed: { comments: [], events: [] },
  })
  await readyWithBaseline(driver)

  driver.addEvent({ id: 30, login: 'mallory', event: 'labeled', label: 'ready' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, 'label by the wrong actor must be ignored')

  driver.addEvent({ id: 31, login: 'alice', event: 'labeled', label: 'ready' })
  assert.ok(await driver.waitForTurns(1), 'label by the configured actor must wake the agent')
})

test('issue: duplicate / replayed events are delivered once', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  await readyWithBaseline(driver)
  driver.addComment({ id: 40, login: 'alice', body: 'first @bob' })
  assert.ok(await driver.waitForTurns(1), 'first delivery')
  await sleep(3000) // several polls re-see the same comment
  assert.equal(driver.turnCount(), 1, 'a comment already delivered must not be redelivered')
})

test('issue: detach stops polling and publishes ready:false', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  await readyWithBaseline(driver)
  await driver.detach()
  const notReady = await driver.waitReady({ ready: false, timeout: 10000 })
  assert.ok(notReady, 'detach must publish ready:false')

  driver.addComment({ id: 50, login: 'alice', body: 'after detach @bob' })
  await sleep(4000)
  assert.equal(driver.turnCount(), 0, 'no delivery after detach')
})

test('issue: auth failure is visible and delivers nothing', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    seed: { comments: [], loginFailure: { status: 401, message: 'Bad credentials' } },
  })
  const notReady = await driver.waitReady({ ready: false, timeout: 20000 })
  assert.ok(notReady, 'a failing gh login must surface ready:false')
  await sleep(3000)
  assert.equal(driver.turnCount(), 0, 'no turns on auth failure')
})

test('issue: cursor survives restart — a seen comment is not redelivered', { skip: BLOCKED, timeout: T }, async t => {
  const hs = await createHarness()
  t.after(() => hs.cleanup())
  const mk = () => new IssueDriver(hs, { config: localConfig(), extension: ENTRY })
  mk().seed({ comments: [] })

  const a = mk()
  a.start()
  t.after(() => a.stop())
  await readyWithBaseline(a)
  a.addComment({ id: 60, login: 'alice', body: 'persist me @bob' })
  assert.ok(await a.waitForTurns(1), 'first session delivers the comment')
  await a.stop()

  const b = mk()
  b.issueHome = a.issueHome // reuse the cursor: the only state between runs
  b.start()
  t.after(() => b.stop())
  await readyWithBaseline(b)
  const afterB = b.turnCount()
  assert.equal(a.turnCount(), afterB, 'restart must not redeliver the already-seen comment')

  b.addComment({ id: 61, login: 'alice', body: 'new after restart @bob' })
  assert.ok(await b.waitForTurns(afterB + 1), 'a genuinely new comment is delivered after restart')
})

test('issue: separate sessions do not cross-deliver', { skip: BLOCKED, timeout: T }, async t => {
  const hsA = await createHarness()
  const hsB = await createHarness()
  t.after(() => hsA.cleanup())
  t.after(() => hsB.cleanup())
  const alice = new IssueDriver(hsA, { config: localConfig({ trusted: ['alice'], from: 'alice' }), extension: ENTRY })
  const bob = new IssueDriver(hsB, { config: localConfig({ trusted: ['bob'], from: 'bob' }), extension: ENTRY })
  alice.seed({ comments: [] })
  bob.seed({ comments: [] })
  alice.start()
  bob.start()
  t.after(() => alice.stop())
  t.after(() => bob.stop())
  await readyWithBaseline(alice)
  await readyWithBaseline(bob)
  assert.equal(alice.turnCount(), 0)
  assert.equal(bob.turnCount(), 0)

  alice.addComment({ id: 70, login: 'alice', body: 'for alice only @bob' })
  bob.addComment({ id: 70, login: 'alice', body: 'for alice only @bob' })
  await alice.waitForTurns(1)
  await sleep(2500)
  assert.equal(bob.turnCount(), 0, 'the bob-trusting session must not react to alice')
})

test('issue: paginated comment reads still deliver a new comment', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, {
    seed: { comments: Array.from({ length: 5 }, (_, i) => ({ id: 200 + i, login: 'alice', body: `old ${i}` })) },
  })
  await readyWithBaseline(driver)
  assert.equal(driver.turnCount(), 0, 'paginated baseline must not be delivered')
  // The read surface is required to paginate.
  assert.ok(
    driver.hs.ghInvocations().some(i => i.argv.includes('--paginate')),
    'comments/events reads must paginate',
  )
  assert.equal(
    pollKinds(driver.hs.ghInvocations()).events,
    0,
    'comments mode must never read /events, so a steady poll is one request',
  )

  driver.addComment({ id: 300, login: 'alice', body: 'beyond page one @bob' })
  assert.ok(await driver.waitForTurns(1), 'a new comment beyond the first page is delivered')
})

test('issue: busy agent batches overlapping deliveries into bounded turns', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  await readyWithBaseline(driver)
  driver.hs.provider.setReply(() => ({ text: 'ack', delayMs: 1500 }))
  driver.addComment({ id: 80, login: 'alice', body: 'one @bob' })
  assert.ok(await driver.waitForTurns(1), 'first delivery starts a turn')
  driver.addComment({ id: 81, login: 'alice', body: 'two @bob' })
  await sleep(7000)
  const turns = driver.turnCount()
  assert.ok(turns >= 1 && turns <= 2, `expected 1-2 turns (batched), got ${turns}`)
})

test('issue: invalid config fails visibly without spending tokens', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { config: localConfig({ mode: 'polls' }), seed: { comments: [] } })
  await sleep(6000)
  const ready = driver.readReady()
  assert.ok(ready === null || ready.ready === false, 'an invalid mode must not publish ready:true')
  assert.equal(driver.turnCount(), 0, 'invalid config must not spend tokens')
})

test('issue: pollSeconds out of range is rejected', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { config: localConfig({ pollSeconds: 0 }), seed: { comments: [] } })
  await sleep(6000)
  const ready = driver.readReady()
  assert.ok(ready === null || ready.ready === false, 'pollSeconds 0 must be rejected')
  assert.equal(driver.turnCount(), 0)
})

test('issue: readiness payload matches the spec shape', { skip: BLOCKED, timeout: T }, async t => {
  const driver = await withDriver(t, { seed: { comments: [] } })
  const ready = await driver.waitReady()
  assert.equal(ready.ready, true)
  assert.equal(ready.issue, 'o/r#42')
  assert.equal(ready.mode, 'comments')
  assert.equal(ready.transport, 'local')
  assert.ok(typeof ready.sessionId === 'string' && ready.sessionId.length > 0, 'sessionId is present')
})
