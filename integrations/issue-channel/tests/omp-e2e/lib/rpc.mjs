// Minimal OMP RPC (JSONL over stdin/stdout) client for the acceptance harness.
//
// The wire format is newline-delimited JSON frames (see
// @oh-my-pi/pi-coding-agent/src/modes/rpc). Commands carry an optional `id`;
// responses echo it; events stream as they happen. We read every frame into
// `frames`, resolve `request()` promises by id, and let tests await event
// predicates.

import { spawn } from 'node:child_process'
import readline from 'node:readline'

export function spawnOmp({ bin, args, env, cwd }) {
  return spawn(bin, args, { env, cwd, stdio: ['pipe', 'pipe', 'pipe'] })
}

export class RpcSession {
  constructor(child) {
    this.child = child
    this.frames = []
    this.stderr = ''
    this.exit = null
    this._seq = 0
    this._pending = new Map()
    this._waiters = new Set()
    this._closed = false

    this._rl = readline.createInterface({ input: child.stdout })
    this._rl.on('line', line => {
      const trimmed = line.trim()
      if (!trimmed) return
      let frame
      try {
        frame = JSON.parse(trimmed)
      } catch {
        this._onProtocolError(`unparseable frame: ${trimmed.slice(0, 200)}`)
        return
      }
      this._handleFrame(frame)
    })

    child.stderr.on('data', d => {
      this.stderr += d.toString()
    })
    child.on('exit', (code, signal) => {
      this.exit = { code, signal }
      this._closed = true
      for (const [, rej] of this._pending) rej(new Error(`omp exited (code=${code} signal=${signal})`))
      this._pending.clear()
      this._notify()
    })
  }

  _onProtocolError(message) {
    for (const [, rej] of this._pending) rej(new Error(message))
    this._pending.clear()
  }

  _handleFrame(frame) {
    this.frames.push(frame)
    if (frame && frame.id && frame.type === 'response' && this._pending.has(frame.id)) {
      const { resolve } = this._pending.get(frame.id)
      this._pending.delete(frame.id)
      resolve(frame)
    }
    this._notify()
  }

  _notify() {
    for (const w of [...this._waiters]) w()
  }

  send(obj) {
    if (this._closed) throw new Error('omp process already exited')
    this.child.stdin.write(JSON.stringify(obj) + '\n')
  }

  request(command, { timeout = 30000 } = {}) {
    const id = command.id ?? `req_${++this._seq}`
    const promise = new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this._pending.delete(id)
        reject(new Error(`RPC request timed out: ${command.type} (${id})`))
      }, timeout)
      this._pending.set(id, {
        resolve: frame => {
          clearTimeout(timer)
          resolve(frame)
        },
        reject: err => {
          clearTimeout(timer)
          reject(err)
        },
      })
    })
    this.send({ ...command, id })
    return promise
  }

  waitFor(predicate, { timeout = 20000, from = 0 } = {}) {
    const existing = this.frames.slice(from).find(predicate)
    if (existing) return Promise.resolve(existing)
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this._waiters.delete(check)
        reject(new Error(`RPC waitFor timed out after ${timeout}ms`))
      }, timeout)
      const check = () => {
        const found = this.frames.slice(from).find(predicate)
        if (found) {
          clearTimeout(timer)
          this._waiters.delete(check)
          resolve(found)
        }
      }
      this._waiters.add(check)
      check()
    })
  }

  /** Wait until `predicate(frames)` is true; resolves the frames snapshot. */
  waitUntil(predicate, { timeout = 20000 } = {}) {
    const check0 = () => predicate(this.frames)
    if (check0()) return Promise.resolve(this.frames)
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this._waiters.delete(check)
        reject(new Error(`RPC waitUntil timed out after ${timeout}ms`))
      }, timeout)
      const check = () => {
        if (predicate(this.frames)) {
          clearTimeout(timer)
          this._waiters.delete(check)
          resolve(this.frames)
        }
      }
      this._waiters.add(check)
      check()
    })
  }

  events(type) {
    return this.frames.filter(f => f?.type === type)
  }

  async ready(timeout = 30000) {
    await this.waitFor(f => f?.type === 'ready', { timeout })
    return this.request({ type: 'negotiate_protocol', protocolVersion: 1 }, { timeout })
  }

  /** Send a prompt and resolve with its response frame (does not wait for the turn). */
  async prompt(message, { timeout = 30000 } = {}) {
    const response = await this.request({ type: 'prompt', message }, { timeout })
    return response
  }

  async getAvailableCommands(timeout = 20000) {
    const res = await this.request({ type: 'get_available_commands' }, { timeout })
    return res?.data?.commands ?? []
  }

  async close({ signal = 'SIGTERM', timeout = 5000 } = {}) {
    if (this._closed) return
    try {
      this.child.stdin.end()
    } catch {}
    try {
      this.child.kill(signal)
    } catch {}
    await new Promise(resolve => {
      const timer = setTimeout(resolve, timeout)
      this.child.once('exit', () => {
        clearTimeout(timer)
        resolve()
      })
    })
  }
}

// Convenience: turn-count proxy is the provider request list; here we expose
// the frames that mark native turns for assertions that prefer host events.
export function agentStarted(frame) {
  return frame?.type === 'agent_start'
}
export function turnStarted(frame) {
  return frame?.type === 'turn_start'
}
