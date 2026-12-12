HOLD

# Task dispatch and flow — R round 1

## Candidate and authority

- Repository: `banodoco/otto`.
- Review branch: `task/task-dispatch-and-flow/R-round-1`.
- Exact base: `737ceadf7a0b139d3eed51942d23de548d83f7f8`.
- Exact reviewed head: `02bca77bcad27f95f8206f247bc6c539fa929526`.
- Route: S. This is R round **1 of 1**. The reviewer wrote none of the candidate's product, tests or project records. No further review round is requested or implied.
- Review date: 12 December 2026.
- Authorized change: this report only. Product and tests remain unchanged. The report is an additive commit on the assigned review branch; it grants no integration or adoption authority.

Before review, `git rev-parse HEAD` returned the exact reviewed head and `git status --short --branch` showed a clean checkout on the assigned branch. Before writing this report, both local HEAD and `git ls-remote origin refs/heads/task/task-dispatch-and-flow/R-round-1` still returned that head.

Range inventory: `git diff --stat BASE..HEAD` reported **189 files changed, 82,930 insertions, 536 deletions**. `git rev-list --count BASE..HEAD` returned **460**, whereas the assignment described 459 commits. The exact supplied endpoints were used throughout; this metadata discrepancy did not change the target or cause HOLD.

**Verdict basis:** findings 1–4 are blocking integrated behavior defects. Finding 5 records the named owner-only readiness discrepancy as non-blocking by itself. The focused J01–J05 module passes, but its assertions do not establish all the required connections and combinations below.

## Coverage and method

The review assessed the complete integrated task-dispatch-and-flow contract and card obligations at the pinned head, including their DT/HB dependencies. It inventoried the full range, inspected the TD implementation and tests, traced the consumed upstream entry points, ran the required focused suite, and used short Python stdin probes with the existing fake external ports. No product/test assertions or fixtures were changed. The probes did not contact live boards, promote real refs or launch workers.

Unqualified `contract.md`, `cards.md` and `evidence/` references below are within `dev/projects/task-dispatch-and-flow/`. All product/test source coordinates refer to the exact reviewed head.

| Contract/card area | Inspection and evidence |
| --- | --- |
| TD-7: declarations, actors, events, scope and readiness | `otto/dispatch_types.py`, `dispatch_config.py`, `dispatch_events.py`, `dispatch_state.py`, `dispatch_ports.py`; event/state/config fixtures and tests. Checked original-content provenance, exact actor/attempt/causal identity, condition confirmations, scope-message resolution, capacity coverage and allocation projection. |
| TD-2a/TD-2b: holders, cadence, admission and durable custody | `otto/dispatch_holders.py`, `dispatch_admission.py`, `dispatch_capacity.py`, topology validation and capacity/schedule ports; holder/admission tests. Findings 2 and 4 identify remaining joins. |
| TD-3: claim, accept, release and decisions | `otto/dispatch_commands.py`, `dispatch_decisions.py`, the three `templates/dispatch/task-*.toml` declarations, `otto/transitions.py` and the relevant declared-runner/effect paths. Reviewed exact proof identities, refusals, shared custody, partial promotion and request recovery. |
| TD-6a: known red | `otto/dispatch_known_red.py`, its configuration and decision adapter, K tests and acceptance consumer. Finding 1 concerns the missing connection to ordinary queue reads. |
| TD-4/TD-6b: views and queues | `otto/dispatch_views.py`, `dispatch_queues.py`, CLI handlers and `delivery_guards._dispatch_task_readiness`; view/queue tests and J01–J05. Findings 1, 3 and 4 concern inputs or duties absent from the default integrated paths. |
| Consumed upstream interfaces | HB observation/provenance and checked posting through `dispatch_ports.HBPort`; HB schedule consumption through `HB3SchedulePort`; typed DT readers, guards and effect execution. This report does not substitute for other projects' own release or host qualification. |

The following inspected boundaries have substantive supporting coverage and produced no additional confirmed blocker in this review:

