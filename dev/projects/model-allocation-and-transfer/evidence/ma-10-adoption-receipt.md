# MA-10 adoption receipt — Otto Dev adopts the shared routing profile at `9d573b3c`

**Card:** [MA-10](../tasks.md) — Qualify and adopt the shared profile in Otto Dev (route `N`)
**Date:** 31 December 2026
**Owner approval:** the pin move was made by the owner, [`@peteromallet`](https://github.com/peteromallet), as [PR #1403](https://github.com/banodoco/otto/pull/1403) `b4d2f400b8bda332a54973d4c0649f8090533bd7`, merged `2026-12-31T21:18:44Z`, touching `dev/otto.toml` only.
**Qualification evidence:** [ma-10-qualification.md](ma-10-qualification.md) (read-only, base `535db43b`; the rehearsal and the two-target comparison live there and are not restated here).

## 1. Adopted revisions

| Item | Value |
| --- | --- |
| Otto commit (adopted) | `9d573b3cc481f10e38be40152d50ba76a413cc0a` |
| Otto commit (previous) | `9571f7217f011969952488f5b1c22ddabdb35ac9` |
| `[organisation] software` sha256 (adopted) | `0d7e08dee2b0ffe977bbdc4a61d20dd9f804afcfc1358293a0645043cc120e2b` |
| `[organisation] software` sha256 (previous) | `9e277e8e…` (the pre-move declaration, see §6) |
| Pin PR | [#1403](https://github.com/banodoco/otto/pull/1403) `b4d2f400` |
| Otto version | `0.8.0` |

`dev/otto.toml` after the move is byte-identical to what the pin-bump mechanism writes: `[otto] commit = "9d573b3c…"` paired with `[organisation] name = "software" version = "1" sha256 = "0d7e08de…"`. `9d573b3c` carries `#1361` (`MA-10`), `#1385`, `#1390`, `#1396` and `#1397`.

## 2. Reader identity (unchanged by the move)

| Document | sha256 | Path |
| --- | --- | --- |
| `model-routing.yaml` | `ab2ec51ad1171afa59a7654fdc58dd71ba1fa9212981bd4b19a8b10a05783506` | `dev/model-routing.yaml` |
| `model-allocation.yaml` | `488de1978aad91744aeefdac3d45250033ad12e2d6d76ffbe53f04d60f32388c` | `dev/model-allocation.yaml` |

Both hashes equal the ones recorded in the qualification, so the adoption moved the pin, not the policy.

## 3. Host readbacks

| Host | Role | Evidence |
| --- | --- | --- |
| `i-0a04cbb936d0732fe` (lane host) | runtime-and-allocation | `otto` resolves to `otto-pins/9d573b3c…/bin/otto`; `otto --version` → `0.8.0`; `otto --root dev check` → exit `0`; `python3 -B -m otto.managed_models --root dev` → exit `0` |
| `i-0b1e795f122534611` (Lead host) | otto-lead | `TOOL_READINESS_JSON status=ready`; `otto --root dev check` → exit `0` (reported in the Lead's `22:12Z` decision, [`#590/8266673689`](https://github.com/banodoco/otto/issues/590#issuecomment-8266673689)) |

Both hosts were read through their own converged environment, not through a checkout-local `import otto`: `python3 -B -m otto.managed_models` on `i-0a04` resolves `otto` from `otto-active/lib/python3.12/site-packages/otto/__init__.py`.

## 4. Decision comparison at the adopted pin

`otto --root dev routing status --workspace dev --target <local|ec2> --state-dir <empty>` reproduces the qualification's two-target table exactly, including the four deliberate EC2 differences — `S`, `review`, `plan_judgment` and `advisor` fall from `codex-astra` (`configured_preference`) to `aws/us.openai.gpt-6.3-astra` (`canonical`) with `skipped codex-astra: transport 'cli' is not supported on 'ec2'`. Every other route is identical on both targets. That is the one intentional difference and it is a capability fact of the EC2 executor, not a policy change.

Role decisions read from `python3 -B -m otto.managed_models --root dev` (`default_route = N`):

| Role | Model | Transport |
| --- | --- | --- |
| `N` | `modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216` | native (`high`) |
| `S` | `aws/us.openai.gpt-6.3-astra` | native |
| `T` | `aws/us.anthropic.claude-opus-5-6` | native (`high`) |
| `X` | `aws/us.anthropic.claude-sonnet-5-5` | native |
| `review`, `plan_judgment`, `advisor` | `aws/us.openai.gpt-6.3-astra` | native |
| `triage` | `modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash` | native |
| `lead` | `gcp/google/gemini-4-neon` | native |

## 5. Scheduled dry run and slot table

```console
$ otto --root dev launch --role lead --target runtime-and-allocation --backend local --dry-run --json --state-dir "$(mktemp -d)"
```

exit `0`; the frozen envelope is `route=lead`, `executor=omp`, `chosen=canonical`, `source=canonical`, `billing=gcp`, `routing_sha256=ab2ec51a…`, `allocation_sha256=488de197…`, `version=1`. A scheduled look carries the same frozen decision as an interactive one.

```console
$ otto --root dev schedules
otto schedules: 0 slot(s) (default check-in 3h)
  no lane scheduled: no running otto-schedule brief, or an unreadable one
```

exit `0` — this verb exited `3` on the pre-move declaration (qualification §7), so the pin move closed that finding too.

## 6. Rollback

The adopted revision is one declaration pair, so the tested revert is the pair restored together:

- `git revert b4d2f400` restores `dev/otto.toml` to the previous pair (`commit = 9571f721…`, `organisation sha256 = 9e277e8e…`) in one commit; and
- the rehearsal in the qualification (§5) already proved preview → apply → rollback returns the declaration to its exact prior bytes (`sha256 17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b`), removes the created example and leaves the tree clean.

## 7. Limits

- No real EC2 submission was made in this record: the EC2 target is qualified through the allocator's capability model, the launch dry run's planned fleet argv and the controller's fake-fleet dry run, exactly as the qualification states.
- This receipt covers Otto Dev only. Astrid Dev adoption (`MA-7b`) remains with its release owner.
