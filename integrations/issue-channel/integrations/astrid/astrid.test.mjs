// Tests for the Astrid integration: config contract, launcher, and the idempotent installer/doctor.
// Disposable temp dirs only; a fake `omp` binary; no network, no real OMP, no real HOME.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { parseIssueRef, normalizeConfig, readClaim, canonicalIssue, boardUrl } from './config.mjs'
import { buildLaunch, main } from './launch.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const LAUNCH = path.join(HERE, 'launch.mjs')
const INSTALL = path.join(HERE, 'install.sh')
const DOCTOR = path.join(HERE, 'doctor.sh')

function tmp(prefix = 'astrid-') { return fs.mkdtempSync(path.join(os.tmpdir(), prefix)) }

// A throwaway checkout with a dummy extension entry and a fake `omp` that records how it was called.
function fixture() {
  const root = tmp()
  const repo = path.join(root, 'repo')
  fs.mkdirSync(path.join(repo, 'adapters', 'omp'), { recursive: true })
  const ext = path.join(repo, 'adapters', 'omp', 'index.ts')
  fs.writeFileSync(ext, 'export default function () {}\n')
  const dump = path.join(root, 'dump')
  fs.mkdirSync(dump)
  const omp = path.join(root, 'omp')
  fs.writeFileSync(omp, `#!/usr/bin/env bash
if [[ "\${1:-}" == --version ]]; then echo "19.6.1"; exit 0; fi
printf '%s\\n' "\$@" > "$DUMP/argv"
printf '%s' "\$OMP_ISSUE_CONFIG" > "$DUMP/config-env"
printf '%s' "\$OMP_ISSUE_HOME" > "$DUMP/home-env"
exit 0
`, { mode: 0o755 })
  const home = path.join(root, 'home')
  const bin = path.join(root, 'bin')
  const runEnv = { ...process.env, HOME: root, DUMP: dump }
  return { root, repo, ext, dump, omp, home, bin, runEnv }
}

test('parseIssueRef / canonicalIssue / boardUrl cover GitHub and Linear', () => {
  assert.deepEqual(parseIssueRef('o/r#42'), { repo: 'o/r', issue: 42 })
  assert.deepEqual(parseIssueRef('https://github.com/o/r/issues/42'), { repo: 'o/r', issue: 42 })
  assert.deepEqual(parseIssueRef('ENG-123'), { repo: 'linear:ENG', issue: 123 })
  assert.throws(() => parseIssueRef('o/r'), /invalid issue ref/)
  assert.equal(canonicalIssue({ repo: 'o/r', issue: 42 }), 'o/r#42')
  assert.equal(boardUrl({ repo: 'o/r', issue: 42 }), 'https://github.com/o/r/issues/42')
  assert.equal(boardUrl({ repo: 'linear:ENG', issue: 123 }), 'https://linear.app/issue/ENG-123')
})

test('normalizeConfig validates modes, trusted and rejects secrets', () => {
  const base = { version: 1, transport: 'local', issue: 'o/r#42', name: 'manager', mode: 'off' }
  assert.deepEqual(normalizeConfig(base), { version: 1, transport: 'local', issue: 'o/r#42', name: 'manager', mode: 'off' })
  assert.throws(() => normalizeConfig({ ...base, mode: 'comments' }), /trusted/)
  assert.equal(normalizeConfig({ ...base, mode: 'comments', trusted: ['alice'] }).trusted[0], 'alice')
  assert.throws(() => normalizeConfig({ ...base, version: 2 }), /version/)
  assert.throws(() => normalizeConfig({ ...base, transport: 'email' }), /transport/)
  assert.throws(() => normalizeConfig({ ...base, mode: 'bot' }), /mode for local/)
  assert.throws(() => normalizeConfig({ ...base, pollSeconds: 0 }), /pollSeconds/)
  assert.throws(() => normalizeConfig({ ...base, apiKey: 'x' }), /secret-looking key/)
  assert.throws(() => normalizeConfig({ ...base, token: 'x' }), /secret-looking key/)
})

