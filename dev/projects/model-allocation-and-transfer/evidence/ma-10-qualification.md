# MA-10 qualification — Otto Dev routing, the scheduled dry run and the paired pin move

**Card:** [MA-10](../tasks.md) — Qualify and adopt the shared profile in Otto Dev (route `N`)
**Date:** 31 December 2026
**Base:** `banodoco/otto` `535db43b251193147761d8377f376da4a8bb864b`, branch `runtime-and-allocation/ma-10`
**Environment:** `python3` 3.12.3, source checkout (`import otto` resolves to the worktree; no `banodoco-otto` distribution is installed), so `installed_vcs_commit` is `null` here.
**Scope of this record:** read-only qualification evidence for the first bounded slice. **No pin was moved, nothing was published, no production routing was edited.** `dev/otto.toml` in this branch is byte-identical to the base commit (`sha256 17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b`), and the pin-move rehearsal ran only inside a throw-away clone under `/tmp`.

Routing-document identity for every comparison below, as reported by the readers:

| Document | sha256 |
| --- | --- |
| `dev/model-routing.yaml` | `ab2ec51ad1171afa59a7654fdc58dd71ba1fa9212981bd4b19a8b10a05783506` |
| `dev/model-allocation.yaml` | `488de1978aad91744aeefdac3d45250033ad12e2d6d76ffbe53f04d60f32388c` |

## 1. The readers used (exact verbs)

| Decision | Command |
| --- | --- |
| Role → route → binding | `python3 -B -m otto.managed_models --root dev --role <worker\|orchestrator\|reviewer\|lead\|qualifier>` |
| Canonical binding of every route | `python3 -B -m otto.runtime.routing --file dev/model-routing.yaml` |
| Frozen per-target selection | `python3 -B -m otto.cli --root dev routing status --workspace dev --target <local\|ec2> --state-dir <empty dir>` |
| Scheduled role decision (dry run) | `python3 -B -m otto.cli --root dev launch --role lead --target runtime-and-allocation --backend <local\|aws-ec2> --dry-run --json --state-dir <scratch>` |
| Controller (scheduled tick) decision | `tests/controller/test_aws_tick.py::SharedAllocatorTests` — `tick.main([... --dry-run], fleet=<fake>, now=<injected>)`, which reads the real `dev/model-routing.yaml` + `dev/model-allocation.yaml` |

`--root dev` alone does not locate the routing file; the workspace flag (`--workspace dev`) or explicit `--routing`/`--allocation` paths do. Every run used a fresh empty `--state-dir` and `OTTO_ROUTING_STATE`, so no owner override, credit window or cooldown from this machine affected a comparison.

## 2. Two-target comparison (local vs EC2)

```console
$ S=$(mktemp -d)
$ for t in local ec2; do python3 -B -m otto.cli --root dev routing status --workspace dev --target $t --state-dir "$S"; done
```

```text
Route         | Selected                                         | Source                | Executor | Reason
--------------+--------------------------------------------------+-----------------------+----------+-------
N             | modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216 | canonical             | omp      |
X             | aws/us.anthropic.claude-sonnet-5-5               | canonical             | omp      |
S             | codex-astra (gpt-6.3-astra)                      | configured_preference | codex    |
T             | aws/us.anthropic.claude-opus-5-6                 | canonical             | omp      |
review        | codex-astra (gpt-6.3-astra)                      | configured_preference | codex    |
plan_judgment | codex-astra (gpt-6.3-astra)                      | configured_preference | codex    |
advisor       | codex-astra (gpt-6.3-astra)                      | configured_preference | codex    |
triage        | modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash   | canonical             | omp      |
lead          | gcp/google/gemini-4-neon                         | canonical             | omp      |

Route         | Selected                                         | Source    | Executor | Reason
--------------+--------------------------------------------------+-----------+----------+---------------------------------------------------------------
N             | modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216 | canonical | omp      |
X             | aws/us.anthropic.claude-sonnet-5-5               | canonical | omp      |
S             | aws/us.openai.gpt-6.3-astra                      | canonical | omp      | skipped codex-astra: transport 'cli' is not supported on 'ec2'
T             | aws/us.anthropic.claude-opus-5-6                 | canonical | omp      |
review        | aws/us.openai.gpt-6.3-astra                      | canonical | omp      | skipped codex-astra: transport 'cli' is not supported on 'ec2'
plan_judgment | aws/us.openai.gpt-6.3-astra                      | canonical | omp      | skipped codex-astra: transport 'cli' is not supported on 'ec2'
advisor       | aws/us.openai.gpt-6.3-astra                      | canonical | omp      | skipped codex-astra: transport 'cli' is not supported on 'ec2'
triage        | modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash   | canonical | omp      |
lead          | gcp/google/gemini-4-neon                         | canonical | omp      |
```

