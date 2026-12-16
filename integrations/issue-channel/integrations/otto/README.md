# Otto integration

Optional glue between the OMP issue extension and [Otto](https://github.com/banodoco/otto), the workspace /
release system Astrid pins in `otto.toml`. It keeps **one** Otto rule intact — the controller eligibility /
single-writer gate — and, by not re-implementing anything, keeps the extension's board addressing equal to
Otto's:

1. **Controller eligibility** (`controller.mjs`) — the Otto controller is version-gated to OMP **17.4.0**, must
   never own an interactive OMP file, and must never become a second writer on a branch a live session may push.
2. **Strict addressed mailbox** — this is **Otto's own grammar**, not one defined here. The board transport
   (`adapters/omp/otto`) runs Otto's real reader (`otto.boards.watch_board_file`) over the current checkout, so
   the wake discipline is exactly Otto's: a message is delivered only when its `run`, `from`/`to` role and
   `to_session` match the binding, the author is trusted, and the type is actionable. Malformed, broadcast,
   unaddressed, mis-addressed and informational traffic is held by Otto. There is deliberately no second parser
   here — the strict cases are proved through the real Otto code, not a re-implementation.

Astrid pins Otto `bea16be4` **without controller**, so the controller path is off by default here; the
eligibility module exists to make the refusal explicit rather than silent.

## Controller eligibility

```js
import { controllerEligibility, singleWriterGuard, parseOmpVersion } from './index.mjs'

controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '17.4.0' })          // { ok: true }
controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '19.6.1' })          // { ok: false, reason }
controllerEligibility({ controllerVersion: '0.5.0', ompVersion: '17.4.0', interactive: true }) // { ok: false }
singleWriterGuard({ branch: 'task/87/1', sessionId: 'sessB', writers: [{ branch: 'task/87/1', sessionId: 'sessA', live: true }] }) // { ok: false }
```

`CONTROLLER_OMP_SUPPORT` is the single source of truth (`{ '0.5.0': ['17.4.0'] }`). Add a version only with
evidence. Never bypass the 17.4.0 gate and never start a second writer.

## Wiring it in

Nothing here edits an Astrid checkout or launches a controller. To use it:

- Address board messages with Otto's own header (`run`, `message_id`, `from`, `from_session`, `to`,
  `to_session`, `type`, `reply_to`) — the same name as the extension's `OMP_ISSUE_CONFIG.name` goes in `to`,
  and the mailbox session in `to_session`. Otto decides what wakes the session; this module never parses it.
- Treat the controller as a headless, non-interactive path only: pick OMP 17.4.0 and a non-interactive session
  file before starting it, and refuse if a live writer already holds the branch.

## Limits

- `CONTROLLER_OMP_SUPPORT` only knows `0.5.0 → 17.4.0`; an unknown controller version is ineligible by design.
- These are pure functions with no I/O or host access. Tests: `node --test integrations/otto/rules.test.mjs`.
- The addressed-mailbox behaviour is covered end to end, through Otto's real code, by the Astrid Dev → Otto →
  OMP suite (`tests/astrid-otto`, `tests/omp-e2e/otto.test.mjs`).