- Admission takes the canonical task guard before the pool lock, refreshes the snapshot under the guard, persists the conservative receipt before POST, and retains uncertain custody (`otto/dispatch_admission.py:506–550`; `otto/dispatch_capacity.py:1176–1249`). The real-store J01 trace checks unknown POST, visible reservation, restart, lagging frontier and later start without a second send (`tests/test_dispatch_join.py:187–229`).
- Coordinator/store validation checks actual workspace, binding, durable directory and common custody identities (`otto/dispatch_config.py:453–533`). Pool headers retain the custody-index identity and refuse a missing/recreated index (`otto/dispatch_capacity.py:591–660`; tests at `tests/test_dispatch_admission.py:609–642`).
- Acceptance recovery retains the original body, complete request specification and sender; fresh recovery preserves recipient and reply-to and does not create first-effect permission (`otto/dispatch_capacity.py:880–921`, `1443–1540`, `1711–1719`). Partial ref outcomes remain recorded before a complete closure is permitted (`1740–1789`; `tests/test_dispatch_admission.py:1849–2021`).
- The command tests exercise aggregate refusals, same-head/different-attempt release, unknown competing claims, board closure, partial multi-repository recovery, unknown MERGED outcome and all-effect preflight (`tests/test_dispatch_commands.py:568–720`). D01–D06 inspect exact decision subjects, parent order, holder transfer, permission and residual claims (`tests/test_dispatch_decisions.py:24–121`). These were inspected; their separate suites were not rerun or represented as new passing executions.

## Finding 1 — blocking: accepted known red does not reach the default repair queue at expiry

**Required behavior.** `contract.md:294–298` requires the exact expiry boundary to refuse the covered gate and open one obligation for the entry's repair owner. The refusal and queue must consume findings from the same reader. R/J02 explicitly owns acceptance followed by expiry in the repair queue (`cards.md:107`).

**Evidence.** Acceptance reads the declared register at `otto/dispatch_commands.py:465–480`. The shared snapshot does not: its decisions are preclaim condition-confirmation results, and it is returned without a known-red register observation or validity findings (`otto/dispatch_state.py:741–823`, `915–922`; snapshot shape at `otto/dispatch_types.py:455–473`).

`build_queue` defaults `known_red_entries` to `()` and evaluates register validity only when entries are explicitly supplied (`otto/dispatch_queues.py:242–244`, `293–316`). The ordinary CLI reads `dispatch.snapshot` and calls the queue builder without those entries, the register steward or authenticated decider observations (`otto/cli.py:1247–1256`).

**Observed output, reproduction A, exit 0:**

```text
accept: applied ok= True
run still red: True
snapshot: 2026-12-10T12:00:00+00:00 lifecycle= done
known-red snapshot findings: []
snapshot decisions: {}
default queue repair entries: []
explicit register queue repair entries: [('known-red:KR-1:expired', 'role:build-owner')]
```

This uses real transition acceptance, advances that fixture's clock to the entry's exact expiry, and obtains a fresh real snapshot. The normal builder path loses the repair duty; supplying the same entry separately makes it appear.

**Why J02 passes.** At `tests/test_dispatch_join.py:283–297`, the test switches to an unrelated `views_snapshot()` and explicitly passes `known_red_entries`. It proves the optional argument's behavior but does not prove that the configured register reaches the queue after acceptance.

**Bounded correction/proof.** Carry the canonical register's typed validity/ownership observation into the shared read/ordinary queue path. Extend the joined proof to accept, advance the clock and invoke the configured queue entry path using that same fixture, with no separately injected entry or invented finding. Preserve the red result, exact expiry, one base obligation and repair-owner/steward distinction.

## Finding 2 — blocking: holder projection overwrites shared writer and next-mover facts

**Required behavior.** `contract.md:198–218` separates custody from substantive mover and requires all projections to retain the same conservative writer accounting. A credible unadmitted resumption remains an unknown writer; a chatless holder can still be waiting on a different decider.

Two independently reproduced combinations fail in the same holder projection boundary:

1. **Resume-waiting plus possible writer.** The reducer correctly retains the current stop and sets `possible_writer=True`, charge 1, component `unknown` after activity without a current admission (`otto/dispatch_state.py:510–523`). The earlier `resume-waiting` branch in `project_holder` unconditionally returns charge 0, no component and a startable/eligible projection (`otto/dispatch_holders.py:150–158`). Its possible-writer handling at `159–165` covers only blocked/proof states.
2. **Chatless proof with a different proof decider.** The reducer selects the configured proof decider (`otto/dispatch_state.py:330–331`, `469–476`). The unconditional chatless branch returns `state.holder` as mover regardless of the proof phase (`otto/dispatch_holders.py:146–149`).

