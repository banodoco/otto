# TD-2b guard correction — held release and transfer

**Holder:** transitions-dispatch-TD-2b-guard. GPT-6.2; Extra High as
verified by dispatcher ACK 7623274997 (the author cannot independently
inspect the picker). **Base:** `4a47ac511df4846d70c2db0b29d19d2971d27930` on
`project/task-dispatch-and-flow`. **Branch:** `task/task-dispatch-and-flow/TD-2b-guard`.
Lead ruling [7620797027](https://github.com/banodoco/otto/issues/174#issuecomment-7620797027);
main records PR #276; GO 7622873161; RESERVE 7623173965; author ACK 7623361955.
The original TD-2b branch remains unchanged.

## Guard interface for TD-3

On the existing active `with store.guard(task) as guard` capability:

```python
guard.verify_release(task, expected_snapshot, relevant_pools,
    holder=expected_actor_key, attempt=expected_attempt,
    payload=release_payload, spec=checked_send_spec, body=checked_body,
    board=trusted_board_binding, sender=trusted_actor_binding,
    invocation=invocation, ports=trusted_dispatch_ports)
```

`verify_transfer` takes the same arguments; it refuses a removed card.
The existing typed `released` event (with its exact verified
`stop_receipt`) is the release leg of a transfer, not a new wire kind.
The workspace's existing authority and proof ports must verify the exact
prospective release subject, attempt, event reference, body digest and
stop/authorized-transfer evidence. The prospective event is labeled
`prospective` and uses no positive native comment ID; it is not inserted
into the snapshot or treated as observed provenance. The existing shared
event and lifecycle validation is reused as a dry run, and its result is
discarded. Only the authoritative reader observing the posted release
ends custody. A replacement holder must pass ordinary claim/admission
on a fresh read (including the new route, binding, ticket and constraints).
No new proof purpose or transfer wire schema is invented.

The caller supplies the same immutable checked payload, SendSpec and
body from the typed HB preparation boundary, and holds the guard through
the first effect and its durable safe-send intent. The guard does not send,
reserve, edit card notes, release a charge, reconcile a release, or confer
successor custody. The caller must reconcile an existing release operation
rather than make a second first POST; the guard rejects an existing
release marker. TD-3 owns command-specific stable release operation identity,
preparation, durable effect application and reconciliation, and proof-author
holder-chain decisions. This correction does not change those files.

Both paths start from actual held custody (including a removed row with
its retained reservation), check exact ActorKey, attempt, reservation and
known writer state, then run the same extracted pool, store revision,
frontier, allocation and indexed safe-send intent checks used by the
unchanged claim/resume entry. The held path additionally requires the
current worker allocation to be linked even when its charge is zero,
complete authoritative custody/destination board coverage, and a fresh
shared reader observation under the guard with matching relevant state,
history, source, stores and board frontiers. An exact release operation
is preflighted through the existing typed event/authority/proof/lifecycle
checks. Wrong holder/attempt, terminal/unheld or removed transfer,
unresolved writer/receipt, missing/partial/stale evidence, mismatched
prepared bytes or a refused declared move do not grant the effect.
No synthesized open/unheld input, no resume overload, no guard bypass.

## Focused proof inventory

New `HeldCustodyGuardCases` in the existing admission module (21 tests;
the dispatcher can run the exact same admission command). It uses the
existing disposable real CapacityStore/index and safe-send journal, the
real shared reader and fake trusted HB/authority/proof ports. No external
provider or production data is used. Tests are authored, not run here.

- Stopped worker release, retained removed-row release, confirmed chatless
  release: verify under the guard; no charge/store mutation or send by
  verification; old custody remains until exact visible release; safe-send
  reconciliation does not repeat the POST; notes, lifecycle and released
  charge are checked.
- Transfer: authorized release evidence, observed release, ordinary
  admission of another holder on the other pool, exact prepared successor
  body observed, new attempt/charge and old charge checked.
- Separate refusals: wrong expected holder, expected attempt, payload
  holder; unverified stop/transfer evidence; stale durable revision; stale
  board even if the old snapshot and observation agree; unknown pool,
  missing pool frontier, incomplete board; observed unadmitted writer;
  unresolved other-pool allocation, absent held-worker receipt, unresolved
  indexed safe-send receipt; already released, removed transfer and denied
  declared move; mismatched exact request bytes. Refusal helpers assert
  unchanged durable pool bytes and no additional send. The positive tests
  also refuse new claim/resume before release and repeated first release
  while its exact safe-send operation is attempted.

## Commands, connector checks and claims left

| Command | Result |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | exit 128: Could not resolve host github.com |
| `python3 -m unittest discover -s tests -p test_dispatch_admission.py` | NOT RUN — no reachable checkout |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN |
| `python3 -m unittest discover -s tests -p test_cli.py` | NOT RUN |
| `python3 -m unittest discover -s tests -p test_dispatch_holders.py` | NOT RUN |
| shared state/event, view, queue and known-red unittest modules | NOT RUN |
| `otto check` in `dev/` (source and pinned) | NOT RUN |

Connector get_repo returned Otto pull/push and astrid-dev pull; pinned
worker/bootstrapped lane documents and main row, PR #276, Lead/GO/RESERVE
and latest board messages read. Exact base commit tree, project ref,
guard and existing test blobs, shared types/reader/ports/forms, contract,
cards and fixtures read. The new guard and admission test blobs were
constructed using unique anchors against those exact base files. Original
admission assertions and fixtures are unchanged. Only the guard, its
existing admission test module and this evidence are in the candidate.
No adjacent edits, no astrid-dev command, worker, live owner effect, PR,
merge, task tick, rebase or force-push. No local Python execution or green
result is asserted.

**Claims left:** dispatcher runs all named proof modules and source/pinned
`otto check` on exact pushed task head and again on merged project head,
including the 21 new tests; one independent review of the exact correction
after dispatcher proof. TD-3's existing author resumes only on separate GO
after acceptance. The trusted workspace must supply the actual stop/transfer
evidence and authority for the prospective exact event; no live adoption
claim is made. R owns integrated cross-card join checks.

## Same-author red-run correction (11 December 2026)

Dispatcher and orchestrator on `be88dec666343fbd76d3052ad34c336ea9105507`: admission ran
51 tests, failures=5, errors=4 (all in the new held-custody class;
original 30 passed). The orchestrator's [diagnostic](https://github.com/banodoco/otto/issues/177#issuecomment-7623791763)
located the refusal on the fresh read, not the preview read. This is
a fixture binding defect: `Rig.snapshot()` registers a capacity observer
with an invocation object; `HeldCustodyGuardCases.verify()` constructed
a distinct invocation but reused that observer via `world.make_ports()`.
The existing `bind_capacity_store` observer checks object identity
(`invocation is not self.invocation`) and reports unavailable coverage,
with error `observer invocation mismatch`. A bound observer therefore
existed, but was not bound to the fresh invocation.

The correction only changes the new held-custody test helper: construct
the fresh Invocation, instantiate its existing registered capacity
observer with that exact object, and supply both to the unchanged public
guard. The current board read is still fresh, the observer reads the
actual durable store, and all custom test rules and expected assertions
are retained. The guard, shared reader, capacity adapter and original 30
tests are unchanged. TD-3 must likewise supply invocation-local ports
bound to the very invocation passed into the guard, as the existing
`bind_dispatch_rules` reader does; a previous invocation's observer
cannot be used with a different Invocation object.

One additive regression deliberately passes the mismatched observer
again, confirms its explicit error, then proves that the unchanged
guard refuses on the fresh read even with verified preview coverage,
without any new send or store mutation. The class now has 22 tests.
The prior 21 tests' assertions are unchanged; no stale/unknown
coverage refusal is waived or snapshot synthesized.

Author commands for this correction: `timeout 10 git ls-remote
https://github.com/banodoco/otto.git HEAD` exit 128 (DNS: could not
resolve github.com); no local repository checkout available.
The three requested unittest modules (admission, config, CLI) are
NOT RUN locally for that reason; no successful exit or corrected
runtime result is claimed. Dispatcher owns exact-head and merged-head
execution. Connector verification: branch ref, orchestrator red-run
comment, pinned guard/test/observer/reader and evidence source inspected;
new blobs and additive single-parent commit are verified against the
previous head, and the task branch alone advances without force.