### Role decisions

```console
$ for r in worker orchestrator reviewer lead qualifier; do python3 -B -m otto.managed_models --root dev --role $r; done
```

| Role | Route | Model | Effort | Transport | Flags |
| --- | --- | --- | --- | --- | --- |
| `worker` | `N` | `modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216` | high | native | — |
| `orchestrator` | `N` | `modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216` | high | native | — |
| `reviewer` | `review` | `aws/us.openai.gpt-6.3-astra` | default | native | read-only, independent |
| `lead` | `lead` | `gcp/google/gemini-4-neon` | default | native | delegates to `N` |
| `qualifier` | `lead` | `gcp/google/gemini-4-neon` | default | native | delegates to `N` |

A role decision is its route's decision: `worker`/`orchestrator` resolve to `N` and `lead`/`qualifier` to `lead` (identical on both targets), while `reviewer` resolves to `review` and therefore inherits the one difference in §3.

### Custom task-type route (`video_qa`)

`dev/model-routing.yaml` declares no route beyond the four required bands plus its own judgment routes, so the custom-route comparison uses the shipped portable conformance fixture (`tests/fixtures/model_allocation/conformance/`, the MA-3 artifact):

```console
$ F=tests/fixtures/model_allocation/conformance; S=$(mktemp -d)
$ for t in local ec2; do python3 -B -m otto.cli --root . routing status \
      --routing $F/model-routing.yaml --allocation $F/model-allocation.yaml --target $t --state-dir "$S"; done
```

```text
Route    | Selected                    | Source    | Executor | Reason
---------+-----------------------------+-----------+----------+---------------------------------------------------------------------
N        | local/fast-model            | canonical | omp      |
X        | vendor-a/team.primary-model | canonical | omp      |
S        | vendor-a/team.primary-model | canonical | omp      |
T        | vendor-b/team.spare-model   | canonical | omp      |
review   | vendor-a/team.primary-model | canonical | omp      |
video_qa | vendor-a/team.primary-model | canonical | omp      | skipped video-cli: executor 'vendor-cli' is not available on 'local'
```

```text
Route    | Selected                    | Source    | Executor | Reason
---------+-----------------------------+-----------+----------+-------------------------------------------------------------
N        | local/fast-model            | canonical | omp      |
X        | vendor-a/team.primary-model | canonical | omp      |
S        | vendor-a/team.primary-model | canonical | omp      |
T        | vendor-b/team.spare-model   | canonical | omp      |
review   | vendor-a/team.primary-model | canonical | omp      |
video_qa | vendor-a/team.primary-model | canonical | omp      | skipped video-cli: transport 'cli' is not supported on 'ec2'
```

The custom route **resolves and falls back identically on both targets** (same model, same executor); only the skip reason for its CLI rail differs. Nothing in Python names `video_qa`.

## 3. Intentional differences, and the file that encodes each

| # | Decision | Local | EC2 | Encoded by |
| --- | --- | --- | --- | --- |
| D1 | `S`, `review`, `plan_judgment`, `advisor` | rail `codex-astra` (`gpt-6.3-astra`, executor `codex`, billing `codex-subscription`, source `configured_preference`) | canonical `aws/us.openai.gpt-6.3-astra` (executor `omp`, billing `aws`, source `canonical`) | `dev/model-allocation.yaml` — the `rails.codex-astra` entry (`transport: cli`, `executor: codex`, `billing: codex-subscription`) and the `preferences` map naming it for those four routes — plus `otto/runtime/allocation.py` (`detect_capabilities`: every non-local target is a managed worker, native transport only; `_unusable`: the literal reason string) |
| D2 | Custom `video_qa` rail `video-cli` | skipped: `executor 'vendor-cli' is not available on 'local'` | skipped: `transport 'cli' is not supported on 'ec2'` | `tests/fixtures/model_allocation/conformance/model-allocation.yaml` (`rails.video-cli`, `preferences.video_qa`) + the same `otto/runtime/allocation.py` capability rules |
| D3 | `N`, `X`, `T`, `triage`, `lead` | canonical, native, `omp` | identical | `dev/model-routing.yaml` (no alternative rail is declared or preferred for them) |
| D4 | Role → route mapping | identical on both targets | identical | `dev/model-routing.yaml` `defaults_by_role` — so a role carries only its route's difference (D1 reaches `reviewer`; `worker`, `orchestrator`, `lead` and `qualifier` are unaffected) |
| D5 | Frozen admission | `selection.target: "local"`, permit `decision_sha256 69d71482f4258346f5189e463c076e2e0b22f68b00fd90171c8953a1b480aa67` | `selection.target: "ec2"`, permit `decision_sha256 3dda73c5870eb5702e8f5ae8e1a4b53156acd0dd83163e154ce2152508e79cc5` | `otto/runtime/allocation.py` (`_envelope` freezes `target` into the selection) and `otto/managed_models.py` (`frozen_permit` binds it into the decision hash) |