**Observed output, reproductions B1/B2, each exit 0:**

```text
snapshot: resume-waiting possible_writer= True writer_charge= 1 component= unknown
holder: resume-waiting writer_charge= 0 component= None startable= True worker_eligible= True
flow: CapacitySummary(active=0, reserved=0, unknown=1, total=1, limit=1, free=0, coverage='complete')
pulse: CapacitySummary(active=0, reserved=0, unknown=1, total=1, limit=1, free=0, coverage='complete')
findings: [('allocation-unknown', 'resume-without-current-admission: missing-ticket')]
read counts: {'cards': 1, 'actors': 1, 'boards': 1, 'authority': 1, 'proofs': 1, 'retained': 1, 'board': 1}

snapshot: proof holder= actor:alpha/orchestrator/session-orch-a/g1 next_mover= actor:workspace/owner/session-owner/g1 charge= 0
projection: proof holder= actor:alpha/orchestrator/session-orch-a/g1 next_mover= actor:alpha/orchestrator/session-orch-a/g1 charge= 0
```

**Impact and limit.** The per-card projection agreement required by J01 is false. This review does **not** claim that B1 allocates an extra worker: admission independently refuses `possible_writer`/blocking findings and retained charges at `otto/dispatch_admission.py:188–191`. The defect is the conflicting public holder result and its eligibility/mover semantics.

**Coverage gap.** J01 tests ordinary chatless and blocked states (`tests/test_dispatch_join.py:100–109`, `125–149`); the holder test covers a blocked possible writer (`tests/test_dispatch_holders.py:78–85`). Neither joins these combinations.

**Bounded correction/proof.** Preserve the authoritative mover and unknown charge across all holder phases, including chatless proof and resume-waiting. Compare snapshot, holder, admission refusal, flow and pulse for B1 and the configured proof decider for B2. Retain the successful ordinary chatless and legitimate admitted-resume cases.

## Finding 3 — blocking: the required per-card start and owner duties are absent from role queues

**Required behavior.** `contract.md:214` explicitly requires released, open, eligible work to become READY with a start obligation in the dispatcher's queue. The incorporated J05 oracle also requires the explicit owner to own the owner-only task's duty (`tests/fixtures/task_dispatch/contract.json:7233–7255`). Terminal done has no task mover/duty (`7257–7267`).

**Evidence.** `otto/dispatch_queues.py:278–376` routes scope signals, explicit register input, selected permission findings, pulse flags and an optional orchestrator timeout. It never derives the baseline start or explicit gate-owner duty from the task's next mover. The aggregate `IDLE SLOTS` alarm requires zero starts in the window and an elapsed idle threshold (`otto/dispatch_views.py:375–385`); it is not the required per-card start obligation.

**Observed output, reproduction C, exit 0:**

```text
task:alpha/A-rel state= released readiness= READY mover= actor:alpha/dispatcher/session-dispatch-a/g1 charge= 0 startable= True
task:alpha/A-owner state= unheld readiness= WAITING mover= actor:workspace/owner/session-owner/g1 charge= 0 startable= False
task:alpha/A-done state= done readiness= DONE mover= None charge= 0 startable= False
admitted: ['task:alpha/A-rel']
refusals: {'task:alpha/A-done': ('task-not-open',), 'task:alpha/A-owner': ('execution-location',)}
queue: []
```

This is the actual J05 three-card setup after release, using real reader, holder projection, admission and queue logic. The task is startable/admitted in the preview, but its dispatcher has no corresponding task obligation. The owner is correctly the other task's mover, but has no task obligation either.

**Why J05 passes.** `tests/test_dispatch_join.py:556–643` asserts state, readiness, holder and admission. It never invokes the queue or asserts either declared `queue_owner` field. The oracle's `holder_readiness_admission_queue_agree` claim (`contract.json:7271`) is therefore unproved and contradicted by the probe.

**Bounded correction/proof.** Derive exactly one task duty for the applicable substantive mover, retaining the terminal exception and distinct escalation visibility. Extend J05 through the actual queue path to assert both task subjects and exact owners. Changing an aggregate idle alarm or only the readiness label does not fix this missing duty.

