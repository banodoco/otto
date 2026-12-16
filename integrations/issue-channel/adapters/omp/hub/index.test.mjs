// Tests for the OMP hub transport against the real local upstream server (in-memory SQLite) fed by signed
// fixture webhooks. No external services, no network beyond 127.0.0.1, no real GitHub, disposable state.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import http from 'node:http'
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { openDb, createApp } from '../../../server/server.mjs'
import { startHub, parseHubConfig, parseHubRef } from './index.mjs'

const SECRET = 's'.repeat(40)
const KEY = 'k'.repeat(40)
const REPO = 'o/r'
const ISSUE = 42

const sleep = ms => new Promise(r => setTimeout(r, ms))
async function until(fn, ms = 4000) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(20)) if (await fn()) return true
  return false
}

// A real upstream server with a disposable in-memory database and a fake `gh` on PATH.
async function harness() {
  const server = http.createServer(createApp({ db: openDb(':memory:'), webhookSecret: SECRET, apiKey: KEY, log: () => {} }))
  await new Promise(r => server.listen(0, '127.0.0.1', r))
  const base = `http://127.0.0.1:${server.address().port}`
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-hub-'))
  const stateDir = path.join(tmp, 'state')
  const bin = path.join(tmp, 'bin')
  fs.mkdirSync(bin)
  const ghLog = path.join(tmp, 'gh-calls')
  // A fake gh that records every invocation. The hub must never call it.
  fs.writeFileSync(path.join(bin, 'gh'), `#!/bin/sh\necho "$@" >> ${JSON.stringify(ghLog)}\nexit 1\n`, { mode: 0o755 })
  let nextComment = 1000, nextDelivery = 0
  async function comment(body, { issue = ISSUE, login = 'alice', action = 'created', id } = {}) {
    const cid = id ?? ++nextComment
    const now = new Date().toISOString()
    const raw = JSON.stringify({
      action, repository: { full_name: REPO }, issue: { number: issue, title: 'T' },
      comment: { id: cid, body, user: { login }, created_at: now, updated_at: now }, sender: { login },
    })
    const res = await fetch(`${base}/webhook/github`, {
      method: 'POST', body: raw,
      headers: { 'x-github-event': 'issue_comment', 'x-github-delivery': `d-${++nextDelivery}`, 'content-type': 'application/json',
        'x-hub-signature-256': 'sha256=' + crypto.createHmac('sha256', SECRET).update(raw).digest('hex') },
    })
    assert.ok(res.ok, `webhook ${res.status}`)
    return cid
  }
  async function issueEdit(body, { login = 'alice' } = {}) {
    const raw = JSON.stringify({ action: 'edited', repository: { full_name: REPO }, issue: { number: ISSUE, title: 'T', body }, sender: { login } })
    const res = await fetch(`${base}/webhook/github`, {
      method: 'POST', body: raw,
      headers: { 'x-github-event': 'issues', 'x-github-delivery': `d-${++nextDelivery}`, 'content-type': 'application/json',
        'x-hub-signature-256': 'sha256=' + crypto.createHmac('sha256', SECRET).update(raw).digest('hex') },
    })
    assert.ok(res.ok, `webhook ${res.status}`)
  }
  async function subscriptions() {
    const res = await fetch(`${base}/api/subscriptions?repo=${encodeURIComponent(REPO)}&issue=${ISSUE}`, { headers: { authorization: `Bearer ${KEY}` } })
    return (await res.json()).subscriptions
  }
  const env = { ISSUECHAN_URL: base, ISSUECHAN_API_KEY: KEY, ISSUECHAN_ENV_FILE: path.join(tmp, 'missing.env'), PATH: `${bin}:${process.env.PATH}` }
  return { base, key: KEY, tmp, stateDir, env, ghLog, comment, issueEdit, subscriptions, close: () => { server.close(); fs.rmSync(tmp, { recursive: true, force: true }) } }
}

