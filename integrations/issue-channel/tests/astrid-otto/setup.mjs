// Shared setup for the Astrid Dev → Otto → OMP acceptance tests
// (`tests/astrid-otto/otto.test.mjs` and `tests/omp-e2e/otto.test.mjs`).
//
// Two interpreters, never mixed:
//   * `PIN_PYTHON` runs the Astrid Dev plan-claim fixture against the *pinned*
//     Otto (bea16be4) installed in the pin venv. Its genuine distribution
//     metadata is verified against `astrid-dev/otto.toml` (`assertPin`) — never
//     fabricated — so a wrong pin fails loudly instead of passing vacuously.
//   * `currentPython()` is a separate interpreter the watcher uses to import the
//     current-Otto checkout by path (Otto's own `watch_board_file`).
//
// Every path comes from the environment (documented in
// `adapters/omp/otto/README.md`); the defaults are stable sibling-work-tree
// locations, never a machine-specific absolute path or a random-suffixed
// directory.
import { execFileSync, spawn } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))

export const REPO = path.resolve(HERE, '..', '..')
export const FIXTURE = path.join(HERE, "fixture")
export const OTTO_CURRENT = process.env.OTTO_TEST_OTTO_CURRENT ?? path.resolve(REPO, '..', '..')
export const ASTRID_DEV = process.env.OTTO_TEST_ASTRID_DEV ?? path.resolve(OTTO_CURRENT, '..', 'astrid-dev')
export const PIN_PYTHON = process.env.OTTO_TEST_PIN_PYTHON ?? path.join(ASTRID_DEV, '.venv', 'bin', 'python')
export const PYTHON_CMD = process.env.OTTO_TEST_PYTHON ?? 'python3'

let cachedPython
/**
 * The *current* interpreter (absolute), used by the watcher to import the
 * current-Otto checkout by path. This is deliberately not the pin venv: a
 * wrong `ottoPath` must fail to import rather than silently fall back to the
 * pinned Otto that lives in the pin venv's site-packages.
 */
export function currentPython() {
  if (cachedPython !== undefined) return cachedPython
  if (path.isAbsolute(PYTHON_CMD)) {
    cachedPython = fs.existsSync(PYTHON_CMD) ? PYTHON_CMD : null
    return cachedPython
  }
  try {
    cachedPython = execFileSync(PYTHON_CMD, ['-c', 'import sys; print(sys.executable)'], { encoding: 'utf8' }).trim() || null
  } catch {
    cachedPython = null
  }
  return cachedPython
}

/** Absolute path to the canonical board issue URL for a fixture manifest. */
export function boardUrl(fx) {
  return `https://github.com/${fx.repository}/issues/${fx.board}`
}

/** The fixture-only watcher env: a read-only fake `gh`, never production credentials. */
export function watcherEnv(fx) {
  return { WF3_FAKE_GH_STATE: fx.stateFile, GH_TOKEN: 'fixture-token', OTTO_BOARD_CACHE: '1' }
}

/**
 * BLOCKED reason for genuinely missing external prerequisites (the generic
 * `node --test` suite), or `null` when they are all present. A *present but
 * wrong* pin is never a skip — see `assertPin`.
 */
export function blockedReason() {
  const missing = []
  if (!fs.existsSync(path.join(ASTRID_DEV, 'otto.toml'))) missing.push(`astrid-dev checkout ${ASTRID_DEV}`)
  if (!fs.existsSync(path.join(OTTO_CURRENT, 'otto', 'boards.py'))) missing.push(`current-Otto checkout ${OTTO_CURRENT}`)
  if (!fs.existsSync(PIN_PYTHON)) missing.push(`pinned venv python ${PIN_PYTHON}`)
  if (!currentPython()) missing.push(`current interpreter (OTTO_TEST_PYTHON=${PYTHON_CMD})`)
  return missing.length ? `BLOCKED: missing external prerequisite(s): ${missing.join('; ')}` : null
}

/** BLOCKED reason when only the pinned-venv check cannot run, else `null`. */
export function pinBlockedReason() {
  const missing = []
  if (!fs.existsSync(PIN_PYTHON)) missing.push(`pinned venv python ${PIN_PYTHON}`)
  if (!fs.existsSync(path.join(ASTRID_DEV, 'otto.toml'))) missing.push(`astrid-dev checkout ${ASTRID_DEV}`)
  return missing.length ? `BLOCKED: missing external prerequisite(s): ${missing.join('; ')}` : null
}

/**
 * Build `node:test` options that skip only when `reason` is a non-empty string.
 * (`{ skip: null }` still skips in current Node, so the key must be omitted.)
 */
export function gate(reason, extra = {}) {
  return reason ? { skip: reason, ...extra } : { ...extra }
}

