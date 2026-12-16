#!/usr/bin/env node
// Otto integration CLI: a safe, read-only preflight for the controller eligibility / single-writer rule.
//
//   node integrations/otto/check.mjs --omp 17.4.0 [--controller 0.5.0] [--interactive]
//   node integrations/otto/check.mjs --branch task/87/1 --session sessB [--writer task/87/1:sessA:live]...
// No I/O beyond argv, no host access, no network.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { controllerEligibility, singleWriterGuard, parseOmpVersion } from './controller.mjs'

function parse(argv) {
  const o = { writers: [] }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    const val = () => { if (i + 1 >= argv.length) throw new Error(`${a} needs a value`); return argv[++i] }
    switch (a) {
      case '--omp': o.omp = val(); break
      case '--controller': o.controller = val(); break
      case '--interactive': o.interactive = true; break
      case '--branch': o.branch = val(); break
      case '--session': o.session = val(); break
      case '--writer': { const [branch, sessionId, live] = val().split(':'); o.writers.push({ branch, sessionId, live: live === 'live' }); break }
      case '-h': case '--help': o.help = true; break
      default: throw new Error(`unknown option ${a}`)
    }
  }
  return o
}

export function run(argv) {
  const o = parse(argv)
  if (o.help) { console.log('Usage: check.mjs --omp <ver> [--controller <ver>] [--interactive] | --branch <b> --session <s> [--writer b:s:live]'); return 0 }
  if (o.branch !== undefined) {
    const r = singleWriterGuard({ branch: o.branch, sessionId: o.session, writers: o.writers })
    if (r.ok) { console.log(`ok: ${r.reason}`); return 0 }
    console.error(`refused: ${r.reason}`); return 1
  }
  const r = controllerEligibility({ controllerVersion: o.controller ?? '0.5.0', ompVersion: parseOmpVersion(o.omp) ?? o.omp, interactive: !!o.interactive })
  if (r.ok) { console.log(`ok: ${r.reason}`); return 0 }
  console.error(`refused: ${r.reason}`); return 1
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  let code
  try { code = run(process.argv.slice(2)) } catch (e) { console.error(`check: ${e.message}`); code = 2 }
  process.exitCode = code
}