There is no unrecorded difference: the four required bands and the workspace's judgment routes differ only where D1 says, and the difference is a *documented, capability-driven* spill from a subscription CLI rail to the canonical AWS binding of the same model — not a second decision table.

## 4. Scheduled dry run (no live wake)

### 4.1 Launch path — blocked before the pin move, green after it

In this worktree the launch path refuses, because the scheduling/premission read loads the workspace declaration strictly:

```console
$ python3 -B -m otto.cli --root dev launch --role lead --target runtime-and-allocation --backend local --dry-run --json --state-dir "$S/launch"
launch refused: standing-permission ledger: otto.toml:13: organisation 'software' sha256 does not match the installed catalogue
```

The same declaration also blocks the slot-table reader:

```console
$ python3 -B -m otto.cli --root dev schedules dev/releases/organisations/briefs/runtime-and-allocation.md
otto schedules: the workspace declaration is invalid: otto.toml:13: organisation 'software' sha256 does not match the installed catalogue
exit=3
```

Run against the disposable checkout **after** the rehearsed pin move (§5), both dry runs exit 0:

```console
$ OTTO_ROUTING_STATE=$S/routing.json python3 -B -m otto.cli --root $D/dev launch \
    --role lead --target runtime-and-allocation --backend local --dry-run --json --state-dir $S/launch
```

| Field | `--backend local` | `--backend aws-ec2` |
| --- | --- | --- |
| `ok` / `refused` | `true` / `false` | `true` / `false` |
| `route` / `model` | `lead` / `gcp/google/gemini-4-neon` | `lead` / `gcp/google/gemini-4-neon` |
| `allocation.target` / `chosen` / `executor` / `billing` | `local` / `canonical` / `omp` / `gcp` | `ec2` / `canonical` / `omp` / `gcp` |
| `allocation_permit.decision_sha256` | `69d71482f4258346f5189e463c076e2e0b22f68b00fd90171c8953a1b480aa67` | `3dda73c5870eb5702e8f5ae8e1a4b53156acd0dd83163e154ce2152508e79cc5` |
| `brief_sha256` | `a428c1bfcb6fc22aa96304e1b7eeefc89202e0e7841ed6f74329751bc297fbb3` | identical |
| `appointment_id` / `state` | `apt-d4cc35425389` / `pending` | `apt-e8a60cb6c053` / `pending` |
| `delivery.status` | `dry-run` | `dry-run` |
| `delivery.command` | `["omp", "--model", "gcp/google/gemini-4-neon"]` | `["/usr/bin/python3", "-m", "deploy.aws.driver.ec2_cli", "run", "--instance-id", "<instance-id>", "--prompt-file", "<brief>.md", "--model", "gcp/google/gemini-4-neon", "--minutes", "45", "--workspace", "home", "--tools", "on", "--job-id", "54dc805fe0f8347419a5f7a978fe9566", "--detach"]` |
| `delivery.detail` | `would pipe 9300 bytes of brief to omp --model gcp/google/gemini-4-neon` | `would submit 9300 bytes to the fleet (limit 3000); size small → t3.small` |
| `check_in` / `schedule_status` | `{"cadence": "3h", "role": "leader", "schedule_verified": false}` / `operator-managed` | identical |

No host was contacted: both runs report `credentials_found: 0`, the fleet command is printed as a plan and `delivery.status` is `dry-run`.

### 4.2 Controller (scheduled tick) dry run

The MA-6 regression harness drives the real scheduled wake offline — a stateful fake fleet, an injected clock, and the real `dev/model-routing.yaml` + `dev/model-allocation.yaml` copied into a throw-away directory with one isolated `OTTO_ROUTING_STATE`:

```console
$ python3 -B -m unittest tests.controller.test_aws_tick.SharedAllocatorTests \
    tests.controller.test_aws_tick.LifecycleTests.test_dry_run_makes_no_fleet_call_and_writes_nothing -v
test_a_workspace_override_steers_the_controller_and_expires_with_the_allocator ... ok
test_an_explicit_model_pin_still_beats_an_active_override ... ok
test_dry_run_makes_no_fleet_call_and_writes_nothing ... ok
Ran 3 tests in 0.640s

OK
```

