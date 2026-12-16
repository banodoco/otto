// Otto board transport integration. The sibling module (adapters/omp/otto)
// owns the real Otto watcher subprocess, board vocabulary and delivery journal;
// this extension owns routing, readiness, trust and turn delivery for every
// transport. The module is imported lazily (dynamic import) so local and hub
// transports never depend on it, and a missing/malformed module fails only the
// otto transport, visibly.
//
// Contract (see adapters/omp/otto/README.md):
//   startOtto({ config, sessionId, stateDir, onEvent, onError }) => { close(): Promise<void> }
//   onEvent is async and receives { id, issue, actor, url }; it MUST resolve
//   only after the event is durably enqueued locally, and reject on failure.

/** Default loader: the sibling `otto/index.mjs` next to the extension root. */
export function defaultOttoImporter() {
  return import(new URL('../otto/index.mjs', import.meta.url).href);
}

/**
 * Start the otto board transport. `importModule` is injectable for tests.
 * Throws a clearly-scoped error when the module is absent or malformed; the
 * caller surfaces it without affecting the local or hub transports.
 */
export async function startOttoTransport({ config, sessionId, stateDir, onEvent, onError, importModule = defaultOttoImporter }) {
  let module;
  try {
    module = await importModule();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(`issue-channel otto transport unavailable: ${message}`);
  }
  if (!module || typeof module.startOtto !== 'function') {
    throw new Error('issue-channel otto module is missing startOtto()');
  }
  const handle = await module.startOtto({ config, sessionId, stateDir, onEvent, onError });
  if (!handle || typeof handle.close !== 'function') {
    throw new Error('issue-channel otto startOtto() did not return { close() }');
  }
  return handle;
}
