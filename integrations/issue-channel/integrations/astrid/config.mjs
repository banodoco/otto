// Astrid integration: the public OMP_ISSUE_* config contract.
//
// The OMP issue extension reads a private JSON file named by OMP_ISSUE_CONFIG (see OMP-SPEC.md "Config v1").
// This module is the single source of truth for that file: parse a canonical board ref, normalize/validate the
// config, and read a plan-claim receipt. It stores no credentials and never contacts the network.
//
// Config v1:
//   { version:1, transport:"local"|"hub", issue:"owner/repo#42", name:"manager", mode,
//     from?, mentions?, to?, by?, trusted:[...], pollSeconds? }
//   local modes: all | comments | label | off
//   hub   modes: bot | updates | off
//   off = attached with no watch (a launcher default: attaching alone never spends tokens)
//
// Node builtins only.
import fs from 'node:fs'

export const TRANSPORTS = ['local', 'hub', 'otto']
export const LOCAL_MODES = ['all', 'comments', 'label', 'off']
export const HUB_MODES = ['bot', 'updates', 'off']
export const OTTO_MODES = ['board', 'off']
export const NAME_RE = /^[A-Za-z0-9_.-]+$/
// Never put these in the config: they belong in the environment or the server's env file.
const SECRET_KEY_RE = /token|secret|password|passwd|api[_-]?key|credential|bearer/i

// The otto board assignment: absolute machine paths plus the run/role/session it
// addresses. The native OMP session UUID is added by the extension at start.
const OTTO_FIELDS = ['python', 'ottoPath', 'workspace', 'run', 'session', 'board', 'actionableTypes', 'ackTimeoutSeconds', 'startupTimeoutSeconds', 'baseline', 'env', 'pathPrepend']

function ottoConfig(raw, mode) {
  const out = {}
  for (const field of ['python', 'ottoPath', 'workspace']) {
    if (raw[field] === undefined) { if (mode !== 'off') throw new Error(`otto config requires ${field}`); continue }
    if (typeof raw[field] !== 'string' || !raw[field].startsWith('/')) throw new Error(`otto config ${field} must be an absolute path`)
    out[field] = raw[field]
  }
  for (const field of ['run', 'session']) {
    if (raw[field] === undefined || raw[field] === null || raw[field] === '') { if (mode !== 'off') throw new Error(`otto config requires ${field}`); continue }
    if (typeof raw[field] !== 'string' || !raw[field].trim() || /\s/.test(raw[field].trim())) throw new Error(`otto config ${field} must be a non-empty token`)
    out[field] = raw[field].trim()
  }
  // The logical board label is an Otto header value: a single printable line.
  if (raw.board !== undefined && raw.board !== null && raw.board !== '') {
    if (typeof raw.board !== 'string' || raw.board !== raw.board.trim() || /[\u0000-\u001f\u007f]/.test(raw.board)) throw new Error('otto config board must be a non-empty single printable line')
    out.board = raw.board
  }
  if (raw.pathPrepend !== undefined) {
    if (!Array.isArray(raw.pathPrepend) || raw.pathPrepend.some(p => typeof p !== 'string' || !p.startsWith('/'))) throw new Error('otto config pathPrepend must be absolute paths')
    out.pathPrepend = [...raw.pathPrepend]
  }
  if (raw.env !== undefined) {
    if (raw === null || typeof raw.env !== 'object' || Array.isArray(raw.env) || Object.values(raw.env).some(v => typeof v !== 'string')) throw new Error('otto config env must be an object of string values')
    out.env = { ...raw.env }
  }
  for (const field of ['actionableTypes', 'ackTimeoutSeconds', 'startupTimeoutSeconds', 'baseline']) {
    if (raw[field] !== undefined) out[field] = raw[field]
  }
  return out
}

