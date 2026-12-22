// Normalize raw GitHub REST objects into candidates and decide which satisfy
// the active criteria. Pure functions: the caller supplies trust and self.
import { loginKey, mentionsLogin } from './refs.mjs';

function positiveId(value) {
  if (typeof value === 'number' && Number.isInteger(value) && value > 0) return value;
  if (typeof value === 'string' && /^[1-9]\d*$/.test(value)) return Number(value);
  return undefined;
}

/** A GitHub App bot login such as `dependabot[bot]`. */
export function isBotLogin(login) {
  return typeof login === 'string' && login.endsWith('[bot]');
}

function actorOf(obj) {
  const login = obj?.user?.login ?? obj?.actor?.login;
  return typeof login === 'string' && login ? login : undefined;
}

/** Normalize a REST issue comment; returns undefined for malformed rows. */
export function normalizeComment(raw, issue) {
  if (!raw || typeof raw !== 'object') return undefined;
  const id = positiveId(raw.id);
  const actor = actorOf(raw);
  if (!id || !actor) return undefined;
  const url = typeof raw.html_url === 'string' ? raw.html_url : issueUrl(issue, `issuecomment-${id}`);
  return {
    kind: 'comment',
    id,
    actor,
    issue,
    url,
    createdAt: typeof raw.created_at === 'string' ? raw.created_at : undefined,
    body: typeof raw.body === 'string' ? raw.body : '',
    bot: raw.user?.type === 'Bot' || isBotLogin(actor),
  };
}

/** Normalize a REST issue event; only label applications become candidates. */
export function normalizeLabelEvent(raw, issue) {
  if (!raw || typeof raw !== 'object' || raw.event !== 'labeled') return undefined;
  const id = positiveId(raw.id);
  const actor = actorOf(raw);
  const label = typeof raw.label?.name === 'string' ? raw.label.name : undefined;
  if (!id || !actor || !label) return undefined;
  const url = typeof raw.html_url === 'string' ? raw.html_url : issueUrl(issue, `event-${id}`);
  return {
    kind: 'label',
    id,
    actor,
    issue,
    url,
    label,
    createdAt: typeof raw.created_at === 'string' ? raw.created_at : undefined,
    bot: isBotLogin(actor),
  };
}

function issueUrl(issue, fragment) {
  const m = String(issue).match(/^([\w.-]+\/[\w.-]+)#(\d+)$/);
  if (!m) return `https://github.com/${issue}`;
  return `https://github.com/${m[1]}/issues/${m[2]}#${fragment}`;
}

// A board comment opens with an Otto header block: canonical envelopes put one
// `key: value` per line and a blank line before the body, while compact ones put
// the same fields on one line separated by `|`. Only the block before the first
// blank line is a header; body prose is never read as one.
const HEADER_BREAK = /\r?\n[ \t]*\r?\n/;

/**
 * Read one field of a leading Otto envelope, or undefined when the comment does
 * not open with one. A field is honoured only as a whole `key: value` segment
 * (keys are lowercase, as Otto's parser requires), so prose that merely mentions
 * `to:` is not a header.
 */
export function envelopeField(body, field) {
  if (typeof body !== 'string') return undefined;
  for (const line of body.split(HEADER_BREAK)[0].split(/\r?\n/)) {
    for (const segment of line.split('|')) {
      const colon = segment.indexOf(':');
      if (colon === -1 || segment.slice(0, colon).trim() !== field) continue;
      const value = segment.slice(colon + 1).trim();
      if (value) return value;
    }
  }
  return undefined;
}

/**
 * Does a comment's envelope address `recipient`? A `to` field may carry a list
 * (`to: owner; chairman`); every entry is compared as a whole token, so
 * `chairman-2`, `otto-lead` and `all` never match `chairman`.
 */
export function envelopeAddresses(body, recipient) {
  const value = envelopeField(body, 'to');
  if (value === undefined) return false;
  const want = String(recipient).toLowerCase();
  return value.split(/[;,]/).some((token) => token.trim().toLowerCase() === want);
}

/**
 * Does a candidate satisfy the active mode and its filters? Filters combine
 * with AND. `from`/`mentions`/`to` apply to comments; `label`/`by` to labels.
 * `to` is the envelope's own recipient field, so it admits only comments that
 * address this reader by name.
 */
export function matchesCriteria(candidate, criteria) {
  const mode = criteria.mode;
  if (mode === 'off') return false;
  if (candidate.kind === 'comment') {
    if (mode !== 'comments' && mode !== 'all') return false;
    if (criteria.from && loginKey(candidate.actor) !== loginKey(criteria.from)) return false;
    if (criteria.mentions && !mentionsLogin(candidate.body, criteria.mentions)) return false;
    if (criteria.to && !envelopeAddresses(candidate.body, criteria.to)) return false;
    return true;
  }
  if (candidate.kind === 'label') {
    if (mode !== 'label' && mode !== 'all') return false;
    if (criteria.label && candidate.label !== criteria.label) return false;
    if (criteria.by && loginKey(candidate.actor) !== loginKey(criteria.by)) return false;
    return true;
  }
  return false;
}

/**
 * Is the actor authorized to wake the agent? Only explicitly trusted senders
 * qualify; the authenticated user is always excluded as self, even if trusted.
 */
export function isTrustedActor(candidate, { trusted, self }) {
  const actor = loginKey(candidate.actor);
  if (!actor) return false;
  if (self && actor === loginKey(self)) return false;
  return trusted.some((entry) => loginKey(entry) === actor);
}

/**
 * Full admission decision for one candidate: must match criteria AND come from
 * a trusted, non-self sender. Bot logins are admissible only when trusted.
 */
export function admit(candidate, criteria, trust) {
  if (!matchesCriteria(candidate, criteria)) return false;
  return isTrustedActor(candidate, trust);
}

/** Filter and order a batch of candidates deterministically by id. */
export function selectCandidates(candidates, criteria, trust) {
  return candidates
    .filter((c) => c && admit(c, criteria, trust))
    .sort((a, b) => a.id - b.id);
}
