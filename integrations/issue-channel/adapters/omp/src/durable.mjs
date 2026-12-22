// Durable per-session state: single-writer ownership, a pending/received
// delivery ledger with cursor reconciliation, and an OMP session-file receipt
// scanner. All writes are atomic (temp file + fsync + rename + dir fsync).
//
// The owner guard and receipt-scanning approach are adapted from the
// issue-channel project (iamwrm/issue-channel, MIT): see adapters/pi/durable.ts.
// The session-file layout differs here — OMP writes an optional fixed-width
// `{"type":"title",...}` first line before the `{"type":"session",...}` header.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

export const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/;
export const DELIVERY_ID = /^[a-f0-9]{64}$/;
export const MARKER = /\[issue-channel delivery=([a-f0-9]{64})\]/g;
export const RECEIVED_CAP = 4096;

/** Stable ordering for delivery ids: numeric (local) or opaque strings (hub/otto). */
function compareIds(a, b) {
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b));
}

/**
 * A cursor mark: a non-negative integer id, or `null` for a stream the poller has
 * never observed. GitHub ids pass 2^31, so they are never truncated to int32.
 */
function cursorMark(value) {
  if (value === null) return null;
  return Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

export function deliveryId(sessionId, key) {
  return createHash('sha256').update(JSON.stringify([sessionId, ...key])).digest('hex');
}

export function assertSessionId(sessionId) {
  if (typeof sessionId !== 'string' || !SESSION_ID.test(sessionId)) {
    throw new Error('Unsafe OMP session id');
  }
  return sessionId;
}

function assertSessionFile(sessionFile) {
  if (typeof sessionFile !== 'string' || !path.isAbsolute(sessionFile)) {
    throw new Error('OMP session file must be an absolute path');
  }
}

export function atomicJson(file, value) {
  const temp = `${file}.${process.pid}.${randomUUID()}.tmp`;
  let fd;
  try {
    fd = fs.openSync(temp, 'wx', 0o600);
    fs.writeFileSync(fd, `${JSON.stringify(value, null, 2)}\n`);
    fs.fsyncSync(fd);
    fs.closeSync(fd);
    fd = undefined;
    fs.renameSync(temp, file);
    const dir = fs.openSync(path.dirname(file), 'r');
    try {
      fs.fsyncSync(dir);
    } catch (e) {
      if (process.platform !== 'win32') throw e;
    } finally {
      fs.closeSync(dir);
    }
  } finally {
    if (fd !== undefined) fs.closeSync(fd);
    try {
      fs.unlinkSync(temp);
    } catch {
      /* renamed or absent */
    }
  }
}

/**
 * One owner per OMP session. Unknown/foreign/stale owners fail closed: a
 * crashed acquisition guard must be inspected and removed by hand, never stolen.
 */
export class SessionOwner {
  constructor(stateDir, sessionId, sessionFile) {
    assertSessionId(sessionId);
    assertSessionFile(sessionFile);
    fs.mkdirSync(stateDir, { recursive: true, mode: 0o700 });
    this.file = path.join(stateDir, `omp-${sessionId}.owner`);
    this.record = { pid: process.pid, host: os.hostname(), nonce: randomUUID(), sessionFile };
    this.released = false;
    const guard = `${this.file}.guard`;
    let guardFd;
    try {
      guardFd = fs.openSync(guard, 'wx', 0o600);
    } catch (e) {
      if (e.code === 'EEXIST') {
        throw new Error(`Issue-channel ownership acquisition in progress or interrupted: ${guard}`);
      }
      throw e;
    }
    try {
      fs.writeFileSync(guardFd, JSON.stringify(this.record));
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const fd = fs.openSync(this.file, 'wx', 0o600);
          try {
            fs.writeFileSync(fd, JSON.stringify(this.record));
            fs.fsyncSync(fd);
          } finally {
            fs.closeSync(fd);
          }
          return;
        } catch (e) {
          if (e.code !== 'EEXIST') throw e;
          const raw = fs.readFileSync(this.file, 'utf8');
          let owner;
          try {
            owner = JSON.parse(raw);
          } catch {
            throw new Error(`Invalid owner file: ${this.file}; inspect it before removing it`);
          }
          if (!Number.isInteger(owner.pid) || owner.pid <= 0 || typeof owner.nonce !== 'string' || owner.host !== os.hostname()) {
            throw new Error(`Unknown or remote issue-channel owner: ${this.file}`);
          }
          let alive = true;
          try {
            process.kill(owner.pid, 0);
          } catch (err) {
            if (err.code === 'ESRCH') alive = false;
          }
          if (alive) throw new Error(`OMP issue-channel session is already owned by process ${owner.pid}`);
          if (fs.readFileSync(this.file, 'utf8') !== raw) throw new Error('Issue-channel ownership changed; retry');
          fs.unlinkSync(this.file);
        }
      }
      throw new Error('Could not acquire issue-channel ownership');
    } finally {
      fs.closeSync(guardFd);
      fs.unlinkSync(guard);
    }
  }

  release() {
    if (this.released) return;
    this.released = true;
    try {
      const owner = JSON.parse(fs.readFileSync(this.file, 'utf8'));
      if (owner.nonce === this.record.nonce) fs.unlinkSync(this.file);
    } catch (e) {
      if (e.code !== 'ENOENT') throw e;
    }
  }
}

