// Receiver black-box harness: the REAL upstream issue-channel local HTTP server.
//
// This starts `server/server.mjs` (the upstream Node server, node:sqlite + the
// same core as the Cloudflare worker) as a child process on a random loopback
// port, then posts HMAC-signed GitHub webhooks to it exactly as GitHub would.
// Nothing here touches the network beyond 127.0.0.1, no real credentials, and
// all state lives in a disposable temp directory.
//
// It is deliberately a real process, not an in-process import: the receiver
// proof has to traverse the actual HTTP surface the hub transport long-polls.

import { spawn } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const REPO_ROOT = path.resolve(HERE, '..', '..', '..')
export const SERVER_MAIN = path.join(REPO_ROOT, 'server', 'server.mjs')

export const REPO = 'o/r'
export const ISSUE = 42

/** Ask the OS for a free loopback port (the server prints only the requested one). */
async function freePort() {
  return await new Promise((resolve, reject) => {
    const srv = net.createServer()
    srv.on('error', reject)
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address()
      srv.close(() => resolve(port))
    })
  })
}

function githubSignature(secret, raw) {
  return `sha256=${crypto.createHmac('sha256', secret).update(raw).digest('hex')}`
}

/**
 * Start the real upstream server. Returns handles to drive it as GitHub and to
 * inspect the subscription registry as an operator would.
 *
 *   const up = await startUpstream()
 *   await up.comment('/bot hello', { login: 'alice' })   // signed webhook
 *   await up.subscriptions()                              // registry snapshot
 *   await up.close()
 */
