// Local transport: read issue comments (and, for label modes, events) through
// `gh`, capture a baseline on first poll, then emit only activity newer than the
// stored cursor. Bodies are treated as data; nothing is ever written to GitHub.
import { canonicalRef } from './refs.mjs';
import { normalizeComment, normalizeLabelEvent, selectCandidates } from './filter.mjs';
import { deliveryId } from './durable.mjs';

/** Overlap subtracted from the last-seen comment time, absorbing poll skew. */
const SINCE_OVERLAP_MS = 60_000;

/** Newest comment `created_at` seen; undefined when none carries a timestamp. */
function latestCommentAt(rawComments) {
  let latest;
  for (const c of rawComments) {
    const at = c?.created_at;
    if (typeof at !== 'string' || !at) continue;
    if (latest === undefined || at > latest) latest = at;
  }
  return latest;
}

/**
 * Does this mode act on label events? `comments` reads comments only, so a poll
 * under it never pays for the events stream.
 */
export function readsEvents(mode) {
  return mode === 'label' || mode === 'all';
}

/**
 * The `since` window for the next comments read: the last-seen comment minus a
 * minute of overlap. Undefined (read the whole thread) when nothing is recorded
 * or the stored anchor is unreadable, so a broken anchor can never hide a comment.
 */
export function sinceWindow(commentsSince) {
  if (typeof commentsSince !== 'string') return undefined;
  const at = Date.parse(commentsSince);
  if (Number.isNaN(at)) return undefined;
  return new Date(at - SINCE_OVERLAP_MS).toISOString();
}

/**
 * Highest comment id, newest comment time and highest event id seen — the durable
 * watermark. Pass `rawEvents = null` when the events stream was not read: it then
 * stays unbaselined (`events: null`) rather than looking like an empty read, so a
 * later mode that needs events adopts its watermark instead of replaying it.
 */
export function watermarkOf(rawComments, rawEvents = []) {
  let comments = 0;
  let events = 0;
  for (const c of rawComments) {
    const id = Number(c?.id);
    if (Number.isInteger(id) && id > comments) comments = id;
  }
  for (const e of rawEvents ?? []) {
    const id = Number(e?.id);
    if (Number.isInteger(id) && id > events) events = id;
  }
  const watermark = { comments, events: rawEvents === null ? null : events };
  const commentsSince = latestCommentAt(rawComments);
  if (commentsSince !== undefined) watermark.commentsSince = commentsSince;
  return watermark;
}

/** Normalize raw REST payloads into candidates; `rawEvents` may be null. */
export function normalizeActivity(rawComments, rawEvents, issue) {
  const out = [];
  for (const raw of rawComments) {
    const c = normalizeComment(raw, issue);
    if (c) out.push(c);
  }
  for (const raw of rawEvents ?? []) {
    const l = normalizeLabelEvent(raw, issue);
    if (l) out.push(l);
  }
  return out;
}

/**
 * Candidates strictly newer than the cursor for their stream. A `null` mark means
 * that stream was never observed, so nothing on it counts as new yet.
 */
export function newerThan(candidates, cursor) {
  return candidates.filter((c) => {
    const mark = c.kind === 'comment' ? cursor.comments : cursor.events;
    return Number.isInteger(mark) && c.id > mark;
  });
}

export function toDelivery(candidate, sessionId, seq) {
  const delivery = {
    id: deliveryId(sessionId, ['local', candidate.kind, String(candidate.id)]),
    stream: 'local',
    kind: candidate.kind,
    eventId: candidate.id,
    seq: seq ?? candidate.id,
    actor: candidate.actor,
    issue: candidate.issue,
    url: candidate.url,
    createdAt: candidate.createdAt ?? new Date().toISOString(),
  };
  if (candidate.kind === 'label') delivery.label = candidate.label;
  if (candidate.kind === 'comment') delivery.content = candidate.body;
  return delivery;
}

/**
 * One poll against one bound issue. The first poll captures the baseline and
 * emits nothing. Later polls enqueue admitted candidates and advance the
 * cursor in a single durable write. Comments are read from a `since` window that
 * starts one comment back, so a watched thread is one request per poll instead
 * of its whole history; the events stream is read only by label modes.
 */
export async function pollLocal(source, { store, criteria, trust, self, cwd, signal, seq = 0, current } = {}) {
  const { gateway, ref } = source;
  const issue = canonicalRef(ref);
  const [rawComments, rawEvents] = await Promise.all([
    gateway.comments(ref, { cwd, signal, since: sinceWindow(store.commentsSince) }),
    readsEvents(criteria.mode) ? gateway.events(ref, { cwd, signal }) : null,
  ]);
  // The reads are async: a detach, rebind or session switch may have overtaken this
  // poll. Re-check at the commit point so a stale response never advances another
  // binding's baseline/cursor or emits the previous issue's events.
  if (current && !current()) return { baselineCaptured: false, added: [], aborted: true };
  const watermark = watermarkOf(rawComments, rawEvents);
  const candidates = normalizeActivity(rawComments, rawEvents, issue);

  if (!store.baseline) {
    store.captureBaseline(watermark);
    return { baselineCaptured: true, added: [] };
  }

  const fresh = newerThan(candidates, store.cursor);
  const admitted = selectCandidates(fresh, criteria, { trusted: trust, self });
  const deliveries = admitted.map((c, i) => toDelivery(c, store.sessionId, seq + i + 1));
  const added = store.commit(deliveries, watermark);
  return { baselineCaptured: false, added };
}
