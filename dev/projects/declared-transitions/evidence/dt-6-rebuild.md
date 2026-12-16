# DT-6 rebuild — the `campaign-launch` fixture rebuilt and re-proved on the shared 0.5.0 wheel

**Task:** DT-6, fixture rebuild. **Date:** 13 December 2026. This is a new proof,
recorded as such. It does not replace [the original DT-6 evidence](dt-6.md), which
was made on a source-built `otto 0.4.0` with a fixture that was never committed.

## What was rebuilt

The original trial's fixture existed only in a disposable copy of
`banodoco/astrid-marketing`. It was rebuilt here from three sources: the "What was
implemented" and "Deviations and findings" sections of the original evidence, the
`campaign-launch` specimen in [contract §8.4](../contract.md) (copied verbatim as
the starting point), and the registration manifest in contract §8.6.

**Wheel:** `banodoco_otto-0.5.0-py3-none-any.whl`, SHA-256
`f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d`, installed into a
fresh virtual environment. `otto --version` printed `otto 0.5.0`.

**Marketing source:** `banodoco/astrid-marketing` at
`ff9a8107951c5619404c9fd6dac80c02191f2b08`, checked out detached in a disposable
clone. Nothing was pushed to Marketing and no Marketing `main` file was edited.

| File in the disposable copy | Change | In [dt-6-fixture/](dt-6-fixture/) |
| --- | --- | --- |
| `transitions/campaign-launch.toml` | New. Contract §8.4 specimen with the trial fix 3 deviation below. | Yes, verbatim |
| `scripts/workspace.py` | Launch section appended. Existing readers, checks and views untouched (zero lines of Marketing `main` changed). | Yes, the whole file |
| `otto.toml` | Added `[transitions]` with `directory = "transitions"` and `rules = "register_transition_rules"`. The `[otto]` pin, checks and views are unchanged. | Yes |
| `campaigns/dt6-launch-campaign.md` | Disposable campaign, `Status: proposed`. | Yes |
| `channels/scratch-discord.md`, `channels/scratch-x.md`, `channels/scratch-x-alt.md` | Disposable channel records: `Platform` `Discord`, `X`, `X`. | Yes |
| `projects/dt6-piece/README.md` | Made with Astrid package shape, with three approved Posts rows. | Yes |
| `projects/dt6-piece/direction.md` | One approval block per Posts row: deliverable, planned date, status, approved by, version, destination, poster, copy path and copy SHA-256. | Yes |
| `projects/dt6-piece/posts/scratch-{discord,x,x-alt}.txt`, `script.md` | Copy files, and a stub script so the README's link resolves. | Yes |
| `dt6-proof.py` | The proof harness used below. | Yes |

Generated views are not kept in the fixture directory. They are rebuilt with
`otto views generate`.

The launch section registers four named rules:

- `marketing.launch-state` (reader): the actor from `--session` (`role:session`; the
  fixture convention is `producer:pom-1`), the allowed actors, and one typed
  `SendSpec` per channel argument carrying provider, channel platform and handle,
  row identity, copy digest, approval identity and the governing timezone.
- `marketing.launch-prerequisites` (guard): caller-timezone equality (RS1.4),
  distinct rows and provider-compatible channels (RS1.5), the Friday window in the
  governing timezone, and exact-item consent for each row not yet posted.
- `marketing.send-discord` and `marketing.send-x`: effect factories on
  `otto.send.safe_send` with a SQLite store. Each re-reads exact-item consent and
  the governing-zone weekday immediately before a new send, and never sends in
  reconcile mode.
- `marketing.refresh-views`: the builtin wrapped with `needed() == True`.

Fake transports only: `DT6_TRANSPORT=fake` is required, and the fixture refuses
without it. No credential is read. The clock is `DT6_CLOCK` or `DT6_CLOCK_FILE`.

## The five recorded trial fixes

