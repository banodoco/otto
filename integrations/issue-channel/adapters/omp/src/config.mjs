// Config v1 parsing and validation for the OMP issue-channel extension.
// The config is private JSON (never carries secrets) supplied either by
// OMP_ISSUE_CONFIG or by in-session `/issue` commands, which persist a
// normalized snapshot back into the per-session state.
import fs from 'node:fs';
import path from 'node:path';
import { loginKey, isValidLogin, parseRefText, NAME, MODES } from './refs.mjs';

export const POLL_MIN = 1;
export const POLL_MAX = 86400;
export const DEFAULT_POLL_SECONDS = 30;
export const TRANSPORTS = Object.freeze(['local', 'hub', 'otto']);

// Otto board transport: the v1 common fields plus the machine/assignment fields
// the watcher needs. The native session UUID is injected by the extension (a
// launcher cannot know it), so it is not part of the file.
const OTTO_FIELDS = ['python', 'ottoPath', 'workspace', 'run', 'session', 'board', 'actionableTypes', 'ackTimeoutSeconds', 'startupTimeoutSeconds', 'baseline', 'env', 'pathPrepend'];
const OTTO_COMMON = ['version', 'transport', 'issue', 'name', 'mode', 'trusted', 'pollSeconds'];
const OTTO_KNOWN = new Set([...OTTO_COMMON, ...OTTO_FIELDS]);

function requireAbs(value, field) {
  if (typeof value !== 'string' || !path.isAbsolute(value)) fail(`${field} must be an absolute path`);
  return value;
}

function requireToken(value, field) {
  if (typeof value !== 'string' || !value.trim() || /\s/.test(value.trim())) fail(`${field} must be a non-empty token`);
  return value.trim();
}

// A logical board label is an Otto header value: any non-empty single printable
// line (spaces allowed, e.g. Astrid's "release 17 plan 145"). Matches
// adapters/omp/otto#validateOtto so the assignment loads and starts identically.
function requireLine(value, field) {
  if (typeof value !== 'string' || !value || value !== value.trim() || /[\u0000-\u001f\u007f]/.test(value)) {
    fail(`${field} must be a non-empty single printable line`);
  }
  return value;
}

/** Validate and collect the otto assignment fields, keeping only those present. */
function ottoFields(raw, mode) {
  for (const key of Object.keys(raw)) if (!OTTO_KNOWN.has(key)) fail(`unknown config field for otto transport: ${key}`);
  const out = {};
  for (const field of ['python', 'ottoPath', 'workspace']) {
    if (raw[field] !== undefined) out[field] = requireAbs(raw[field], field);
    else if (mode !== 'off') fail(`active otto config requires ${field}`);
  }
  for (const field of ['run', 'session']) {
    if (raw[field] !== undefined && raw[field] !== null && raw[field] !== '') out[field] = requireToken(raw[field], field);
    else if (mode !== 'off') fail(`active otto config requires ${field}`);
  }
  if (raw.board !== undefined && raw.board !== null && raw.board !== '') out.board = requireLine(raw.board, 'board');
  if (raw.actionableTypes !== undefined) {
    if (!Array.isArray(raw.actionableTypes) || !raw.actionableTypes.length) fail('actionableTypes must be a non-empty array of board type names');
    out.actionableTypes = raw.actionableTypes.map((t) => requireToken(t, 'actionableTypes entry'));
  }
  for (const field of ['ackTimeoutSeconds', 'startupTimeoutSeconds']) {
    if (raw[field] !== undefined) {
      if (!Number.isInteger(raw[field]) || raw[field] < 1) fail(`${field} must be a positive integer`);
      out[field] = raw[field];
    }
  }
  if (raw.baseline !== undefined) {
    if (typeof raw.baseline !== 'boolean') fail('baseline must be a boolean');
    out.baseline = raw.baseline;
  }
  if (raw.env !== undefined) {
    if (!raw.env || typeof raw.env !== 'object' || Array.isArray(raw.env)) fail('env must be an object of string values');
    for (const [k, v] of Object.entries(raw.env)) if (typeof v !== 'string') fail(`env.${k} must be a string`);
    out.env = { ...raw.env };
  }
  if (raw.pathPrepend !== undefined) {
    if (!Array.isArray(raw.pathPrepend)) fail('pathPrepend must be an array of absolute directories');
    out.pathPrepend = raw.pathPrepend.map((p) => requireAbs(p, 'pathPrepend entry'));
  }
  return out;
}

function fail(message) {
  throw new Error(`issue-channel config: ${message}`);
}

function optionalLogin(value, field) {
  if (value === undefined || value === null || value === '') return undefined;
  if (!isValidLogin(value)) fail(`${field} must be a GitHub login`);
  return value;
}

/**
 * Normalize and validate a raw config object into a frozen v1 snapshot.
 * Throws a descriptive Error on any invalid or unavailable combination.
 */