## Finding 4 — blocking: elapsed schedule opportunities are disconnected from ordinary pulse/queue entry paths

**Required behavior.** Two completed opportunities for the next mover must open the orchestrator duty even when no tick was served; unknown schedule evidence must remain unknown (`contract.md:75`, `228–241`, `342`, `349`; TD-6b delivery at `cards.md:99`).

**Evidence.** HB schedule adaptation and `elapsed_opportunities` exist (`otto/dispatch_ports.py:214–257`; `otto/dispatch_holders.py:282–313`). However, emission of `ORCHESTRATOR NEXT MOVER` requires an explicitly supplied `next_mover_opportunities` mapping (`otto/dispatch_views.py:417–422`; `dispatch_queues.py:357–376`). Opportunity-based due evaluation likewise depends on a separately supplied count (`dispatch_queues.py:196–216`, `347–355`).

The ordinary view and queue handlers obtain snapshot and health only, and pass no schedule/count observation (`otto/cli.py:1140–1171`, `1231–1256`). The snapshot contains no such observation (`otto/dispatch_types.py:455–473`; construction at `dispatch_state.py:920–922`). Thus a configured slot table and passing counter unit tests do not reach the ordinary queue invocation. Missing counts cannot open the next-mover obligation; existing opportunity-based entries remain `overdue=False` because `elapsed_count is None` (`dispatch_queues.py:203–206`).

**Observed output, reproduction D, exit 0:**

```text
snapshot: proof mover= actor:alpha/orchestrator/session-orch-a/g1 proof_time= 2026-12-10T10:01:00+00:00
HB elapsed opportunities: 2 served slots: 0
default next-mover queue: []
explicit count next-mover queue: [('task:alpha/A-1', 'orchestrator', 2)]
```

This obtains native-event task state and computes the two opportunities with the actual HB3 schedule adapter and holder counter. The separate explicit-count call proves that the downstream queue logic works when somebody supplies the missing observation. Code inspection establishes that the default CLI never does so.

**Coverage gap.** Q05 supplies the count as a literal fixture argument (`tests/test_dispatch_queues.py:137–162`), and J03 injects `{task: 2}` (`tests/test_dispatch_join.py:359–362`). Neither exercises the slot-table-to-command connection.

**Bounded correction/proof.** Bind the configured schedule and measured delay to an invocation-local typed observation, carry its counts/coverage to pulse and queue, and test the ordinary entry path at one/two elapsed opportunities with zero served ticks. Preserve unknown schedule evidence and the separation between elapsed opportunities and actual served-slot/start-budget evidence.

## Finding 5 — non-blocking by itself: both named owner-only readiness results differ from the contract oracle

The worked fixtures are explicitly part of the contract (`contract.md:3`). Both checked-in copies, `evidence/td-1b-fixtures.json` and `tests/fixtures/task_dispatch/contract.json`, specify CHECK for the named owner-only cases. The landed state code emits WAITING when there is an explicit gate owner and no earlier blocking finding (`otto/dispatch_state.py:812–821`).

| Named case | Declared result | Landed result and join assertion |
| --- | --- | --- |
| J01 owner-only | CHECK, unheld, charge 0, ineligible — `tests/fixtures/task_dispatch/contract.json:6963–6968` | WAITING, owner as next mover, charge 0 — `tests/test_dispatch_join.py:123–149`; execution-location refusal at `159` |
| J05 owner-only | CHECK, owner mover, not startable, owner queue duty — `contract.json:7245–7255` | WAITING, owner mover, not startable — `tests/test_dispatch_join.py:615–623`; execution-location refusal at `642` |

**Judgment:** they agree on custody, owner as substantive next mover, zero writer charge and exclusion from worker admission. They do **not** agree on the readiness value. WAITING is a coherent description of a known external owner gate, but the join tests hard-code that value instead of establishing the declared CHECK oracle. This is not exact contract parity and needs an explicit specification/assertion disposition by the deciding authority.

The label difference alone does not demonstrate unauthorized worker admission, so it is not an independent blocking behavior finding. The missing owner queue duty is blocking under finding 3. Merely switching to CHECK would produce the generic orchestrator-owned `READINESS CHECK` flag (`otto/dispatch_views.py:412–416`), not the required owner duty. Both semantics must remain visible during disposition; this review changes neither.