test('normalizeConfig carries the comments `to` recipient and keeps it local', () => {
  const base = { version: 1, transport: 'local', issue: 'o/r#42', name: 'chairman', mode: 'comments', trusted: ['alice'] }
  assert.equal(normalizeConfig({ ...base, to: ' chairman ' }).to, 'chairman')
  assert.throws(() => normalizeConfig({ ...base, to: '' }), /to must be a non-empty string/)
  assert.throws(() => normalizeConfig({ ...base, to: 42 }), /to must be a non-empty string/)
  assert.throws(() => normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'board', trusted: ['a'],
    python: '/p', ottoPath: '/o', workspace: '/w', run: 'r', session: 's', to: 'chairman' }), /not valid for otto/)
})

test('readClaim accepts the common receipt aliases', () => {
  const f = path.join(tmp(), 'claim.json')
  fs.writeFileSync(f, JSON.stringify({ board_url: 'https://github.com/o/r/issues/42', role: 'manager' }))
  assert.deepEqual(readClaim(f), { board: 'https://github.com/o/r/issues/42', name: 'manager' })
  fs.writeFileSync(f, JSON.stringify({ name: 'x' }))
  assert.throws(() => readClaim(f), /no board/)
})

test('buildLaunch resolves config, env and argv (mode off by default, no prompt)', () => {
  const plan = buildLaunch({ board: 'o/r#42', name: 'manager', mode: 'off', transport: 'local', home: '/tmp/h', ext: '/e/index.ts', omp: 'omp' })
  assert.equal(plan.config.mode, 'off')
  assert.equal(plan.childEnv.OMP_ISSUE_CONFIG, '/tmp/h/omp-issue-config.json')
  assert.equal(plan.childEnv.OMP_ISSUE_HOME, '/tmp/h')
  // A launch attaches and waits: no unsolicited initial message.
  assert.deepEqual(plan.argv, ['-e', '/e/index.ts'])
  // --prompt opts into an initial message.
  const prompted = buildLaunch({ board: 'o/r#42', name: 'manager', mode: 'off', transport: 'local', home: '/tmp/h', ext: '/e/index.ts', prompt: 'kick off' })
  assert.deepEqual(prompted.argv, ['-e', '/e/index.ts', 'kick off'])
})

test('buildLaunch default state/config paths are per-launch unique so same-role launches cannot clobber', () => {
  // Same role, different assignments, no explicit --home: the defaults must differ.
  const a = buildLaunch({ board: 'o/r#1', name: 'manager', mode: 'off', transport: 'local', ext: '/e/index.ts' })
  const b = buildLaunch({ board: 'o/r#2', name: 'manager', mode: 'off', transport: 'local', ext: '/e/index.ts' })
  assert.notEqual(a.configOut, b.configOut)
  assert.notEqual(a.home, b.home)
  // An explicit --home/--config-out is still honoured verbatim.
  const c = buildLaunch({ board: 'o/r#1', name: 'manager', mode: 'off', transport: 'local', home: '/tmp/h', ext: '/e/index.ts' })
  assert.equal(c.home, '/tmp/h')
  assert.equal(c.configOut, '/tmp/h/omp-issue-config.json')
})

test('launch --dry-run prints the config and command without writing or launching', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#42', '--name', 'manager', '--home', f.home, '--ext', f.ext, '--omp', f.omp, '--dry-run'], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  assert.match(res.stdout, /"mode": "off"/)
  assert.match(res.stdout, /-e .*index\.ts/)
  assert.equal(fs.existsSync(path.join(f.home, 'omp-issue-config.json')), false)
  assert.equal(fs.existsSync(path.join(f.dump, 'argv')), false)
})