| Fix | Status in the rebuild |
| --- | --- |
| 1. `result_fields` on the send registry entries | Applied. The six `SendEffect` result fields are declared on both send entries. |
| 2. Local `marketing.refresh-views` with `needed() == True` | Applied, and reproduced: see the control run below. |
| 3. `views-after-launch` requires the two record completions, not `activate` | Applied, with the reason recorded as a comment in the TOML. |
| 4. A `—` Link cell counts as no link | Applied. The not-Friday case refuses at the preflight `launch-window` Gate with zero sends. |
| 5. Harness-only snapshot incident | Not applicable. The rebuilt harness restores records by file copy, with no tar archive. |

## Commands and exit codes

Every command ran with `--root` pointing at the disposable Marketing copy, except
the setup commands. `<wheel>` is the wheel path above.

**Precondition.** The copy must have had `otto --root <copy> skills build` run on it
before the launch scenarios. Without it `otto check` fails before any launch with
`skill-packages-current: generated skill packages are missing`, and the harness
reports `check after launch` as its one failing assertion. The harness runs the build
itself after its first restore. On an unbuilt copy, 15 of its 16 assertions passed and
that one failed. On a built copy, all 16 passed.
the setup commands. `<wheel>` is the wheel path above.

| Command | Exit |
| --- | --- |
| `git clone https://github.com/banodoco/astrid-marketing.git <copy>` then `git checkout --detach ff9a810…` | 0 |
| `python3 -m venv <venv>` and `pip install <wheel>` | 0 |
| `<venv>/bin/otto --version` | 0 (`otto 0.5.0`) |
| `shasum -a 256 <wheel>` | 0 (digest as recorded above) |
| `otto --root <copy> skills build`, untouched Marketing `main` | 0 |
| `otto --root <copy> check`, untouched Marketing `main` | 0 |
| `otto --root <copy> views generate`, after the fixture was written | 0 |
| `otto --root <copy> check`, fixture before launch | 0 |
| `otto --root <copy> transitions list` | 0 |
| `otto --root <copy> transitions show campaign-launch` | 0 |
| `python dt6-proof.py <copy>`, the final run | 0 (16 assertions, `FAILURES: none`) |

## Scenarios

The harness restores the fixture before each scenario and runs the real `otto`
CLI in a subprocess. Each refusal row was checked for zero fake sends and an
unchanged campaign. The rows marked "by hand" were run as single commands with the
same clock and transport settings.

| Scenario | Exit | Outcome |
| --- | --- | --- |
| `otto check` before launch | 0 | Green, including generated views |
| Dry-run, Friday 2026-12-11 10:00 `Europe/Berlin` | 0 | Both records and both sends planned; no writes; no store created |
| Not Friday (Thu 2026-12-10) | 1 | `launch-window` Gate at preflight; zero sends |
| No approval (rows draft) | 1 | `approval-missing`; zero sends |
| Placeholder handle | 1 | `placeholder-handle`; zero sends |
| Changed copy | 1 | `copy-changed`; zero sends |
| Changed destination | 1 | `destination-changed`; zero sends |
| Changed poster (`producer:alice-1`) | 1 | `poster-not-permitted`; zero sends |
| Withdrawn approval | 1 | `approval-withdrawn`; zero sends |
| RS1.4 T1: `--timezone America/Los_Angeles` on Friday | 1 | `launch-timezone-mismatch`; zero sends |
| RS1.5 Trace A: equal channel arguments | 1 | `aliased-post-rows`; zero sends |
| RS1.5 Trace B: swapped provider channels | 1 | `channel-platform-mismatch`; zero sends |
| RS1.5 Trace C: wrong platform, distinct rows | 1 | `channel-platform-mismatch`; zero sends |
| Both sends on Friday | **0** | `applied`; one send per provider; each confirmed link on its own row; views refreshed; campaign `active` |
| Retry of the successful launch | 0 | `no-op`; one lookup per provider; still one send per provider |
| `otto check` immediately after the launch | 0 | Green, including generated views |
| Hand-edited invalid record (Posts Status `bogus`), then `otto check` | 1 | Fails naming the edited row |
| Midnight crossing, by hand (Fri 23:40, advanced to Sat 00:10 by the Discord send) | 1 | Discord posted and its row stands; X send refused at send-time recheck; X row `approved`; campaign `proposed` |
| RS1.4 T2, by hand: Saturday retry with `--timezone America/Los_Angeles` after a lost X acknowledgement | 1 | `launch-timezone-mismatch` and the governing-zone Saturday Gate; zero new sends |
| RS1.4 T3, by hand: Saturday `--mode reconcile` of that state | 0 | Zero new sends; both links recorded by lookup; campaign activated; `otto check` after: 0 |
| X definitively not sent, by hand | 1 | Discord posted; X zero posts; campaign `proposed` |
| Saturday reconcile of the not-sent X, by hand | 1 | `pending`; zero new sends; X row untouched; campaign `proposed` |

