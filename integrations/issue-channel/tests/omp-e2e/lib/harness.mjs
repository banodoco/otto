// Shared acceptance harness for the OMP issue-channel extension.
//
// Guarantees, by construction:
//   * an isolated HOME and agent dir (PI_CODING_AGENT_DIR) under a temp root,
//   * a fake `gh` first on PATH that only serves the read-only REST surface,
//   * a loopback OpenAI-compatible provider wired in via models.yml,
//   * a real `omp` process (default on PATH, overridable with OMP_BIN) driven
//     over its JSONL RPC protocol.
//
// Nothing here reaches the network, reads real credentials, or touches ~/.omp.

import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { startMockProvider } from './mock-provider.mjs'
import { RpcSession, spawnOmp } from './rpc.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const FIXTURES_DIR = path.resolve(HERE, '..', 'fixtures')
export const REPO_ROOT = path.resolve(HERE, '..', '..', '..')

// Env keys that must never leak into the child: real credentials, sibling
// issue-channel state, or an inherited OMP/Pi profile.
const SCRUB_EXACT = new Set([
  'ANTHROPIC_API_KEY',
  'ANTHROPIC_OAUTH_TOKEN',
  'OPENAI_API_KEY',
  'GEMINI_API_KEY',
  'COPILOT_GITHUB_TOKEN',
  'GH_TOKEN',
  'GITHUB_TOKEN',
  'PI_PROFILE',
  'OMP_PROFILE',
  'PI_CODING_AGENT_DIR',
])
const SCRUB_PREFIXES = ['OMP_ISSUE_', 'ISSUECHAN_', 'E2E_']
const SCRUB_SUFFIXES = ['_API_KEY']

export function resolveOmpBin() {
  return process.env.OMP_BIN || 'omp'
}

export function ompVersion(bin = resolveOmpBin()) {
  const res = spawnSync(bin, ['--version'], { encoding: 'utf8' })
  const out = `${res.stdout ?? ''}${res.stderr ?? ''}`.trim()
  const m = out.match(/(\d+\.\d+\.\d+)/)
  return { raw: out, version: m ? m[1] : null, status: res.status }
}

function sanitizedEnv() {
  const env = {}
  for (const [k, v] of Object.entries(process.env)) {
    if (v === undefined) continue
    if (SCRUB_EXACT.has(k)) continue
    if (SCRUB_PREFIXES.some(p => k.startsWith(p))) continue
    if (SCRUB_SUFFIXES.some(s => k.endsWith(s))) continue
    env[k] = v
  }
  return env
}

/** Locate the extension entry under test without reading its source. */
export function extensionEntry() {
  const candidate = path.join(REPO_ROOT, 'adapters', 'omp', 'index.ts')
  return fs.existsSync(candidate) ? candidate : null
}

export async function createHarness(options = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'omp-e2e-'))
  const dirs = {
    root,
    home: path.join(root, 'home'),
    agent: path.join(root, 'agent'),
    control: path.join(root, 'control'),
    work: path.join(root, 'work'),
    sessions: path.join(root, 'sessions'),
    bin: path.join(root, 'bin'),
  }
  for (const dir of Object.values(dirs)) fs.mkdirSync(dir, { recursive: true })

  const provider = await startMockProvider()
  const ghState = path.join(dirs.control, 'gh-state.json')
  const ghLog = path.join(dirs.control, 'gh-log.jsonl')
  writeGhState(ghState, options.ghState ?? { user: { login: 'test-agent' }, comments: [], events: [] })
  fs.writeFileSync(ghLog, '')

  // models.yml points OMP at the loopback provider through its real HTTP stack.
  fs.writeFileSync(
    path.join(dirs.agent, 'models.yml'),
    [
      'providers:',
      '  e2e-local:',
      `    baseUrl: "${provider.url}"`,
      '    apiKey: "e2e-local-not-a-secret"',
      '    api: "openai-completions"',
      '    models:',
      '      - id: "e2e-deterministic"',
      '        name: "E2E Deterministic"',
      '        reasoning: false',
      '        input: ["text"]',
      '        supportsTools: true',
      '        cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }',
      '        contextWindow: 1000000',
      '        maxTokens: 4096',
      '',
    ].join('\n'),
  )

  const ompBin = resolveOmpBin()
  const sessions = new Set()

  function baseEnv(extra = {}) {
    return {
      ...sanitizedEnv(),
      HOME: dirs.home,
      PI_CODING_AGENT_DIR: dirs.agent,
      PATH: `${FIXTURES_DIR}:${dirs.bin}:${process.env.PATH ?? ''}`,
      E2E_GH_STATE: ghState,
      E2E_GH_LOG: ghLog,
      TMPDIR: dirs.control,
      ...extra,
    }
  }

  function defaultArgs(extraArgs = []) {
    return [
      '--mode',
      'rpc',
      '--model',
      'e2e-local/e2e-deterministic',
      '--no-title',
      '--no-skills',
      '--no-rules',
      '--no-lsp',
      '--no-extensions',
      '--session-dir',
      dirs.sessions,
      ...extraArgs,
    ]
  }

  function startRpc({ args = [], env = {}, cwd = dirs.work, extension = null } = {}) {
    const fullArgs = defaultArgs(extension ? ['-e', extension, ...args] : args)
    const child = spawnOmp({ bin: ompBin, args: fullArgs, env: baseEnv(env), cwd })
    const session = new RpcSession(child)
    sessions.add(session)
    return session
  }

  function setGhState(next) {
    writeGhState(ghState, next)
  }

  function mutateGhState(mutator) {
    const current = readGhState(ghState)
    mutator(current)
    writeGhState(ghState, current)
    return current
  }

  function ghInvocations() {
    try {
      return fs
        .readFileSync(ghLog, 'utf8')
        .split('\n')
        .filter(Boolean)
        .map(line => JSON.parse(line))
    } catch {
      return []
    }
  }

  async function cleanup() {
    for (const session of sessions) {
      try {
        await session.close()
      } catch {}
    }
    await provider.close()
    try {
      fs.rmSync(root, { recursive: true, force: true })
    } catch {}
  }

  return {
    root,
    dirs,
    provider,
    ompBin,
    ghStatePath: ghState,
    ghLogPath: ghLog,
    startRpc,
    setGhState,
    mutateGhState,
    ghInvocations,
    readGhState: () => readGhState(ghState),
    baseEnv,
    cleanup,
  }
}

function writeGhState(file, state) {
  fs.writeFileSync(file, JSON.stringify(state, null, 2))
}

function readGhState(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'))
  } catch {
    return {}
  }
}

export function readJsonFile(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'))
  } catch {
    return null
  }
}

export async function waitFor(predicate, { timeout = 10000, interval = 50 } = {}) {
  const deadline = Date.now() + timeout
  for (;;) {
    const value = await predicate()
    if (value) return value
    if (Date.now() > deadline) return null
    await new Promise(resolve => setTimeout(resolve, interval))
  }
}

export { RpcSession }