function messageText(content) {
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    return content
      .filter((part) => part && part.type === 'text' && typeof part.text === 'string')
      .map((part) => part.text)
      .join('\n');
  }
  return '';
}

/** Extract every delivery marker from a message body (a batched wake may carry several). */
export function extractMarkers(text) {
  const out = [];
  if (typeof text !== 'string' || !text.includes('[issue-channel delivery=')) return out;
  MARKER.lastIndex = 0;
  let m;
  while ((m = MARKER.exec(text)) !== null) out.push(m[1]);
  return out;
}

/**
 * Incrementally scans an OMP session JSONL file for persisted user messages
 * that carry delivery markers. The physical first line may be a non-JSON
 * fixed-width title slot, so every line is parsed defensively.
 */
export class DiskReceipts {
  constructor(file, sessionId) {
    this.file = file;
    this.sessionId = sessionId;
    this.ids = new Set();
    this.offset = 0;
    this.tail = '';
    this.inode = '';
  }

  scan() {
    let stat;
    try {
      stat = fs.statSync(this.file);
    } catch (e) {
      if (e.code === 'ENOENT') {
        this.offset = 0;
        this.tail = '';
        this.inode = '';
        this.ids.clear();
        return this.ids;
      }
      throw e;
    }
    const inode = `${stat.dev}:${stat.ino}`;
    if (inode !== this.inode || stat.size < this.offset) {
      this.offset = 0;
      this.tail = '';
      this.inode = inode;
      this.ids.clear();
    }
    if (stat.size === this.offset) return this.ids;
    const fd = fs.openSync(this.file, 'r');
    try {
      let carry = Buffer.from(this.tail, 'base64');
      const chunk = Buffer.alloc(64 * 1024);
      let sawHeader = this.offset > 0;
      while (this.offset < stat.size) {
        const n = fs.readSync(fd, chunk, 0, Math.min(chunk.length, stat.size - this.offset), this.offset);
        if (!n) break;
        this.offset += n;
        carry = Buffer.concat([carry, chunk.subarray(0, n)]);
        let start = 0;
        for (let at = carry.indexOf(10, start); at !== -1; at = carry.indexOf(10, start)) {
          const line = carry.subarray(start, at).toString('utf8');
          start = at + 1;
          if (line.trim()) this.#ingest(line, () => {
            sawHeader = true;
          }, () => sawHeader);
        }
        carry = carry.subarray(start);
      }
      this.tail = carry.toString('base64');
    } catch (e) {
      this.offset = 0;
      this.tail = '';
      this.inode = '';
      this.ids.clear();
      throw e;
    } finally {
      fs.closeSync(fd);
    }
    return this.ids;
  }

  #ingest(line, markHeader, headerSeen) {
    let entry;
    try {
      entry = JSON.parse(line);
    } catch {
      return; // title slot (non-JSON) or a partially written line
    }
    if (!entry || typeof entry !== 'object') return;
    if (entry.type === 'session') {
      if (entry.id !== this.sessionId) throw new Error('OMP session file identity mismatch');
      markHeader();
      return;
    }
    if (entry.type !== 'message' || entry.message?.role !== 'user') return;
    if (!headerSeen()) throw new Error('OMP session file missing header');
    for (const id of extractMarkers(messageText(entry.message.content))) this.ids.add(id);
  }
}