export async function startUpstream({ webhookSecret = 'w'.repeat(40), apiKey = 'k'.repeat(40) } = {}) {
  const port = await freePort()
  const base = `http://127.0.0.1:${port}`
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'receiver-upstream-'))
  const child = spawn(process.execPath, [SERVER_MAIN], {
    env: {
      ...process.env,
      WEBHOOK_SECRET: webhookSecret,
      API_KEY: apiKey,
      PORT: String(port),
      HOST: '127.0.0.1',
      DB_PATH: path.join(root, 'events.db'),
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  let stderr = ''
  child.stderr.on('data', (d) => {
    stderr += d.toString()
  })

  const deadline = Date.now() + 15000
  for (;;) {
    try {
      const res = await fetch(`${base}/healthz`)
      if (res.ok) break
    } catch {
      /* not up yet */
    }
    if (Date.now() > deadline) {
      child.kill('SIGKILL')
      throw new Error(`upstream server did not become healthy: ${stderr}`)
    }
    await new Promise((r) => setTimeout(r, 50))
  }

  let n = 0
  const authHeaders = { authorization: `Bearer ${apiKey}`, 'content-type': 'application/json' }

  /** POST a signed GitHub webhook. `deliveryId` lets a test replay one delivery. */
  async function webhook(event, payload, { deliveryId = `d-${++n}` } = {}) {
    const raw = JSON.stringify(payload)
    const res = await fetch(`${base}/webhook/github`, {
      method: 'POST',
      body: raw,
      headers: {
        'content-type': 'application/json',
        'x-github-event': event,
        'x-github-delivery': deliveryId,
        'x-hub-signature-256': githubSignature(webhookSecret, raw),
      },
    })
    return { status: res.status, body: await res.json().catch(() => null), deliveryId }
  }

  /** An `issue_comment` webhook as GitHub emits it. */
  async function comment(body, { login = 'alice', issue = ISSUE, action = 'created', id, deliveryId } = {}) {
    const cid = id ?? 1_000_000 + Math.floor(Math.random() * 1_000_000)
    const now = new Date().toISOString()
    const res = await webhook(
      'issue_comment',
      {
        action,
        repository: { full_name: REPO },
        issue: { number: issue, title: 'T' },
        comment: { id: cid, body, user: { login }, created_at: now, updated_at: now },
        sender: { login },
      },
      { deliveryId },
    )
    return { cid, ...res }
  }

  /** The registry an operator (or a sibling watcher) would read. */
  async function subscriptions() {
    const res = await fetch(`${base}/api/subscriptions?repo=${encodeURIComponent(REPO)}&issue=${ISSUE}`, {
      headers: { authorization: `Bearer ${apiKey}` },
    })
    return (await res.json()).subscriptions
  }

  /** Register a session directly (a second live watcher on the same board). */
  async function subscribe(session) {
    const res = await fetch(`${base}/api/subscriptions`, {
      method: 'PUT',
      headers: authHeaders,
      body: JSON.stringify({ repo: REPO, issue: ISSUE, session }),
    })
    return res.ok
  }

  async function cursor() {
    const res = await fetch(`${base}/api/cursor`, { headers: { authorization: `Bearer ${apiKey}` } })
    return (await res.json()).seq
  }

  async function close() {
    if (child.exitCode === null && child.signalCode === null) {
      child.kill('SIGTERM')
      await new Promise((resolve) => {
        const t = setTimeout(() => {
          child.kill('SIGKILL')
          resolve()
        }, 2000)
        child.once('exit', () => {
          clearTimeout(t)
          resolve()
        })
      })
    }
    fs.rmSync(root, { recursive: true, force: true })
  }

  return {
    base,
    apiKey,
    webhookSecret,
    webhook,
    comment,
    subscriptions,
    subscribe,
    cursor,
    root,
    stderrText: () => stderr,
    close,
  }
}

/**
 * A delaying reverse proxy in front of the real upstream server. It forwards
 * every request unchanged, but holds `DELETE /api/subscriptions` for `delayMs`
 * before contacting the real server — and if the downstream client (the OMP
 * process) drops the connection during that hold, it cancels the forward, so
 * the real server never sees the unregister.
 *
 * That models the real shutdown race: an implementation that *awaits* close()
 * keeps the socket open until the round trip finishes; one that fires close()
 * without awaiting lets `process.exit()` tear the socket down first. Used only
 * by the focused closure test; the primary proof runs straight against
 * `startUpstream()`.
 */
export async function startDelayingProxy(targetBase, { delayMs = 1500, path: matchPath = '/api/subscriptions', method = 'DELETE' } = {}) {
  let clientAborts = 0
  let held = 0

  const server = http.createServer(async (req, res) => {
    const isTarget = req.method === method && req.url.split('?')[0] === matchPath
    const body = await new Promise((resolve) => {
      const chunks = []
      req.on('data', (c) => chunks.push(c))
      req.on('end', () => resolve(Buffer.concat(chunks)))
    })
    let aborted = false
    req.on('aborted', () => {
      aborted = true
      clientAborts += 1
    })
    res.on('close', () => {
      if (!res.writableEnded) aborted = true
    })
    if (isTarget) {
      held += 1
      await new Promise((r) => setTimeout(r, delayMs))
    }
    if (aborted) {
      try {
        res.destroy()
      } catch {
        /* already gone */
      }
      return
    }
    try {
      const headers = { ...req.headers }
      delete headers.host
      const upstream = await fetch(`${targetBase}${req.url}`, {
        method: req.method,
        headers,
        body: req.method === 'GET' || req.method === 'HEAD' ? undefined : body,
      })
      const buf = Buffer.from(await upstream.arrayBuffer())
      res.writeHead(upstream.status, { 'content-type': upstream.headers.get('content-type') ?? 'application/json' })
      res.end(buf)
    } catch (e) {
      res.writeHead(502)
      res.end(JSON.stringify({ error: String(e) }))
    }
  })
  await new Promise((r) => server.listen(0, '127.0.0.1', r))
  const base = `http://127.0.0.1:${server.address().port}`

  return {
    base,
    get clientAborts() {
      return clientAborts
    },
    get held() {
      return held
    },
    close: () => new Promise((r) => server.close(() => r())),
  }
}
