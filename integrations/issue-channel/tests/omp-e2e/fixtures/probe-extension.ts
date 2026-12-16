// Test-only probe extension for the OMP acceptance harness.
//
// This is NOT the extension under test. It exists so the harness can prove, on
// its own, that the real OMP host loads an explicit `-e` extension, dispatches
// extension slash commands over RPC, and starts a native model turn on request.
//
// Behaviour is driven entirely by env vars set by the harness; it makes no
// network calls and reads no credentials:
//   E2E_PROBE_READY  - path to write a load/receipt JSON (optional)
//   E2E_PROBE_TRACE  - append-only JSONL of command executions (optional)
//
// Commands:
//   /probe turn <text>   -> pi.sendUserMessage(text) (one native turn)
//   /probe ready         -> write E2E_PROBE_READY
//   /probe notify <text> -> ctx.ui.notify
//   /probe shutdown      -> ctx.shutdown()

import fs from 'node:fs'
import type { ExtensionAPI } from '@oh-my-pi/pi-coding-agent'

function trace(event: Record<string, unknown>): void {
  const file = process.env.E2E_PROBE_TRACE
  if (!file) return
  try {
    fs.appendFileSync(file, JSON.stringify({ at: Date.now(), ...event }) + '\n')
  } catch {}
}

function writeReady(patch: Record<string, unknown>): void {
  const file = process.env.E2E_PROBE_READY
  if (!file) return
  try {
    fs.writeFileSync(file, JSON.stringify({ at: Date.now(), ...patch }))
  } catch {}
}

export default function (pi: ExtensionAPI): void {
  pi.on('session_start', (_event, ctx) => {
    trace({ kind: 'session_start', mode: ctx.mode, sessionId: ctx.sessionManager.getSessionId() })
    writeReady({ loaded: true, sessionId: ctx.sessionManager.getSessionId() })
  })

  pi.registerCommand('probe', {
    description: 'Test-only probe (not production)',
    handler: async (args, ctx) => {
      const [verb, ...rest] = String(args ?? '').trim().split(/\s+/)
      const text = rest.join(' ')
      trace({ kind: 'command', verb, text, sessionId: ctx.sessionManager.getSessionId() })
      if (verb === 'turn') {
        pi.sendUserMessage(text || 'probe turn')
      } else if (verb === 'ready') {
        writeReady({ loaded: true, ready: true, sessionId: ctx.sessionManager.getSessionId() })
      } else if (verb === 'ghexec') {
        const res = await pi.exec('gh', rest.length ? rest : ['api', 'user'])
        trace({ kind: 'ghexec', argv: rest, stdout: res.stdout, stderr: res.stderr, code: res.code })
      } else if (verb === 'notify') {
        ctx.ui.notify(text || 'probe notify', 'info')
      } else if (verb === 'shutdown') {
        ctx.shutdown()
      } else {
        ctx.ui.notify(`probe: ${verb ?? '(none)'}`, 'info')
      }
    },
  })
}
