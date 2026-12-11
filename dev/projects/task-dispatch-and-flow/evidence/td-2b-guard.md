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

## Round 3 — held acceptance and terminal closure (11 December 2026)

Same holder, author, conversation, reservation and route X, GPT-6.2,
Extra High per dispatcher ACK 7631807922 (author cannot independently
inspect the picker). The accepted release/transfer slice is on main
(PR #279, b8e2e2c); its task branch at 6e7c27c remains untouched.
TD-3 stop 7629350924 identified a distinct upstream acceptance gap.
Lead routing 7629664684, original GO 7629904621, corrected GO
[7630730597](https://github.com/banodoco/otto/issues/177#issuecomment-7630730597)
and operative clarification 7631029594 authorize this bounded round.
Author ACK 7631861131. Exact base `644ed0c734cc918f8766391bdab82d97f133c175`;
new branch `task/task-dispatch-and-flow/TD-2b-guard-acceptance`. Current
main 3bb2e87 is records-only; merged-head proof incorporates it under
the dispatcher. No restart/rebase and no change to TD-3.

### Public acceptance/closure boundary

The existing registered `dispatch_ports` / `fresh_for(invocation)`
factory already suffices; no change to dispatch_ports.py is necessary.
The guard now exposes `acceptance_event_id(workspace, run, task, attempt)`,
`PromotionTarget`, `TaskGuard.verify_acceptance` and its read-only
`TaskGuard.observe_acceptances`. The ID is deterministic and distinct
from release and chatless reservation identities. TD-3 prepares the
existing checked typed MERGED payload/body/SendSpec using that ID,
including a stable exact `verified_closure_receipt` reference and
selected repository heads. The reference is not evidence until the
registered closure rule verifies it. No new board form or schema field.

The caller supplies the same expected snapshot, relevant pools, holder,
attempt, payload, spec, body, board, sender, invocation and trusted
ports as held release. Acceptance additionally takes the complete
selected `promotions` (one `PromotionTarget(repository, branch,
expected_head, head)` per required proof repository, including verified
no-op heads), and `readback(invocation, target, acceptance_event_id)`.
TD-3 owns the actual proof/holder-chain/forward-head/residual-claim
gates and all-effect preflight before the first promotion, and the
workspace's registered non-forced expected-current-ref effect and
its exact reconciliation. There is no generic Git effect, new reader
registration, network transport, send store, or synthesized merge.
The readback is the trusted registered effect's read-only result
adapter, never a CLI-supplied receipt or a guessed string head.

The readback returns DT's existing `ConfirmedResult` with
`operation_id=target.operation_id(event_id)`,
`payload_digest=target.payload_digest(event_id)`,
`target_identity=target.target_identity`,
`values=target.result_values(outcome)` and the actual nonempty verified
evidence. The helpers define the required exact identity/value binding;
they are not themselves a proof or an effect. Only a trusted readback
of the actual registered operation can return this result.
`outcome="confirmed"` means the exact selected ref is confirmed;
`"no-effect"` means the exact expected old ref and definitive no-effect
of the operation have both been established by that adapter. A missing
result, failed lookup, or uncertain in-flight update is `None`, not
no-effect. A confirmed no-op may have expected_head == head.
The caller must not promote if the returned permission is absent.

Under the same active TaskRef guard:
- `verify_acceptance(..., promotions=targets, readback=readback)`
  checks exact current open held proof, ActorKey and attempt,
  reservation and proof identity, all shared custody coverage including
  relevant stores/revisions/receipts/frontiers and a fresh authoritative
  read under the guard. It validates the exact prepared MERGED event,
  proof cause, sender and authority and the selected repository set.
  It records the immutable plan and exact observed progress without
  applying any effect or closing custody.
- `verify_acceptance(..., promote=repository)` repeats the same checks
  and all exact readbacks; returns `promotion_to_apply` only for that
  specific target with definitive no-effect, recording that intent
  before the first effect. If that target is already confirmed, the
  permission is None. A missing/uncertain ref result prevents a further
  first effect. Known confirmed progress is durable; the next invocation
  rereads rather than trusting a cached or asserted success. A changed
  plan, closure body or proof cannot replace the original acceptance.
- `verify_acceptance(..., close=True)` revalidates the same held proof
  and exact plan and all current promotion results. It requires *every*
  selected ref confirmed, then runs the existing prospective typed
  event/terminal-closure and declared move verification; only then
  records the closure intent before returning `closure_to_post=True`.
  The dry-run result is discarded, never substituted for authoritative
  task state. The caller holds the guard through its exact checked HB
  effect. A closure intent already recorded is reconciliation-only
  except for the exact immutable SendSpec with HB definitive ready/
  no-effect, after complete fresh verification.
- `observe_acceptances(task, expected_snapshot, invocation=invocation,
  ports=ports, relevant_pools=pools)` renews the registered board reader
  under the guard and checks exact expected source/task/history, relevant
  pool/receipt and frontier coverage. This is read-only recovery, never
  permission to apply a new first effect. A lost MERGED response is
  reconciled using HB's existing original safe-send operation, not a
  new marker. The returned intent is resolved only when all durable
  ref confirmations, exact accepted original MERGED, and its exact
  confirmed HB receipt agree. If the board already exposes the verified
  MERGED before the local send journal confirms, the unchanged reader
  may project terminal state; the guard's acceptance fence remains
  unresolved and the command must not report successful acceptance,
  tick or issue another first effect. No reader/projection change is
  made. Re-observe after HB confirmation; TD-3 uses this result, not a
  caller's invented terminal/unheld snapshot. Historical externally
  evidenced terminal records remain the reader's existing responsibility.

The guard uses the existing inode-anchored `task-operations.sqlite3`
index. Its existing link table gains the canonical acceptance marker;
a plan/progress table in that *same database* is added lazily on the
first fully authorized acceptance write, atomically with the link.
Old index files without any acceptance links remain readable; reads
never provision/migrate/reset the store. A missing/foreign plan or
link, malformed progress, missing attempt/proof history or unlinked
managed closure receipt refuses. The plan binds workspace/run/task/
attempt, holder, original proof/reservation evidence, exact selected
ref targets, original MERGED body and SendSpec binding and closure
reference. It retains authorized promotion identities, confirmed
readbacks and whether closure was authorized. It is not a second
send journal: HB's original safe-send record is read directly and is
the only post receipt authority. Every other custody path sees an
unresolved acceptance as a fence; only revalidation of that exact
acceptance may continue it. The guard records no fictitious release.
Accepted release/transfer verification after the fresh-read comparison
is byte-identical; their fresh read has been extracted into a common
private guard helper with the same comparisons. TD-3 calls public
methods only. No dispatch_ports.py, reader, projection, event/types,
safe-send, boards, contract or TD-3 edit.

### Round-3 focused proof inventory

All 56 previously accepted tests (including the original 52 referenced
in the GO) and their bodies/assertions are unchanged; the test module
adds imports and an independent AcceptanceGuardCases class with a
disposable trusted fake ref-effect venue and real local custody index,
shared typed reader and HB safe-send journal. Fourteen new test methods,
70 expected admission tests total:

- `test_exact_held_proof_acceptance_registers_intent_without_ending_custody`;
  exact holder/attempt, durable immutable plan, no premature effect,
  custody/charge/store unchanged, release and transfer fenced.
- `test_acceptance_wrong_holder`, `test_acceptance_wrong_attempt`,
  `test_acceptance_stale_store_revision`,
  `test_acceptance_unknown_pool_coverage`,
  `test_acceptance_unknown_board_coverage`,
  `test_acceptance_revalidates_previously_used_ports_under_guard`,
  `test_acceptance_unresolved_worker_receipt`,
  `test_acceptance_refuses_an_unverified_promotion_readback`:
  separate refusal conditions, no extra sends or pool mutations;
  previously memoized HB ports cannot hide a new frontier.
- `test_acceptance_merging_post_unknown_survives_restart_and_reconciles_exactly_once`:
  persist closure authorization before HB send, fence even the
  pre-receipt gap, lose response, exit/restart, discover same attempted
  safe-send receipt and refuse same/different marker and competing
  release/transfer; actual visible MERGED is still not journal-confirmed;
  refuse stale recovery snapshot and reconcile exact original POST once.
- `test_partial_multi_repo_promotion_keeps_custody_until_last_exact_result`:
  authorize both exact selected refs, first confirmed and second unknown,
  restart with durable first confirmation and second intent, refuse
  closure/unknown ref retry and competing custody moves, recover definitive
  no-effect, reject altered plan, first ref no-op and second same
  expected-ref effect, closure only when both current readbacks confirm.
  Actual sends and pool bytes checked; no forced update or rollback.
- `test_acceptance_intent_blocks_resume_in_its_own_current_history`:
  real current resume-waiting observation cannot ignore partial intent.
- `test_acceptance_missing_durable_link_is_unknown_not_free_custody`:
  missing inverse link while plan remains, restart; no new effect.
- `test_acceptance_requires_registered_terminal_closure_evidence`:
  ref confirmation cannot bypass the existing closure rule.

The existing 56 tests including release/transfer regressions are
authored and previously passed on the accepted base, not asserted
green on this candidate. All fourteen additional tests are authored,
not asserted executed. The dispatcher owns exact and merged-head
runtime proof and independent cumulative review.

### Author commands and proof availability

| Command / check | Result |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | exit 128 (Could not resolve host github.com) |
| `python3 -m unittest discover -s tests -p test_dispatch_admission.py` | NOT RUN — connector-only, no reachable checkout |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN |
| `python3 -m unittest discover -s tests -p test_cli.py` | NOT RUN |
| holder, state/event, view, queue, known-red modules and `otto check` in dev/ | NOT RUN |

Connector get_repo, exact commit and old/new/main ref checks, GO, Lead
clarification, board, exact base guard/ports/state/typed event/effect/
receipt source, contract, fixtures and tests read. New branch cut from
full authorized base. Static candidate comparison preserves all 56
previous selectors, all original test bodies/fixtures (only imports
and new class differ), and release verification after fresh read.
No trailing whitespace in candidate Python blobs. Exact ancestry and
three-file scope verified before non-force update; old ref unchanged.
No local or hosted green run claimed, no adjacent edit, no PR, merge,
tick, force-push, astrid-dev command, live effect or TD-3 change.

**Claims left:** dispatcher runs all fourteen focused tests plus all
prior accepted tests and required neighbouring modules and source/
pinned `otto check` on exact and merged head; one fresh independent
cumulative review ACCEPT before merge. TD-3's actual registered
proof gates, effect preflight/readback composition, and successful
terminal reporting are its separate GO; R retains integrated join proof.
TD-3 stays stopped meanwhile.

## Round 3 continuation — exact prepared-request recovery (11 December 2026)

Same author, holder transitions-dispatch-TD-2b-guard, conversation and
reservation, route X (GPT-6.2, Extra High as assigned; picker not
independently inspectable). Lead [7632815950](https://github.com/banodoco/otto/issues/177#issuecomment-7632815950),
operative continuation GO [7632957153](https://github.com/banodoco/otto/issues/177#issuecomment-7632957153),
author ACK 7633327842, independent HOLD report
[bbb256dc](https://github.com/banodoco/otto/blob/bbb256dcc6cb14f860abef7d6ae55f76f4c0a341/dev/projects/task-dispatch-and-flow/evidence/td-2b-guard-review-3.md).
Exact continuation base `4e1d5b4d1124ba0e545a4c9d4dab71e26e9e69f8` on the same
`task/task-dispatch-and-flow/TD-2b-guard-acceptance` branch; original
commit and prior release/transfer branch retained. Main at GO is
4b569fd5c6adadea06e66164f805c4b4fd104973, for dispatcher merged-head
proof. Prior exact and merged-head proof (70 admission, config 20,
CLI 17, neighbouring modules, source/pinned checks) was green per
dispatcher 7632571827, not a result of this continuation.

### The only blocking finding

The previously verified durable intent retained digests, but not the
original prepared MERGED request. A partly confirmed promotion or a
lost post response cannot rely on a caller retaining its original
effect, arguments, or reconstructing current-default routing.

The immutable acceptance plan in the existing anchored TaskRef index
now includes `request`: original full checked board body (including
its header and exact original message body), all public SendSpec
fields (including Destination), and canonical original sender key.
`request_digest` binds those retained fields; the original separate
`body_digest` and `spec_digest`, canonical attempt marker and
safe-send content digest checks are retained. The immutable comparison
includes the stored request as well as the existing plan. Nothing in
the index is a second send receipt. HB's original safe-send store
alone establishes whether the post was attempted or confirmed.

The accepted HB preparation serializes a canonical BoardMessage
header, preserving its message body unchanged. Initial acceptance
therefore verifies parse/format equality of the supplied original
body before recording the request, in addition to the existing typed,
authority, holder, plan and digest checks. On every subsequent
acceptance observation the record is decoded via the existing HB
parser and shared typed wire-form validator. The round-trip equality
and original body, spec and content digests must still match. The
record's run, task, attempt, marker, closure reference, held subject
and selected heads must match that exact decoded request. An existing
HB row must have the exact same SendSpec, and an observed MERGED
must have the exact original body as well as the already required
digest, native/event identity and receipt. Missing request/record
or changed content fails closed; old digest-only intent records
are not silently reconstructed or repaired.

### Public recovery handoff to TD-3

Under the existing active TaskRef guard, with a fresh expected
snapshot and trusted invocation-local ports, a new caller may use:

```python
recovered = guard.recover_acceptance(
    task, snapshot, attempt=expected_attempt, invocation=invocation,
    ports=ports, relevant_pools=pools)
effect = ports.prepare_board_post(
    recovered.board, recovered.message, recovered.sender)
```

The recovery entry uses the same registered fresh reader and locked
acceptance observation/coverage checks. It captures the current
registered board bindings used by that reader once. It requires the
exact original attempt, a unique current trusted board for the
stored native target/run, and the original sender re-resolved by
canonical key, original envelope and public poster identity. It
does not reconstruct a new default recipient or reply-to from
the current card. It returns an immutable RecoveredAcceptanceRequest:
original `body`, `spec`, validated typed `payload`, parsed
`message` with its exact original envelope/body, fresh `board` and
`sender`, original canonical `holder`, `promotions` reconstructed
from the durable selected plan, and the original `intent` status.
HB's checked prepare port can build a new effect from the exact
BoardMessage; it does not rerender typed JSON or reconstruct from
a hash. No ports/reader factory change is needed.

This is read-only request recovery, not an effect permission.
The caller still supplies the existing trusted exact ref readback,
preflight, and proof gates, and calls verify_acceptance with those
recovered original fields and fresh snapshot/ports. Only its
`promotion_to_apply` / `closure_to_post` authorizations permit a
first effect, with the guard held through application. If an
existing HB receipt is attempted/confirmed, reconciliation is
of that same exact operation through the existing HB/safe-send
effect. Mere absence of a journal row or visible board event is
never permission for a first post after closure authorization.
The existing fence and no-effect/partial-progress policies are
unchanged. Recovery of an already visible original MERGED is
still unresolved until the exact HB receipt confirms. No new
send store, second reader, generated different event, direct
provider bypass, resume overload, or TD-3 change.

The review's non-blocking abandonment/disposition finding is
explicitly outside this GO. No retirement, deletion or new
no-effect escape path is implemented. An otherwise stranded
intent still awaits the existing operator decision.

### Focused fresh-caller proof

All 70 prior tests and fixtures, including lost-post and partial
promotion assertions, are **byte-identical**. New independent
AcceptanceRequestRecoveryCases adds four methods (74 expected
admission tests total), with actual local custody/index and
safe-send stores and the existing fake external ref/board seams:

- `test_partial_promotion_recovers_nondefault_exact_request_without_caller_memory`:
  an original caller prepares a checked MERGED with a non-default
  bound recipient, native proof permalink reply-to and explicit
  native/logical causes. It confirms the first ref and persists
  that confirmation while no HB receipt exists. Its helper frame
  returns only the external fixture handles and one-way digest/
  marker oracles, not the original body/request/effect/args,
  snapshot, ports or invocation. Reopen the store with a new
  invocation and registered ports, recover from the guarded
  durable plan alone, assert both original digests plus content
  digest and exact non-default envelope, prepare a new HB effect,
  and revalidate the exact readbacks. Confirmed first ref is not
  updated again; closure refused until last target confirms.
  One actual checked send, original provider body and confirmed
  native receipt resolve the same intent.
- `test_lost_post_recovered_request_reconciles_original_provider_bytes_after_restart`:
  first caller confirms both targets and sends the exact original
  checked effect, losing the response. The fake external provider
  independently persists the actual received body on send, initially
  hidden from the board reader; this is disposable test-provider
  state, not a production send store or recovery input. The original
  caller frame exits. Fresh store/invocation/ports recover the exact
  original from the index. First-effect requests remain refused;
  the new checked effect's attempted-receipt lookup fails while
  the post is hidden, no second first send. Reveal the provider's
  already-retained original, assert byte equality, recover even
  after visible terminal projection, reconcile original marker,
  content/binding digests, native ID, URL and safe-send attempt.
  No repeated confirmed-target update or extra first POST.
- `test_recovery_refuses_missing_record_or_request_and_changed_body_or_spec`:
  separate missing row, missing request, changed valid routing
  body and changed spec subtests. For the changed variants even
  recomputing the newly added request digest cannot bypass the
  original separate digest checks. Restart and public recovery
  refuse; no new effects, pool mutation or custody loss.
- `test_recovered_request_changed_to_another_checked_envelope_is_refused`:
  recover the exact original, prepare another valid recipient
  envelope with the same marker and changed body/spec, refuse
  immutable-plan revalidation and recover the original again.

The test helper never supplies the original request to the
recovering caller; even the fake provider's delayed post is not
read by that caller to reconstruct the request. The digest
oracles are assertions only. The original 70 test bodies and
all earlier fixture definitions are unmodified. Connector
comparison also verifies release/transfer public methods and
release reducer/validation identical, and acceptance fence
logic after immutable comparison byte-identical.

### Author proof availability

| Command / check | Result |
| --- | --- |
| `timeout 10 git ls-remote https://github.com/banodoco/otto.git HEAD` | actually attempted; exit 128 (Could not resolve host github.com) |
| `python3 -m unittest discover -s tests -p test_dispatch_admission.py` | NOT RUN on this candidate; no reachable checkout (includes all four new and 70 previous tests) |
| `python3 -m unittest discover -s tests -p test_dispatch_config.py` | NOT RUN |
| `python3 -m unittest discover -s tests -p test_cli.py` | NOT RUN |
| holder/state/event/view/queue/known-red modules and `otto check` in dev/ | NOT RUN |

Connector get_repo; exact branch, base and main refs; Lead/GO,
HOLD report, exact prior guard, HB/typed reader, public send
and checked preparation source and fixture reads; static
comparison (70 original methods/fixtures byte-identical, 74
selectors total, unchanged release/transfer methods and
acceptance fence), zero trailing whitespace in candidate Python
files; exact parent and path-scope comparison and non-forced
same-branch update/readback. No local or hosted green result
claimed. No dispatch_ports.py change required; only capacity,
admission tests and this evidence differ. No new branch, rewrite,
PR, merge, tick, live effects, astrid-dev command or TD-3 edit.

**Claims left:** dispatcher runs all four focused cases and all
previous admission and neighbouring prescribed modules and
source/pinned checks on exact and current-main-merged head,
then one fresh independent cumulative review ACCEPT before
merge. TD-3 remains stopped, with test-166 ruling 7631518079
noted for its own separate resume GO; that work is not included.
