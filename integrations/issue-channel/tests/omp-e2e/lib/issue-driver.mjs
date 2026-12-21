// Drives the OMP issue-channel extension as a black box: writes the
// OMP_ISSUE_CONFIG the spec defines, starts a real `omp` RPC host with the
// extension loaded, and exposes the observable surface the acceptance suite
// needs (readiness file, native-turn count, gh reads).
//
// It encodes the OMP-SPEC.md contract only. It never imports or inspects the
// extension's own modules.

import fs from 'node:fs'
import path from 'node:path'
import { readJsonFile, waitFor } from './harness.mjs'

/**
 * Readiness is a precondition (host start plus the extension's first poll on a
 * loaded machine), not a latency claim about the extension, so it gets the
 * suite's whole per-test budget rather than a hidden cap. The gate is asserted
 * by the caller: a timed-out readiness wait must fail the case, never be read as
 * "the baseline is probably committed by now".
 */
export const READY_TIMEOUT_MS = 60_000

/** Count the issue-subresource reads the extension performed, by kind. */
export function pollKinds(invocations) {
  let comments = 0
  let events = 0
  for (const invocation of invocations) {
    const argv = invocation?.argv?.join(' ') ?? ''
    if (/\/comments\b/.test(argv)) comments++
    else if (/\/events\b/.test(argv)) events++
  }
  return { comments, events }
}

/**
 * Does a local poll of this mode read the events stream? Per OMP-SPEC.md
 * ("Cost") only `label` and `all` need `/events`; `comments` reads the comment
 * tail alone, so its comment reads are already whole polls.
 */
export function readsEvents(mode) {
  return mode === 'label' || mode === 'all'
}

/**
 * Whole polls observed: a poll reads every stream its mode needs, so the count
 * is its least-advanced stream.
 */
export function completePolls(invocations, mode = 'comments') {
  const { comments, events } = pollKinds(invocations)
  return readsEvents(mode) ? Math.min(comments, events) : comments
}

/** Config v1 defaults matching OMP-SPEC.md, with `issue: o/r#42`. */
export function localConfig(overrides = {}) {
  return {
    version: 1,
    transport: 'local',
    issue: 'o/r#42',
    name: 'manager',
    mode: 'comments',
    from: 'alice',
    mentions: '@bob',
    trusted: ['alice'],
    pollSeconds: 1,
    ...overrides,
  }
}

export class IssueDriver {
  constructor(hs, { config = localConfig(), extension, env = {}, issueHome, extraArgs = [], readyName = 'ready.json' } = {}) {
    this.hs = hs
    this.config = config
    this.extension = extension
    this.env = env
    this.extraArgs = extraArgs
    this.configPath = path.join(hs.dirs.control, `config-${Math.random().toString(36).slice(2, 8)}.json`)
    this.issueHome = issueHome ?? path.join(hs.dirs.control, 'issue-home')
    this.readyPath = path.join(hs.dirs.control, readyName)
    this.issueRef = this.config?.issue ?? 'o/r#42'
    this.session = null
  }

  writeConfig(config = this.config) {
    fs.mkdirSync(path.dirname(this.configPath), { recursive: true })
    fs.writeFileSync(this.configPath, JSON.stringify(config))
  }

  start() {
    if (this.config) this.writeConfig()
    else {
      try {
        fs.rmSync(this.configPath, { force: true })
      } catch {}
    }
    // Drop any readiness file from an earlier run so waitReady() observes a
    // fresh publish rather than a stale one.
    try {
      fs.rmSync(this.readyPath, { force: true })
    } catch {}
    const base = {
      OMP_ISSUE_HOME: this.issueHome,
      OMP_ISSUE_READY: this.readyPath,
      ...this.env,
    }
    if (this.config) base.OMP_ISSUE_CONFIG = this.configPath
    this.session = this.hs.startRpc({ extension: this.extension, args: this.extraArgs, env: base })
    return this.session
  }
  async waitReady({ ready = true, timeout = READY_TIMEOUT_MS } = {}) {
    return waitFor(
      () => {
        const j = readJsonFile(this.readyPath)
        return j && j.ready === ready ? j : null
      },
      { timeout },
    )
  }

  readReady() {
    return readJsonFile(this.readyPath)
  }

  turnCount() {
    return this.hs.provider.requests.length
  }

  requests() {
    return this.hs.provider.requests
  }

  turnBodies() {
    return this.hs.provider.requests.map(r => r.body)
  }