const collector = () => { const events = []; return { events, onEvent: async e => { events.push(e) }, onError: (() => { const errs = []; const fn = e => errs.push(e); fn.errors = errs; return fn })() } }

const hubConfig = (over = {}) => ({ version: 1, transport: 'hub', issue: `${REPO}#${ISSUE}`, name: 'manager', mode: 'bot', trusted: ['alice'], pollSeconds: 1, ...over })

test('parseHubRef accepts owner/repo#N and issue URLs, rejects the rest', () => {
  assert.deepEqual(parseHubRef('o/r#42'), { repo: 'o/r', issue: 42 })
  assert.deepEqual(parseHubRef('https://github.com/o/r/issues/42'), { repo: 'o/r', issue: 42 })
  assert.deepEqual(parseHubRef('https://github.com/o/r/issues/42#issuecomment-9'), { repo: 'o/r', issue: 42 })
  for (const bad of ['', 'o/r', 'o/r#0', 'o/r#x', 'linear:ENG#1', 'http://example.com/o/r/issues/1']) {
    assert.throws(() => parseHubRef(bad), /invalid hub issue ref/)
  }
})

test('parseHubConfig validates the hub contract and fails visibly', () => {
  const env = { ISSUECHAN_URL: 'http://x/', ISSUECHAN_API_KEY: 'k' }
  const cfg = parseHubConfig(hubConfig({ pollSeconds: 9999 }), { env, envFile: {} })
  assert.equal(cfg.baseUrl, 'http://x')
  assert.equal(cfg.pollSeconds, 50) // clamped to the long-poll ceiling
  assert.deepEqual(cfg.trusted, ['alice'])
  assert.throws(() => parseHubConfig(hubConfig({ version: 2 }), { env, envFile: {} }), /version/)
  assert.throws(() => parseHubConfig(hubConfig({ transport: 'local' }), { env, envFile: {} }), /transport/)
  assert.throws(() => parseHubConfig(hubConfig({ mode: 'all' }), { env, envFile: {} }), /mode/)
  assert.throws(() => parseHubConfig(hubConfig({ trusted: [] }), { env, envFile: {} }), /trusted/)
  assert.throws(() => parseHubConfig(hubConfig({ name: 'no/slash' }), { env, envFile: {} }), /name/)
  assert.throws(() => parseHubConfig(hubConfig(), { env: { ISSUECHAN_URL: 'http://x' }, envFile: {} }), /API key/)
})

test('baseline: history before start is never delivered; new approved events are', async () => {
  const h = await harness()
  try {
    await h.comment('/bot old work') // exists before the hub starts
    const c = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 'sess1', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered), 'hub registers with the server')
      await h.comment('/bot new work')
      assert.ok(await until(() => c.events.length === 1), 'delivers the new /bot')
      assert.equal(c.events[0].issue, `${REPO}#${ISSUE}`)
      assert.equal(c.events[0].actor, 'alice')
      assert.match(c.events[0].url, new RegExp(`^https://github.com/${REPO}/issues/${ISSUE}#issuecomment-`))
      assert.equal(c.events[0].trigger, true)
      assert.equal(c.events.length, 1, 'old history not delivered')
    } finally { await hub.close() }
  } finally { h.close() }
})

test('only approved authors are surfaced', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 's2', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot from mallory', { login: 'mallory' })
      await h.comment('/bot from alice', { login: 'alice' })
      assert.ok(await until(() => c.events.length >= 1))
      await sleep(150)
      assert.equal(c.events.length, 1)
      assert.equal(c.events[0].actor, 'alice')
    } finally { await hub.close() }
  } finally { h.close() }
})

test('mode bot: only newly created /bot comments wake; edits, replies and bot-marked bodies are ignored', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig({ mode: 'bot' }), sessionId: 's3', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('an ordinary comment')
      await h.comment('/bot edit only', { action: 'edited' })
      await h.comment('/bot <the agent> <!-- issue-channel:bot -->')
      await h.comment('ok, /bot later') // not at the start
      await h.comment('/bot real')
      assert.ok(await until(() => c.events.length === 1))
      await sleep(150)
      assert.equal(c.events.length, 1)
      assert.equal(c.events[0].trigger, true)
    } finally { await hub.close() }
  } finally { h.close() }
})

