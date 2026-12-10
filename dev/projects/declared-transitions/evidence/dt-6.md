# DT-6 evidence — Marketing trial: `campaign-launch`

**Task:** DT-6, Marketing trial `campaign-launch` ([tasks](../tasks.md) row DT-6;
[plan](../plan.md) Completion §4; contract §§7, 8.4, 8.6, 9 including RS1.4/RS1.5).

**Otto base:** `70e913160e7f2429ffefc39f18fe051629b69fa5` on
`task/declared-transitions/DT-6` (contains DT-3a built-ins, DT-3b safe-send
helper `otto/send.py`, DT-4 guidance; DT-3c rewired declarations through
`otto/builtins.py`).

**Marketing source:** `ff9a8107951c5619404c9fd6dac80c02191f2b08`. Verified
before cloning that `banodoco/astrid-marketing` `main` still resolves to
exactly that SHA (`git ls-remote` exit 0, `HEAD` = `main` =
`ff9a8107951c5619404c9fd6dac80c02191f2b08`), so the recorded SHA is `main`
itself; nothing had moved. Worked only in a disposable detached clone at
`/tmp/dt6-marketing`. Nothing was pushed to Marketing, no consumer pin was
changed, nothing was published, and no Marketing `main` file was edited.

**Otto used:** source-built editable install from this checkout into
`/tmp/dt6-venv` (`otto 0.4.0`). Per dispatch, the published-0.4.0 pinned
check fails by construction at this base (DT-4 guidance page present), so
all results below are source-built results; the pin was not chased.

## What was implemented (disposable Marketing copy only)

| File in disposable copy | Change |
| --- | --- |
| `transitions/campaign-launch.toml` | New. The contract §8.4 specimen with two recorded deviations (below). |
| `scripts/workspace.py` | Appended launch section only (existing readers/checks/views untouched): `marketing.launch-state` reader, `marketing.launch-prerequisites` predicate, `marketing.send-discord` / `marketing.send-x` effect factories on `otto.send.safe_send` with SQLite store, `marketing.refresh-views` wrapper, fake transports, real Discord webhook adapter, X adapter stub (unverified access returns no confirmation), injected clock (`DT6_CLOCK` / `DT6_CLOCK_FILE`, else Europe/Berlin now). |
| `otto.toml` | Added `[transitions] directory = "transitions"`, `rules = "register_transition_rules"`. Existing `[otto]` pin, checks, views unchanged. |
| `campaigns/dt6-launch-campaign.md`, `channels/scratch-{discord,x,x-alt}.md`, `projects/dt6-piece/` (`README.md` Made-with-Astrid package shape, `direction.md`, `posts/<channel>.txt` copy files) | Disposable fixture records. Each Posts row is separately keyed `(Deliverable, Channel, Planned)`; each channel has its own `direction.md` approval block (deliverable, planned, status, approved-by, version, destination, poster, copy path and copy SHA-256). |

Consent model in the trial: the reader binds actor from `--session`
(`role:session`, fixture convention `producer:pom-1`; person `POM` derived
from the session id), allowed actors, both typed SendSpecs (provider,
channel platform/handle from the channel record, row identity, copy digest,
governing timezone `Europe/Berlin` fixed by the declaration literal), and
both approval blocks. Prerequisites aggregate Gates/Decisions (timezone
equality RS1.4, distinct rows and provider-compatible channels RS1.5,
Friday window in the governing timezone, exact-item approval/destination/
poster/copy, placeholder handles). Each send wrapper re-reads exact-item
consent and the governing-zone weekday immediately before a new send under
safe-send custody (`authorize_send`), and never sends in reconcile mode.

## Deviations and findings found during the proof

1. **`result_fields` on the registry entries.** `otto check` rejected
   `{result = "send-discord.url"}` because the `RuleEntry` declared no
   result fields, although `SendEffect` carries them at runtime. Trial fix:
   declare `result_fields=(url, provider_id, operation_id, content_digest,
   target, binding_digest)` on both send entries in `register_transition_rules`.
2. **Refresh-views needed() is captured before record writes.** With the
   specimen's builtin `refresh-views`, a first successful launch skipped
   both refreshes (receipt showed them skipped), left `views/calendar.md`
   and channel pages stale, and the immediately following `otto check`
   failed `generated-views` (observed exit 1; a retry then refreshed, which
   is how an early harness run misleadingly passed check-after-launch).
   Trial fix: local `marketing.refresh-views` rule wrapping the builtin
   with `needed() == True`, so apply re-reads post-write state; sync stays
   idempotent. This looks like an Otto builtins/runner behaviour worth its
   own card; DT-6 works around it consumer-side only.
