// Hub transport integration. The hub module owns transport and authentication
// only; this extension owns routing, readiness, trust and delivery for both
// transports. The hub is loaded lazily (dynamic import) so the local transport
// never depends on it. If the hub is missing, only the hub transport fails, and
// it fails visibly.
//
// Contract (owned by the hub engineer, see README):
//   startHub({ config, sessionId, stateDir, onEvent, onError }) => { close(): Promise<void> }
//   onEvent is async and receives { id, issue, actor, url }; it MUST resolve only
//   after the event is durably enqueued locally, and reject on failure.

/** Default loader: the sibling `hub/index.mjs` next to the extension root. */
export function defaultHubImporter() {
  return import(new URL('../hub/index.mjs', import.meta.url).href);
}

/**
 * Start the hub transport. `importModule` is injectable for tests.
 * Throws a clearly-scoped error when the hub module is absent or malformed;
 * the caller surfaces it without affecting local mode.
 */
export async function startHubTransport({ config, sessionId, stateDir, onEvent, onError, importModule = defaultHubImporter }) {
  let module;
  try {
    module = await importModule();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(`issue-channel hub transport unavailable: ${message}`);
  }
  if (!module || typeof module.startHub !== 'function') {
    throw new Error('issue-channel hub module is missing startHub()');
  }
  const handle = await module.startHub({ config, sessionId, stateDir, onEvent, onError });
  if (!handle || typeof handle.close !== 'function') {
    throw new Error('issue-channel hub startHub() did not return { close() }');
  }
  return handle;
}
