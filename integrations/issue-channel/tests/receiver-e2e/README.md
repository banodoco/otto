# Receiver end-to-end proof (`tests/receiver-e2e/`)

Black-box proof of the **hosted (`hub`) receive path** described in
[`OMP-SPEC.md`](../../OMP-SPEC.md):

```
signed GitHub webhook  →  real upstream issue-channel local HTTP server
                       →  adapters/omp/hub (long-poll transport)
                       →  real OMP host with adapters/omp/index.ts loaded
                       →  one observed native model turn at the fake provider
```

Everything is asserted through public surfaces only — the real HTTP server
(GitHub webhook + operator API), OMP's JSONL RPC protocol, the readiness file,
the loopback provider's request counter, and the fake `gh` invocation log. No
test imports the extension's own modules. The only exception is `hub-close`'s
*unit contrast*, which drives `adapters/omp/hub/index.mjs` directly to separate
"hub is correct" from "the host wires it up correctly".

## Run it

```sh
# OMP 17.4.0 (PATH `omp`)
tests/receiver-e2e/run.sh

# OMP 19.6.1 (explicit binary, as in tests/omp-e2e/README.md)
OMP_BIN="/absolute/path/to/omp19" tests/receiver-e2e/run.sh

# single file
node --test tests/receiver-e2e/receiver-e2e.test.mjs
```

Node 24 required. The suite is gated: if `adapters/omp/index.ts` is absent or
the configured OMP binary is not runnable, every case reports **skipped /
BLOCKED** rather than passing vacuously.

## Real vs. simulated

| Piece | Real | Notes |
| --- | --- | --- |
| Signer / webhook | ✅ | HMAC-SHA256 `x-hub-signature-256`, real headers |
| Upstream server | ✅ | `server/server.mjs` child process, `node:sqlite`, loopback TCP |
| Hub transport | ✅ | dynamic-imported by the real extension inside OMP |
| OMP host | ✅ | `omp --mode rpc`, default 17.4.0, 19.6.1 via `OMP_BIN` |
| Model turn | ⚠️ simulated | loopback `openai-completions` provider; counts turns |
| GitHub reads | ⚠️ simulated | fake `gh` (read-only `gh api`); hub must not use it for the board |

No network beyond `127.0.0.1`, no real credentials, no `~/.omp` writes.

## Isolation (enforced by `tests/omp-e2e/lib/harness.mjs`)

Fresh `HOME`/`PI_CODING_AGENT_DIR` under a temp root, a per-test `models.yml`
pointing at the loopback provider, credential and `OMP_ISSUE_*`/`ISSUECHAN_*`
keys scrubbed from the child env, and a fake `gh` first on `PATH`. `lib/upstream.mjs`
adds a disposable temp DB per server. Everything is torn down in `t.after`.

Default discovery (`node --test` / `npm test`) can therefore never reach a real
API: the only outbound sockets any file opens are loopback.

## Cases (`receiver-e2e.test.mjs`)

| Case | Expectation |
| --- | --- |
| signed `/bot` for this session | exactly **one** turn; wake carries issue + comment link |
| untrusted author | **zero** turns |
| `/bot <other live session>` | **zero** turns; an untargeted `/bot` still wakes |
| replayed delivery id | server stores once (`duplicate:true`); **zero** extra turns |
| fresh restart | never replays history predating it; new events still wake |
| resume same session | catches up on missed events **without** replay |
| transport separation | hub never reads the board via `gh` (`repos/…`); never writes |

## Cases (`hub-close.test.mjs`)

| Case | Expectation |
| --- | --- |
| graceful shutdown (real server) | unregisters the session |
| shutdown with a delayed unregister | still unregisters |
| **unit:** `await hub.close()` (delayed server) | unregisters — the hub module is correct |
| rebind after shutdown | a new session re-registers and wakes |

## Regression checks

The shutdown tests caught a stranded subscription when the extension returned
before unregistering. They require both normal and delayed unregister to finish.
The resume test requires the subscription to be rebuilt using the persisted
binding and cursor. Run all eleven cases on each supported OMP version.
