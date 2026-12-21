// Issue references, trusted-sender logins, mention boundaries and the /issue
// argument grammar. Pure functions only: no I/O, no host access, no globals.

/** GitHub logins: 1..39 chars, alphanumeric with interior hyphens. */
export const LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
/** Session/target names surfaced to the hub and readiness file. */
export const NAME = /^[A-Za-z0-9_.-]{1,64}$/;
const REPO = /^([\w.-]+)\/([\w.-]+)$/;
const ISSUE_REF = /^([\w.-]+\/[\w.-]+)#([1-9]\d*)$/;
const ISSUE_URL = /^https?:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/([1-9]\d*)(?:[/?#].*)?$/;

/**
 * A login is a GitHub handle, optionally carrying the App marker `[bot]`
 * (e.g. `dependabot[bot]`). The slug before the marker must still match LOGIN,
 * so `[bot]` alone is rejected; `loginKey` stays exact so a bare user cannot
 * spoof a trusted App.
 */
export function isValidLogin(value) {
  if (typeof value !== 'string') return false;
  return LOGIN.test(value.endsWith('[bot]') ? value.slice(0, -5) : value);
}

/** Normalize a login for comparison (GitHub logins are case-insensitive). */
export function loginKey(value) {
  return typeof value === 'string' ? value.toLowerCase() : '';
}

/**
 * Parse `owner/repo#42` or a canonical GitHub issue URL into `{owner, repo, number}`.
 * A pull-request URL (`/pull/N`) is rejected: this extension watches issues only.
 */
export function parseIssueRef(input) {
  const text = String(input ?? '').trim();
  const url = text.match(ISSUE_URL);
  if (url) {
    const [owner, repo] = url[1].split('/');
    return { owner, repo, number: Number(url[2]) };
  }
  if (/^https?:\/\//i.test(text)) throw new Error(`Not a GitHub issue link: ${text}`);
  const ref = text.match(ISSUE_REF);
  if (ref) {
    const [owner, repo] = ref[1].split('/');
    return { owner, repo, number: Number(ref[2]) };
  }
  throw new Error(`Invalid issue reference: ${text}; use owner/repo#42 or an issue URL`);
}

/** Canonical `owner/repo#42` string for a parsed ref. */
export function canonicalRef(ref) {
  return `${ref.owner}/${ref.repo}#${ref.number}`;
}

export function parseRefText(input) {
  return canonicalRef(parseIssueRef(input));
}

/** Split a canonical ref back into its parts; throws on anything else. */
export function splitCanonical(text) {
  const m = String(text ?? '').trim().match(ISSUE_REF);
  if (!m) throw new Error(`Invalid canonical issue reference: ${text}`);
  const [owner, repo] = m[1].split('/');
  return { owner, repo, number: Number(m[2]) };
}

/**
 * Exact mention match: `@bob` matches "@bob", "hi @bob.", "@bob!" but never
 * "@bobby" or "x@bob". Boundary classes use the GitHub login alphabet.
 */
export function mentionPattern(mention) {
  const login = String(mention).replace(/^@/, '');
  if (!isValidLogin(login)) throw new Error(`Invalid mention: ${mention}; use @login`);
  const escaped = login.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`(^|[^A-Za-z0-9_-])@${escaped}(?![A-Za-z0-9_-])`);
}

export function mentionsLogin(body, mention) {
  if (typeof body !== 'string') return false;
  return mentionPattern(mention).test(body);
}

export const MODES = Object.freeze({
  local: Object.freeze(['all', 'comments', 'label', 'off']),
  hub: Object.freeze(['bot', 'updates', 'off']),
  otto: Object.freeze(['board', 'off']),
});

const DASH_FLAGS = Object.freeze({
  '--from': 'from',
  '--mentions': 'mentions',
  '--by': 'by',
  '--to': 'to',
});

export const WATCH_USAGE =
  'Usage: /issue watch all | comments [--from <login>] [--mentions @login] [--to <name>] | label <name> [--by <login>] | off';

/**
 * Parse the arguments of `/issue watch ...` into
 * `{mode, from?, mentions?, to?, label?, by?}`.
 * Filters accept both `--flag value` and `--flag=value`. Criteria combine with AND.
 */
export function parseWatchArgs(input, transport = 'local') {
  const text = String(input ?? '').trim();
  if (!text) throw new Error(WATCH_USAGE);
  const tokens = text.split(/\s+/);
  const mode = tokens.shift();
  if (!MODES[transport].includes(mode)) {
    throw new Error(`Mode "${mode}" is not available for ${transport} transport. ${WATCH_USAGE}`);
  }
  const out = { mode };
  if (mode === 'off' || mode === 'all' || mode === 'bot' || mode === 'updates' || mode === 'board') {
    if (tokens.length) throw new Error(`Mode "${mode}" takes no filters. ${WATCH_USAGE}`);
    return out;
  }
  if (mode === 'label') {
    const label = tokens.shift();
    if (!label || label.startsWith('--')) throw new Error(`Mode "label" needs a label name. ${WATCH_USAGE}`);
    out.label = label;
  }
  while (tokens.length) {
    const token = tokens.shift();
    const eq = token.indexOf('=');
    const name = eq === -1 ? token : token.slice(0, eq);
    const field = DASH_FLAGS[name];
    if (!field) throw new Error(`Unknown option "${token}". ${WATCH_USAGE}`);
    const value = eq === -1 ? tokens.shift() : token.slice(eq + 1);
    if (value === undefined || value.startsWith('--')) throw new Error(`Option "${name}" needs a value. ${WATCH_USAGE}`);
    out[field] = value;
  }
  if (mode === 'comments' && out.by !== undefined) throw new Error(`"by" applies to label mode. ${WATCH_USAGE}`);
  if (mode === 'comments' && out.label !== undefined) throw new Error(`Unexpected filter. ${WATCH_USAGE}`);
  if (mode === 'label' && (out.from !== undefined || out.mentions !== undefined || out.to !== undefined)) {
    throw new Error(`"from"/"mentions"/"to" apply to comments mode. ${WATCH_USAGE}`);
  }
  if (out.from !== undefined && !isValidLogin(out.from)) throw new Error(`Invalid --from login: ${out.from}`);
  if (out.by !== undefined && !isValidLogin(out.by)) throw new Error(`Invalid --by login: ${out.by}`);
  // A board recipient name, not a login: Otto roles may look like logins and the
  // value is compared as a whole envelope `to:` token, never resolved.
  if (out.to !== undefined && !NAME.test(out.to)) throw new Error(`Invalid --to name: ${out.to}; use a board recipient name`);
  if (out.mentions !== undefined) {
    const m = String(out.mentions);
    if (!m.startsWith('@') || !isValidLogin(m.slice(1))) throw new Error(`Invalid --mentions: ${m}; use @login`);
  }
  return out;
}

/** Parse `/issue trust <login>` / `/issue untrust <login>`. */
export function parseTrustArgs(action, input) {
  const login = String(input ?? '').trim().replace(/^@/, '');
  if (!isValidLogin(login)) throw new Error(`Usage: /issue ${action} <login>`);
  return login;
}