test('launch writes a 0600 config and execs omp with the OMP_ISSUE_* env', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#42', '--name', 'manager', '--mode', 'comments', '--trusted', 'alice', '--home', f.home, '--ext', f.ext, '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  const cfgPath = path.join(f.home, 'omp-issue-config.json')
  assert.equal(fs.statSync(cfgPath).mode & 0o777, 0o600)
  const cfg = JSON.parse(fs.readFileSync(cfgPath, 'utf8'))
  assert.equal(cfg.mode, 'comments')
  assert.deepEqual(cfg.trusted, ['alice'])
  assert.equal('token' in cfg, false)
  assert.equal(fs.readFileSync(path.join(f.dump, 'config-env'), 'utf8'), cfgPath)
  assert.equal(fs.readFileSync(path.join(f.dump, 'home-env'), 'utf8'), f.home)
  const argv = fs.readFileSync(path.join(f.dump, 'argv'), 'utf8').split('\n').filter(Boolean)
  assert.deepEqual(argv, ['-e', f.ext], 'no unsolicited prompt is appended by default')
})

test('launch appends a prompt only when --prompt is given', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#42', '--name', 'manager', '--prompt', 'begin the run', '--home', f.home, '--ext', f.ext, '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  const argv = fs.readFileSync(path.join(f.dump, 'argv'), 'utf8').split('\n').filter(Boolean)
  assert.deepEqual(argv, ['-e', f.ext, 'begin the run'])
})

test('concurrent same-role launches with different assignments write distinct config files', () => {
  const f = fixture()
  const run = (board) => spawnSync('node', [LAUNCH, '--board', board, '--name', 'manager', '--home', f.home, '--config-out', path.join(f.home, `${board.replace(/[^\w]/g, '_')}.json`), '--ext', f.ext, '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  const [a, b] = [run('o/r#1'), run('o/r#2')]
  assert.equal(a.status, 0, a.stderr)
  assert.equal(b.status, 0, b.stderr)
  const cfgA = JSON.parse(fs.readFileSync(path.join(f.home, 'o_r_1.json'), 'utf8'))
  const cfgB = JSON.parse(fs.readFileSync(path.join(f.home, 'o_r_2.json'), 'utf8'))
  assert.equal(cfgA.issue, 'o/r#1')
  assert.equal(cfgB.issue, 'o/r#2')
})

test('launch fails visibly when the extension is missing', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#42', '--name', 'manager', '--home', f.home, '--ext', path.join(f.root, 'nope.ts'), '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 3)
  assert.match(res.stderr, /extension not found/)
})

test('main() reports a bad mode instead of launching', () => {
  const code = main(['--board', 'o/r#42', '--name', 'manager', '--mode', 'nonsense'], { env: {} })
  assert.equal(code, 2)
})

test('install is idempotent and leaves the launcher pointing at this repo', () => {
  const f = fixture()
  for (let i = 0; i < 2; i++) {
    const res = spawnSync('bash', [INSTALL, '--repo', f.repo, '--ext', f.ext, '--bin', f.bin, '--home', f.home], { encoding: 'utf8', env: f.runEnv })
    assert.equal(res.status, 0, `${res.stderr}`)
  }
  assert.equal(fs.readFileSync(path.join(f.home, 'extension'), 'utf8').trim(), f.ext)
  const launcher = path.join(f.bin, 'omp-issue')
  assert.ok(fs.existsSync(launcher))
  assert.match(fs.readFileSync(launcher, 'utf8'), /launch\.mjs/)
})

test('install --dry-run writes nothing', () => {
  const f = fixture()
  const res = spawnSync('bash', [INSTALL, '--dry-run', '--repo', f.repo, '--ext', f.ext, '--bin', f.bin, '--home', f.home], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  assert.match(res.stdout, /DRY/)
  assert.equal(fs.existsSync(f.bin), false)
  assert.equal(fs.existsSync(f.home), false)
})

test('install refuses a missing extension', () => {
  const f = fixture()
  const res = spawnSync('bash', [INSTALL, '--repo', f.repo, '--ext', path.join(f.root, 'gone.ts'), '--bin', f.bin, '--home', f.home], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 1)
  assert.match(res.stderr, /extension not found/)
})

test('doctor passes on a good setup and fails on a missing extension', () => {
  const f = fixture()
  spawnSync('bash', [INSTALL, '--repo', f.repo, '--ext', f.ext, '--bin', f.bin, '--home', f.home], { encoding: 'utf8', env: f.runEnv })
  const ok = spawnSync('bash', [DOCTOR, '--repo', f.repo, '--ext', f.ext, '--bin', f.bin, '--omp', f.omp, '--json'], { encoding: 'utf8', env: f.runEnv })
  assert.equal(ok.status, 0, `${ok.stdout}\n${ok.stderr}`)
  assert.match(ok.stdout, /"ok":true/)
  assert.match(ok.stdout, /PASS omp version 19\.6\.1/)
  const bad = spawnSync('bash', [DOCTOR, '--repo', f.repo, '--ext', path.join(f.root, 'gone.ts'), '--bin', f.bin, '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  assert.equal(bad.status, 1)
  assert.match(bad.stderr, /FAIL extension entry/)
})

test('normalizeConfig accepts an otto board assignment', () => {
  const cfg = normalizeConfig({
    version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'],
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'release-1-plan-1', session: 'manager',
  })
  assert.equal(cfg.transport, 'otto')
  assert.equal(cfg.mode, 'board')
  // Flat, exactly like the extension's own config reader; no nested `otto`.
  assert.deepEqual(cfg, {
    version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'],
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'release-1-plan-1', session: 'manager',
  })
  // The logical board label keeps its spaces (an Otto header value).
  assert.equal(normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'manager', mode: 'board', trusted: ['alice'],
    python: '/usr/bin/python3', ottoPath: '/opt/otto', workspace: '/tmp/ws', run: 'r', session: 'manager', board: 'release 17 plan 145' }).board,
  'release 17 plan 145')
  assert.throws(() => normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'board', trusted: ['a'],
    python: '/p', ottoPath: '/o', workspace: '/w', run: 'r', session: 's', board: 'a\nb' }), /printable line/)
  assert.throws(() => normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'board', trusted: ['a'] }), /requires python/)
  assert.throws(() => normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'comments', trusted: ['a'] }), /mode for otto/)
  assert.throws(() => normalizeConfig({ version: 1, transport: 'otto', issue: 'o/r#7', name: 'm', mode: 'board', trusted: ['a'], python: '/p', ottoPath: '/o', workspace: '/w', run: 'r', session: 's', from: 'alice' }), /not valid for otto/)
})

