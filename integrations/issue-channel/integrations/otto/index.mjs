// Otto integration surface for the OMP issue extension.
//
// The strict addressed-mailbox rules are Otto's own (`otto.boards`) and are exercised through the real
// watcher in adapters/omp/otto (see that README and tests/astrid-otto). This module owns only the
// controller eligibility / single-writer rules: machine and role eligibility, not message routing.
// See README.md.
export { CONTROLLER_OMP_SUPPORT, parseOmpVersion, controllerEligibility, assertControllerEligible, singleWriterGuard } from './controller.mjs'
