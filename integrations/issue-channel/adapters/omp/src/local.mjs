// Local transport: read issue comments and events through `gh`, capture a
// baseline on first poll, then emit only events newer than the stored cursor.
// Bodies are treated as data; nothing is ever written to GitHub.
import { canonicalRef } from './refs.mjs';
import { normalizeComment, normalizeLabelEvent, selectCandidates } from './filter.mjs';
import { deliveryId } from './durable.mjs';

/** Highest comment id and event id seen — the durable watermark. */
export function watermarkOf(rawComments, rawEvents) {
  let comments = 0;
  let events = 0;
  for (const c of rawComments) {
    const id = Number(c?.id);
    if (Number.isInteger(id) && id > comments) comments = id;
  }
  for (const e of rawEvents) {
    const id = Number(e?.id);
    if (Number.isInteger(id) && id > events) events = id;
  }
  return { comments, events };
}

/** Normalize raw REST payloads into candidates (comments and label events). */
export function normalizeActivity(rawComments, rawEvents, issue) {
  const out = [];
  for (const raw of rawComments) {
    const c = normalizeComment(raw, issue);
    if (c) out.push(c);
  }
  for (const raw of rawEvents) {
    const l = normalizeLabelEvent(raw, issue);
    if (l) out.push(l);
  }
  return out;
}

/** Candidates strictly newer than the cursor for their stream. */
export function newerThan(candidates, cursor) {
  return candidates.filter((c) => c.id > (c.kind === 'comment' ? cursor.comments : cursor.events));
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
 * cursor in a single durable write.
 */
export async function pollLocal(source, { store, criteria, trust, self, cwd, signal, seq = 0, current } = {}) {
  const { gateway, ref } = source;
  const issue = canonicalRef(ref);
  const [rawComments, rawEvents] = await Promise.all([
    gateway.comments(ref, { cwd, signal }),
    gateway.events(ref, { cwd, signal }),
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
