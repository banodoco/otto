#!/usr/bin/env node
// Astrid integration: the assignment launcher.
//
// Starts one OMP session from a structured canonical board URL and a named assignment, consuming the public
// OMP_ISSUE_* config contract. It writes the private config (no secrets), points OMP at the extension with an
// explicit absolute path, and execs OMP. It never subscribes, never contacts the network and stores no
// credentials; mode defaults to "off" (attached, not watching), so attaching alone never spends tokens.
//
//   node integrations/astrid/launch.mjs --claim <receipt.json> [--dry-run]
//   node integrations/astrid/launch.mjs --board owner/repo#42 --name manager [--mode comments --trusted alice]
//
// Node builtins only.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { normalizeConfig, readClaim, parseIssueRef, canonicalIssue } from './config.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const REPO_ROOT = path.resolve(HERE, '..', '..')
const DEFAULT_EXT = path.join(REPO_ROOT, 'adapters', 'omp', 'index.ts')

const USAGE = `Usage: launch.mjs (--claim <receipt.json> | --board <ref> --name <name>) [options] [-- <omp args>]

Start one OMP session bound to a board.
  --claim FILE        plan-claim receipt with a board and a name
  --board REF         owner/repo#42, a GitHub issue URL, or ENG-123
  --name NAME         role/session name (the /bot target)
  --mode MODE         local: all|comments|label|off (default off); hub: bot|updates|off; otto: board|off
  --transport T       local (default), hub, or otto
  --from LOGIN        comments: only this comment author
  --mentions @NAME    comments: only comments mentioning this login
  --to NAME           comments: only comments whose Otto envelope addresses this name
  --by LOGIN          label: only this label actor
  --trusted A,B,C     approved authors (default: none; required for an active mode)
  --poll-seconds N    integer 1..86400
  # otto board transport (machine assignment; requires all of the below):
  --python PATH       Python 3.11+ interpreter for the Otto watcher
  --otto-path DIR     absolute path to the current Otto checkout
  --workspace DIR     the board workspace (holds otto.toml)
  --run ID            the run the board addresses
  --session NAME      the mailbox/session name on that run
  --config-out PATH   where to write OMP_ISSUE_CONFIG (default <home>/omp-issue-config.json)
  --home DIR          OMP_ISSUE_HOME (private per-session state; default is per-launch unique)
  --ready PATH        OMP_ISSUE_READY readiness file
  --omp BIN           OMP executable (default: omp)
  --ext PATH          extension entry (default: <repo>/adapters/omp/index.ts)
  --prompt TEXT       opt-in first message (default: none; a launch attaches and waits)
  --dry-run           print the resolved config and command; write nothing, launch nothing
  --help`

function parseArgs(argv) {
  const o = { mode: 'off', transport: 'local' }
  const ompArgs = []
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    const val = () => { if (i + 1 >= argv.length) throw new Error(`${a} needs a value`); return argv[++i] }
    switch (a) {
      case '--help': case '-h': o.help = true; break
      case '--dry-run': o.dryRun = true; break
      case '--claim': o.claim = val(); break
      case '--board': o.board = val(); break
      case '--name': o.name = val(); break
      case '--mode': o.mode = val(); break
      case '--transport': o.transport = val(); break
      case '--from': o.from = val(); break
      case '--mentions': o.mentions = val(); break
      case '--by': o.by = val(); break
      case '--to': o.to = val(); break
      case '--trusted': o.trusted = val().split(',').map(s => s.trim()).filter(Boolean); break
      case '--poll-seconds': o.pollSeconds = Number(val()); break
      case '--python': o.python = val(); break
      case '--otto-path': o.ottoPath = val(); break
      case '--workspace': o.workspace = val(); break
      case '--run': o.run = val(); break
      case '--session': o.session = val(); break
      case '--config-out': o.configOut = val(); break
      case '--home': o.home = val(); break
      case '--ready': o.ready = val(); break
      case '--omp': o.omp = val(); break
      case '--ext': o.ext = val(); break
      case '--prompt': o.prompt = val(); break
      case '--': ompArgs.push(...argv.slice(i + 1)); i = argv.length; break
      default: throw new Error(`unknown option ${a}`)
    }
  }
  o.ompArgs = ompArgs
  return o
}