/**
 * Pending/received ledger plus binding, trust, cursor and baseline for one
 * session. Enqueue and cursor advance share a single atomic write so an
 * event is either fully recorded or not at all (no silent loss, no early ack).
 */
export class DurableStore {
  constructor(stateDir, sessionId, sessionFile) {
    assertSessionId(sessionId);
    assertSessionFile(sessionFile);
    fs.mkdirSync(stateDir, { recursive: true, mode: 0o700 });
    this.file = path.join(stateDir, `omp-${sessionId}.state.json`);
    this.state = {
      version: 1,
      sessionId,
      sessionFile,
      binding: null,
      trusted: [],
      detached: false,
      cursor: { comments: 0, events: 0 },
      baseline: false,
      pending: {},
      received: [],
      sent: {},
    };
    this.committed = null;
    this.#read(sessionFile);
  }

  #read(sessionFile) {
    let raw;
    try {
      raw = fs.readFileSync(this.file, 'utf8');
    } catch (e) {
      if (e.code !== 'ENOENT') throw new Error(`Cannot read issue-channel state ${this.file}: ${e.message}`);
      this.#commit();
      return;
    }
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (e) {
      throw new Error(`Invalid issue-channel state ${this.file}: ${e.message}`);
    }
    if (
      parsed?.version !== 1 ||
      parsed.sessionId !== this.state.sessionId ||
      typeof parsed.sessionFile !== 'string' ||
      !path.isAbsolute(parsed.sessionFile) ||
      !parsed.cursor ||
      !Number.isInteger(parsed.cursor.comments) ||
      // `null` records a stream the poller has never observed (comments-only mode).
      !(parsed.cursor.events === null || Number.isInteger(parsed.cursor.events)) ||
      (parsed.commentsSince !== undefined && (typeof parsed.commentsSince !== 'string' || !parsed.commentsSince)) ||
      typeof parsed.baseline !== 'boolean' ||
      typeof parsed.detached !== 'boolean' ||
      !parsed.pending ||
      typeof parsed.pending !== 'object' ||
      Array.isArray(parsed.pending) ||
      !Array.isArray(parsed.received)
    ) {
      throw new Error(`Invalid issue-channel state format: ${this.file}`);
    }
    if (parsed.sent === undefined) parsed.sent = {};
    if (typeof parsed.sent !== 'object' || parsed.sent === null || Array.isArray(parsed.sent)) {
      throw new Error(`Invalid issue-channel state format: ${this.file}`);
    }
    if (parsed.sessionFile !== sessionFile) {
      // OMP writes no file until the first user message. A same-id restart before
      // that can plan a new filename; only accept it while nothing is recorded.
      const dirty =
        Object.keys(parsed.pending).length > 0 ||
        parsed.received.length > 0 ||
        Object.keys(parsed.sent).length > 0 ||
        parsed.binding;
      if (dirty) throw new Error('Issue-channel state session file identity mismatch');
      try {
        fs.lstatSync(parsed.sessionFile);
        throw new Error('Issue-channel state session file identity mismatch');
      } catch (e) {
        if (e.code !== 'ENOENT') throw e;
      }
    }
    parsed.sessionFile = sessionFile;
    this.state = parsed;
    this.#commit();
  }

  #commit() {
    this.committed = structuredClone(this.state);
    atomicJson(this.file, this.state);
  }

  get sessionId() {
    return this.state.sessionId;
  }

  get binding() {
    return this.state.binding;
  }

  get trusted() {
    return [...this.state.trusted];
  }

  get cursor() {
    return { ...this.state.cursor };
  }

  /**
   * ISO timestamp of the newest comment seen; anchors the next `since` window.
   * Sticky: a poll that returns no comments keeps the last known anchor instead
   * of falling back to reading the whole thread.
   */
  get commentsSince() {
    return typeof this.state.commentsSince === 'string' ? this.state.commentsSince : undefined;
  }

  get baseline() {
    return this.state.baseline;
  }

  get detached() {
    return this.state.detached;
  }

  setDetached(value) {
    this.state.detached = Boolean(value);
    this.#commit();
  }

  setBinding(binding) {
    this.state.binding = binding ? { ...binding } : null;
    this.#commit();
  }

  setTrusted(list) {
    this.state.trusted = [...list];
    this.#commit();
  }

  /**
   * Apply a watermark: per-stream marks plus the newest comment timestamp. A
   * `events: null` mark records that the events stream was not observed, which is
   * how a later label/all mode knows to adopt its watermark rather than replay it.
   */
  #applyWatermark(cursor) {
    this.state.cursor = {
      comments: cursorMark(cursor.comments),
      events: cursorMark(cursor.events),
    };
    if (typeof cursor.commentsSince === 'string' && cursor.commentsSince) this.state.commentsSince = cursor.commentsSince;
  }

  /** Record the baseline watermark; the first poll emits nothing. */
  captureBaseline(cursor) {
    this.#applyWatermark(cursor);
    this.state.baseline = true;
    this.#commit();
  }

  hasDelivery(id) {
    return Boolean(this.state.pending[id]) || this.state.received.includes(id);
  }

  /**
   * Durably enqueue deliveries and advance the cursor in one atomic write.
   * Returns the pending records that were newly added.
   */
  commit(deliveries, cursor) {
    const added = [];
    for (const delivery of deliveries) {
      if (this.hasDelivery(delivery.id)) continue;
      this.state.pending[delivery.id] = { ...delivery };
      added.push(delivery);
    }
    if (cursor) this.#applyWatermark(cursor);
    if (added.length || cursor) this.#commit();
    return added;
  }

  /** Drop a pending delivery without receipt (e.g. on detach); never re-delivered. */
  discard(ids) {
    let changed = false;
    for (const id of ids) {
      if (this.state.pending[id]) {
        delete this.state.pending[id];
        changed = true;
      }
      if (Object.prototype.hasOwnProperty.call(this.state.sent, id)) {
        delete this.state.sent[id];
        changed = true;
      }
    }
    if (changed) this.#commit();
  }

  /** Move receipted deliveries from pending to received. */
  reconcile(receipts) {
    let changed = false;
    for (const id of Object.keys(this.state.pending)) {
      if (!receipts.has(id)) continue;
      delete this.state.pending[id];
      if (Object.prototype.hasOwnProperty.call(this.state.sent, id)) delete this.state.sent[id];
      if (!this.state.received.includes(id)) this.state.received.push(id);
      changed = true;
    }
    for (const id of receipts) {
      if (Object.prototype.hasOwnProperty.call(this.state.sent, id)) {
        delete this.state.sent[id];
        changed = true;
      }
      if (!this.state.received.includes(id)) {
        this.state.received.push(id);
        changed = true;
      }
    }
    if (changed) {
      if (this.state.received.length > RECEIVED_CAP) {
        this.state.received = this.state.received.slice(-RECEIVED_CAP);
      }
      this.#commit();
    }
  }

  /** Whether a durable send-intent exists for this delivery (attempted, not yet receipted). */
  isSent(id) {
    return Object.prototype.hasOwnProperty.call(this.state.sent, id);
  }

  sentIds() {
    return new Set(Object.keys(this.state.sent));
  }

  /** Persist send-intents for these deliveries before the host is asked to send them. */
  markSent(ids) {
    let changed = false;
    const at = new Date().toISOString();
    for (const id of ids) {
      if (!Object.prototype.hasOwnProperty.call(this.state.sent, id)) {
        this.state.sent[id] = at;
        changed = true;
      }
    }
    if (changed) this.#commit();
  }

  /** Drop send-intents so these deliveries count as never-attempted again (explicit /issue retry). */
  clearSent(ids) {
    let changed = false;
    for (const id of ids) {
      if (Object.prototype.hasOwnProperty.call(this.state.sent, id)) {
        delete this.state.sent[id];
        changed = true;
      }
    }
    if (changed) this.#commit();
  }

  pending() {
    return Object.values(this.state.pending).sort((a, b) => a.seq - b.seq || compareIds(a.eventId, b.eventId));
  }
}