## Joined-proof assessment

| Case | What the passing test actually establishes | Remaining conclusion |
| --- | --- | --- |
| J01 | Eight normal card projections agree with the test's constants; real durable unknown/reservation/start trace preserves one allocation and one send. | Finding 2 exposes untested projection combinations; finding 5 preserves the changed owner-only oracle. |
| J02 | Real known-red acceptance leaves the run red; explicit-entry queue construction and evaluator enforce exact expiry. | Finding 1: the fresh default queue does not receive that register entry. |
| J03 | Native E13 scope-message normalization/resolution and queue identity are exercised; the 16 emitted flag labels in its supplied scenarios route once; escalation is the same identity with a distinct `escalated_from` view (`tests/test_dispatch_join.py:310–449`). | Several scenarios supply prebuilt states/findings or optional inputs (`331–375`). They do not prove default producers supply every required signal/duty; findings 1, 3 and 4 remain. |
| J04 | Real `otto.transitions.invoke` executes declared claim/release/accept, dry-run, bad-session and red-proof refusals, plus an unknown command (`452–505`). Assertions use typed receipts and no rendered-output parsing. The registered reader counter increments once for each selected command and zero for the unknown command. | CLI handlers are tested with injected snapshot providers (`506–548`); that does not cover the configured observation connections missing above. |
| J05 | Release clears custody/charge and restores READY; owner-only remains excluded; done has no mover or start permission. | The two required owning queue entries are never asserted and are absent in reproduction C. |

The one-reader rule is interpreted per shared observation/registered DT reader. Guarded writes intentionally obtain fresh ports/snapshots before effects (`otto/dispatch_commands.py:148–155`; `dispatch_admission.py:515–526`; `dispatch_capacity.py:1329–1354`). Those freshness checks implement `contract.md:255–257`; they are not counted as duplicate independent parsers or defects. Neither the inspected command path nor the join assertions derives policy from printed output.

## Reproduction recipes

Run the following bodies with `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'` from the exact reviewed checkout, closing with `PY`. They use existing test fakes for external services and real product components. They were executed as stdin probes; no extra script was written. Outputs used above came from executions with exit 0.

### A — accept, then read at exact known-red expiry

```python
import sys, unittest
from copy import deepcopy
from dataclasses import replace
sys.path.insert(0, 'tests')
from test_dispatch_commands import Fixture, raw_commands
from test_dispatch_events import CASES, TASK
from test_dispatch_join import ORCH_REF
from test_dispatch_views import HEALTHY
from otto.dispatch_known_red import entry_from_mapping
from otto.dispatch_queues import build_queue

case = unittest.TestCase()
try:
    raw = raw_commands()
    raw['decision_kinds'].append({
        'id': 'known-red', 'source': 'fixture/dispatch/manifest.toml',
        'resolver': 'dispatch.known-red',
        'allowed_gate_ids': ['proof-result/fixture/one'],
        'authority': 'fixture.command-authority'})
    raw['known_red'] = {
        'source': 'fixture/dispatch/manifest.toml',
        'record_binding': 'fixture.known-red', 'steward': ORCH_REF,
        'matcher': 'dispatch.known-red'}
    f = Fixture(case, raw=raw)
    f.history(red=True)
    value = deepcopy(CASES['J02']['input']['entry'])
    value['bindings'] = [{'task': TASK, 'gate': 'proof-result/fixture/one',
                          'candidate_sha': 'a' * 40}]
    entry = entry_from_mapping(value)
    key = ('fixture/one', 'c7', 1)
    f.runs[key] = replace(f.runs[key], check_id='windows-install',
        failure_signature='install-old-signature', failures=('test_install_old',))
    f.known_red = {'entries': (entry,), 'authorized_deciders': (entry.decider,)}
    result = f.accept()
    print(result.status, result.ok, f.runs[key].red)
    f.rig.at(entry.expires_at)
    snap = f.snapshot()
    print(snap.identity.observed_at, snap.tasks[TASK].lifecycle, dict(snap.decisions))
    print([(x.code, x.source) for x in snap.findings if x.code.startswith('known-red')])
    for queue in (build_queue(snap, health=HEALTHY), build_queue(
            snap, health=HEALTHY, known_red_entries=(entry,),
            known_red_steward=ORCH_REF, authorized_deciders=(entry.decider,))):
        print([(e.obligation_id, e.owner_role) for e in queue.entries
               if 'known-red' in e.obligation_id])
finally:
    case.doCleanups()
```

