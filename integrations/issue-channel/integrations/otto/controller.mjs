// Otto integration: controller eligibility and the single-writer rule.
//
// The Otto controller drives OMP non-interactively. It is version-gated: Otto 0.5.0's controller supports OMP
// 17.4.0 only. It must never own an interactive OMP session file, and never a second writer on a branch a live
// session may still push. Astrid pins Otto bea16be4 "without controller", so the controller is optional and
// off by default; this module makes both refusals explicit and testable rather than silent.
//
// Kept separate from the OMP extension and from the addressed-mailbox rules: this is machine/role eligibility,
// not message routing.
//
// Node builtins only.

// Controller version -> the OMP versions it may drive. Extend only with evidence.
export const CONTROLLER_OMP_SUPPORT = Object.freeze({ '0.5.0': Object.freeze(['17.4.0']) })

// "19.6.1", "omp 17.4.0", "v17.4.0+build" -> "17.4.0"
export function parseOmpVersion(text) {
  const m = String(text ?? '').match(/(\d+\.\d+\.\d+)/)
  return m ? m[1] : null
}

/**
 * May the Otto controller start against this OMP?
 *   controllerVersion  the installed Otto controller version (e.g. "0.5.0")
 *   ompVersion         the OMP version it would drive (e.g. "17.4.0")
 *   interactive        whether the target session file is interactive (default false)
 * Returns { ok, reason }. Any missing/unknown input is ineligible.
 */
export function controllerEligibility({ controllerVersion, ompVersion, interactive = false } = {}) {
  const supported = CONTROLLER_OMP_SUPPORT[controllerVersion]
  if (!supported) return { ok: false, reason: `unknown Otto controller version ${JSON.stringify(controllerVersion)}` }
  if (interactive) return { ok: false, reason: 'the Otto controller must never own an interactive OMP file' }
  if (!supported.includes(ompVersion)) {
    return { ok: false, reason: `Otto controller ${controllerVersion} supports OMP ${supported.join(', ')}, not ${ompVersion ?? '(unknown)'}` }
  }
  return { ok: true, reason: `Otto controller ${controllerVersion} may drive OMP ${ompVersion}` }
}

export function assertControllerEligible(input) {
  const { ok, reason } = controllerEligibility(input)
  if (!ok) throw new Error(reason)
  return true
}

/**
 * Refuse a second writer on a branch a live session may still push.
 *   branch         the branch the new writer would take
 *   sessionId      the new writer's session
 *   writers        [{ branch, sessionId, live }] currently known
 * Returns { ok, reason }.
 */
export function singleWriterGuard({ branch, sessionId, writers = [] } = {}) {
  const clash = writers.find(w => w && w.live && w.branch === branch && w.sessionId !== sessionId)
  if (clash) return { ok: false, reason: `branch ${branch} already has a live writer (session ${clash.sessionId})` }
  return { ok: true, reason: 'no other live writer on this branch' }
}