// Reads the installed banodoco-otto distribution's real metadata (its version
// and the git commit in `direct_url.json`) and asks Astrid Dev's own
// `otto_pin_problem` whether it matches the workspace pin. Nothing here
// fabricates dist-info; a mismatch is reported, not hidden.
const PIN_SCRIPT = `
import json, sys
from pathlib import Path
from importlib.metadata import distribution, PackageNotFoundError
sys.path.insert(0, sys.argv[1])
root = Path(sys.argv[2])
report = {"executable": sys.executable, "installed": False, "version": None,
          "commit": None, "editable": False, "problem": None}
try:
    dist = distribution("banodoco-otto")
except PackageNotFoundError:
    dist = None
if dist is not None:
    report["installed"] = True
    report["version"] = dist.version
    try:
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
    except Exception:
        direct = {}
    report["commit"] = (direct.get("vcs_info") or {}).get("commit_id")
    report["editable"] = bool((direct.get("dir_info") or {}).get("editable"))
import astrid_dev
report["problem"] = astrid_dev.otto_pin_problem(root)
print(json.dumps(report))
`

/**
 * Genuine pinned-Otto metadata report for a workspace.
 * `root` is the directory whose `otto.toml` holds the `[otto].commit` pin
 * (default: the astrid-dev checkout). The installed distribution is always
 * read from the pin venv; a mismatch surfaces in `problem`.
 */
export function ottoPinReport({ astridDev = ASTRID_DEV, root = astridDev, python = PIN_PYTHON } = {}) {
  const out = execFileSync(python, ['-B', '-c', PIN_SCRIPT, path.join(astridDev, 'scripts'), root], {
    cwd: astridDev,
    encoding: 'utf8',
  })
  return JSON.parse(out)
}

/**
 * Fail loudly unless the pinned venv really is the Otto commit that
 * `astrid-dev/otto.toml` pins. Returns the report on success.
 */
export function assertPin(options = {}) {
  const astridDev = options.astridDev ?? ASTRID_DEV
  const pinned = fs.readFileSync(path.join(astridDev, 'otto.toml'), 'utf8')
    .match(/\[otto\][\s\S]*?commit\s*=\s*"([0-9a-f]{40})"/)?.[1]
  if (!pinned) throw new Error(`astrid-dev ${astridDev}/otto.toml has no [otto].commit pin`)
  const report = ottoPinReport({ ...options, astridDev })
  if (!report.installed) throw new Error(`wrong pin: banodoco-otto is not installed for ${PIN_PYTHON}`)
  if (report.problem) throw new Error(`wrong pin: ${report.problem}`)
  if (report.commit !== pinned) {
    throw new Error(`wrong pin: installed Otto commit ${report.commit} != astrid-dev otto.toml pin ${pinned}`)
  }
  return report
}

/** Environment for the pinned fixture Python (plan-claim harness + board vocabulary). */
export function fixtureEnv(extra = {}) {
  return {
    ...process.env,
    PYTHONDONTWRITEBYTECODE: '1',
    PYTHONPATH: path.join(ASTRID_DEV, 'scripts'),
    ...extra,
  }
}

/** Spawn a process and resolve its stdout, rejecting (with stderr) on non-zero exit. */
export function run(file, args, { env, cwd } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(file, args, { env, cwd, stdio: ['ignore', 'pipe', 'pipe'] })
    let out = ''
    let err = ''
    child.stdout.on('data', (d) => { out += d })
    child.stderr.on('data', (d) => { err += d })
    child.on('error', reject)
    child.on('exit', (code) => (code === 0 ? resolve(out) : reject(new Error(`${file} exited ${code}: ${err || out}`))))
  })
}

/**
 * Run the pinned Astrid Dev plan-claim fixture into `<tmpRoot>/astrid`,
 * verify the pin, and return the canonical board manifest plus helpers that
 * write real board comments into the same fake-GitHub state.
 */
export async function createFixture(tmpRoot, { verifyPin = true } = {}) {
  if (verifyPin) assertPin()
  const persist = path.join(tmpRoot, 'astrid')
  await run(PIN_PYTHON, ['-B', path.join(FIXTURE, 'prepare.py'), persist], { env: fixtureEnv() })
  const manifest = JSON.parse(fs.readFileSync(path.join(persist, 'manifest.json'), 'utf8'))
  const fx = {
    ...manifest,
    tmpRoot,
    boardUrl: boardUrl(manifest),
    /** Add or edit one board comment in the fixture's fake-GitHub state. */
    async comment(spec) {
      const file = path.join(tmpRoot, `comment-${randomUUID()}.json`)
      fs.writeFileSync(file, JSON.stringify({
        repository: manifest.repository,
        stateFile: manifest.stateFile,
        workspaceRoot: manifest.workspaceRoot,
        ...spec,
      }))
      return JSON.parse(await run(PIN_PYTHON, ['-B', path.join(FIXTURE, 'comment.py'), file], { env: fixtureEnv() }))
    },
    /** Replace one issue body (e.g. to append a rollover continuation marker). */
    async setIssueBody(number, body) {
      return this.comment({ op: 'set-body', board: number, body })
    },
    /** Create the continuation segment issue a rollover points at. */
    async addIssue({ number, title, body }) {
      return this.comment({ op: 'add-issue', number, title, body })
    },
    /** A well-formed addressed REQUEST with overridable fields. */
    request(extra = {}) {
      return {
        op: 'add', board: manifest.board, run: manifest.run, kind: 'REQUEST',
        fromRole: 'lead', fromSession: manifest.lead, toRole: 'manager', toSession: manifest.manager,
        body: 'Review the scratch demo evidence.', author: 'alice', ...extra,
      }
    },
  }
  return fx
}
