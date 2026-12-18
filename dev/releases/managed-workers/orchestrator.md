# Start the Fleet Operations orchestrator

The [release](../managed-workers.md) and [brief](briefs/fleet-operations.md) govern this lane. One named dispatcher serves all seven projects. The orchestrator owns sequencing, blockers and independent verification. A separate dispatcher per project would risk duplicate claims against shared capacity.

## First turn

Read the current release, brief, [dispatch contract](dispatch.md), [issue history](issues.md), [reuse decisions](reuse.md) and the [shared procedure](../../../guidance/workstreams/release-lane-delivery.md#programmatic-dispatch). Read the current owner instructions and any outstanding stops, appointments, grants and handoffs. Record the exact Otto and Astrid Dev revisions. Inspect existing assignments before creating any new ones.

In a clean trusted Otto source checkout with Python 3.11 or newer, run the following from the root. Use the source and its generated workspace skills when an installed skill predates this procedure. Keep the existing Astrid and Otto workspace pins.

```sh
python3 -B -m otto.cli --root dev skills build
python3 -B -m otto.cli --root dev check
python3 -B -m otto.cli --root dev pipeline show delivery lane:fleet-operations
python3 -B -m otto.managed_models --root dev
python3 -B -m otto.managed_models --root dev --permit-fragment
python3 -B scripts/fleet_operations.py
python3 -B scripts/fleet_operations.py --rehearse --brief task:shared-github-reads/GH-1
python3 -B scripts/lane_checkpoint.py fleet-operations-manager inspect --repo . --project managed-worker-startup --row RS1
python3 -B -m unittest discover -s tests -p 'test_fleet*.py'
```

The initial pack has 43 rows across seven projects. There are 33 worker tasks, eight independent review stops, one lead preflight and one separate AWS trial. `--json` includes the cross-project prerequisites and open predecessors. `--rehearse` assumes FQ-0 for planning only. A draft contains no live authority. In the initial rehearsal the worker candidates are WS-1, GH-1, LB-1, SR-1, RT-1, AW-1 and FQ-1. Read the actual table again before assigning. Match project-qualified IDs, including each R.

The offline test uses the real local capacity store and a simulated board. It loses a claim acknowledgement, reopens the store, checks that the remaining slot stays unavailable, reconciles the original message and has a disposable subprocess hash the received GH-1 draft. This tests the delivery boundary only. It never completes a card or starts a model.

The 16 December independent sizing pass puts 13 workers on N, 19 on X and one on S. FQ-1b consumes tested interfaces on N. Keep its prerequisites. Escalate if a new ordering or recovery decision is needed. Treat this as a sizing decision only. No model has been qualified by these counts.

## Prepare the requested bindings

Use the [workspace routing file](../../model-routing.yaml) for new managed permits. Inspect `--role N`, `X`, `S` or `--role reviewer` separately, or resolve one route with `--route NAME`. Apply the permit fragment to a new Astrid permit only; it carries the file's `sha256`, so a changed routing file is a different profile. Keep the approved limits, ledger, grants and proof checks. Compare resolved roles on both hosts and freeze them before admission. Never retrofit an existing permit.

N runs through Modal and OMP. For X verify the private deployment serving that route's model via Modal, reading the model id from the routing file rather than from this prose. X and S require a supervisor capable of the Astrid `--native-parent` handoff. Give both the resolved delegation instruction (`delegate_to`) and bounded helper capacity. Hold unavailable bindings. Use a fresh read-only reviewer on the `review` route at every review stop, including RS1. Never queue a review as a worker.

Consult the [assigned advisor](../managed-workers.md) for design or custody exceptions. Routine progress, dependencies and reconciliation belong to the orchestrator. The advisor cannot activate this lane through that assignment.

## Resolve FQ-0 before any worker start

FQ-0 belongs to the release lead. The orchestrator can prepare evidence and the missing setup on an isolated copy. If the dispatch host is unavailable, the first engineering work is to connect it. Do not leave an idle queue polling a missing prerequisite.

1. Check the installed reader with `python3 -B -m otto.cli --root dev task ready lane:fleet-operations --free --json`. A missing declaration is a setup gap. Use the [dispatch adoption project](https://github.com/banodoco/otto/pull/371) and [supervised dispatcher project](https://github.com/banodoco/otto/pull/304) to locate the accepted implementation. Confirm what actually landed. At preparation time the pinned workspace has no dispatch declaration, and the live guard, board and review tables cover incumbent lanes only. The local inspection command cannot issue a grant.
2. In a disposable checkout, adapt the accepted workspace reader and controller to this lane. Consume the qualified prerequisites from `scripts/fleet_operations.py --json` and independently verify completed project evidence. The basic project reader sees only local task dependencies. Prove missing pins, stale generation, mismatched base, missing scope, unresolved joins, spent review rounds, a missing permit and a second starter all refuse. Reserve capacity and reconcile the same operation on a lost response. Follow the [adoption boundaries](briefs/fleet-operations.md#existing-work-that-stays-with-its-owners).
3. Resolve one release lead, orchestrator, dispatcher and independent completion reviewer. Record the trusted authorization, run, board roots and cursors, each native session and generation, repository and exact base, allowed task refs, branches, review limits, model routes, capacity store, slot limits, deadline, cancellation owner and return channel. Use the lane's own registry and observed schedule receipts. Do not copy another lane's boards, timer or counters. Explicitly distinguish an existing controller from one that must start.
4. The lead verifies the readback and records FQ-0. If an appointment or grant is missing, provide a single consolidated request with the proposed scope, existing evidence and exact missing decisions. Continue independent local preparation while waiting. A preview, an issue label and a manager wake confer no task authority.

## First authorized pass

Start with one eligible task, preferably GH-1. Let the designated dispatcher issue the reservation. Use one repository per permit. Give an Astrid change and an Otto change separate permits with an explicit join. Load the reviewed controller on its own host. If it implements [the supervised pass interface](https://github.com/banodoco/otto/blob/44aa13120015a9c497403059a7a74b230c326142/otto/dispatch_workers.py#L483), use `serve_pass` with scope `lane:fleet-operations`, fresh state and tick, checked claim, per-task authorization, approved routes, private scratch and parallelism one. A confirmed reservation already in custody goes through its existing handoff. Never claim it again.

Verify the reservation, exact holder, private brief digest, initial model request and first STATUS. Check the controller's actual next pass separately from the orchestrator's own wake. Reconcile results, review and release the slot before widening within the approved limits. Delegate bounded work on N by default, justify X for a named hard problem and reserve S for WS-1's design decision. Track every parent, child, actual model and fallback privately. Keep raw transcripts off issues. Recover ambiguous effects by readback before retry.

## Finish

- **M1** requires actual Astrid Dev installation, plan and task claims, two isolated workers, issue handoff, parent and child log restore, interruption, recovery and a single verified completion. Reuse the [receiver](https://github.com/banodoco/otto/pull/414) and [Astrid hook](https://github.com/banodoco/astrid-dev/pull/4914). A successful wake proves one input to M1.
- **M2** repeats the contract in Otto dev without an Astrid checkout and exercises the 50-worker simulation, bounded reads, recovery and [retirement](retirement.md). Report real and simulated worker counts separately. FQ-3a performs private, retrospective accounting.
- **M3** requires separate authorization for the [bounded AWS trial](aws.md). Prove two real workers, restore from S3 and independent teardown readback. A credit balance never authorizes a deployment. Leave the trial pending when access or authority is absent.

At each handoff report exact heads, current holders and open effects, proof links, remaining risks, next owner and cleanup. Stop only the schedules owned by this run when the work finishes or ownership transfers.