test('launch writes an otto assignment config and execs omp', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#7', '--name', 'manager', '--transport', 'otto', '--mode', 'board', '--trusted', 'alice',
    '--python', '/usr/bin/python3', '--otto-path', '/opt/otto', '--workspace', '/tmp/ws', '--run', 'release-1-plan-1', '--session', 'manager',
    '--home', f.home, '--ext', f.ext, '--omp', f.omp], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  const cfg = JSON.parse(fs.readFileSync(path.join(f.home, 'omp-issue-config.json'), 'utf8'))
  assert.equal(cfg.transport, 'otto')
  assert.equal(cfg.mode, 'board')
  assert.equal(cfg.run, 'release-1-plan-1')
  assert.equal(cfg.ottoPath, '/opt/otto')
  assert.equal('otto' in cfg, false, 'otto fields are flat, as the extension reads them')
  assert.equal('sessionId' in cfg, false, 'the native OMP session UUID is not in the file')
})

test('launch --dry-run prints the otto config without writing', () => {
  const f = fixture()
  const res = spawnSync('node', [LAUNCH, '--board', 'o/r#7', '--name', 'manager', '--transport', 'otto', '--mode', 'board', '--trusted', 'alice',
    '--python', '/usr/bin/python3', '--otto-path', '/opt/otto', '--workspace', '/tmp/ws', '--run', 'r1', '--session', 'manager',
    '--home', f.home, '--ext', f.ext, '--omp', f.omp, '--dry-run'], { encoding: 'utf8', env: f.runEnv })
  assert.equal(res.status, 0, res.stderr)
  assert.match(res.stdout, /"transport": "otto"/)
  assert.equal(fs.existsSync(path.join(f.home, 'omp-issue-config.json')), false)
})