test('mode updates: every approved change is surfaced', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig({ mode: 'updates' }), sessionId: 's4', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('plain comment')
      await h.comment('edited text', { action: 'edited' })
      await h.issueEdit('issue body')
      await h.comment('from mallory', { login: 'mallory' })
      assert.ok(await until(() => c.events.length === 3))
      await sleep(150)
      assert.equal(c.events.length, 3)
      assert.deepEqual(c.events.map(e => e.event), ['issue_comment', 'issue_comment', 'issues'])
    } finally { await hub.close() }
  } finally { h.close() }
})

test('resume: a stopped hub catches up from its cursor without re-delivering', async () => {
  const h = await harness()
  try {
    const first = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 's5', stateDir: h.stateDir, onEvent: first.onEvent, onError: first.onError, env: h.env })
    await until(() => hub.getStatus().registered)
    await h.comment('/bot one')
    await until(() => first.events.length === 1)
    await hub.close()
    await h.comment('/bot two') // posted while stopped
    const second = collector()
    const hub2 = await startHub({ config: hubConfig(), sessionId: 's5', stateDir: h.stateDir, onEvent: second.onEvent, onError: second.onError, env: h.env })
    try {
      assert.ok(await until(() => second.events.length === 1))
      await sleep(150)
      assert.equal(second.events.length, 1, 'already-delivered event is not repeated')
      assert.equal(second.events[0].actor, 'alice')
    } finally { await hub2.close() }
  } finally { h.close() }
})

test('a different session never resumes a predecessor cursor', async () => {
  const h = await harness()
  try {
    const first = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 'sA', stateDir: h.stateDir, onEvent: first.onEvent, onError: first.onError, env: h.env })
    await until(() => hub.getStatus().registered)
    await hub.close()
    await h.comment('/bot old') // exists before the new session starts
    const second = collector()
    const hub2 = await startHub({ config: hubConfig(), sessionId: 'sB', stateDir: h.stateDir, onEvent: second.onEvent, onError: second.onError, env: h.env })
    try {
      assert.ok(await until(() => hub2.getStatus().registered))
      await h.comment('/bot fresh')
      assert.ok(await until(() => second.events.length === 1))
      await sleep(120)
      assert.equal(second.events.length, 1)
      assert.equal(second.events[0].trigger, true)
    } finally { await hub2.close() }
  } finally { h.close() }
})

test('close() aborts polling and unregisters the session', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 's6', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    assert.ok(await until(() => hub.getStatus().registered))
    assert.equal((await h.subscriptions()).length, 1)
    await hub.close()
    assert.equal((await h.subscriptions()).length, 0)
    await hub.close() // idempotent
    await h.comment('/bot after close')
    await sleep(120)
    assert.equal(c.events.length, 0)
  } finally { h.close() }
})

test('a missing API key fails visibly', async () => {
  const h = await harness()
  try {
    await assert.rejects(
      startHub({ config: hubConfig(), sessionId: 's7', stateDir: h.stateDir, onEvent: async () => {}, onError: () => {}, env: { ISSUECHAN_URL: h.base, ISSUECHAN_ENV_FILE: path.join(h.tmp, 'missing.env') } }),
      /API key/)
  } finally { h.close() }
})

test('onEvent rejection reports the error and retries the same event without losing it', async () => {
  const h = await harness()
  try {
    const delivered = []
    const errors = []
    let fail = true
    const hub = await startHub({
      config: hubConfig(), sessionId: 's8', stateDir: h.stateDir,
      onEvent: async e => { if (fail) { fail = false; throw new Error('local enqueue failed') } delivered.push(e) },
      onError: e => errors.push(e), env: h.env,
    })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot retry me')
      assert.ok(await until(() => delivered.length === 1), 'delivered after the failed attempt')
      assert.equal(errors.length, 1)
      assert.match(errors[0].message, /local enqueue failed/)
      await sleep(120)
      assert.equal(delivered.length, 1, 'exactly once after retry')
    } finally { await hub.close() }
  } finally { h.close() }
})