**Control for trial fix 2.** With both refresh effects pointing at the builtin
`refresh-views` instead of the wrapper, the same Friday launch ended `applied` but
left `views/calendar.md` and both scratch channel pages stale, and the following
`otto check` exited 1 with `generated-views` errors. With the wrapper in place the
same check exits 0. So the behaviour the original evidence recorded is still
present in the 0.5.0 wheel.

## Deviations from the original evidence

- **A different Otto build.** The original ran on a source-built `otto 0.4.0`; this
  proof ran on the shared 0.5.0 wheel.
- **Fewer harness assertions.** The original harness made 54; the rebuilt harness
  makes 16, and six further scenarios were run by hand. The original harness was
  never committed, so its exact assertions could not be recovered.
- **`approval-mismatch` not produced as a standalone Gate.** In the original table
  it is the code for the "no approval" row. The rebuilt fixture reports
  `approval-missing` for that row, and `approval-mismatch` when a row's
  `Approved by` differs from its approval block.
- **The "changed destination" case also raises `operation-unresolved`.** With the
  approval block's destination edited, the reader can no longer build that
  operation, so both Gates appear.
- **A Saturday retry of a fully completed launch is refused.** The rebuilt
  predicate applies the Friday window whenever `--mode` is `send`, even when both
  sends are already confirmed, so a retry after `Europe/Berlin` midnight exits 1
  with `launch-window`. The idempotent retry was proved on Friday instead. Reconcile
  mode on Saturday accepts the same state. The original evidence does not say
  which behaviour its predicate had.
- **Fixture details the evidence does not determine.** These are choices: the
  handle values on the scratch channels; the text of the copy files and their
  digests; the field names of the approval block; the actor convention
  (`owner:pom-1` and `producer:pom-1` are the two allowed actors); the operation id
  (a hash of the workspace name, piece path and row key); the store location
  (`.dt6/sends.sqlite` inside the disposable copy); and the fake provider's state
  file (`.dt6/fake-provider.json`).
- **No real Discord adapter.** The original listed a real Discord webhook adapter,
  present but never exercised live. It is not rebuilt, because this proof is
  fake-transport only and no live adapter is needed offline.

## What remains unverified

- **No live send of any kind.** No live account, real credential or external
  destination was used. The card's one owner-approved live scratch Discord send is
  still the claim left, and no such approval was given.
- **The real Discord adapter** is absent from this fixture, so its behaviour is
  unproved here as it was unexercised in the original.
- **Not re-run from the original table:** two independent callers racing one
  operation; a restart between the provider call and the store write; and the
  midnight-crossing retry path run inside the harness rather than by hand. The
  safe-send helper's own tests cover the first two, but this proof did not.
- **The fixture is not a Marketing migration.** Its approval-block format, session
  encoding and allowed actors are trial conventions. Live Marketing records still
  have placeholder handles and no Discord channel.
- **Trial fix 2 is worked around, not fixed.** The stale-refresh behaviour belongs
  to the `refresh-views` builtin or the runner's preflight, and is recorded here
  for its owner. No Otto code was changed.
