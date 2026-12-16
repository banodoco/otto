// Receiver-side driver helpers: compose the OMP acceptance harness
// (tests/omp-e2e/lib) with the real upstream server (lib/upstream.mjs) and
// drive the extension's `hub` transport as a black box.
//
// Everything here is transport glue. The assertions live in the *.test.mjs
// files; nothing here imports the extension's own modules.

import { spawnSync } from 'node:child_process'
import path from 'node:path'
import { createHarness, extensionEntry, readJsonFile, waitFor } from '../../omp-e2e/lib/harness.mjs'
import { IssueDriver } from '../../omp-e2e/lib/issue-driver.mjs'

/** The hub-transport config the spec defines (OMP_ISSUE_CONFIG v1). */
export function hubConfig(over = {}) {
  return {
    version: 1,
    transport: 'hub',
    issue: 'o/r#42',
    name: 'manager',
    mode: 'bot',
    trusted: ['alice'],
    pollSeconds: 1,
    ...over,
  }
}

/** The env the hub transport reads its endpoint + key from (not the config file). */
export function hubEnv(up) {
  return { ISSUECHAN_URL: up.base, ISSUECHAN_API_KEY: up.apiKey }
}

/** Resolve the OMP binary (OMP_BIN override, else PATH `omp`). */
export function ompBin() {
  return process.env.OMP_BIN || 'omp'
}

/** True when the configured OMP binary is runnable; gates the whole suite. */
export function ompRunnable(bin = ompBin()) {
  try {
    const res = spawnSync(bin, ['--version'], { encoding: 'utf8', timeout: 20000 })
    return res.status === 0 && /(\d+\.\d+\.\d+)/.test(`${res.stdout ?? ''}${res.stderr ?? ''}`)
  } catch {
    return false
  }
}

export function ompVersion(bin = ompBin()) {
  const res = spawnSync(bin, ['--version'], { encoding: 'utf8', timeout: 20000 })
  const m = `${res.stdout ?? ''}${res.stderr ?? ''}`.match(/(\d+\.\d+\.\d+)/)
  return m ? m[1] : 'unknown'
}

export function receiverEntry() {
  return extensionEntry()
}

/**
 * Start an isolated OMP host with the extension loaded, bound to a hub config
 * that points at `up` (the real upstream server or the delaying proxy).
 */
export function startReceiver(hs, up, { config = hubConfig(), env = {}, issueHome, extraArgs = [] } = {}) {
  const driver = new IssueDriver(hs, {
    config,
    extension: receiverEntry(),
    env: { ...hubEnv(up), ...env },
    issueHome,
    extraArgs,
  })
  driver.start()
  return driver
}

/** Wait until the upstream registry does/does not contain `session`. */
export async function waitForSubscription(up, session, { present = true, timeout = 20000 } = {}) {
  return waitFor(
    async () => {
      const subs = await up.subscriptions()
      return subs.some((s) => s.session === session) === present
    },
    { timeout },
  )
}

/**
 * Shut the host down the way a launcher would: close stdin, which drives OMP's
 * RPC input loop to EOF, disposes the session (emitting `session_shutdown`) and
 * calls `process.exit(0)`. Returns how long shutdown took and the exit record.
 */
export async function gracefulShutdown(session, { timeout = 10000 } = {}) {
  const started = Date.now()
  try {
    session.child.stdin.end()
  } catch {
    /* already gone */
  }
  await Promise.race([
    new Promise((r) => session.child.once('exit', r)),
    new Promise((r) => setTimeout(r, timeout)),
  ])
  return { ms: Date.now() - started, exit: session.exit }
}

export { createHarness, readJsonFile, waitFor, path }