### B1 — answered stop followed by unadmitted activity

```python
import sys
sys.path.insert(0, 'tests')
from test_dispatch_events import (
    CASES, World, FakeCapacity, fixture_card, capacity_receipt, normalize_e14, TASK)
from test_dispatch_views import HEALTHY
from otto.dispatch_holders import project_holder
from otto.dispatch_views import Window, flow_view, pulse_view

r = CASES['E14']['input']
variants = {v['id']: v for v in r['variants']}
receipts = {v['operation_id']: v for v in r['capacity_receipts']}
events = [normalize_e14(e) for e in
          r['common_events'] + variants['valid-slot-freed']['append_events']]
progress = normalize_e14(variants['no-ticket']['append_events'][0])
progress['observed_source']['created_at'] = '2026-12-10T09:12:00Z'
events.append(progress)
capacity = FakeCapacity([capacity_receipt(receipts[i]) for i in
                         variants['valid-slot-freed']['receipt_ids']], revision=8)
w = World(events, cards=[fixture_card(), fixture_card('task:alpha/B-1')],
          pool=True, capacity=capacity, now=r['as_of'], extra_proofs=events)
snap = w.read()
s = snap.tasks[TASK]
h = project_holder(s, now=snap.identity.observed_at)
window = Window.ending_at(snap.identity.observed_at)
print(s.phase, s.possible_writer, s.writer_charge, s.charge_component)
print(h.state, h.writer_charge, h.charge_component, h.startable, h.worker_eligible)
print(flow_view(snap, 'lane:alpha', window, health=HEALTHY).capacity)
print(pulse_view(snap, window, health=HEALTHY).capacity_by_scope['lane:alpha'])
print([(f.code, f.detail) for f in snap.findings], w.counts)
```

### B2 — chatless proof with the owner as proof decider

```python
import sys
from copy import deepcopy
sys.path.insert(0, 'tests')
from test_dispatch_events import CASES, FIXTURES, World, fixture_card, actor_key, TASK
from otto.dispatch_holders import project_holder

reserve = deepcopy(CASES['E01']['input']['events'][0])
proof = deepcopy(CASES['E01']['input']['events'][5])
orch = FIXTURES['fixture_context']['actors']['orchestrator']
owner = FIXTURES['fixture_context']['actors']['owner']
reserve['subject'] = orch
reserve['data'].update(holder=orch, binding=None,
                       chatless_role='role:alpha/orchestrator')
reserve['data'].pop('admission_ticket')
proof.update(actor=orch, subject=orch, causes=['reserve-a1'])
w = World([reserve, proof], cards=[fixture_card(proof_decider=actor_key(owner))],
          extra_proofs=[proof])
s = w.read().tasks[TASK]
h = project_holder(s)
print(s.phase, s.holder.ref, s.next_mover.ref, s.writer_charge)
print(h.state, h.holder.ref, h.next_mover.ref, h.writer_charge)
```

### C — the J05 task states through the queue builder

```python
import sys, unittest
from dataclasses import replace
sys.path.insert(0, 'tests')
from test_dispatch_admission import Rig, card, raw_manifest
from test_dispatch_events import CASES, FakeProofs
from test_dispatch_join import _retask, OWNER_KEY
from test_dispatch_views import HEALTHY
from otto.dispatch_holders import project_holder
from otto.dispatch_queues import build_queue

case = unittest.TestCase()
try:
    rel, owner, done = 'task:alpha/A-rel', 'task:alpha/A-owner', 'task:alpha/A-done'
    cards = [card(rel), replace(card(owner, location='owner-computer'),
        gate_owner=OWNER_KEY), replace(card(done),
        terminal_evidence={'verified_closure_receipt': 'historical-closure-1'},
        progress_closed=True)]
    rig = Rig(case, cards=cards, raw=raw_manifest())
    events = _retask(CASES['E04']['input']['events'], rel, 'rel')
    rig.set_events(events)
    rig.world.proofs = FakeProofs(extra=events)
    rig.world.proofs.closure_records.add((done, 'historical-closure-1'))
    snap = rig.snapshot()
    for task in (rel, owner, done):
        s = snap.tasks[task]
        h = project_holder(s, now=snap.identity.observed_at)
        print(task, s.state, s.readiness,
              s.next_mover.ref if s.next_mover else None, h.writer_charge, h.startable)
    plan = rig.plan(snapshot=snap)
    print([c.task for c in plan.admitted], dict(plan.refusals))
    print([(e.obligation_id, e.subject, e.owner_role)
           for e in build_queue(snap, health=HEALTHY).entries])
finally:
    case.doCleanups()
```

