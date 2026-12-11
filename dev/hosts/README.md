# Hosts, slots and health — Otto dev

This workspace's own declaration of how its lanes are hosted and scheduled.
It uses only the delivered adapters and commands; it adds no new
configuration convention. The workspace declaration in `dev/otto.toml` is a
closed schema with no host, slot or health table, and board health takes
settings only from an explicit settings file, so the declarations live in
the two JSON files in this folder and are pointed to from `dev/otto.toml`.

## Files

- `slots.json` — the normalized declared slot table consumed by
  `otto host schedule --slot-table`. One row per continuing scheduled
  session: role, run, binding ID, generation, assigned session, timezone,
  hourly due minutes, active scope, one-line check-in pointer and resource
  policy. This is the only cadence source; launch prompts are generated
  from it, never hand-written separately.
- `health.json` — workspace settings for `otto board health --settings`:
  the quiet threshold (two missed slots) and one roster member per
  continuing role, on host `omp-relay`, with the same binding ID and
  generation as its slot row and its due minutes expanded to
  minute-of-day values.

## Hosts and adapters

- The only evidenced host adapter registered in Otto is `omp-relay` (the
  OMP browser relay), and it is the CLI default. A host without an adapter
  is unknown, not healthy. Capabilities are advertised per binding and
  only with evidence: run `otto host capabilities` before claiming
  start, wake, resume, observe or stop for a binding.
- The adapter generates and diagnoses schedules from `slots.json`; native
  scheduler installation is unsupported by the adapter and is never
  claimed by a generated plan. Continuing OMP sessions install their own
  schedule from the generated representation (the six-field cron form,
  per the OMP host reference in Otto's guidance) and prove the wake on
  the actual host.
- Lane dispatchers run in OMP sessions on the owner's computer and drive
  ChatGPT chats through the OMP browser relay in their own tabs under
  their lane's sentinel. Orchestrators open no chats and run no browser.
  One writer per tab.
- Bounded task workers (Muse Ember workers and ChatGPT card chats)
  are not standing slot rows. The dispatcher starts their bindings per
  task with the declared binding, generation and session for that task;
  a successor session is a new generation, never a retargeted row.
- The paused `templates` lane and the closed `workspace-delivery` lane
  have no slot rows and no health members. Add a row only when the lane
  relaunches with a named session.
- Slot times are wall-clock minutes in `Europe/Berlin`, the timezone of
  the owner's computer where the OMP sessions run. The dispatcher
  verifies the host timezone at preflight and updates this declaration
  before use if it differs.

## Sessions, bindings and runs

- `boards-hosts-orchestrator` uses its recorded actual session,
  `omp-local-boards-hosts-orchestrator-20261210`. For the other roles the
  session named in `slots.json` is the assigned session the binding must
  be started with; the dispatcher records the actual session in its first
  board STATUS and, if it differs, updates the row (with a generation
  bump) before relying on it. The table is changed to match the binding,
  never the other way round.
- Every row declares run `dispatch-mechanism`. Board commands are passed
  the run the board's envelopes actually carry; if a board carries a
  different run, the dispatcher uses that value for read, watch and
  health and updates the rows to match.

## Commands the dispatcher runs

All commands run from a checkout of this repository at the declared head,
with Otto from that checkout. `--state-dir` is the dispatcher's own
durable controller state; it is never committed to this workspace.

- Start and wake a session binding:
  `otto host start --adapter omp-relay --state-dir <dir> --binding-id <id> --generation <n> --session <session> --run dispatch-mechanism --actor <role> --url <native URL>`
  then `otto host schedule --slot-table dev/hosts/slots.json --binding-id <id> --generation <n> --session <session>` to generate its
  cadence and launch text, and `otto host deliver --mode wake` /
  `otto host reconcile` for addressed messages (journal first, never
  resend on unknown).
- Read and watch a lane board: `otto board read` and `otto board watch`
  with `--repo banodoco/otto`, the board issue, the envelope run, the
  recipient `--to` role and `--to-session`, trusted authors and the
  actionable types the recipient declares. Boards declare their message
  types in `dev/otto.toml` under `[boards.types]`; posts go through
  `otto board post`, which refuses a body that does not match its type.
- Health: `otto board health --repo banodoco/otto --issue <lane board>
  --run <envelope run> --settings dev/hosts/health.json`. Lane boards are
  #175 (transitions-and-dispatch) and #176 (boards-and-hosts); the Lead
  board is #174, and each project keeps its own board as its lane brief
  records.
- Readiness before a lane starts new work: `otto run check-start` with
  the release, lane and project selection, kept separate from owner
  decisions.

## Health coverage, honestly stated

No member declares scheduler coverage as measured, a slot lateness bound,
or a schedule-applicable-from instant, because none is yet evidenced for
these sessions: Otto records that no numerical OMP lateness distribution
can yet be computed, and a historical Antigravity delay is not an OMP
bound. Health therefore reports quiet coverage as unknown for these
members, never as healthy and never as conclusively quiet. After paired
`scheduled_for` and `tick_started_at` samples on the actual hosts, the
dispatcher records the evidenced lateness bound and the instant the
binding, schedule and bound jointly took effect, and only then may
quiet be measured in missed slots.
