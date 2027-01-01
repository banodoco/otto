# MA-6 slice 1 — the Lead override on the scheduled controller (reproduction record)

**Card:** [MA-6](../tasks.md) — *Use the shared allocator for scheduled controller launches*
**Procedure reproduced:** [inputs.md → Controller amendment](../inputs.md#controller-amendment)
**Date:** 1 January 2027 · **Verdict: the recorded divergence does not reproduce on this base — it is already fixed.**

## 1. Base and fixture

| Item | Value |
| --- | --- |
| Repository / base commit | `banodoco/otto` `74b5bfd25749212340644a4e98fc3a9c225e2872` (`main`, 1 January 2027) |
| Worktree / branch | `/home/ec2-user/astrid/worktrees/otto-ma6-leadoverride` · `runtime-and-allocation/ma6-lead-override` |
| Controller under test | `deploy/aws/controller/tick.py` (`tick.main`, the scheduled wake) |
| Allocator under test | `otto/runtime/allocation.py:select_route` (`role="lead"`, `target="ec2"`) |
| `dev/model-routing.yaml` | sha256 `ab2ec51ad1171afa59a7654fdc58dd71ba1fa9212981bd4b19a8b10a05783506` |
| `dev/model-allocation.yaml` | sha256 `488de1978aad91744aeefdac3d45250033ad12e2d6d76ffbe53f04d60f32388c` |

Both documents are copied into a scratch directory and read from there, and both paths
are handed **one isolated `$OTTO_ROUTING_STATE`** (`/tmp/ma6-lead-override-repro/routing-state.json`),
so nothing reads the operator's own `~/.omp/agent` or `~/.local/state` files. Both paths
resolve the same state scope — the copy's own path — so a workspace override written for
that scope is visible to both:

```console
scope key:          /tmp/ma6-lead-override-repro/model-routing.yaml
```

The 30-minute override is exactly the one the amendment names
(`allocation.set_override("lead", "opus", duration=timedelta(minutes=30), now=SET_AT)`,
`SET_AT = 2026-12-30T17:14Z`):

```json
{"expires_at": "2026-12-30T17:44:00Z", "reason": "Lead override", "set_at": "2026-12-30T17:14:00Z", "source": "owner", "target": "opus"}
```

## 2. The amendment's comparison on this base (dry run) — both paths agree

Command: `python3 /tmp/ma6_lead_override_repro.py` (harness listed in §6; run from the
worktree root, offline, fake fleet, injected clock). Verbatim output, current base:

```console
base sha:           74b5bfd25749212340644a4e98fc3a9c225e2872
routing file:       /tmp/ma6-lead-override-repro/model-routing.yaml   (copy of dev/model-routing.yaml)
allocation sidecar: /tmp/ma6-lead-override-repro/model-allocation.yaml   (copy of dev/model-allocation.yaml)
state file:         /tmp/ma6-lead-override-repro/routing-state.json
scope key:          /tmp/ma6-lead-override-repro/model-routing.yaml

$ A) dry run, no override  (2026-12-30T17:13:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
controller run_tick('--dry-run') -> gcp/google/gemini-4-neon   [exit=0 outcome=dry-run]
controller fleet calls: []

$ allocation.set_override('lead', 'opus', duration=timedelta(minutes=30), now=SET_AT)
  -> {"expires_at": "2026-12-30T17:44:00Z", "reason": "Lead override", "set_at": "2026-12-30T17:14:00Z", "source": "owner", "target": "opus"}

$ B) dry run, inside the 30-minute workspace override  (2026-12-30T17:43:00+00:00)
allocator  select_route(role='lead', target='ec2') -> aws/us.anthropic.claude-opus-5-6   [owner_override]
controller run_tick('--dry-run') -> aws/us.anthropic.claude-opus-5-6   [exit=0 outcome=dry-run]
controller fleet calls: []

$ C) dry run, at expiry (SET_AT + 30 min)  (2026-12-30T17:44:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
controller run_tick('--dry-run') -> gcp/google/gemini-4-neon   [exit=0 outcome=dry-run]
controller fleet calls: []
```

* Before the override both paths name **Gemini 4 Neon**, exactly as the amendment recorded
  for its 30 December baseline.
* Inside the override both paths name **Opus 5.6** — this is where the amendment recorded
  the split (allocator Opus, controller Neon). **It does not split here.**
* At expiry both paths fall back to **Neon**.
* **Fleet-call count: 0** on every dry-run comparison (`controller fleet calls: []`); the
  dry run never submits.

## 3. The effective decision at the submit boundary (fake fleet)

The amendment's fourth step — the argv the fleet is actually handed — is reachable
without editing production code: `tick.main` takes `fleet=`, and the suite's stateful
`FakeFleet` is injected, with host status/readiness and a green poll script. Same
harness, `--dry-run` omitted. Verbatim output:

```console
$ D) submit boundary, no override  (2026-12-30T17:13:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
controller run_tick(<submit>) -> gcp/google/gemini-4-neon   [exit=0 outcome=green]
controller submitted:   ['gcp/google/gemini-4-neon']

$ E) submit boundary, inside the override  (2026-12-30T17:43:00+00:00)
allocator  select_route(role='lead', target='ec2') -> aws/us.anthropic.claude-opus-5-6   [owner_override]
controller run_tick(<submit>) -> aws/us.anthropic.claude-opus-5-6   [exit=0 outcome=green]
controller submitted:   ['aws/us.anthropic.claude-opus-5-6']
```

The submitted request carries the overridden model, and the receipt agrees
(`receipt["model"] = aws/us.anthropic.claude-opus-5-6`, `receipt["route"] = lead`,
`receipt["launched"] = true`). The fleet calls for a submit run are the expected
`['status', 'ready', 'submit', 'poll', 'messages', 'outputs']`.

Tracing the code, the reason the two paths cannot split is that the controller *is* the
allocator's caller — `deploy/aws/controller/tick.py:962-965`:

```python
binding = allocation_mod.select_route(
    q.route, role=q.role, model=q.model, routing=routing,
    routing_path=q.routing_file, workspace=q.workspace_root, env=q.env,
    target="ec2", now=self.started)["binding"]
```

`model = binding["model"]` (`tick.py:970`) is then the single source for the brief, the
intent record and `record["submit"]` (`tick.py:1081`), so the dry-run receipt and the
submitted argv are the same decision.

## 4. Where the divergence *was* — and why it is green here

The divergence is real; this base already carries its fix. `88c06b1c8` — *“Controller:
resolve scheduled launch models through the shared allocator”*, branch
`runtime-and-allocation/ma-6`, merged as [PR #1304](https://github.com/banodoco/otto/pull/1304)
(merge commit `84d6568648e798677326f9286ee62928d3151ea0`, `2026-12-31T00:39:31+01:00`) —
is an ancestor of this base (`git merge-base --is-ancestor 88c06b1c8 HEAD` → exit 0).

That commit replaced the static resolver in `_plan` with the shared allocator. The
pre-fix line is `deploy/aws/controller/tick.py:804-806` at `2ed1f201574b9e464d8a80a935bf498667e88748`
(`88c06b1c8^`):

```python
binding = routing_mod.resolve_route(
    q.route, role=q.role, model=q.model, routing=routing,
    path=q.routing_file, workspace=q.workspace_root)
```

`resolve_route` is the canonical-binding resolver; it never reads `$OTTO_ROUTING_STATE`,
so a scheduled wake could not see the override that decided an interactive launch.

**Pre-fix control.** The same harness run against that revision (tree extracted with
`git archive 88c06b1c8^ deploy | tar -x -C /tmp/ma6-before`; output verbatim):

```console
tick under test:    /tmp/ma6-before/deploy/aws/controller/tick.py   (deploy tree at 2ed1f201574b9e464d8a80a935bf498667e88748)
it imports the shared allocator: False
scope key:          /tmp/ma6-lead-override-prefix/model-routing.yaml

$ A) dry run, no override  (2026-12-30T17:13:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
pre-MA-6 run_tick('--dry-run') -> gcp/google/gemini-4-neon   [exit=0 outcome=dry-run]
pre-MA-6 fleet calls: []

$ allocation.set_override('lead', 'opus', duration=timedelta(minutes=30), now=SET_AT)
  -> {"expires_at": "2026-12-30T17:44:00Z", "reason": "Lead override", "set_at": "2026-12-30T17:14:00Z", "source": "owner", "target": "opus"}

$ B) dry run, inside the 30-minute workspace override  (2026-12-30T17:43:00+00:00)
allocator  select_route(role='lead', target='ec2') -> aws/us.anthropic.claude-opus-5-6   [owner_override]
pre-MA-6 run_tick('--dry-run') -> gcp/google/gemini-4-neon   [exit=0 outcome=dry-run]
pre-MA-6 fleet calls: []

$ C) dry run, at expiry (SET_AT + 30 min)  (2026-12-30T17:44:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
pre-MA-6 run_tick('--dry-run') -> gcp/google/gemini-4-neon   [exit=0 outcome=dry-run]
pre-MA-6 fleet calls: []

$ D) submit boundary, no override  (2026-12-30T17:13:00+00:00)
allocator  select_route(role='lead', target='ec2') -> gcp/google/gemini-4-neon   [canonical]
pre-MA-6 run_tick(<submit>) -> gcp/google/gemini-4-neon   [exit=0 outcome=green]
pre-MA-6 submitted:   ['gcp/google/gemini-4-neon']

$ E) submit boundary, inside the override  (2026-12-30T17:43:00+00:00)
allocator  select_route(role='lead', target='ec2') -> aws/us.anthropic.claude-opus-5-6   [owner_override]
pre-MA-6 run_tick(<submit>) -> gcp/google/gemini-4-neon   [exit=0 outcome=green]
pre-MA-6 submitted:   ['gcp/google/gemini-4-neon']
```

That is the amendment's observation reproduced exactly: allocator Opus 5.6, controller
Gemini 4 Neon — in the dry run *and* in the submitted argv — with no fleet call in the
dry-run comparison.

## 5. What still does not reach the controller: **project-scoped** overrides

The workspace-scope override is fixed. One narrower override path is not, and it is the
same failure mode: an override the allocator honours that a scheduled wake cannot see.

* Writer: `otto routing override … --project <slug>` — the subcommand is declared with
  `_routing_args(routing_override, project=True)` (`otto/bootstrap/command_tree.py:1062`,
  parser at `1053-1062`) and `otto/bootstrap/routing.py:88-90` passes
  `project=args.project` to `set_override`.
* Reader that honours it: the interactive launch — `otto/runtime/launch.py:2222-2226`
  calls `_allocation_decision(..., project=project, ...)`, and `select_route` then takes
  its `project_override` rung (`otto/runtime/allocation.py:1158-1172`).
* The scheduled controller passes **no** `project=` (`deploy/aws/controller/tick.py:962-965`)
  and has no project input at all, so `scopes[scope]["project_overrides"]`
  (`allocation.py:1160-1161`) is never consulted for a wake.

Observed on this base, same fixture, `INSIDE` = `2026-12-30T17:43Z`, one 30-minute
project pin for `lead` → `opus` under project `model-allocation-and-transfer`
(`python3 /tmp/ma6_project_probe.py`):

```console
moment: 2026-12-30T17:43:00+00:00
allocator select_route(..., project='model-allocation-and-transfer') -> ('aws/us.anthropic.claude-opus-5-6', 'project_override', 'opus')
allocator select_route(... no project=)                            -> ('gcp/google/gemini-4-neon', 'canonical', 'canonical')
controller run_tick('--dry-run')                                  -> gcp/google/gemini-4-neon exit 0
```

**Red-first control for the fix slice — do not commit as-is (it is red on this base).**
This is the smallest test that would close it; it was run and observed to fail:

```python
class ProjectScopedOverrideControl(LeadOverrideParityTests):
    def test_a_project_scoped_override_reaches_the_controller(self):
        from otto.runtime import allocation

        allocation.set_override("lead", "opus", duration=timedelta(minutes=30),
                                project="model-allocation-and-transfer",
                                reason="project pin", scope=self.scope(),
                                state_path=self.state_file, env=self.base_env, now=self.SET_AT)
        decision = allocation.select_route(role="lead", target="ec2", routing_path=self.routing,
                                           env=self.base_env, state_path=self.state_file,
                                           now=self.INSIDE, project="model-allocation-and-transfer")
        self.assertEqual(decision["binding"]["model"], self.OPUS)
        code, receipt = self.tick_at(self.fleet(), self.INSIDE, "--dry-run")
        self.assertEqual((code, receipt["model"]), (0, self.OPUS),
                         "the scheduled controller honours the project pin")
```

```console
test_a_project_scoped_override_reaches_the_controller (__main__.ProjectScopedOverrideControl.test_a_project_scoped_override_reaches_the_controller) ... FAIL
test_both_paths_agree_before_during_and_after_the_override (__main__.ProjectScopedOverrideControl.test_both_paths_agree_before_during_and_after_the_override) ... ok
test_the_submit_boundary_hands_the_fleet_the_allocators_model (__main__.ProjectScopedOverrideControl.test_the_submit_boundary_hands_the_fleet_the_allocators_model) ... ok

======================================================================
FAIL: test_a_project_scoped_override_reaches_the_controller (__main__.ProjectScopedOverrideControl.test_a_project_scoped_override_reaches_the_controller)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/tmp/ma6_project_control.py", line 23, in test_a_project_scoped_override_reaches_the_controller
    self.assertEqual((code, receipt["model"]), (0, self.OPUS),
AssertionError: Tuples differ: (0, 'gcp/google/gemini-4-neon') != (0, 'aws/us.anthropic.claude-opus-5-6')

First differing element 1:
'gcp/google/gemini-4-neon'
'aws/us.anthropic.claude-opus-5-6'

- (0, 'gcp/google/gemini-4-neon')
+ (0, 'aws/us.anthropic.claude-opus-5-6') : the scheduled controller honours the project pin

----------------------------------------------------------------------
Ran 3 tests in 0.193s

FAILED (failures=1)
```

Whether a scheduled wake *should* be project-scoped is a design decision for the MA-6
fix slice, not something this record decides: the tick's inputs are a workspace
(`--workspace`), a board (`--target`) and a route, and nothing maps those to the project
slug a pin is keyed by. **Inference (not measured):** a fix would have to fix that
mapping first — e.g. `--project` on the tick, or deriving the slug from the board — and
that is exactly the kind of production change today's scope excludes.

## 6. Committed test (green on this base)

`tests/controller/test_ma6_lead_override.py` — sha256
`2380da560b1164ea8b594028227f0ba2afe3694a1c1edc5b9eadde486a42ff14` — holds the §2 and §3
comparisons as a regression: both paths agree before, during and after the override, the
dry-run comparison makes no fleet call, and the *submitted* model (the argv the fleet is
handed) is the allocator's model — the boundary `--dry-run` receipts cannot show.

```console
$ python3 -m unittest tests.controller.test_ma6_lead_override -v
test_both_paths_agree_before_during_and_after_the_override (tests.controller.test_ma6_lead_override.LeadOverrideParityTests.test_both_paths_agree_before_during_and_after_the_override) ... ok
test_the_submit_boundary_hands_the_fleet_the_allocators_model (tests.controller.test_ma6_lead_override.LeadOverrideParityTests.test_the_submit_boundary_hands_the_fleet_the_allocators_model) ... ok

----------------------------------------------------------------------
Ran 2 tests in 0.330s

OK
```

It is a genuine control: run against the pre-MA-6 tree (`/tmp/ma6-before`) both tests are
red — verbatim tail, with the two tracebacks elided:

```console
tick under test: /tmp/ma6-before/deploy/aws/controller/tick.py
test_both_paths_agree_before_during_and_after_the_override (tests.controller.test_ma6_lead_override.LeadOverrideParityTests.test_both_paths_agree_before_during_and_after_the_override) ... FAIL
test_the_submit_boundary_hands_the_fleet_the_allocators_model (tests.controller.test_ma6_lead_override.LeadOverrideParityTests.test_the_submit_boundary_hands_the_fleet_the_allocators_model) ... FAIL

AssertionError: Tuples differ: (0, 'dry-run', 'gcp/google/gemini-4-neon') != (0, 'dry-run', 'aws/us.anthropic.claude-opus-5-6')
AssertionError: Tuples differ: (0, 'gcp/google/gemini-4-neon', True) != (0, 'aws/us.anthropic.claude-opus-5-6', True)

----------------------------------------------------------------------
Ran 2 tests in 0.147s

FAILED (failures=2)
```

The repository's own controller suite is unaffected (verbatim tail; 100 tests, the
per-test lines elided):

```console
$ python3 -m unittest tests.controller.test_aws_tick -v
...
test_stay_warm_by_default_and_stop_only_on_request_with_no_detached_worker (tests.controller.test_aws_tick.VerdictTests.test_stay_warm_by_default_and_stop_only_on_request_with_no_detached_worker) ... ok

----------------------------------------------------------------------
Ran 100 tests in 22.474s

OK
```

and both modules together, in either order, are green (`Ran 102 tests … OK`), so the
borrowed harness's `deploy` import/purge does not disturb the shared test process.

Reproduction harness used for §2 and §3 (kept in the session scratch space rather than
committed, since the committed test is its lasting form; the listing is the script as it
ran, less the blank lines between its definitions):

```python
"""MA-6 slice 1 reproduction harness (current base)."""
import importlib, io, json, shutil, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path("/home/ec2-user/astrid/worktrees/otto-ma6-leadoverride")
sys.path.insert(0, str(REPO))
tt = importlib.import_module("tests.controller.test_aws_tick"); tt.setUpModule()
tick = tt.tick
from otto.runtime import allocation, routing

SET_AT = datetime(2026, 12, 30, 17, 14, tzinfo=timezone.utc)
BEFORE, INSIDE, AFTER = (SET_AT - timedelta(minutes=1), SET_AT + timedelta(minutes=29),
                         SET_AT + timedelta(minutes=30))
tmp = Path("/tmp/ma6-lead-override-repro"); shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
routing_file = tmp / "model-routing.yaml"
shutil.copy(REPO / "dev" / "model-routing.yaml", routing_file)
shutil.copy(REPO / "dev" / "model-allocation.yaml", tmp / "model-allocation.yaml")
state_file = tmp / "routing-state.json"; base_env = {"OTTO_ROUTING_STATE": str(state_file)}
clock, runs = tt.Clock(), {"n": 0}

def scope():
    return allocation.scope_key(routing.load_routing(path=routing_file))

def tick_run(fleet, moment, *, dry):
    runs["n"] += 1
    env = dict(base_env, OTTO_SLOT_OB=tt.SLOT, OTTO_CONTROLLER_TIMEOUT_SECONDS="900",
               OTTO_CONTROLLER_INTENT_ID=f"intent-ma6-repro-{runs['n']}")
    argv = ["--host", tt.HOST, "--role", "lead", "--target", "banodoco/otto#174",
            "--workspace", "otto", "--routing-file", str(routing_file),
            "--state-dir", str(tmp / "tick-state"), "--release-prefix", tt.PREFIX,
            "--allowed-host", tt.HOST, "--poll-interval", "1"]
    if dry:
        argv.append("--dry-run")
    out = io.StringIO()
    code = tick.main(argv, env=env, fleet=fleet, sleep=clock.sleep, monotonic=clock.monotonic,
                     now=lambda: moment, out=out, log=lambda line: None)
    return code, json.loads(out.getvalue())

def allocator_model(moment):
    decision = allocation.select_route(role="lead", target="ec2", routing_path=routing_file,
                                       env=base_env, state_path=state_file, now=moment)
    return decision["binding"]["model"], decision["selection"]["source"]

def green_fleet():
    fleet = tt.FakeFleet(tmp / "fleetsim")
    fleet.poll_script = [tt.TickCase.green_output(tt.TickCase, tt.SLOT)]
    return fleet

def compare(label, moment, *, dry):
    fleet = green_fleet()
    model, source = allocator_model(moment)
    code, receipt = tick_run(fleet, moment, dry=dry)
    how = "'--dry-run'" if dry else "<submit>"
    print(f"\n$ {label}  ({moment.isoformat()})")
    print(f"allocator  select_route(role='lead', target='ec2') -> {model}   [{source}]")
    print(f"controller run_tick({how}) -> {receipt['model']}   [exit={code} outcome={receipt['outcome']}]")
    if dry:
        print(f"controller fleet calls: {fleet.calls}")
    else:
        print(f"controller submitted:   {[request['model'] for request in fleet.submits]}")

def pin():
    return allocation.set_override("lead", "opus", duration=timedelta(minutes=30),
                                   reason="Lead override", scope=scope(),
                                   state_path=state_file, env=base_env, now=SET_AT)

def unpin():
    allocation.clear_state("override", "lead", scope=scope(), state_path=state_file, env=base_env)

sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                     text=True).stdout.strip()
print(f"base sha:           {sha}")
print(f"routing file:       {routing_file}   (copy of dev/model-routing.yaml)")
print(f"allocation sidecar: {tmp / 'model-allocation.yaml'}   (copy of dev/model-allocation.yaml)")
print(f"state file:         {state_file}")
print(f"scope key:          {scope()}")

compare("A) dry run, no override", BEFORE, dry=True)
print(f"\n$ allocation.set_override('lead', 'opus', duration=timedelta(minutes=30), now=SET_AT)"
      f"\n  -> {json.dumps(pin(), sort_keys=True)}")
compare("B) dry run, inside the 30-minute workspace override", INSIDE, dry=True)
compare("C) dry run, at expiry (SET_AT + 30 min)", AFTER, dry=True)
unpin()
compare("D) submit boundary, no override", BEFORE, dry=False)
pin()
compare("E) submit boundary, inside the override", INSIDE, dry=False)
```

## 7. Limits of what was measured

* **Measured:** `deploy/aws/controller/tick.py` (`tick.main`, both `--dry-run` and the
  submit path) against `otto/runtime/allocation.py:select_route`, with the stateful
  `FakeFleet` from `tests/controller/test_aws_tick.py`, an injected clock and an injected
  environment, over copies of the real `dev` routing and allocation files, at one scope
  and two 30-minute override kinds (workspace-wide and project-scoped).
* **Not measured:** `deploy/aws/controller/convert.py` (converted clock and board wakes),
  `deploy/aws/controller/intake.py` owner replies, the real EC2 transport, real host
  capability probing, cooldown and credit-window behaviour, and the no-routing-table
  `--model` path. No AWS call of any kind was made, and no production file was edited,
  so nothing here speaks for the deployed controller build.
* **Mixed revision in §4:** the pre-fix control runs the `88c06b1c8^` `deploy` tree
  against this base's `otto` runtime. The two `tick.py` revisions differ only by that
  commit's `_plan` change (the import, the `allocation_mod.select_route(...)` call and the
  `AllocationError` arm), so the comparison is of the wiring that changed, not of the
  runtime. Nothing in §2/§3/§6 is affected by this: those are all-current-base runs.
* **Inference, not observation:** the statements in §5 about *why* the project pin does
  not reach the tick (no `project=` argument, no project input on the command line) are
  read from the code at the named lines; the suggestion that a fix needs a slug mapping is
  an inference. §5 is beyond the amendment's recipe and is offered as a candidate for the
  fix slice, not as a reproduction of the recorded divergence.