3. **`views-after-launch` requires the record completions, not `activate`.**
   The specimen's `requires = ["activate"]` fails on a clean retry because
   the runner does not count a skipped no-result `set-field` (campaign
   already active) as completed (`declarations.py`: "Producer
   skipped-without-confirmation cannot satisfy requires"). Trial fix:
   `requires = ["send-discord.record", "send-x.record"]`; declared order
   still applies activation before the final refresh. Recorded as a
   comment in the TOML.
4. **Pending-row test in trial code.** An early harness run showed the
   not-Friday case reaching send-time authorization instead of a preflight
   Gate, because a `Link` cell of `—` is truthy. Fixed by treating `—`/
   empty as no link (`_empty`); the preflight `launch-window` Gate then
   refuses with zero sends as specified.
5. Harness-only incident, no product effect: the first pristine snapshot
   tar (macOS `tar`) carried `._*` AppleDouble files that broke
   `markdown-links` decoding, and a re-snapshot briefly captured a mutated
   fixture row. Both were corrected (clean tar, fixture row restored,
   views regenerated, `otto check` exit 0) before the passing run.

## Proof (disposable records, fake transports, injected clock)

Harness `/tmp/dt6-proof.py` (scratch, not committed) resets the fixture
from a pristine snapshot per scenario, deletes the send store and fake
provider state, sets `DT6_TRANSPORT=fake` and the clock file, runs the
real `otto` CLI in subprocesses, and asserts exit codes, receipt codes,
fake send/call/lookup counts, and record contents: 54 assertions.

| Scenario | Exit | Zero sends / outcome |
| --- | --- | --- |
| `otto check` on fixture (before launch) | 0 | green, including generated views |
| dry-run Friday | 0 | plans both records, zero sends, no writes |
| not Friday (Thu 2026-12-10, planned 2026-12-11) | 1 | `launch-window` Gates, zero sends |
| no approval (rows draft, `Approved by` —) | 1 | `approval-mismatch` Gates, zero sends |
| placeholder handle (`@scratch-discord-placeholder`) | 1 | `placeholder-handle` Gate, zero sends |
| changed copy (copy file edited after approval) | 1 | `copy-changed` Gate, zero sends |
| changed destination (approval destination ≠ row channel) | 1 | `destination-changed` Gate, zero sends |
| changed poster (`producer:alice-1` vs approved/permitted POM) | 1 | `poster-not-permitted` Gate, zero sends |
| withdrawn approval (direction block Status withdrawn) | 1 | `approval-withdrawn` Gate, zero sends |
| RS1.4 T1 `--timezone America/Los_Angeles` on Friday | 1 | `launch-timezone-mismatch` Gate, zero sends |
| RS1.5 Trace A equal channel arguments | 1 | `aliased-post-rows` (+ platform) Gates, zero sends, rows/campaign unchanged |
| RS1.5 Trace B swapped provider channels | 1 | `channel-platform-mismatch` Gates, zero sends |
| RS1.5 Trace C wrong platform, distinct rows (`scratch-x` as Discord, `scratch-x-alt` as X) | 1 | one `channel-platform-mismatch` Gate, zero sends |
| Both sends Friday (fake transports) | 0 | `applied`; both confirmed links recorded on their own Posts rows; views refreshed; campaign `Status: active` only after both records; exactly 1 send per provider |
| Retry of successful launch | 0 | no-op recovery by lookup, still exactly 1 send per provider (no double send) |
| `otto check` immediately after successful launch | 0 | green including generated views |
| Hand-edited invalid record (Posts Status `bogus`) then `otto check` | 1 | fails naming the edited row (plus stale generated views for that source) |
| Clock crosses Europe/Berlin midnight between sends (Fri 23:40 → Sat 00:10 injected by the fake Discord send) | 1 | Discord confirmed and its row posted stands; X send refused at send-time recheck, X row still `approved`, campaign still `proposed`, X sends 0 |
| RS1.4 T2 retry Sat 00:10 Berlin with `--timezone America/Los_Angeles` (still Friday there) | 1 | `launch-timezone-mismatch` (and governing-zone Saturday), zero new sends |
| Partial failure Friday: X fake loses acknowledgement after recording provider-side | 1 | Discord posted; X row unrecorded, campaign inactive; X provider sends = 1 |
| Saturday `--mode reconcile` of that state (RS1.4 T3) | 0 | zero new sends (X lookups ≥ 1); X confirmed link recorded from lookup, campaign activated; `otto check` after: 0 |
| Partial failure Friday: X fake definitively not-sent | 1 | Discord posted, X zero posts, campaign inactive |
| Saturday reconcile of not-sent X | 1 | truthful `pending` failure; zero new sends; X row untouched, campaign still `proposed` |

Successful-launch receipt (final harness run): `applied`, changed both
Posts rows and the campaign plus two `refreshed views`, posted both
`https://example.invalid/...` fake URLs. Reconcile receipt: `applied`,
posted none, both send effects skipped as recovered confirmations.

## Commands run

Setup (Otto checkout unless stated):

| Command | Exit |
| --- | --- |
| `git ls-remote https://github.com/banodoco/astrid-marketing.git HEAD refs/heads/main` | 0 (both = `ff9a8107951c5619404c9fd6dac80c02191f2b08`) |
| `git clone https://github.com/banodoco/astrid-marketing.git /tmp/dt6-marketing` | 0 |
| `git -C /tmp/dt6-marketing checkout --detach ff9a8107951c5619404c9fd6dac80c02191f2b08` | 0 |
| `python3 -m venv /tmp/dt6-venv && /tmp/dt6-venv/bin/pip install -q -e . && /tmp/dt6-venv/bin/otto --version` | 0 (`otto 0.4.0`) |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing skills build` | 0 |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing check` (untouched Marketing main) | 0 |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing views generate` (after fixture) | 0 |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing check` (fixture, before harness) | 1 (`declared-transitions: effect 'send-discord' declares no result field 'url'` — deviation 1) |
| same check after declaring `result_fields` | 0 |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing transitions list` | 0 |
| `/tmp/dt6-venv/bin/otto --root /tmp/dt6-marketing transitions show campaign-launch` | 0 |

Harness iterations (each run executes the scenario table above through
the real CLI; full output of the passing run kept at
`/tmp/dt6-proof-output.txt`):

| Command | Exit |
| --- | --- |
| `python3 /tmp/dt6-proof.py` (run 1) | 1 (findings 2–4 plus AppleDouble snapshot files) |
| manual single successful launch with builtin refresh-views, then `otto check` | launch 0, check 1 (`generated-views` stale — deviation 2) |
| `python3 /tmp/dt6-proof.py` (run 2) | 1 (traceback: re-snapshot had captured a mutated fixture row; not-Friday Gate fix verified passing before the traceback) |
| fixture restore + `otto views generate` + `otto check` + clean re-snapshot | 0, 0, 0 |
| `python3 /tmp/dt6-proof.py` (run 3, local refresh wrapper in place) | 0 (54 assertions, `FAILURES: none`) |
| `/tmp/dt6-venv/bin/python -m unittest tests.test_send tests.test_declarations tests.test_builtins` (Otto checkout) | 0 (53 tests, OK) |
| `/tmp/dt6-venv/bin/otto --root dev check` (Otto checkout, after writing this evidence) | 1 (`skill-packages-current: generated skill packages are missing` — pre-existing in this fresh worktree, unrelated to this file; not chased, per the pinned-check note above) |

Per-scenario `otto` exits are in the proof table above; every refusal
row also asserted the fake providers' send counts stayed at zero, and
the success/retry/reconcile rows asserted exact provider send counts.

## Limits and claims left

- **No live send was made.** All sends used fake transports
  (`DT6_TRANSPORT=fake`, `example.invalid` URLs). The card's final proof
  item — one live send to a scratch Discord destination with the owner's
  approval of that exact post — is excluded by dispatch (no such approval
  given) and remains the claim left. X stayed fake (D4: access unverified).
- The real Discord adapter is present but unexercised live; its lookup
  returns no confirmation, so a real lost-ack Discord send would stay
  unknown rather than resend (safe-send behaviour, by design).
- The fixture's approval-block format, session encoding, and allowed
  actors are disposable trial conventions, not a live Marketing migration.
  Live records still have placeholder handles and no Discord channel;
  normalising them is separate reviewed work.
- Deviations 1–3 are trial-side workarounds/registrations; deviation 2 in
  particular may belong to Otto's `refresh-views` builtin or runner
  preflight semantics and is recorded here for the owner rather than
  fixed from this card (Otto code was out of scope).
- The disposable Marketing copy, its fixture, store, fake-provider state,
  this harness, and `/tmp/dt6-venv` live outside the repository. Only
  this evidence file is committed on the Otto side. Marketing `main` was
  not touched and the scratch clone was not pushed from.