The receipt itself, from `tick.main([... "--dry-run"], fleet=<fake>, now=<injected>)`:

```json
{ "dry_run": true, "launched": false, "ok": true, "outcome": "dry-run", "reason": "dry_run",
  "role": "lead", "route": "lead", "model": "gcp/google/gemini-4-neon",
  "routing_sha256": "ab2ec51ad1171afa59a7654fdc58dd71ba1fa9212981bd4b19a8b10a05783506",
  "host": "i-0123456789abcdef0", "job_id": "5a5c95ea615a61d5033187deaacbb875",
  "prompt_bytes": 1695, "prompt_sha256": "16deaf1e39a7a704390f164ec7532f2f0fd611316e608ea1289e18d2704f44bc",
  "tool_readiness": {"status": "unknown", "fault": "TOOL_READINESS_ABSENT"},
  "would_run": {"host": "i-0123456789abcdef0", "minutes": 10, "prelude_mode": "repo otto",
                "prompt_bytes": 1695, "stop_policy": "keep-warm", "tools": "on", "workspace": "home"} }
fleet calls: []
```

The controller and the allocator agree: the same dry run inside the regression resolves `lead` to Gemini 4 Neon (`gcp/google/gemini-4-neon`), a temporary 30-minute workspace override of `lead` moves **both** the allocator and the controller to `aws/us.anthropic.claude-opus-5-6` and back at expiry, an explicit `--model` pin still wins, and `fleet.calls == []` throughout. `tool_readiness` reports `unknown` (no readiness sender on this host) — observed, not a failure of the dry run.

## 5. Rollback rehearsal of the paired `dev/otto.toml` pins (disposable checkout)

The pair is `[otto] commit` (the fallback commit) and `[organisation] name/version/sha256` (the accepted catalogue selection); `.github/workflows/otto-pin-bump.yml` moves them together through `scripts/bump_workspace_pin.py`, which resolves the organisation digest **from the target installed Otto** and writes both keys in one patch. `dev/otto.toml` currently declares:

```toml
[otto]
commit = "fb38a210786d5c8293cb13bed00c1dfb4333950e"

[organisation]
name = "software"
version = "1"
sha256 = "9a3ef9ef69ff61194eccbbf429bf1bfdc0967df08bea791285601b7420851b8b"
```

whereas the catalogue installed in this checkout resolves `software@1` to `7f00c97020046ab3a60340cec372022a570fdff4297c24935be0b2c4bf38a92a` — the digest moved when MA-8 shipped the pack's routing default without moving this pin. The rehearsal therefore ran where MA-8's own CI runs it: a disposable clone, never `dev/`.

```console
$ W=/tmp/ma10-rehearsal; mkdir -p $W
# 1. the previous catalogue, read as data only
$ git clone --quiet --local --no-hardlinks /home/ec2-user/worktrees/otto-ma-10 $W/prev
$ git -C $W/prev checkout --quiet --detach fb38a210786d5c8293cb13bed00c1dfb4333950e
# 2. the disposable copy of HEAD
$ git clone --quiet --local --no-hardlinks /home/ec2-user/worktrees/otto-ma-10 $W/disposable
$ D=$W/disposable
```

**Before the move** — the same red as the worktree:

```console
$ python3 -B -m otto.cli --root $D/dev check
otto.toml:13: organisation 'software' sha256 does not match the installed catalogue
exit=1
$ sha256sum $D/dev/otto.toml
17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b  /tmp/ma10-rehearsal/disposable/dev/otto.toml
```

**Preview** (inert, exit 0, no refusals):

```console
$ UP="python3 -B -m otto.cli --root $D/dev upgrade --repo-root $D \
    --owner projects/software-development-template/plan.md \
    --intake projects/software-development-template/inputs.md \
    --authority MA-10-disposable-rehearsal --previous-package $W/prev/otto"
$ $UP > $W/preview.json; echo "exit=$?"            # exit=0
preview_id: 8afbced108acd8e4faea10fd93816cd81c85740ce7b5038239cfd52fd6e4c49f
changes:    organisation.sha256  9a3ef9ef…851b8b → 7f00c970…bf38a92a
            entry.routing        "" → routing/software-model-routing.yaml   (requires_resolution)
effects:    dev/otto.toml (update), dev/model-allocation.example.yaml (create, the inert example)
rollback:   "no automatic undo; inspect actual results, remove only reviewed unchanged creations or
             restore retained reviewed prior bytes only while the result still matches"
```