test('a transient poll failure reconnects and continues', async () => {
  const h = await harness()
  try {
    const c = collector()
    let failedOnce = false
    const fetchImpl = (url, init) => {
      if (!failedOnce && String(url).includes('/api/events/query')) { failedOnce = true; return Promise.reject(new Error('socket hang up')) }
      return fetch(url, init)
    }
    const hub = await startHub({ config: hubConfig(), sessionId: 's9', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env, fetchImpl })
    try {
      assert.ok(await until(() => c.onError.errors.length >= 1), 'reports the failure')
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot after reconnect')
      assert.ok(await until(() => c.events.length === 1))
    } finally { await hub.close() }
  } finally { h.close() }
})

test('paginates through more events than one page', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig(), sessionId: 's10', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env, limit: 2 })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      for (let i = 0; i < 5; i++) await h.comment(`/bot work ${i}`)
      assert.ok(await until(() => c.events.length === 5))
      await sleep(120)
      assert.equal(c.events.length, 5)
      assert.deepEqual([...c.events].map(e => e.seq).sort((a, b) => a - b), c.events.map(e => e.seq).sort((a, b) => a - b))
      assert.equal(new Set(c.events.map(e => e.id)).size, 5)
    } finally { await hub.close() }
  } finally { h.close() }
})

test('never writes to GitHub: gh is present on PATH but never invoked', async () => {
  const h = await harness()
  try {
    assert.ok(fs.existsSync(path.join(h.tmp, 'bin', 'gh')), 'fake gh installed')
    const c = collector()
    const hub = await startHub({ config: hubConfig({ mode: 'updates' }), sessionId: 's11', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot hello')
      await h.issueEdit('body')
      await until(() => c.events.length >= 1)
      await sleep(100)
      assert.equal(fs.existsSync(h.ghLog), false, 'gh must never be called by the hub transport')
    } finally { await hub.close() }
  } finally { h.close() }
})

test('the approved-author check is case-insensitive', async () => {
  const h = await harness()
  try {
    const c = collector()
    const hub = await startHub({ config: hubConfig({ trusted: ['Alice'] }), sessionId: 's12', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot from alice', { login: 'alice' })
      assert.ok(await until(() => c.events.length === 1))
      assert.equal(c.events[0].actor, 'alice')
    } finally { await hub.close() }
  } finally { h.close() }
})

test('/bot <name> targets a named session, ignorable by others, and untargeted comments reach all', async () => {
  const h = await harness()
  try {
    // A second session already watching the same board.
    const reg = await fetch(`${h.base}/api/subscriptions`, {
      method: 'PUT', headers: { authorization: `Bearer ${h.key}`, 'content-type': 'application/json' },
      body: JSON.stringify({ repo: REPO, issue: ISSUE, session: 'other' }),
    })
    assert.ok(reg.ok)
    const c = collector()
    const hub = await startHub({ config: hubConfig({ name: 'manager' }), sessionId: 's13', stateDir: h.stateDir, onEvent: c.onEvent, onError: c.onError, env: h.env })
    try {
      assert.ok(await until(() => hub.getStatus().registered))
      await h.comment('/bot other')   // names another live session -> ignored here
      await sleep(150)
      assert.equal(c.events.length, 0)
      await h.comment('/bot manager') // names us -> delivered
      assert.ok(await until(() => c.events.length === 1))
      await h.comment('/bot stranger') // names nobody active -> untargeted, delivered
      assert.ok(await until(() => c.events.length === 2))
    } finally { await hub.close() }
  } finally { h.close() }
})