// Pure resolver: options (+ a claim receipt) -> the private config, the launcher env, and the OMP argv.
export function buildLaunch(options, { env = process.env } = {}) {
  if (options.help) return { help: true }
  let board = options.board, name = options.name
  if (options.claim) { const c = readClaim(options.claim); board = board ?? c.board; name = name ?? c.name }
  if (!board) throw new Error('a board is required (--claim or --board)')
  if (!name) throw new Error('a name is required (--claim or --name)')
  const ref = parseIssueRef(board)
  const raw = {
    version: 1, transport: options.transport, issue: canonicalIssue(ref), name, mode: options.mode,
    ...(options.from !== undefined ? { from: options.from } : {}),
    ...(options.mentions !== undefined ? { mentions: options.mentions } : {}),
    ...(options.by !== undefined ? { by: options.by } : {}),
    ...(options.to !== undefined ? { to: options.to } : {}),
    ...(options.trusted !== undefined ? { trusted: options.trusted } : {}),
    ...(options.pollSeconds !== undefined ? { pollSeconds: options.pollSeconds } : {}),
    ...(options.transport === 'otto' ? {
      ...(options.python !== undefined ? { python: path.resolve(options.python) } : {}),
      ...(options.ottoPath !== undefined ? { ottoPath: path.resolve(options.ottoPath) } : {}),
      ...(options.workspace !== undefined ? { workspace: path.resolve(options.workspace) } : {}),
      ...(options.run !== undefined ? { run: options.run } : {}),
      ...(options.session !== undefined ? { session: options.session } : {}),
    } : {}),
  }
  const config = normalizeConfig(raw)
  // An explicit --home/--config-out is honoured verbatim. The default home is
  // unique per launch so two concurrent launches that share a role but differ in
  // assignment cannot write the same OMP_ISSUE_CONFIG before OMP reads it.
  const home = options.home !== undefined
    ? path.resolve(options.home)
    : path.join(os.homedir(), '.local', 'state', 'issue-channel', `omp-${name}-${randomUUID().slice(0, 8)}`)
  const configOut = path.resolve(options.configOut ?? path.join(home, 'omp-issue-config.json'))
  const ext = path.resolve(options.ext ?? DEFAULT_EXT)
  const omp = options.omp ?? env.OMP_ISSUE_OMP ?? 'omp'
  // No prompt by default: a launch attaches and waits, spending no turn until a
  // matched event wakes the session. --prompt opts into an initial message.
  const argv = ['-e', ext, ...(options.ompArgs ?? []), ...(options.prompt !== undefined ? [options.prompt] : [])]
  const childEnv = { ...env, OMP_ISSUE_CONFIG: configOut, OMP_ISSUE_HOME: home, ...(options.ready ? { OMP_ISSUE_READY: path.resolve(options.ready) } : {}) }
  return { config, configOut, home, ext, omp, childEnv, argv, dryRun: !!options.dryRun }
}

function writeConfig(file, config) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 })
  const tmp = `${file}.${process.pid}.tmp`
  try {
    fs.writeFileSync(tmp, JSON.stringify(config, null, 2) + '\n', { mode: 0o600, flag: 'wx' })
    fs.renameSync(tmp, file)
  } finally { fs.rmSync(tmp, { force: true }) }
}

export function main(argv, { env = process.env, spawn = spawnSync } = {}) {
  let plan
  try { plan = buildLaunch(parseArgs(argv), { env }) } catch (e) { console.error(`launch: ${e.message}`); return 2 }
  if (plan.help) { console.log(USAGE); return 0 }
  if (plan.config.mode === 'off') console.error(`launch: mode off — the session attaches to ${plan.config.issue} but will not watch until you say so`)
  if (!fs.existsSync(plan.ext)) { console.error(`launch: extension not found at ${plan.ext} (another engineer owns adapters/omp/index.ts; pass --ext)`); return 3 }
  if (plan.dryRun) {
    console.log(`# OMP_ISSUE_CONFIG=${plan.configOut}`)
    console.log(JSON.stringify(plan.config, null, 2))
    console.log(`# ${plan.omp} ${plan.argv.map(a => (/\s/.test(a) ? JSON.stringify(a) : a)).join(' ')}`)
    return 0
  }
  writeConfig(plan.configOut, plan.config)
  const res = spawn(plan.omp, plan.argv, { stdio: 'inherit', env: plan.childEnv })
  if (res.error) { console.error(`launch: could not start ${plan.omp}: ${res.error.message}`); return 127 }
  return res.status ?? 0
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))) {
  // process.exitCode (not process.exit) so piped stdout is fully flushed before exit.
  process.exitCode = main(process.argv.slice(2))
}
