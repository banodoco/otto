// The OMP issue-channel orchestrator. Owns routing, readiness, trust and
// delivery for both transports; the hub module owns transport/auth only.
// Built on Node standard library only, driven through a duck-typed host so the
// same code runs under a real OMP ExtensionAPI and under a fake host in tests.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { normalizeConfig, loadConfigFile, bindingFromConfig, readyRecord, DEFAULT_POLL_SECONDS } from './config.mjs';
import { parseIssueRef, canonicalRef, parseRefText, splitCanonical, parseWatchArgs, parseTrustArgs, loginKey, WATCH_USAGE } from './refs.mjs';
import { GitHubGateway, GitHubError } from './gh.mjs';
import { SessionOwner, DurableStore, DiskReceipts, atomicJson, deliveryId, assertSessionId } from './durable.mjs';
import { watermarkOf, pollLocal, readsEvents } from './local.mjs';
import { formatWake } from './wake.mjs';
import { startHubTransport } from './hub.mjs';
import { startOttoTransport } from './otto.mjs';

export const DEFAULT_HOME = path.join(os.homedir(), '.omp', 'issue-channel');
export const HELP = [
  'Usage:',
  '  /issue attach OWNER/REPO#N   bind the home issue and capture a baseline (no turns)',
  '  /issue watch all|comments|label <name>|off [--from <login>] [--mentions @login] [--to <name>] [--by <login>]',
  '  /issue status                show binding, trust, readiness and pending deliveries',
  '  /issue detach                stop watching and drop undelivered wakes',
  '  /issue trust <login>         allow a sender to wake the agent (default: none)',
  '  /issue untrust <login>       remove a trusted sender',
  '  /issue retry                 re-admit wakes that were not confirmed by a receipt',
].join('\n');

/** Resolve the private state directory from OMP_ISSUE_HOME (absolute) or the default. */
export function resolveHome(env = process.env) {
  const home = env.OMP_ISSUE_HOME;
  if (home === undefined || home === '') return DEFAULT_HOME;
  if (!path.isAbsolute(home)) throw new Error('OMP_ISSUE_HOME must be an absolute path');
  return home;
}

/** Resolve the optional readiness file path (absolute). */
export function resolveReadyFile(env = process.env) {
  const file = env.OMP_ISSUE_READY;
  if (file === undefined || file === '') return undefined;
  if (!path.isAbsolute(file)) throw new Error('OMP_ISSUE_READY must be an absolute path');
  return file;
}

/**
 * Read the OMP session header (`{type:"session",id,parentSession,...}`). The
 * physical first line may be a non-JSON fixed title slot, so every line is
 * parsed defensively. Returns undefined when the file is absent.
 */
export function readSessionHeader(sessionFile, maxBytes = 256 * 1024) {
  let text;
  try {
    const fd = fs.openSync(sessionFile, 'r');
    try {
      const buf = Buffer.alloc(maxBytes);
      const n = fs.readSync(fd, buf, 0, maxBytes, 0);
      text = buf.subarray(0, n).toString('utf8');
    } finally {
      fs.closeSync(fd);
    }
  } catch (e) {
    if (e.code === 'ENOENT') return undefined;
    throw e;
  }
  for (const line of text.split('\n')) {
    if (!line.trim()) continue;
    let entry;
    try {
      entry = JSON.parse(line);
    } catch {
      continue;
    }
    if (entry?.type === 'session') return { id: entry.id, parentSession: entry.parentSession };
  }
  return undefined;
}

function makeTimers(ctx, fallback) {
  const managed = typeof ctx?.setTimeout === 'function' && typeof ctx?.clearTimer === 'function';
  return {
    after(fn, ms) {
      return managed ? ctx.setTimeout(fn, ms) : fallback.setTimeout(fn, ms);
    },
    cancel(handle) {
      if (handle === undefined || handle === null) return;
      if (managed) ctx.clearTimer(handle);
      else fallback.clearTimeout(handle);
    },
  };
}

function notify(ctx, message, type = 'info') {
  try {
    ctx?.ui?.notify?.(message, type);
  } catch {
    /* UI failures must never break delivery */
  }
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error);
}

function canonicalizeLoose(issue) {
  try {
    return parseRefText(issue);
  } catch {
    return String(issue ?? '');
  }
}