// owner/repo#42, its GitHub URL, or linear:ENG#123 / ENG-123 (matches the Pi adapter's ref grammar).
export function parseIssueRef(text) {
  const t = String(text ?? '').trim()
  const gh = t.match(/^([\w.-]+\/[\w.-]+)#([1-9]\d*)$/) ?? t.match(/^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/([1-9]\d*)(?:[/?#].*)?$/)
  if (gh) return { repo: gh[1], issue: Number(gh[2]) }
  const lin = t.match(/^linear:([A-Za-z0-9]+)#([1-9]\d*)$/) ?? t.match(/^([A-Za-z0-9]+)-([1-9]\d*)$/) ?? t.match(/^https:\/\/linear\.app\/[^/]+\/issue\/([A-Za-z0-9]+)-([1-9]\d*)(?:[/?#].*)?$/)
  if (lin) return { repo: `linear:${lin[1].toUpperCase()}`, issue: Number(lin[2]) }
  throw new Error(`invalid issue ref ${JSON.stringify(t)}: use owner/repo#42 or a GitHub issue URL`)
}

export const isLinear = repo => /^linear:[A-Za-z0-9]+$/.test(repo ?? '')

export function canonicalIssue({ repo, issue }) {
  return isLinear(repo) ? `${repo.slice(7)}-${issue}` : `${repo}#${issue}`
}

export function boardUrl({ repo, issue }) {
  return isLinear(repo) ? `https://linear.app/issue/${repo.slice(7)}-${issue}` : `https://github.com/${repo}/issues/${issue}`
}

// Return the config with a stable key order and only the recognized fields, or throw on anything invalid.
export function normalizeConfig(raw) {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('config must be a JSON object')
  for (const k of Object.keys(raw)) if (SECRET_KEY_RE.test(k)) throw new Error(`config must not contain the secret-looking key ${JSON.stringify(k)}; keep secrets in the environment`)
  if (raw.version !== 1) throw new Error('config version must be 1')
  if (!TRANSPORTS.includes(raw.transport)) throw new Error(`config transport must be one of ${TRANSPORTS.join(', ')}`)
  const ref = parseIssueRef(raw.issue)
  if (typeof raw.name !== 'string' || !NAME_RE.test(raw.name)) throw new Error('config name must match [A-Za-z0-9_.-]+')
  const modes = raw.transport === 'hub' ? HUB_MODES : raw.transport === 'otto' ? OTTO_MODES : LOCAL_MODES
  const mode = raw.mode ?? 'off'
  if (!modes.includes(mode)) throw new Error(`config mode for ${raw.transport} must be one of ${modes.join(', ')}`)
  if (raw.pollSeconds !== undefined && (!Number.isInteger(raw.pollSeconds) || raw.pollSeconds < 1 || raw.pollSeconds > 86400)) {
    throw new Error('config pollSeconds must be an integer 1..86400')
  }
  const trusted = raw.trusted === undefined ? undefined : raw.trusted
  if (trusted !== undefined) {
    if (!Array.isArray(trusted) || trusted.some(a => typeof a !== 'string' || !a.trim())) throw new Error('config trusted must be an array of GitHub logins')
    if (mode !== 'off' && trusted.length === 0) throw new Error('active config needs a non-empty trusted array of GitHub logins')
  } else if (mode !== 'off') {
    throw new Error('active config needs a non-empty trusted array of GitHub logins')
  }
  for (const key of ['from', 'mentions', 'to', 'by', 'label']) {
    if (raw[key] === undefined) continue
    if (typeof raw[key] !== 'string' || !raw[key].trim()) throw new Error(`config ${key} must be a non-empty string`)
    if (raw.transport === 'otto') throw new Error(`config ${key} is not valid for otto transport`)
  }
  const out = { version: 1, transport: raw.transport, issue: canonicalIssue(ref), name: raw.name, mode }
  for (const key of ['from', 'mentions', 'to', 'by']) if (raw[key] !== undefined) out[key] = raw[key].trim()
  if (trusted?.length) out.trusted = trusted.map(a => a.trim())
  if (raw.pollSeconds !== undefined) out.pollSeconds = raw.pollSeconds
  // Otto assignment fields are flat, exactly as the extension's own
  // `normalizeConfig` (adapters/omp/src/config.mjs) and the otto transport
  // (adapters/omp/otto#validateOtto) read them; a nested object is rejected.
  if (raw.transport === 'otto') Object.assign(out, ottoConfig(raw, mode))
  return out
}

// Read a plan-claim receipt (or any { board, name } object). The exact receipt spelling is Otto's; the common
// aliases are accepted so a captured receipt works without editing.
export function readClaim(file) {
  let raw
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')) } catch (e) { throw new Error(`unreadable claim receipt ${file}: ${e.message}`) }
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('claim receipt must be a JSON object')
  const board = raw.board ?? raw.board_url ?? raw.boardUrl ?? raw.url ?? raw.issue
  const name = raw.name ?? raw.session ?? raw.role
  if (!board) throw new Error('claim receipt has no board (board / board_url / url)')
  if (!name) throw new Error('claim receipt has no name (name / session / role)')
  return { board: String(board), name: String(name) }
}
