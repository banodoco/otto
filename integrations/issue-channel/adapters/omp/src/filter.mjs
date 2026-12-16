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

/**
 * Does a candidate satisfy the active mode and its filters? Filters combine
 * with AND. `from`/`mentions` apply to comments; `label`/`by` to labels.
 */
export function matchesCriteria(candidate, criteria) {
  const mode = criteria.mode;
  if (mode === 'off') return false;
  if (candidate.kind === 'comment') {
    if (mode !== 'comments' && mode !== 'all') return false;
    if (criteria.from && loginKey(candidate.actor) !== loginKey(criteria.from)) return false;
    if (criteria.mentions && !mentionsLogin(candidate.body, criteria.mentions)) return false;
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