**Apply** the reviewed preview (`--apply 8afbced1…`, `status: "applied"`, `failed: []`, `uncertain: []`) writes exactly those two paths; the declaration diff is the one organisation line, and the `[otto] commit` pin is untouched. The commit-pin half of the pair is written by the same function the pin-bump tool uses:

```console
$ python3 -B -c "… import scripts/bump_workspace_pin as bwp; bwp.edit_declaration(text, \
    {('otto','commit'): '535db43b251193147761d8377f376da4a8bb864b'})"   # the patch otto-pin-bump.yml applies
```

```console
$ python3 -B -m otto.cli --root $D/dev check                        # exit=0
```

**Rollback** — restore the pair and delete the one created file:

```console
$ git -C $D checkout -- dev/otto.toml; echo "exit=$?"               # exit=0
$ rm -f $D/dev/model-allocation.example.yaml; echo "exit=$?"         # exit=0
$ sha256sum $D/dev/otto.toml
17fc8e531c5b060ea577231e89965d9a1e8ed3212e0cb40c617c5729c6076d4b  …/dev/otto.toml   # byte-identical to the base blob
$ git -C $D status --porcelain                                       # (empty — clean tree)
$ python3 -B -m otto.cli --root $D/dev check
otto.toml:13: organisation 'software' sha256 does not match the installed catalogue
exit=1
```

Observed result: preview → apply → rollback is complete and idempotent at the file level (the declaration returns to its exact prior bytes, the created example is removed, and the workspace is back to its pre-move, pre-adoption state). Nothing was committed or pushed from the disposable copy, and this branch's `dev/otto.toml` is unchanged.

**Two things the rehearsal could not do here, stated plainly.**

1. `--pin-commit` refuses in a source checkout, so the commit half of the pair cannot be moved by the CLI locally:
   `otto upgrade … --pin-commit 535db43b… → --pin-commit requires matching installed Otto VCS provenance` (exit 1). `.github/workflows/otto-pin-bump.yml` installs Otto at the target commit into its own venv first, which is what supplies that provenance.
2. `scripts/bump_workspace_pin.py prepare` (the GitHub-driven move: target selection, `checks`, `prove`, the PR) was **not** run: it needs the GitHub API, a `pip`-installable target commit and a `prove` command, and it is the mechanism that performs the live pin move — owner-gated by MA-10.

## 6. What remains owner-gated

- **The pin move itself.** `dev/otto.toml`'s pair (`[otto] commit` + `[organisation] sha256`) is not moved on this branch; MA-10 requires the owner's approval and a recorded adoption receipt before it is. The rehearsal above is the evidence that the move (a) makes the workspace valid and (b) is cleanly reversible.
- **Adoption receipt.** The actual `otto-organisations-2026-12` adoption of the moved pin (and the MA-9 routing preview/apply of the workspace-local effective table) is not recorded here.

## 7. Blocked here, with the reason

- `python3 -B -m otto.cli --root dev check` exits **1** at this base — `otto.toml:13: organisation 'software' sha256 does not match the installed catalogue`. This is **pre-existing on `main`** at `535db43b` (the same failure reproduces in a second, clean checkout of `main`), it is caused by MA-8 shipping the pack routing default, and the only fix is the owner-gated pin move (§5 proves it goes green in a disposable copy afterwards). No other `otto check` finding is hidden behind it: after the move, `otto check` exits 0 in the disposable copy.
- Astrid Dev (§MA-7b) is out of this record: no receiver, release or source pin is placed, so no Astrid target was compared.
- `otto schedules <lane brief>` (the slot-table projection) exits 3 with the same declaration error, so the HB-3 slot table could not be produced at this base; the scheduled *launch* dry runs in §4 stand in for it.
- The EC2 target was qualified through the allocator's capability model (`routing status --target ec2`), the launch dry run's planned fleet argv and the controller's fake-fleet dry run. **No real EC2 submission was made** (no credentials, no instance, no fleet call).

## 8. Limitations

- Both dry runs report the plan only; a passing dry run proves offline behaviour, not delivery. The EC2 detail line already reports `would submit 9300 bytes to the fleet (limit 3000)` for the lead brief at this base — worth confirming at the real submit boundary when the controller path is qualified (MA-6/#422), and not a claim made here.
- `otto upgrade --preview`'s `preview_id` binds the source tree state, not only the declaration: re-previewing after generated skill packages exist changes the id (`8afbced1…` → `3ea68bf5…`) with identical `changes`, `effects` and `source.index_sha256`. The id is a review token, not a declaration digest.
- The role table is read from `defaults_by_role`; no role on this workspace has a per-target difference of its own (§3 D4).