/**
 * Register the issue-channel extension on an OMP ExtensionAPI host. `opts.env`
 * and `opts.timers` are injectable for tests; `opts.hubImporter` and
 * `opts.ottoImporter` override the dynamic imports used to load those modules.
 */
export function createIssueChannel(pi, opts = {}) {
  const env = opts.env ?? process.env;
  const fallbackTimers = opts.timers ?? { setTimeout, clearTimeout };
  let epoch = 0;
  let bootstrapped = false;
  let active;
  let startupError;

  const isCurrent = (rt) => Boolean(rt) && active === rt && !rt.stopped && rt.epoch === epoch;

  /** Advance a session's binding generation; fences async results started before a rebind. */
  function bumpBinding(rt) {
    rt.gen += 1;
  }

  function updateStatus(rt) {
    if (rt.stopped || rt.ctx?.mode !== 'tui') return;
    const binding = rt.store.binding;
    const pending = rt.store.pending().length;
    const marker = !binding
      ? undefined
      : `${rt.error ? '○' : '●'} ${binding.issue}${binding.mode === 'off' ? ' · idle' : ''}${pending ? ` · queued ${pending}` : ''}${rt.paused ? ' · paused' : ''}`;
    try {
      rt.ctx.ui.setStatus('issue-channel', marker);
    } catch {
      /* ignore */
    }
  }

  function publishReady(rt, ready, error) {
    if (!rt.readyFile) return;
    try {
      atomicJson(rt.readyFile, readyRecord({ ready, sessionId: rt.id, binding: rt.store.binding, config: rt.config, error }));
    } catch {
      /* readiness file is best-effort; never break the session */
    }
  }

  function fail(rt, error) {
    if (rt.stopped) return;
    rt.error = errorMessage(error);
    publishReady(rt, false, rt.error);
    notify(rt.ctx, `issue-channel: ${rt.error}`, 'error');
    updateStatus(rt);
  }

  /** Pending deliveries whose send-intent is durable but unconfirmed by a session receipt. */
  function heldIds(rt) {
    const sent = rt.store.sentIds();
    return rt.store.pending().filter((d) => sent.has(d.id)).map((d) => d.id);
  }

  function reconcile(rt) {
    if (rt.stopped) return;
    let receipts;
    try {
      receipts = rt.receipts.scan();
    } catch (e) {
      // The transcript is unreadable: acceptance is unknown, so hold delivery
      // instead of risking a duplicate turn.
      rt.paused = true;
      fail(rt, e);
      return;
    }
    rt.store.reconcile(receipts);
    for (const id of [...rt.inFlight]) if (receipts.has(id)) rt.inFlight.delete(id);
    const held = heldIds(rt).length;
    if (held) rt.paused = true;
    else if (rt.inFlight.size === 0) rt.paused = false;
    updateStatus(rt);
  }

  function schedulePump(rt) {
    if (!isCurrent(rt) || rt.pumpTimer) return;
    rt.pumpTimer = rt.timers.after(() => {
      rt.pumpTimer = undefined;
      void pump(rt);
    }, 0);
  }

  function scheduleReconcile(rt) {
    if (!isCurrent(rt) || rt.receiptTimer) return;
    rt.receiptTimer = rt.timers.after(() => {
      rt.receiptTimer = undefined;
      reconcile(rt);
      if (!rt.paused && rt.store.pending().length) schedulePump(rt);
    }, 0);
  }

  async function pump(rt) {
    if (!isCurrent(rt)) return;
    reconcile(rt);
    if (rt.paused || rt.inFlight.size || rt.initializing) return;
    const binding = rt.store.binding;
    if (!binding || binding.mode === 'off') return;
    // Auto-deliver only never-attempted pending for the current binding. Deliveries
    // already attempted (durable send-intent) stay held until a receipt or /issue
    // retry; deliveries for a previous binding are never delivered here. `root`
    // is the configured binding the delivery was committed under, so a wake on a
    // rolled-over continuation segment still matches the original root.
    const pending = rt.store.pending().filter((d) => (d.root ?? d.issue) === binding.issue && !rt.store.isSent(d.id));
    if (!pending.length) return;
    const gen = rt.gen;
    const ids = pending.map((d) => d.id);
    rt.inFlight = new Set(ids);
    rt.store.markSent(ids); // durable intent BEFORE the host is asked to send
    const text = formatWake(pending);
    try {
      const idle = rt.ctx?.isIdle?.() !== false;
      await Promise.resolve(pi.sendUserMessage(text, idle ? undefined : { deliverAs: 'followUp' }));
    } catch (e) {
      // Ambiguous: keep the durable intent so the wake is held, not lost or resent.
      rt.inFlight.clear();
      rt.paused = true;
      fail(rt, e);
      return;
    }
    if (!isCurrent(rt) || rt.gen !== gen) return;
    updateStatus(rt);
  }

  function criteriaOf(binding) {
    const criteria = { mode: binding.mode };
    if (binding.from) criteria.from = binding.from;
    if (binding.mentions) criteria.mentions = binding.mentions;
    if (binding.to) criteria.to = binding.to;
    if (binding.label) criteria.label = binding.label;
    if (binding.by) criteria.by = binding.by;
    return criteria;
  }

  function pollSecondsOf(rt) {
    return rt.store.binding?.pollSeconds ?? rt.config?.pollSeconds ?? DEFAULT_POLL_SECONDS;
  }

  async function ensureSelf(rt) {
    if (rt.self) return rt.self;
    rt.self = await rt.gateway.user({ cwd: rt.ctx?.cwd });
    return rt.self;
  }

  function schedulePoll(rt, ms) {
    if (!isCurrent(rt)) return;
    rt.pollTimer = rt.timers.after(() => {
      rt.pollTimer = undefined;
      void tick(rt);
    }, ms);
  }

  async function tick(rt) {
    if (!isCurrent(rt)) return;
    const binding = rt.store.binding;
    if (!binding || binding.mode === 'off' || binding.transport !== 'local') return;
    // Fence the whole poll on the binding generation: a detach, rebind or switch
    // while the reads are in flight must not commit, publish readiness or reschedule.
    const gen = rt.gen;
    const current = () => isCurrent(rt) && rt.gen === gen;
    let stop = false;
    try {
      await ensureSelf(rt);
      if (!current()) return;
      const ref = splitCanonical(binding.issue);
      const { added, aborted } = await pollLocal(
        { gateway: rt.gateway, ref },
        { store: rt.store, criteria: criteriaOf(binding), trust: rt.store.trusted, self: rt.self, cwd: rt.ctx?.cwd, seq: rt.seq, current },
      );
      if (aborted || !current()) return;
      rt.seq += added.length;
      rt.error = undefined;
      publishReady(rt, true); // a successful read means the baseline is established
      if (added.length) schedulePump(rt);
    } catch (e) {
      if (!current()) return;
      stop = handlePollError(rt, e);
    }
    updateStatus(rt);
    if (!stop && current() && rt.store.binding?.mode !== 'off') schedulePoll(rt, pollSecondsOf(rt) * 1000);
  }

  function handlePollError(rt, error) {
    const kind = error instanceof GitHubError ? error.kind : 'transient';
    if (kind === 'transient' || kind === 'rate_limit') {
      // Temporary: retry silently on the next tick.
      if (kind === 'rate_limit') rt.error = 'GitHub rate limited; retrying';
      updateStatus(rt);
      return false;
    }
    fail(rt, error);
    return true;
  }

  // The hub config is rebuilt from the durable binding (as startOttoFor does)
  // rather than the in-memory rt.config: on a same-session resume the config
  // file is not re-read, so rt.config is undefined and the transport would
  // otherwise fail with "hub config must be a JSON object" and never catch up.
  async function startHubFor(rt) {
    const binding = rt.store.binding;
    if (!binding) throw new Error('hub transport requires an issue binding');
    const gen = rt.gen;
    const config = {
      version: 1,
      transport: 'hub',
      issue: binding.issue,
      name: binding.name,
      mode: binding.mode,
      trusted: rt.store.trusted,
      pollSeconds: binding.pollSeconds,
    };
    const handle = await startHubTransport({
      config,
      sessionId: rt.id,
      stateDir: rt.stateDir,
      onEvent: (event) => transportOnEvent(rt, 'hub', event, gen),
      onError: (error) => {
        if (isCurrent(rt) && rt.gen === gen) fail(rt, error);
      },
      ...(opts.hubImporter ? { importModule: opts.hubImporter } : {}),
    });
    if (!isCurrent(rt) || rt.gen !== gen) {
      await handle.close();
      return;
    }
    rt.hub = handle;
    publishReady(rt, true);
  }

  // The otto transport relays the routing Otto parsed for a board message
  // (``_classify``): run, from/from_session, to/to_session and the type. The
  // extension owns trust and turn delivery, so it repeats the identity checks it
  // owns from those labels instead of the GitHub login: two sessions may share
  // one account, so the author is never the self key on a board.
  function ottoEligible(binding, event) {
    const otto = binding.otto;
    const address = event?.address;
    if (!otto || !address || typeof address !== 'object') return false;
    if (address.to === 'all' || address.toSession === 'all') return false; // broadcast
    if (address.run !== otto.run) return false; // wrong run
    if (address.to !== binding.name) return false; // wrong role
    if (!otto.session || address.toSession !== otto.session) return false; // unbound/wrong session
    // Own-session echo: this session's own post, regardless of the shared account.
    if (address.fromSession && address.fromSession === otto.session) return false;
    // STATUS/ACK are informational; Otto never wakes on them, so never enqueue one.
    if (address.messageType === 'STATUS' || address.messageType === 'ACK') return false;
    return true;
  }

  // Trust/eligibility and the durable enqueue are transport-independent: hub and
  // otto both hand the extension { id, issue, actor, url } (otto also relays the
  // board routing as ``address``) and require the durable write to finish before
  // the transport is acked. Local has its own poll path (see pollLocal).
  async function transportOnEvent(rt, stream, event, gen) {
    // `gen` is the binding generation captured when this transport registered, so a
    // callback that outlives its binding (rebind/detach) is rejected, not enqueued.
    if (!isCurrent(rt) || rt.gen !== gen) throw new Error(`issue-channel ${stream} session is not active`);
    const actor = typeof event?.actor === 'string' ? event.actor : '';
    const rawId = event?.id;
    if (!actor || rawId === undefined || rawId === null || rawId === '') {
      throw new Error(`issue-channel ${stream} event missing id or actor`);
    }
    // Preserve the transport's opaque id verbatim: hub/otto ids are strings like
    // "seq:12" and must survive into the wake metadata.
    const eventId = typeof rawId === 'number' ? rawId : String(rawId);
    const binding = rt.store.binding;
    if (!binding || binding.mode === 'off') return;
    if (stream === 'otto') {
      // Otto's own addressed-mailbox rules already filtered run/role/session/
      // broadcast/type/untrusted before this wake; re-apply the identity checks
      // the extension owns, keyed on the session rather than the GitHub account.
      if (!ottoEligible(binding, event)) return;
    } else if (rt.self && loginKey(actor) === loginKey(rt.self)) {
      return; // local/hub self-exclusion is the authenticated GitHub login
    }
    if (!rt.store.trusted.some((l) => loginKey(l) === loginKey(actor))) return;
    const delivery = {
      id: deliveryId(rt.id, [stream, String(eventId)]),
      stream,
      kind: stream,
      eventId,
      seq: ++rt.seq,
      actor,
      // The event lives on its own segment issue (which may differ from the root
      // after a verified board rollover); ``root`` is the configured binding it
      // was committed under, so the pump still matches the original root.
      issue: canonicalizeLoose(event.issue),
      root: binding.issue,
      url: typeof event.url === 'string' ? event.url : '',
      createdAt: new Date().toISOString(),
    };
    if (rt.store.hasDelivery(delivery.id)) return;
    rt.store.commit([delivery], null); // durable before resolving
    schedulePump(rt);
  }

  // The otto transport needs a board assignment; the native session UUID is this
  // session's, injected here (a launcher cannot know it before OMP starts).
  async function startOttoFor(rt) {
    const binding = rt.store.binding;
    if (!binding?.otto) throw new Error('otto transport requires a board assignment (python, ottoPath, workspace, run, session) in OMP_ISSUE_CONFIG');
    const gen = rt.gen;
    const config = {
      version: 1,
      transport: 'otto',
      mode: 'board',
      issue: binding.issue,
      name: binding.name,
      trusted: rt.store.trusted,
      pollSeconds: binding.pollSeconds,
      ...binding.otto,
      sessionId: rt.id,
    };
    const handle = await startOttoTransport({
      config,
      sessionId: rt.id,
      stateDir: rt.stateDir,
      onEvent: (event) => transportOnEvent(rt, 'otto', event, gen),
      onError: (error) => {
        if (isCurrent(rt) && rt.gen === gen) fail(rt, error);
      },
      ...(opts.ottoImporter ? { importModule: opts.ottoImporter } : {}),
    });
    if (!isCurrent(rt) || rt.gen !== gen) {
      await handle.close();
      return;
    }
    rt.otto = handle;
    publishReady(rt, true); // the watcher reported ready after its first poll
  }

  // Transport lifecycle is serialized per session on rt.transportChain: a stop
  // must finish before the next start, and dispose() awaits the tail so an
  // in-flight start or a slow unregister is not stranded by OMP's process.exit().
  function chainTransport(rt, task) {
    const next = rt.transportChain.then(task).catch(() => {});
    rt.transportChain = next;
    return next;
  }

  async function teardownTransport(rt) {
    if (rt.pollTimer) {
      rt.timers.cancel(rt.pollTimer);
      rt.pollTimer = undefined;
    }
    const closing = [];
    if (rt.hub) {
      const hub = rt.hub;
      rt.hub = undefined;
      closing.push(Promise.resolve().then(() => hub.close()).catch(() => {}));
    }
    if (rt.otto) {
      const otto = rt.otto;
      rt.otto = undefined;
      closing.push(Promise.resolve().then(() => otto.close()).catch(() => {}));
    }
    if (closing.length) await Promise.all(closing);
  }

  function stopTransport(rt) {
    return chainTransport(rt, () => teardownTransport(rt));
  }

  function startTransport(rt) {
    return chainTransport(rt, async () => {
      await teardownTransport(rt);
      if (!isCurrent(rt)) return;
      const binding = rt.store.binding;
      if (!binding || binding.mode === 'off') return;
      if (binding.transport === 'hub') {
        try {
          await startHubFor(rt);
        } catch (e) {
          fail(rt, e);
        }
        return;
      }
      if (binding.transport === 'otto') {
        try {
          await startOttoFor(rt);
        } catch (e) {
          fail(rt, e);
        }
        return;
      }
      // Local activation (config or resume) confirms a real issue target before its
      // first poll, exactly like /issue attach: a PR or missing issue fails visibly
      // instead of leaving a stale ready:true.
      if (!rt.store.baseline) {
        try {
          await rt.gateway.issue(splitCanonical(binding.issue), { cwd: rt.ctx?.cwd });
        } catch (e) {
          fail(rt, e);
          return;
        }
      }
      schedulePoll(rt, 0);
    });
  }

  async function activate(rt) {
    const binding = rt.store.binding;
    if (!binding) return;
    if (binding.mode !== 'off') {
      await ensureSelf(rt);
      startTransport(rt);
    }
    // Local readiness is published once a baseline is captured; the hub path
    // publishes its own after registration. A bound, baselined session is ready.
    if (rt.store.baseline) publishReady(rt, true);
  }

  async function dispose(rt) {
    if (rt.stopped) return;
    // Reconcile synchronously while we still own the session, including a just-persisted message.
    try {
      reconcile(rt);
    } catch {
      /* best effort */
    }
    rt.stopped = true;
    epoch++;
    if (rt.pumpTimer) rt.timers.cancel(rt.pumpTimer);
    if (rt.receiptTimer) rt.timers.cancel(rt.receiptTimer);
    // Wait for the transport to release its server subscription (or an
    // in-flight start to self-close) before dropping the owner lock: OMP runs
    // process.exit() as soon as this session_shutdown handler resolves.
    await stopTransport(rt);
    publishReady(rt, false, 'stopped');
    if (rt.ctx?.mode === 'tui') {
      try {
        rt.ctx.ui.setStatus('issue-channel', undefined);
      } catch {
        /* ignore */
      }
    }
    try {
      rt.owner.release();
    } catch {
      /* ignore */
    }
    if (active === rt) active = undefined;
  }

  async function start(ctx) {
    let id;
    try {
      id = ctx.sessionManager.getSessionId();
    } catch (e) {
      notify(ctx, `issue-channel: ${errorMessage(e)}`, 'error');
      return;
    }
    if (active && active.id === id && !active.stopped) return;
    const initialSession = !bootstrapped;
    bootstrapped = true;
    epoch++;
    if (active) await dispose(active);
    startupError = undefined;

    let rt;
    try {
      assertSessionId(id);
      const sessionFile = ctx.sessionManager.getSessionFile();
      if (!sessionFile) throw new Error('requires a persisted OMP session (sessions are disabled)');
      const stateDir = resolveHome(env);
      const readyFile = resolveReadyFile(env);
      const owner = new SessionOwner(stateDir, id, sessionFile);
      let store;
      let receipts;
      try {
        store = new DurableStore(stateDir, id, sessionFile);
        receipts = new DiskReceipts(sessionFile, id);
      } catch (e) {
        owner.release();
        throw e;
      }
      rt = {
        epoch,
        gen: 0,
        ctx,
        id,
        sessionFile,
        stateDir,
        readyFile,
        owner,
        store,
        receipts,
        gateway: new GitHubGateway((command, args, options) => pi.exec(command, args, options)),
        timers: makeTimers(ctx, fallbackTimers),
        self: undefined,
        config: undefined,
        fork: false,
        error: undefined,
        paused: false,
        inFlight: new Set(),
        seq: Date.now(),
        pollTimer: undefined,
        receiptTimer: undefined,
        pumpTimer: undefined,
        transportChain: Promise.resolve(),
        hub: undefined,
        otto: undefined,
        stopped: false,
        initializing: true,
      };
      active = rt;
    } catch (e) {
      startupError = errorMessage(e);
      notify(ctx, `issue-channel: ${startupError}`, 'error');
      if (rt) await dispose(rt);
      return;
    }

    // Non-fatal setup: a bad config or unauthenticated gh must not lock the session.
    try {
      const header = readSessionHeader(rt.sessionFile);
      rt.fork = Boolean(header?.parentSession);
      if (!rt.store.binding && !rt.store.detached) {
        const configPath = env.OMP_ISSUE_CONFIG;
        if (configPath) {
          if (rt.fork || !initialSession) {
            // A launcher's config describes the session it started, not a fork
            // or a session switched into later in this process.
            notify(ctx, `issue-channel: ignoring OMP_ISSUE_CONFIG for a ${rt.fork ? 'forked' : 'switched'} session; run /issue attach explicitly`, 'warning');
          } else {
            const config = loadConfigFile(configPath);
            rt.config = config;
            rt.store.setBinding(bindingFromConfig(config));
            rt.store.setTrusted(config.trusted);
          }
        }
      }
    } catch (e) {
      startupError = errorMessage(e);
      fail(rt, e);
    }

    rt.initializing = false;
    reconcile(rt);
    try {
      await activate(rt);
    } catch (e) {
      fail(rt, e);
    }
    // Catch up deliveries that were durably enqueued but not receipted before a restart.
    schedulePump(rt);
    updateStatus(rt);
  }

  async function commandAttach(rt, arg) {
    if (!arg) throw new Error('Usage: /issue attach owner/repo#42');
    const ref = parseIssueRef(arg);
    const issue = canonicalRef(ref);
    await ensureSelf(rt);
    const info = await rt.gateway.issue(ref, { cwd: rt.ctx?.cwd }); // rejects a PR target
    const prev = rt.store.binding;
    const binding = prev && prev.issue === issue ? { ...prev } : { issue, name: prev?.name ?? `omp-${rt.id.slice(0, 8)}`, mode: 'off', transport: 'local' };
    await captureBaseline(rt, ref, binding.mode);
    rt.store.setBinding(binding);
    rt.store.setDetached(false);
    bumpBinding(rt);
    // A rebind to another binding must not deliver the previous binding's queued
    // wakes (``root``, the committed binding; ``issue`` is the event's segment).
    const stale = rt.store.pending().filter((d) => (d.root ?? d.issue) !== issue).map((d) => d.id);
    if (stale.length) {
      rt.store.discard(stale);
      rt.inFlight = new Set([...rt.inFlight].filter((id) => !stale.includes(id)));
    }
    stopTransport(rt);
    publishReady(rt, true);
    updateStatus(rt);
    if (binding.mode !== 'off') startTransport(rt);
    return `Attached ${issue} ("${info.title}"). Baseline captured; no turns until /issue watch.`;
  }

  // Baseline the streams the binding will actually read: a comments-only binding
  // leaves the events stream unobserved, so enabling `all`/`label` later adopts
  // its watermark instead of replaying the backlog.
  async function captureBaseline(rt, ref, mode) {
    const cwd = rt.ctx?.cwd;
    const [comments, events] = await Promise.all([
      rt.gateway.comments(ref, { cwd }),
      readsEvents(mode) ? rt.gateway.events(ref, { cwd }) : null,
    ]);
    rt.store.captureBaseline(watermarkOf(comments, events));
  }

  async function commandWatch(rt, arg) {
    const binding = rt.store.binding;
    if (!binding) throw new Error('Attach an issue first: /issue attach owner/repo#42');
    const parsed = parseWatchArgs(arg, binding.transport);
    if (parsed.mode !== 'off' && rt.store.trusted.length === 0) {
      throw new Error('Add a trusted sender first: /issue trust <login>');
    }
    const next = { issue: binding.issue, name: binding.name, transport: binding.transport, mode: parsed.mode, pollSeconds: binding.pollSeconds };
    if (parsed.from) next.from = parsed.from;
    if (parsed.mentions) next.mentions = parsed.mentions;
    if (parsed.to) next.to = parsed.to;
    if (parsed.label) next.label = parsed.label;
    if (binding.otto) next.otto = binding.otto;
    rt.store.setBinding(next);
    rt.store.setDetached(false);
    bumpBinding(rt);
    // The local transport diffs GitHub's watermark; the otto watcher owns its own
    // baseline (Otto's delivery journal), so the extension never reads gh for it.
    if (binding.transport === 'local' && !rt.store.baseline) await captureBaseline(rt, splitCanonical(binding.issue), parsed.mode);
    await ensureSelf(rt).catch((e) => fail(rt, e));
    startTransport(rt);
    // Local readiness follows a captured baseline; hub/otto publish readiness only
    // after their own registration succeeds (inside startTransport).
    if (binding.transport === 'local') publishReady(rt, true);
    else if (parsed.mode === 'off' && rt.store.baseline) publishReady(rt, true);
    updateStatus(rt);
    return `${binding.issue}: ${parsed.mode === 'off' ? 'watching disabled' : `watching mode "${parsed.mode}"`}${describeFilters(next)}`;
  }

  function describeFilters(binding) {
    const parts = [];
    if (binding.from) parts.push(`--from ${binding.from}`);
    if (binding.mentions) parts.push(`--mentions ${binding.mentions}`);
    if (binding.to) parts.push(`--to ${binding.to}`);
    if (binding.label) parts.push(`label ${binding.label}`);
    if (binding.by) parts.push(`--by ${binding.by}`);
    return parts.length ? ` (${parts.join(', ')})` : '';
  }

  async function commandDetach(rt) {
    const binding = rt.store.binding;
    stopTransport(rt);
    rt.store.discard(rt.store.pending().map((d) => d.id));
    rt.inFlight.clear();
    rt.paused = false;
    rt.store.setBinding(null);
    rt.store.setDetached(true);
    bumpBinding(rt);
    publishReady(rt, false, 'detached');
    updateStatus(rt);
    return binding ? `Detached from ${binding.issue}. Trusted senders kept.` : 'No active issue.';
  }

  function commandTrust(rt, add, arg) {
    const login = parseTrustArgs(add ? 'trust' : 'untrust', arg);
    const map = new Map(rt.store.trusted.map((l) => [loginKey(l), l]));
    if (add) map.set(loginKey(login), login);
    else map.delete(loginKey(login));
    const list = [...map.values()].sort((a, b) => a.localeCompare(b));
    rt.store.setTrusted(list);
    updateStatus(rt);
    return `${add ? 'Trusted' : 'Untrusted'} ${login}. Trusted: ${list.join(', ') || '(none)'}`;
  }

  async function commandRetry(rt) {
    reconcile(rt);
    // Recheck first: a receipt may have landed since the warning; re-admit only the rest.
    const held = heldIds(rt);
    if (held.length) rt.store.clearSent(held);
    rt.inFlight.clear();
    rt.paused = false;
    if (!rt.store.baseline && rt.store.binding) await captureBaseline(rt, splitCanonical(rt.store.binding.issue), rt.store.binding.mode);
    startTransport(rt);
    schedulePump(rt);
    return held.length
      ? `Re-admitting ${held.length} unconfirmed wake(s); a duplicate turn is possible if the earlier one was accepted.`
      : 'Reconciled and retrying pending issue-channel deliveries.';
  }

  function statusText(rt) {
    const binding = rt.store.binding;
    if (!binding) {
      return `issue-channel ${rt.id.slice(0, 8)}: no issue attached.${rt.fork ? ' Forked session; run /issue attach.' : ''}${rt.error ? `\n${rt.error}` : ''}`;
    }
    const held = heldIds(rt).length;
    const lines = [
      `issue-channel ${binding.name} · session ${rt.id.slice(0, 8)}`,
      `${binding.issue} [${binding.mode}] ${binding.transport}${describeFilters(binding)}`,
      `trusted: ${rt.store.trusted.join(', ') || '(none)'}`,
      `self: ${rt.self ?? '(unresolved)'}`,
      `pending: ${rt.store.pending().length}${held ? ` · unconfirmed ${held}` : ''}${rt.paused ? ' · paused (/issue retry)' : ''}`,
    ];
    if (rt.error) lines.push(`error: ${rt.error}`);
    return lines.join('\n');
  }

  async function dispatch(args, ctx) {
    const rt = active;
    const text = String(args ?? '').trim();
    const space = text.search(/\s/);
    const sub = space === -1 ? text : text.slice(0, space);
    const rest = space === -1 ? '' : text.slice(space + 1).trim();
    if (!rt || rt.stopped) {
      notify(ctx, startupError ? `issue-channel: ${startupError}` : 'issue-channel is not initialized', 'error');
      return;
    }
    try {
      let result;
      switch (sub) {
        case '':
        case 'help':
          result = `${HELP}\n\n${statusText(rt)}`;
          break;
        case 'status':
          result = statusText(rt);
          break;
        case 'attach':
          result = await commandAttach(rt, rest);
          break;
        case 'watch':
          result = await commandWatch(rt, rest);
          break;
        case 'detach':
          result = await commandDetach(rt);
          break;
        case 'trust':
          result = commandTrust(rt, true, rest);
          break;
        case 'untrust':
          result = commandTrust(rt, false, rest);
          break;
        case 'retry':
          result = await commandRetry(rt);
          break;
        default:
          notify(ctx, `Unknown /issue subcommand "${sub}".\n${HELP}`, 'warning');
          return;
      }
      notify(ctx, result, 'info');
      updateStatus(rt);
      return result;
    } catch (e) {
      notify(ctx, `issue-channel: ${errorMessage(e)}`, 'error');
    }
  }

  pi.on('session_start', async (_event, ctx) => {
    await start(ctx);
  });
  pi.on('session_switch', async (_event, ctx) => {
    await start(ctx);
  });
  pi.on('session_shutdown', async () => {
    if (active) await dispose(active);
  });
  pi.on('agent_start', (_event, ctx) => {
    const rt = active;
    if (!rt || rt.id !== ctx?.sessionManager?.getSessionId?.()) return;
    scheduleReconcile(rt);
    schedulePump(rt);
  });
  pi.on('agent_end', (event, ctx) => {
    const rt = active;
    if (!rt || rt.id !== ctx?.sessionManager?.getSessionId?.()) return;
    if (event?.willContinue) return;
    reconcile(rt);
    if (heldIds(rt).length && (rt.ctx?.isIdle?.() ?? true) && !(rt.ctx?.hasPendingMessages?.() ?? false)) {
      rt.paused = true;
      notify(ctx, 'issue-channel: a wake was not confirmed by a session receipt; run /issue retry to resend', 'warning');
    }
    schedulePump(rt);
  });
  pi.on('message_end', (event, ctx) => {
    const rt = active;
    if (!rt || rt.id !== ctx?.sessionManager?.getSessionId?.()) return;
    if (event?.message?.role !== 'user') return;
    scheduleReconcile(rt);
    schedulePump(rt);
  });

  pi.registerCommand('issue', {
    description: 'Follow a GitHub issue: /issue attach|watch|status|detach|trust|untrust|retry',
    handler: (args, ctx) => dispatch(args, ctx),
  });

  return {
    // Test/embedding hooks; not part of the OMP surface.
    get active() {
      return active;
    },
    async stop() {
      if (active) await dispose(active);
    },
  };
}

export default createIssueChannel;