  /** Concatenated user-visible text of every request body seen so far. */
  allPromptText() {
    return this.turnBodies()
      .map(b => JSON.stringify(b?.messages ?? []))
      .join('\n')
  }

  async waitForTurns(n, { timeout = 20000 } = {}) {
    return waitFor(() => this.turnCount() >= n, { timeout })
  }

  /**
   * Wait until `n` *complete* issue-subresource polls have been observed.
   *
   * A poll reads every stream its mode needs (`comments`, plus `/events` for
   * `label`/`all`); the fixture logs an invocation only after it has read the
   * state file, so a logged read is the minimum evidence that the read behind
   * the extension's watermark really happened. Counting one in-flight read of a
   * two-stream mode (as this once did) is satisfied while the same poll's other
   * read is still in flight, so a caller can inject an event into the very poll
   * it is waiting on — which the extension then folds into its baseline and
   * never delivers.
   */
  async waitForPolls(n = 1, { timeout = 15000 } = {}) {
    return waitFor(() => completePolls(this.hs.ghInvocations(), this.config?.mode) >= n, { timeout })
  }

  /**
   * Compact forensic snapshot for gate failures: it must be possible to tell
   * "the host never got ready", "the host stopped polling" and "the extension is
   * holding an undelivered wake" apart from the failure message alone.
   */
  evidence() {
    return {
      ready: this.readReady(),
      ghReads: pollKinds(this.hs.ghInvocations()),
      turns: this.turnCount(),
      notifies: this.notifies().slice(-3),
      stderrTail: (this.session?.stderr ?? '').slice(-600),
    }
  }

  /** Wait until the turn count has been stable at >= min for `quiet` ms. */
  async waitForQuiet({ quiet = 2000, timeout = 20000 } = {}) {
    const deadline = Date.now() + timeout
    let last = this.turnCount()
    let lastChange = Date.now()
    for (;;) {
      await new Promise(r => setTimeout(r, 200))
      const now = this.turnCount()
      if (now !== last) {
        last = now
        lastChange = Date.now()
      } else if (Date.now() - lastChange >= quiet) {
        return now
      }
      if (Date.now() > deadline) return now
    }
  }

  /** User-visible notifications the extension emitted via ctx.ui.notify. */
  notifies() {
    return this.session.frames
      .filter(f => f.type === 'extension_ui_request' && f.method === 'notify')
      .map(f => String(f.message ?? ''))
  }

  async waitForNotify(pattern, { timeout = 15000 } = {}) {
    return waitFor(() => this.notifies().some(m => pattern.test(m)), { timeout })
  }

  command(text, opts) {
    return this.session.prompt(text, opts)
  }

  attach(issue = this.issueRef) {
    return this.command(`/issue attach ${issue}`)
  }

  trust(login) {
    return this.command(`/issue trust ${login}`)
  }

  status() {
    return this.command('/issue status')
  }

  detach() {
    return this.command('/issue detach')
  }

  watch(args) {
    return this.command(`/issue watch ${args}`)
  }

  async stop() {
    if (this.session) await this.session.close()
  }

  // ---- gh state helpers ------------------------------------------------------

  seed({ comments = [], events = [], issue = this.issueRef, user = { login: 'test-agent' }, ...rest }) {
    const key = issue
    this.hs.setGhState({
      user,
      issue: { number: issueNumber(key), title: 'Seeded issue', state: 'open', ...(rest.issue ?? {}) },
      comments: comments.map(c => ({ issue: key, ...c })),
      events: events.map(e => ({ issue: key, ...e })),
      ...(rest.failures ? { failures: rest.failures } : {}),
      ...(rest.loginFailure ? { loginFailure: rest.loginFailure } : {}),
    })
  }

  addComment({ id, login, body, issue = this.issueRef }) {
    this.hs.mutateGhState(s => {
      s.comments = s.comments ?? []
      s.comments.push({ id, issue, user: { login }, body, html_url: `https://example.test/${issue.replace('#', '/issues/')}#issuecomment-${id}` })
    })
  }

  addEvent({ id, login, event, label, issue = this.issueRef }) {
    this.hs.mutateGhState(s => {
      s.events = s.events ?? []
      s.events.push({ id, issue, event, actor: { login }, ...(label ? { label: { name: label } } : {}) })
    })
  }
}

export function issueNumber(ref) {
  const m = String(ref).match(/#(\d+)$/)
  return m ? Number(m[1]) : null
}
