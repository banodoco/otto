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

## Round 2 — sustained HOLD disposition (11 December 2026)

Same author, same conversation and reservation; GPT-6.2, Extra High
confirmed by dispatcher ACK [7626835873](https://github.com/banodoco/otto/issues/177#issuecomment-7626835873).
Round base `5d6217372b476da36c875324b38d4ca121045f2e`, following
[review report 9f92bfb0](https://github.com/banodoco/otto/blob/9f92bfb0d6a976fceacca803de2cfa2e243f4939/dev/projects/task-dispatch-and-flow/evidence/td-2b-guard-review.md),
Lead DECISION [7626258825](https://github.com/banodoco/otto/issues/174#issuecomment-7626258825)
and GO [7626506050](https://github.com/banodoco/otto/issues/177#issuecomment-7626506050).
Author ACK 7627023917. Scope is exactly the original three paths plus
`otto/dispatch_ports.py` solely for the trusted fresh factory.
The old exact head was green (52 admission, 20 config, 17 CLI and source
check in dispatcher proof, orchestrator 7624593680) but review HOLD
identified three source gaps. That proof is not proof of this new head.

### Current consumer interface (supersedes the earlier interface notes)

- The existing `bind_dispatch_rules` registered state reader returns
  its ordinary `snapshot` / `dispatch` facts plus `dispatch_ports`
  (the trusted invocation-local DispatchPorts). Its same factory constructs
  a fresh HBPort/reader and capacity observer for the supplied Invocation.
  `DispatchPorts.fresh_for(invocation)` rejects a missing factory, a
  returned identical ports/observe callable or an identifiable reused
  HB reader. The guard calls it inside the TaskRef lock, even if passed
  the ports already used for preview. Both original coverage passes
  remain, including matching source, task history, board frontiers and
  durable receipt/store observations; no direct network/cache bypass
  or second state reader.
- Use public `release_event_id(snapshot.scope.workspace,
  snapshot.identity.run, task, expected_attempt)` for the event_id of
  either release or transfer. The deterministic managed event/operation
  identity is namespaced by canonical workspace/TaskRef and exact
  run/attempt (not branch/head, release mode, reason or caller).
  Use the existing checked HB post preparation and SendSpec for that
  identity. Same arguments to `guard.verify_release` / `verify_transfer`
  as above; the supplied ports must carry their trusted factory.
- On successful validation the guard registers the marker in the existing
  inode-anchored TaskRef operation index **before** the caller's first
  effect under the same lock. This is linkage only, not a second receipt
  store or a new projected custody state. The original safe-send store
  is the only receipt authority. `guard.observe_releases(task, snapshot)`
  exposes its indexed receipts/resolution. No new release/transfer or
  ordinary claim/resume may proceed past unresolved linked intents.
  Absent/unreadable journal receipt, absent attempt history, mismatched
  visible event or missing linkage for an observed managed release /
  derivable existing receipt refuses. An orphaned link before any journal
  row is unknown and requires reconciliation, not automatic repair.
  Only exact confirmed original visible RELEASE, or definitive HB
  `ready` no-effect evidence, resolves the fence. The latter permits
  fresh revalidation of the original immutable SendSpec only, not new
  bytes or another marker. Pending/attempted/confirmed-but-unobserved
  receipts never permit a second first POST. Reconcile the original
  checked effect via the existing safe-send API. A later legitimate
  attempt has a distinct operation identity even at the same head.
  If earlier run/attempt history cannot be verified, refuse instead of
  guessing that an indexed release has resolved.
- The common custody verification also requires the inverse exact link
  for a current managed chatless reservation, distinguished by the
  existing task-namespaced `chatless-<hash>-<nonce>` event identity.
  Its matching indexed receipt must be confirmed and resolve against
  the exact observed event. The old forward checks are retained;
  an external historical reservation without the managed namespace
  still relies on authoritative event/stop evidence, not invented
  safe-send receipts. The release namespace is likewise reserved
  for the new canonical release identity.

TD-3 consumes the public API, supplies the registered invocation/ports
and exact prepared effect, holds the guard through application, and
reconciles the same operation. It does not duplicate this index, invent
new IDs, call guard-private helpers, or fabricate an unheld snapshot.
The earlier text delegating stable identity to TD-3 and describing
held verification as purely read-only is superseded by this bounded
guard-owned linkage. No changes to the typed event schema, shared
reader/reducer, projection, boards, safe-send, or TD-3.

### Focused regressions for the sustained findings

`tests/test_dispatch_admission.py` adds four cases (56 expected tests
total, including the 52 on 5d62173). The old test setup is adjusted to
use the canonical managed release event ID and the existing registered
fresh factory; the previous mismatch regression deliberately returns a
wrong-invocation observer from a fresh board-reader factory. The original
30 tests/Rig source is unchanged apart from additional imports. Connector
comparison finds all 52 prior test selectors and all 243 earlier assertion
lines retained; the original single-release notes assertion remains and
the successive-attempt case additionally checks cumulative preserved notes.

1. `test_registered_factory_renews_already_used_preview_ports`: real
   named `bind_dispatch_rules` registration, real ConditionalBoardReader
   / HBPort with disposable fake provider, preview uses and memoizes its
   ports; change relevant board frontier with unchanged stores, show
   those same ports are stale, then both guarded release and transfer
   obtain new reader instances and refuse stale plan. A newly observed
   current frontier verifies. Existing independent stale-board/observer
   tests remain.
2. `test_release_intent_survives_restart_and_later_attempt_is_distinct`:
   refuse an alternative ID even before first effect, verify the gap
   between index linkage and HB receipt is not free, attempt actual
   safe-send, exit the guard/restart, discover the unresolved intent,
   refuse different-marker release/transfer and same-marker retry,
   refuse a real resume-waiting state through ordinary verification,
   and refuse a claim after board-visible release before receipt
   confirmation. Reconcile only the original operation, then ordinary
   admission of a distinct later attempt and a release at the same
   branch/head. Check actual sends, store bytes, new attempt identity,
   notes and charge.
3. `test_managed_chatless_inverse_link_required_but_historical_event_allowed`:
   real indexed chatless reservation and confirmed original receipt;
   simulate loss of its link while keeping receipt and anchored index,
   restart, refuse release and transfer without new effects or pool
   mutation; restore exact fixture linkage and release normally. Also
   release an externally evidenced non-managed historical role attempt,
   without fabricating a reservation receipt.
4. `test_release_definite_no_effect_retries_only_original_checked_operation`:
   HB definitive no-effect survives restart, changed release bytes
   refuse, exact original immutable operation can retry only with
   fresh full revalidation and then reconcile. No alternate operation
   identity.

All four are authored tests, not asserted runtime successes.

### Author proof availability

| Command / check | Result |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | actually attempted locally; exit 128 (Could not resolve host github.com) |
| exact base public archive download | attempted; download tool denied unviewed URL, web open returned inaccessible, retry denied; no local archive or checkout |
| `python3 -m unittest discover -s tests -p test_dispatch_admission.py` (includes the four focused regressions) | NOT RUN on this candidate; no checkout |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN |
| `python3 -m unittest discover -s tests -p test_cli.py` | NOT RUN |
| holder, state/event, view, queue, known-red modules and `otto check` in dev/ | NOT RUN |

Connector get_repo, exact task ref, Lead decision, GO, review report,
current board, pinned capacity/ports/board reader/reader registration/
safe-send/types/config and test source, and candidate blobs inspected.
Candidate static check: all 52 original selectors and all 243 original
assertion lines retained, original Rig/test bodies outside HeldCustodyGuardCases
identical, no trailing whitespace in the three Python blobs. No local
green result or independently executed focused proof claimed.

**Claims left:** dispatcher runs all four focused regressions and full
required modules/check on exact new head and merged-project-head candidate;
one fresh independent cumulative review must ACCEPT before merge.
TD-3 remains held under its existing reservation until separate GO.
No additional card, PR, merge, tick, production mutation, rebase or
force-push, no astrid-dev command.
