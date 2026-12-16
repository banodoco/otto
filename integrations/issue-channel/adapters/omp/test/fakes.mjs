// Shared test fakes: a controllable timer, a fake `gh`, an OMP session-file
// writer, and a duck-typed OMP host. No real GitHub, OMP process or network.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

/** Deterministic timers: nothing fires until the test advances time. */
export class FakeTimers {
  constructor() {
    this.timers = new Map();
    this.next = 1;
    this.now = 0;
  }

  setTimeout(fn, ms = 0) {
    const id = this.next++;
    this.timers.set(id, { fn, at: this.now + Math.max(0, ms) });
    return id;
  }

  clearTimeout(id) {
    this.timers.delete(id);
  }

  pending() {
    return this.timers.size;
  }

  /** Advance time, running every due timer and letting its async continuations settle. */
  async advance(ms = 0) {
    this.now += ms;
    for (let guard = 0; guard < 100_000; guard++) {
      const due = [...this.timers.entries()]
        .filter(([, t]) => t.at <= this.now)
        .sort((a, b) => a[1].at - b[1].at || a[0] - b[0]);
      if (!due.length) {
        await drain();
        if (![...this.timers.values()].some((t) => t.at <= this.now)) return;
        continue;
      }
      const [id, timer] = due[0];
      this.timers.delete(id);
      await timer.fn();
      await drain();
    }
    throw new Error('FakeTimers.advance did not settle');
  }
}

/** Let fire-and-forget async continuations progress. */
export async function drain(rounds = 4) {
  for (let i = 0; i < rounds; i++) await new Promise((resolve) => setImmediate(resolve));
}

export function sleep(ms = 0) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Drain the microtask + macrotask queue a few times. */
export async function settle(rounds = 5) {
  for (let i = 0; i < rounds; i++) await new Promise((resolve) => setImmediate(resolve));
}

/**
 * Fake `gh api`. Records calls so tests can assert read-only usage, and returns
 * JSON the way `gh api --paginate --slurp` would.
 */
export class GitHubFake {
  constructor({ login = 'me' } = {}) {
    this.login = login;
    this.commentPages = [[]];
    this.eventPages = [[]];
    this.issue = { number: 1, title: 'T', html_url: '', labels: [], pull_request: undefined };
    this.failure = null; // { code, stderr } to force a classified failure
    this.calls = [];
    this.readsGate = null;
  }

  setComments(list, pageSize = 0) {
    this.commentPages = pageSize > 0 ? chunk(list, pageSize) : [list];
    return this;
  }

  setEvents(list, pageSize = 0) {
    this.eventPages = pageSize > 0 ? chunk(list, pageSize) : [list];
    return this;
  }

  exec(command, args) {
    this.calls.push([command, ...args]);
    if (command !== 'gh') {
      const err = new Error(`${command}: command not found`);
      err.code = 'ENOENT';
      throw err;
    }
    const joined = args.join(' ');
    const respond = () => {
      if (this.failure) return { stdout: '', stderr: this.failure.stderr, code: this.failure.code ?? 1, killed: false };
      if (joined === 'api user') return ok({ login: this.login });
      if (/repos\/[^/]+\/[^/]+\/issues\/\d+$/.test(joined)) return ok(this.issue);
      if (joined.includes('/comments')) return ok(this.commentPages);
      if (joined.includes('/events')) return ok(this.eventPages);
      return { stdout: '', stderr: `unexpected gh call: ${joined}`, code: 1, killed: false };
    };
    // Optional gate: a test can hold an in-flight comments/events read open to
    // simulate a slow poll that resolves after a detach/rebind.
    if (this.readsGate && (joined.includes('/comments') || joined.includes('/events'))) {
      return this.readsGate.then(respond);
    }
    return respond();
  }

  /** Hold comments/events reads open until the returned release() resolves them. */
  holdReads() {
    let release;
    this.readsGate = new Promise((resolve) => {
      release = resolve;
    });
    return () => {
      this.readsGate = null;
      release();
    };
  }
}

function ok(value) {
  return { stdout: JSON.stringify(value), stderr: '', code: 0, killed: false };
}

function chunk(list, size) {
  const out = [];
  for (let i = 0; i < list.length; i += size) out.push(list.slice(i, i + size));
  return out.length ? out : [[]];
}

export function comment(id, login, body, extra = {}) {
  return { id, body, html_url: `https://github.com/o/r/issues/1#issuecomment-${id}`, created_at: '2026-01-01T00:00:00Z', user: { login, type: extra.type ?? 'User' }, ...extra };
}

export function labelEvent(id, login, name) {
  return { id, event: 'labeled', label: { name }, actor: { login }, created_at: '2026-01-01T00:00:00Z', html_url: `https://github.com/o/r/issues/1#event-${id}` };
}

/** Write an OMP session file including the optional fixed-width title slot. */
export function writeSessionFile(file, { id, parentSession, title = '' } = {}) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const lines = [
    JSON.stringify({ type: 'title', v: 1, title, updatedAt: '2026-01-01T00:00:00Z', pad: ' '.repeat(32) }),
    JSON.stringify({ type: 'session', version: 3, id, timestamp: '2026-01-01T00:00:00Z', cwd: '/tmp', ...(parentSession ? { parentSession } : {}) }),
  ];
  fs.writeFileSync(file, `${lines.join('\n')}\n`);
  return file;
}

/** Append a persisted user message entry (the shape OMP writes). */
export function appendUserMessage(file, content) {
  const entry = { type: 'message', id: crypto.randomUUID(), parentId: null, timestamp: new Date().toISOString(), message: { role: 'user', content } };
  fs.appendFileSync(file, `${JSON.stringify(entry)}\n`);
}

/**
 * Duck-typed OMP host. `api` mimics `ExtensionAPI`; `ctx` mimics
 * `ExtensionContext` (without managed timers so injected FakeTimers are used).
 */
export function createHost({ sessionId, sessionFile, cwd = '/tmp', mode = 'tui', gh = new GitHubFake() } = {}) {
  const handlers = new Map();
  const commands = new Map();
  const sent = [];
  const notifications = [];
  const statuses = new Map();
  let idle = true;
  let pending = false;

  const ctx = {
    mode,
    cwd,
    hasUI: mode === 'tui',
    ui: {
      notify(message, type = 'info') {
        notifications.push({ message, type });
      },
      setStatus(key, text) {
        statuses.set(key, text);
      },
    },
    sessionManager: {
      getSessionId: () => sessionId,
      getSessionFile: () => sessionFile,
    },
    isIdle: () => idle,
    hasPendingMessages: () => pending,
  };

  const api = {
    on(event, handler) {
      const list = handlers.get(event) ?? [];
      list.push(handler);
      handlers.set(event, list);
    },
    registerCommand(name, def) {
      commands.set(name, def);
    },
    exec(command, args, options) {
      return Promise.resolve(gh.exec(command, args, options));
    },
    sendUserMessage(content, options) {
      sent.push({ content, options });
      return undefined;
    },
  };

  return {
    api,
    ctx,
    sent,
    notifications,
    statuses,
    handlers,
    commands,
    gh,
    setIdle(value) {
      idle = value;
    },
    setPending(value) {
      pending = value;
    },
    async fire(event, ctxOverride = ctx) {
      for (const handler of handlers.get(event.type) ?? []) await handler(event, ctxOverride);
    },
    async runCommand(name, args = '', ctxOverride = ctx) {
      const def = commands.get(name);
      if (!def) throw new Error(`no command ${name}`);
      return def.handler(args, ctxOverride);
    },
    lastSent() {
      return sent[sent.length - 1];
    },
  };
}
