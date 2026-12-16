# Astrid integration

Optional, self-contained install/doctor and launch entrypoint for the OMP issue extension on an
[Astrid](https://github.com/banodoco/astrid-dev) machine. It consumes the public `OMP_ISSUE_*` config contract
(see [`../../OMP-SPEC.md`](../../OMP-SPEC.md)) and nothing else: no framework, no service, no credential store.

| File | What |
|---|---|
| `config.mjs` | the `OMP_ISSUE_CONFIG` **v1** contract: parse a board ref, normalize/validate the config, read a plan-claim receipt |
| `launch.mjs` | the assignment launcher: board + name → private config → exec `omp -e <extension>` |
| `install.sh` | idempotent installer for the managed `omp-issue` launcher |
| `doctor.sh` | read-only preflight: OMP version/paths, extension, launcher, node |

```sh
node --test integrations/astrid/astrid.test.mjs
```

## Contract

`OMP_ISSUE_CONFIG` is an absolute path to a private JSON file (no secrets):

```json
{ "version": 1, "transport": "local", "issue": "owner/repo#42", "name": "manager", "mode": "off", "trusted": ["alice"] }
```

`transport` is `local` or `hub`; `mode` is `all|comments|label|off` (local) or `bot|updates|off` (hub); optional
`from`/`mentions` (comments), `by` (label), `pollSeconds` 1..86400. The launcher also sets `OMP_ISSUE_HOME`
(private per-session state) and, with `--ready`, `OMP_ISSUE_READY` (a readiness JSON path). `normalizeConfig`
rejects any secret-looking key, so a token can never be persisted by accident.

`transport` may also be `otto`: `--transport otto --mode board` binds the session to a real Astrid Dev board
(`--python`, `--otto-path`, `--workspace`, `--run`, `--session`). The assignment fields are **flat** in the
file, exactly as the extension (`adapters/omp/src/config.mjs`) and the otto transport
(`adapters/omp/otto#validateOtto`) read them — there is no nested `otto` object:

```json
{ "version": 1, "transport": "otto", "issue": "owner/repo#42", "name": "manager", "mode": "board",
  "trusted": ["alice"], "pollSeconds": 30, "python": "/abs/python", "ottoPath": "/abs/otto",
  "workspace": "/abs/ws", "run": "release-1-plan-1", "session": "manager-1" }
```

## Tests

```sh
node --test integrations/astrid/astrid.test.mjs   # config contract, launcher, installer/doctor
node --test integrations/otto/rules.test.mjs      # controller eligibility / single-writer
node --test tests/astrid-otto/otto.test.mjs        # real board through current Otto, real pin metadata
OMP_BIN=... tests/omp-e2e/run.sh otto              # the extension on a real OMP host (17.4.0 / 19.6.1)
```

The end-to-end suite feeds the extension exactly the config this launcher writes (never a hand-written test
config). It is gated on stable, env-overridable paths — `OTTO_TEST_ASTRID_DEV`,
`OTTO_TEST_OTTO_CURRENT`, `OTTO_TEST_PIN_PYTHON`, `OTTO_TEST_PYTHON` — and reports BLOCKED only when a real
external prerequisite is absent; a wrong pin fails loudly instead of skipping.

## Install (optional, idempotent, dry-run)

```sh
bash integrations/astrid/install.sh --dry-run          # print actions, write nothing
bash integrations/astrid/install.sh --profile codex    # then, for real
```

It writes two owned locations only — `~/.local/bin/omp-issue` (the launcher) and
`~/.local/share/astrid-omp-issue/extension` (the recorded extension path). It **never** edits OMP settings,
other users' extensions, or any profile; re-running is a no-op; it stores no credentials and starts no
subscription. A missing `node` or a missing extension entry is refused (exit 1); a missing `omp` is a warning.

This is a deliberately separate step from Astrid's `env/install.sh` (tools, skills, product, verification),
which is not modified. The `codex`/`claude` profiles install OMP 19.6.1 on clean Linux x86_64; `linux` installs
no OMP and an existing machine may run 17.4.0. Both 17.4.0 and 19.6.1 are supported.

## Doctor

```sh
bash integrations/astrid/doctor.sh --profile codex            # human PASS/FAIL, exit 1 on any failure
bash integrations/astrid/doctor.sh --profile codex --json     # + one machine-readable line
```

Read-only: no inference, no network, no workspace change. Checks that `omp` is on `PATH` and reports a
supported version, that `node` is 24+, that the extension entry exists, and that the managed launcher is
installed.

## Launch from a plan claim

Astrid's `plan claim` (alias `manager launch`) finds or creates the plan board and names the accountable
manager; its receipt carries the canonical board URL and the role/session name. Launch from it:

```sh
# dry-run first: prints the resolved config and command, writes nothing
omp-issue --claim receipt.json --dry-run

# attach (default mode off — no automatic subscription), then enable a watch inside the session
omp-issue --claim receipt.json
```

`readClaim` accepts `board`/`board_url`/`url` and `name`/`session`/`role` aliases, for a normalized JSON receipt. Convert raw CLI output to this shape before use. Without a receipt, pass `--board owner/repo#42 --name manager`. The launcher writes the config with
mode `0600`, sets the `OMP_ISSUE_*` env, and execs `omp -e <absolute extension path>` — **no initial prompt by
default**, so a launch attaches and waits and spends no turn until a matched event wakes the session. Pass
`--prompt TEXT` to opt into an initial message. It does **not** subscribe: the default `off` mode attaches the
session to its board and spends no tokens until the session is told to watch.

## Limits and deployment

- The extension itself (`adapters/omp/index.ts`, owned separately) provides `/issue attach|watch|status|detach`.
  The launcher only prepares the private config and the session; it never watches on its own.
- Verified with a **fake `omp`** and disposable temp dirs (no real OMP, no live model, no network). A real
  session is exercised by the black-box suite, not here.
- Deployment: a **persistent Linux x86_64 workspace** (or a **replaceable AWS container**) requires persistent session state. To rehearse it,
  install once, then run `omp-issue --claim …` per session. Without `--home`/`--config-out` the launcher writes
  to a **per-launch unique** state dir, so two concurrent launches that share a role but differ in assignment
  cannot clobber one another's config before OMP reads it; pass `--home`/`--config-out` for a fixed, resumable
  location. Keep that on durable storage; nothing here writes secrets or bills beyond the session's own model
  turns.
- The launcher takes `--omp`, `--ext`, `--home`, `--config-out`, `--prompt` and `-- <args>` so a different
  checkout, profile or state directory can be used without editing it.