export function normalizeConfig(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) fail('config must be a JSON object');
  if (raw.version !== 1) fail('version must be 1');

  const transport = raw.transport ?? 'local';
  if (!TRANSPORTS.includes(transport)) fail(`transport must be one of ${TRANSPORTS.join(', ')}`);

  const issue = parseRefText(raw.issue);

  const name = raw.name;
  if (typeof name !== 'string' || !name.trim()) fail('name is required');

  const mode = raw.mode;
  if (!MODES[transport].includes(mode)) {
    fail(`mode "${mode}" is unavailable for ${transport} transport (expected ${MODES[transport].join(', ')})`);
  }

  const out = { version: 1, transport, issue, name: name.trim(), mode };

  if (transport === 'local') {
    for (const field of ['from', 'by', 'label', 'to']) {
      if (raw[field] !== undefined && raw[field] !== null && raw[field] !== '') {
        if (typeof raw[field] !== 'string') fail(`${field} must be a string`);
      }
    }
    if (raw.from !== undefined && raw.from !== null && raw.from !== '') out.from = optionalLogin(raw.from, 'from');
    if (raw.by !== undefined && raw.by !== null && raw.by !== '') out.by = optionalLogin(raw.by, 'by');
    if (raw.label !== undefined && raw.label !== null && raw.label !== '') out.label = raw.label;
    // A board recipient name: the reader admits only comments whose Otto
    // envelope addresses it, so the value is a name token, never a pattern.
    if (raw.to !== undefined && raw.to !== null && raw.to !== '') {
      if (!NAME.test(raw.to)) fail(`to must be a board recipient name matching ${NAME.source}`);
      out.to = raw.to;
    }
    if (raw.mentions !== undefined && raw.mentions !== null && raw.mentions !== '') {
      const m = String(raw.mentions).startsWith('@') ? String(raw.mentions) : `@${raw.mentions}`;
      if (!isValidLogin(m.slice(1))) fail('mentions must be @login');
      out.mentions = m;
    }
    if (mode === 'label' && !out.label) fail('mode "label" requires a label name');
    if (mode !== 'label' && (out.label || out.by)) fail('label/by are only valid in label mode');
    if (mode !== 'comments' && (out.from || out.mentions || out.to)) fail('from/mentions/to are only valid in comments mode');
    if (mode === 'all' && out.from) fail('from filter is not supported in all mode');
  } else if (transport === 'hub') {
    for (const field of ['from', 'mentions', 'label', 'by', 'to']) {
      if (raw[field] !== undefined && raw[field] !== null && raw[field] !== '') {
        fail(`${field} is not valid for hub transport`);
      }
    }
  } else {
    // otto: a named board assignment. Local filters never apply; the assignment
    // fields are validated here and the strict board contract is re-checked when
    // the transport actually starts (adapters/omp/otto#validateOtto).
    for (const field of ['from', 'mentions', 'label', 'by', 'to']) {
      if (raw[field] !== undefined && raw[field] !== null && raw[field] !== '') {
        fail(`${field} is not valid for otto transport`);
      }
    }
    out.otto = Object.freeze(ottoFields(raw, mode));
  }

  const trusted = raw.trusted;
  if (!Array.isArray(trusted)) fail('trusted must be an array of GitHub logins');
  const dedup = new Map();
  for (const entry of trusted) {
    if (typeof entry !== 'string' || !isValidLogin(entry)) fail(`trusted entries must be GitHub logins (got ${JSON.stringify(entry)})`);
    if (!dedup.has(loginKey(entry))) dedup.set(loginKey(entry), entry);
  }
  out.trusted = Object.freeze([...dedup.values()].sort((a, b) => a.localeCompare(b)));
  if (mode !== 'off' && out.trusted.length === 0) fail('active config needs a non-empty trusted array');

  const poll = raw.pollSeconds ?? DEFAULT_POLL_SECONDS;
  if (!Number.isInteger(poll) || poll < POLL_MIN || poll > POLL_MAX) {
    fail(`pollSeconds must be an integer ${POLL_MIN}..${POLL_MAX}`);
  }
  out.pollSeconds = poll;

  return Object.freeze(out);
}

/** Read and parse a config JSON file; absolute paths only. */
export function loadConfigFile(file) {
  if (typeof file !== 'string' || !path.isAbsolute(file)) fail('OMP_ISSUE_CONFIG must be an absolute path');
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (e) {
    fail(`cannot read ${file}: ${e.message}`);
  }
  let raw;
  try {
    raw = JSON.parse(text);
  } catch (e) {
    fail(`cannot parse ${file}: ${e.message}`);
  }
  return normalizeConfig(raw);
}

/**
 * The config-derived binding persisted per session (excludes trusted, which is
 * tracked separately and mutable via /issue trust).
 */
export function bindingFromConfig(config) {
  const binding = {
    issue: config.issue,
    name: config.name,
    mode: config.mode,
    transport: config.transport,
    pollSeconds: config.pollSeconds,
  };
  if (config.from !== undefined) binding.from = config.from;
  if (config.mentions !== undefined) binding.mentions = config.mentions;
  if (config.label !== undefined) binding.label = config.label;
  if (config.to !== undefined) binding.to = config.to;
  if (config.by !== undefined) binding.by = config.by;
  if (config.otto !== undefined) binding.otto = config.otto;
  return binding;
}

/**
 * Readiness record published to OMP_ISSUE_READY. `ready` is true only after a
 * successful baseline capture or hub registration; consumers must also check
 * liveness because the file is not removed on crash.
 */
export function readyRecord({ ready, sessionId, config, binding, error }) {
  const effective = config ?? binding;
  const record = {
    ready: Boolean(ready),
    sessionId,
  };
  if (effective) {
    record.issue = typeof effective.issue === 'string' ? effective.issue : String(effective.issue);
    record.mode = effective.mode;
    record.transport = effective.transport;
  }
  if (error) record.error = String(error);
  return record;
}
