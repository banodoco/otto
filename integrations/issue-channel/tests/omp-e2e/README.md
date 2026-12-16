# OMP issue-channel acceptance harness (`tests/omp-e2e/`)

Black-box acceptance suite for the OMP issue-channel extension described in
[`OMP-SPEC.md`](../../OMP-SPEC.md). It drives a **real** `omp` process and never
imports or inspects the extension's own modules — everything is asserted through
the extension's public surface (slash commands, `OMP_ISSUE_*` files, `gh` reads,
and native model turns).

## Run it

```sh
tests/omp-e2e/run.sh            # host smoke + acceptance (Node 24)
```

Target OMP 19.6.1 instead of the PATH `omp` (17.4.0):

```sh
OMP_BIN="/absolute/path/to/omp19" tests/omp-e2e/run.sh
```

Individual files: `node --test tests/omp-e2e/host-smoke.test.mjs`
(or `tests/omp-e2e/run.sh host-smoke`).

## What is real vs. simulated

| Piece | Real | Notes |
| --- | --- | --- |
| OMP host (`omp --mode rpc`) | ✅ real process | default 17.4.0; 19.6.1 via `OMP_BIN` |
| Extension loading (`-e …/index.ts`) | ✅ real loader | the extension under test, plus a test-only probe |
| Native model turn | ✅ real round trip | loopback `openai-completions` server, deterministic reply |
| GitHub reads | ⚠️ simulated | fake `gh` on PATH serving the read-only REST surface |
| Transport | local RPC over stdio | JSONL frames |

No network beyond `127.0.0.1`, no real credentials, no `~/.omp` writes.

## Isolation guarantees (enforced by `lib/harness.mjs`)

- fresh `HOME` and `PI_CODING_AGENT_DIR` under a temp root per test;
- a `models.yml` that points OMP at a per-test loopback provider;
- credential/OMP/Pi env keys scrubbed from the child environment;
- a fake `gh` first on `PATH`, state + invocation log in the temp root;
- every spawned process killed and the temp root removed in `t.after`.

## Layout

- `host-smoke.test.mjs` — proves the harness itself: isolated host, exactly one
  native turn per prompt (zero before), fake-`gh` shapes/pagination/auth-failure,
  extension-defined `gh` reads through OMP, and the driver primitives.
- `acceptance.test.mjs` — the OMP-SPEC.md cases (baseline, trusted positive,
  wrong author, self-exclusion, exact mention boundary, label actor, duplicates,
  detach, auth failure, restart/cursor, session isolation, pagination, busy,
  config validation, readiness shape).
- `otto.test.mjs` — the required Astrid Dev → Otto → OMP path: the production
  launcher (`integrations/astrid/launch.mjs`) writes the config from a real
  plan-claim board, the extension's `otto` transport imports the *current* Otto
  checkout, and one addressed board REQUEST wakes exactly one native turn.
- `lib/` — `harness.mjs`, `rpc.mjs`, `mock-provider.mjs`, `issue-driver.mjs`.
- `fixtures/gh` — fake GitHub CLI (read-only `gh api`).
- `fixtures/probe-extension.ts` — test-only probe extension (NOT the extension
  under test); proves the host loads `-e` extensions and dispatches commands.

## Status and gating

The acceptance cases are gated on `adapters/omp/index.ts` existing. When it is
absent they report as **skipped / BLOCKED** (reason in the test name) rather than
passing vacuously. `host-smoke.test.mjs` runs green regardless and is the proof
that the harness reaches an isolated host and provider.

Run the standalone cases and the six Otto cases on each version. The latter
need the Astrid checkout and its installed pin described in the [setup guide](../../README.md).
Treat any skipped case as missing evidence.

### Notes on command-mode behaviour (observed black-box)

- Commands take effect asynchronously; the command test gates each step on the
  extension's own `ctx.ui.notify` messages (`/issue trust` → `/issue attach` →
  `/issue watch`) instead of assuming the RPC response implies completion.
- Command mode has no config file, so it does not carry the `pollSeconds`/trust
  defaults that `OMP_ISSUE_CONFIG` supplies; most cases therefore use the config
  (automation) path, which is the spec's deterministic surface.

### Interpretation assumptions

- `trusted` is the delivery allowlist; `from`/`mentions`/`by` are additional AND
  filters; local and hub transports exclude the authenticated login. Otto uses the sending session so a shared account can address a different session.
- A "wake" is one native model turn; the loopback provider counts them, so a
  control case asserts exactly zero and a positive case exactly one.