### D — two real elapsed opportunities, no served ticks

```python
import sys
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
sys.path.insert(0, 'tests')
from test_dispatch_events import CASES, World, TASK
from test_dispatch_holders import FIXTURE as HOLDER_FIXTURE
from test_dispatch_views import HEALTHY
from otto.dispatch_ports import HB3SchedulePort
from otto.dispatch_holders import elapsed_opportunities, count_served_slots
from otto.dispatch_queues import build_queue

events = deepcopy(CASES['E01']['input']['events'])
for event in events:
    if event['kind'] == 'proof':
        event['observed_source']['created_at'] = '2026-12-10T10:01:00Z'
w = World(events, now='2026-12-10T10:43:00Z', extra_proofs=events)
snap = w.read()
s = snap.tasks[TASK]
binding = SimpleNamespace(actor='orchestrator', run='fixture-run',
    binding_id='dispatcher-a', generation=1, session='session-orch-a')
port = HB3SchedulePort(HOLDER_FIXTURE['slot_table'])
slots = tuple(slot for slot in port.slots_between(binding,
    s.proof.evidence.created_at, snap.identity.observed_at,
    expected_delay=timedelta(minutes=10)) if slot.scheduled_for.minute in (2, 32))
count = elapsed_opportunities(slots, since=s.proof.evidence.created_at,
                              observe_at=snap.identity.observed_at)
print(s.phase, s.next_mover.ref, s.proof.evidence.created_at)
print(count, count_served_slots([]))
for queue in (build_queue(snap, health=HEALTHY), build_queue(
        snap, health=HEALTHY, next_mover_opportunities={TASK: count})):
    print([(e.subject, e.owner_role, e.obligation.elapsed_opportunities)
           for e in queue.entries if e.signal_id == 'orchestrator-next-mover'])
```

An initial B1 diagnostic print used the nonexistent `Finding.message` attribute after printing the differing product results and exited 1. The corrected probe uses `Finding.detail` and exited 0 as recorded above. That diagnostic mistake is not a product/test failure or a change to the focused-suite result.

## Exclusions, remaining claims and handoff

- **Known main-only adoption gap:** as explicitly supplied in the assignment, one adoption test in the integration suite expects the older start page, fails on main alone, and has been ruled pre-existing/separately scoped by the Lead. It was not rerun here and is **not counted against this candidate or used to justify HOLD**.
- **PR #304 is outside this review.** No finding or disposition on it is made.
- No live pilot, adoption or Astrid write was performed. No PR or board post was made. No merge, rebase, amend or force-push was performed.
- The dispatcher owns the installed/source `otto check` evidence named by the card; those checks were not run by this reviewer and are not claimed passed. No broad suite or live-host/package qualification is claimed.
- R round 1 of 1 is consumed by this report. The dispatcher/orchestrator owns dispositions and any bounded correction rows for findings 1–4, plus the explicit oracle disposition in finding 5. This HOLD does not request another review round or authorize adoption.

## Focused-proof result

Executed on exact HEAD `02bca77bcad27f95f8206f247bc6c539fa929526`, before the report was written, with Python **3.12.16**:

```text
$ python3 -m unittest discover -s tests -p test_dispatch_join.py
.....
----------------------------------------------------------------------
Ran 5 tests in 0.447s

OK
```

**Exit code: 0. Tests: 5. Failures: 0. Errors: 0. Skips: 0.** The runner does not separately report the subtest count. This is a passing focused suite on the pinned candidate, with the integrated limitations and blocking findings recorded above.
