# Hosts, slots and health — Otto dev

These declarations cover the five continuing roles of the dispatch-mechanism
release. Their board envelope run is `otto-organisations-2026-12`, not the
release slug. The workspace schema has no host, slot or health table; the two
JSON files are linked from `dev/otto.toml` and use the delivered schemas.

The separate [board directory](boards.json) keeps the Reliability addresses and maps
the Workspace practices lane and its project to one issue. Addresses grant no
authority to schedule, wake or dispatch a worker. See the [lane brief](../releases/organisations/briefs/workspace-practices.md#run-start-and-limits)
for the conditions on starting work.

## Declarations and identity

- `slots.json` is the normalized cadence table for `otto host schedule
  --slot-table`: exact role, envelope run, binding ID, generation, native
  session UUID, timezone, due minutes, scope, check-in pointer and resource
  policy. Generate cadence and launch text from this one source.
- `health.json` is the explicit settings file for `otto board health
  --settings`: two missed slots, exact (role, session) identities, the same
  binding ID and generation, and the declared schedule version (the digest
  of the corresponding semantic slot row). Its minute-of-day slots expand
  the hourly due minutes. No digest asserts installation or observed ticks.
- The four standing OMP roles use `omp-controller`, the delivered private
  OMP RPC controller adapter. `omp-relay` is a different adapter for exact
  ChatGPT browser targets; a dispatcher using the relay does not make its
  own OMP session a relay target. Bounded workers and review chats do not
  have continuing slot rows.
- The Lead is a local Codex session, with host `codex` in health, not OMP.
  Neither delivered adapter supports that host. Its slot is retained as
  the declared cadence, its health coverage remains unknown, and it must
  not be passed to the OMP controller or board-watch wake path. A Codex
  adapter is a separate owner decision.
- The binding IDs and generation 1 in these files are intended first
  assignments, not evidence that the running sessions have been adopted.
  The exact native UUIDs are the future board `from_session` and
  `to_session` values for these roles. Role aliases and display strings
  are not equivalent UUIDs; historical posts remain unchanged. Other
  recipients retain their own exact session identities.
- Times are in `Europe/Berlin`; verify the host timezone before use.
  Health slots are UTC minute-of-day values; the declared hourly patterns
  are invariant under the whole-hour Berlin offset. Unknown coverage is
  retained until the applicable scheduler evidence is recorded.

## Custody and scope

The dispatcher verifies the exact native session UUID and canonical local
session JSONL file URI on the host. The adapter owns only its private RPC
child. It does not attach to an interactive live process. Start requires
the trusted governing owner's confirmed handoff, the exact absent
predecessor PID, retirement, local-changes and confirmation evidence.
A proof must use a disposable session after its predecessor has stopped or
released custody; never attach to a live owner, orchestrator or dispatcher.
Do not start a parallel writer or infer release from silence.

Keep the one authoritative private BindingStore directory and its receipts
on the host; do not commit paths, PIDs, native file URIs or custody evidence.
For a successor, account for the previous writer, pending delivery custody
and the native schedule before retirement and consecutive generation
activation. Preserve receipts and pending work; a stale generation never
follows a successor. Update both declarations together only after the
authorized binding is established; do not retarget existing generation
rows or create an independent delivery journal. A crash restart of the
same exact controller uses its persisted budget and is not a new
assignment or a substitute for an authorized handoff.

## Commands on the exact checkout

Run from the repository root with Otto installed from that checkout.
`--root dev` selects Otto dev's vocabulary. The examples below are shell
templates, not a launch authorization or a proof receipt. Set the
following variables locally from the approved assignment and actual host
evidence; do not substitute a role alias for SESSION:

```sh
RUN=otto-organisations-2026-12
STATE_DIR='<private-authoritative-state-dir>'
ROLE='<exact-recipient-role>'
BINDING_ID='<exact-binding-id>'
GENERATION='<exact-generation>'
SESSION='<exact-native-session-uuid>'
ISSUE='<authorized-disposable-board-issue>'
TRUSTED_LOGIN='<authorized-GitHub-login>'
ACTIONABLE_TYPE='<authorized-actionable-board-type>'
```

For standing roles, select ROLE, BINDING_ID, GENERATION and SESSION from
the same slots row (and verify the actual store matches). For live proof,
select the separately authorized disposable binding, not a standing row.
Start the foreground private supervisor in its own local terminal, only
for that authoritative store:

```sh
otto --root dev host controller-serve --state-dir "$STATE_DIR"
```

Capture the board watermark **before** the authorized launch and save
every returned segment/comment ID. This is read-only:

```sh
otto --root dev board watermark --repo banodoco/otto --issue "$ISSUE" \
  --run "$RUN" --json
```

With a confirmed stopped predecessor and all required local evidence,
start the exact OMP controller (replace the angle-bracket placeholders
locally; none is a real receipt):

```sh
otto --root dev host start --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" \
  --native-id "$SESSION" --url '<private-canonical-session-file-uri>' \
  --run "$RUN" --actor "$ROLE" --governing-owner '<trusted-owner>' \
  --predecessor-pid '<private-predecessor-pid>' --confirmed-by '<same-trusted-owner>' \
  --retirement-evidence '<private-retirement-receipt>' \
  --changes-evidence '<private-local-changes-receipt>' \
  --confirmation-evidence '<private-owner-confirmation-receipt>' --json
```

Inspect capabilities and the exact slot schedule on an established
controller binding; never use the default relay adapter by accident:

```sh
otto --root dev host capabilities --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" --json
otto --root dev host schedule --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" \
  --slot-table dev/hosts/slots.json --json
```

The schedule command generates and diagnoses a plan, not native
installation. Use the generated cadence and launch text for authorized
native scheduling; supply `--readback '<private-native-scheduler-readback-json>'`
to the same schedule command for diagnosis and durable accounting of an
actual installation. Do not copy a scheduler to a successor or claim it
installed from a generated plan. A disposable session not in the standing
table needs its own locally authorized exact slot declaration if testing
schedule diagnosis, not a fabricated standing assignment.

Read the board without waking; watch the same board with the actual
controller store, exact session and generation. Repeat trusted-author
and actionable-type options for the approved allowlists. On the first
watch, pass the saved pre-launch watermark as `ISSUE:COMMENT_ID` for
each segment. Do not capture a fresh watermark after launch; on later
polls reuse the same store and binding, with no reset. Use the same
logical board ID with `--board` on all commands if a continuation chain
declares one.

```sh
otto --root dev board read --repo banodoco/otto --issue "$ISSUE" --run "$RUN" \
  --to "$ROLE" --to-session "$SESSION" --trusted-author "$TRUSTED_LOGIN" \
  --actionable-type "$ACTIONABLE_TYPE" --json

# First poll; supply every saved watermark with a separate --watermark.
otto --root dev board watch --repo banodoco/otto --issue "$ISSUE" --run "$RUN" \
  --to "$ROLE" --to-session "$SESSION" --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" \
  --trusted-author "$TRUSTED_LOGIN" --actionable-type "$ACTIONABLE_TYPE" \
  --watermark '<issue:pre-launch-comment-id>' --json

# Subsequent polls on the same binding and board.
otto --root dev board watch --repo banodoco/otto --issue "$ISSUE" --run "$RUN" \
  --to "$ROLE" --to-session "$SESSION" --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" \
  --trusted-author "$TRUSTED_LOGIN" --actionable-type "$ACTIONABLE_TYPE" --json
```

Each watch is one poll; arrange the approved polls without starting
duplicate writers. It resolves the exact existing `omp-controller`
binding and uses its durable pending/acceptance journal and reconciliation
path. Never manually forward the message or resend when its outcome is
unknown. Exit 3 with pending work requires reconciliation on the same
binding. For a separate, directly journalled host operation, reconcile
only its exact recorded host message ID and digest, not a guessed board
comment ID:

```sh
otto --root dev host reconcile --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" \
  --message-id '<recorded-host-message-id>' --digest '<recorded-exact-digest>' --json
otto --root dev host observe --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" --json
```

Post the authorized proof message with the actual sender's exact envelope
and the disposable recipient's exact session UUID. Use the same stable
message ID on reconciliation. Check the
[deployment sender](../../docs/pulse.md#sender-readiness-and-recovery)
from a fresh role session before enabling checked publication. Use the same
authoritative send journal across writers and clones. Provisioned roles
load their binding without shell exports. Legacy hosts supply
`OTTO_BOARD_SEND_STORE` and `OTTO_BOARD_POSTER` directly. A GitHub App
requires its canonical `<slug>[bot]` login.

```sh
otto --root dev board post --repo banodoco/otto --issue "$ISSUE" --run "$RUN" \
  --actor '<authorized-sender-role>' --actor-session '<exact-sender-session>' \
  --message-file '<private-complete-message-file>' --json
```

Use a new post only when authorized; `--reconcile` on the same command
is readback-only after uncertain posting. For readiness, use
`otto --root dev run check-start --record '<private-run-record-json>' --json`;
it refuses a mismatch without launching.

## Health and live proof

Run the read-only health command for the Lead board (#174) and the two
lane boards (#175 and #176), and for the relevant project board when
needed. The settings file is shared; each report evaluates only its
requested board/run, not aggregate activity on all boards. For example:

```sh
otto --root dev board health --repo banodoco/otto --issue 176 \
  --run otto-organisations-2026-12 --settings dev/hosts/health.json \
  --trusted-author "$TRUSTED_LOGIN" --json
```

A declared member with no exact-session evidence remains visible.
Historical aliases may appear as separate observed actors; they do not
prove the current binding. No member declares supported scheduler
coverage, a lateness bound or a schedule-applicable-from instant:
none is established by this declaration. Record paired scheduled-for
and tick-start evidence on the actual host, then the justified bound and
the instant the binding, schedule and bound jointly apply. Until then,
quiet coverage is unknown, not healthy or conclusively quiet. A health
exit 1 can report findings or unevaluable coverage; retain that report.

The dispatcher runs the live qualification on the exact candidate:
post a real addressed message on the authorized disposable board, wake
the released/stopped disposable session through the production watch,
inspect the exact controller record and its wake receipt, and explain
the observed post-wake state. In particular an idle controller without
a current declared outcome may report unknown; neither that status nor
a heartbeat alone proves a wake. Confirm the wake from the actual
record, not from an assumed idle state. Exercise the restart and BLOCKED
cases only on that disposable binding after confirming the prior
process exit and resolving delivery custody. The production commands are:

```sh
otto --root dev host restart --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" \
  --kind crash --cap '<approved-restart-cap>' --json
otto --root dev host observe --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" --json
otto --root dev host stop --adapter omp-controller --state-dir "$STATE_DIR" \
  --binding-id "$BINDING_ID" --generation "$GENERATION" --session "$SESSION" --json
otto --root dev host controller-shutdown --state-dir "$STATE_DIR"
```

A refused/unconfirmed restart or an exhausted persisted cap reports
BLOCKED; do not reset the cap or stop an active writer to simulate a
crash. Stop only the owned idle disposable child with resolved delivery
custody, account for its schedule and retirement, and shut down only an
empty disposable supervisor. Preserve the exact receipts and command
exits. None of these live operations is established by JSON validity or
a generated schedule.
