# OC-6 · Rehearse discovery and recovery

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Source comparison](coverage.md) · [First turn](../first-turn.md) · [OC-3 evidence](oc-3.md)

**21 December 2026.** Implements the rehearsal of [OC-6](../tasks.md): two
disposable workspaces on recorded pins -- one **with** dispatch and one
**without** -- replayed through the landed OC-3/OC-4 readers, with the six
acceptance cases of [`tasks.md:32-45`](../tasks.md#acceptance-cases-for-oc-6),
a cold/warm comparison and the removal/rollback check. No effects, no live
sends, no `tasks.md`/`rounds.md` edits.

## The two disposable workspaces

Both workspaces are real `TemporaryDirectory` trees; each case is driven only
from the actor's own entry point (`otto board outstanding` / `resolve_line`),
never from a judge-supplied issue number.

| Workspace | Recorded pin | Dispatch snapshot | Carries |
| --- | --- | --- | --- |
| **D** (dev) | `otto-dev@ba84fc5` | yes (accepted, in `dispatch.json`) | the exact-session delivery ask, a guarded thread |
| **C** (campaign) | `banodoco/astrid-marketing@ff9a8107951c5619404c9fd6dac80c02191f2b08` | none | the shared campaign approval |

Workspace D additionally materialises `tasks.md` and `permissions.json`; the
shared durable delivery journal is one `OTTO_BOARD_SEND_STORE` SQLite file
outside both workspaces, as a real deployment shares it across every writer.
Neither workspace is written to: the rehearsal supplies synthetic board
contents as data and runs the landed readers over them, exactly as an incoming
holder runs `otto board outstanding` / `resolve_line`. Cases live in
`tests/test_oc6_rehearsal.py`.

## How the rehearsal runs

The transport is a scripted GitHub REST board chain (`FakeGitHub`) whose
`(endpoint, etag) -> FetchResult` callable is the exact `ConditionalBoardReader`
seam. It serves issue JSON and comment pages for a verified continuation chain
(segment `90` -> `92`, linked both ways), returns an ETag per endpoint, and
answers a conditional GET with `304` when the caller's cached ETag matches. A
denied (`403`) or missing (`404`) segment, a short/incomplete page and a broken
continuation are real transport failures the reader surfaces -- never an empty
board. Cases drive `collect_from_board` (OC-3/HB-2a read) and `outstanding`
(OC-3 view) / `resolve_line` (OC-4), not a pure in-memory call.

## Cold vs warm reads and request accounting

Measured over the D chain (root `90`, successor `92`) at the branch head
(`test_cold_and_warm_reads_agree_and_account_for_every_request`):

| Read | Requests | Cache hits (304) | Cache misses (200) | Per source |
| --- | --- | --- | --- | --- |
| Cold (empty cache) | 4 | 0 | 4 | 1 request per endpoint |
| Warm (same scoped cache) | 4 | 4 | 0 | 1 request per endpoint |

Per-endpoint requests are identical between cold and warm: `/issues/90`,
`/issues/92`, `/issues/90/comments?page=1`, `/issues/92/comments?page=1` --
one each. The warm command revalidates every source conditionally (`304`) and
downloads no body again, so the extra network read is one conditional GET per
source, per trust scope. The cached body is scoped to the credential context:
a reader under a different scope (`ctx-other`) re-fetches with `200`, never
reusing another scope's cached body
(`test_the_conditional_cache_is_scoped_to_the_credential_context`). Both reads
return identical `(group, message_id, root_ref)` triples and identical counts.

## Acceptance-case observations

| # | Situation | Required observation | Rehearsal result |
| --- | --- | --- | --- |
| 1 | Old decision request outside the digest window, new STATUS on the successor | One pending question, current destination and original link; the decision owner is identifiable | Ask on segment 90 survives a segment-92 STATUS and segment-92 noise: one `needs-reply` row, `next_actor`=lead, `root_ref`=`.../issues/90#issuecomment-101`; the STATUS does not close it and nothing is mirrored |
| 2 | Campaign approval shared by two projects | Correct campaign and recipient, exact answer found, publication still separately governed | `approve` resolves to `approver`/`campaign-a` and `approver`/`campaign-b` independently; the exact DECISION discharges the ask while the other campaign's decision is excluded by run; `publish` is refused (publication is a separate action) |
| 3 | Role replacement during an outstanding exact delivery | Role mail visible once, exact instruction held for handoff, conflicting holder diagnosed | Over the reader: role-addressed mail (`delivery-6`) and exact-delivery mail (`delivery-5`) are each returned exactly once -- never lost, never duplicated; the exact one carries `exact session lead-1; confirm handoff to lead-2`, a second conflicting holder (`lead-9`) is diagnosed by name, and the role-addressed one is not |
| 4 | Denied parent board, partial page or broken continuation | Results qualified by coverage and a recovery step | Driven through `ConditionalBoardReader`/`read_board`: a denied parent `403` is a named `BoardReadError` that advances no cursor; a broken continuation (`does not verify`) and a short page (`incomplete`) refuse rather than truncate; the recovery step is the reader's own refusal (`parent-board=88`), the readable row is still returned under `coverage=partial`, and no hidden source body leaks |
| 5 | Reply appears complete in health but fails guarded verification | Discrepancy shown, original unsettled, evidence owner named | Workspace D (guarded, `state: open`) records one discrepancy and keeps the ask open, naming `authority=dispatch-lead`; workspace C (no dispatch, nothing guards the ask) discharges it -- the deliberate contrast, read over the same board |
| 6 | Remove optional policy and summary | Repeat baseline read: unchanged native links, permissions, task state, delivery journal | Removing the declared line leaves the derived resolution identical (`via=derived`); removing the optional `sources` leaves the same rows, the same `root_ref` and the same `counts`; the workspace `tasks.md`/`permissions.json` and the shared `OTTO_BOARD_SEND_STORE` journal are byte-identical after the reads; cold and warm reads agree on `(group, message_id, root_ref)` |

Failure modes checked and not observed: an issue number supplied by the judge
(cases are driven only from the recorded board contents and bindings), an
all-clear over an unread source (case 4), ordinary mail clearing a guarded ask
(case 5 in D), rollback rebuilding authority or moving comments (case 6), and
cross-scope reuse of a cached body (warm-read accounting).

## Reproduce

~~~sh
python3 -m unittest tests.test_oc6_rehearsal
python3 -m unittest tests.test_correspondence
~~~

## Blinded actor rehearsal (R finding 5)

The independent review held OC-6 on "discovery and reversal remain unproved".
Two gaps are now closed at source.

**Blinded cold read.** `otto agent-test checkout --blinded --artifact-boundary
projects/organisational-communication/evidence` exports the candidate into an
independent repository (export commit `df9252e`) and withholds the case files,
run sheets and the declared evidence subtree (verified absent). One fresh
read-only session, started from `otto agent-test prompt oc-reader-rehearsal`
alone, read the outstanding mail through the role's own entry point, kept the
exact-session obligation open, refused the successor STATUS and the off-session
DECISION as answers, and named the original link -- OC-6 acceptance case 1's
required observation, without its two failure modes. An independent judge
checked every Expect and Must-not line against the checkout and returned
`VERDICT: pass`. Record: [`agent-tests/runs/2026-12-21-oc-reader-rehearsal.md`](../../../agent-tests/runs/2026-12-21-oc-reader-rehearsal.md)
(`history://OcActor`, `history://OcJudge`).

**Genuine summary-disabled baseline.** The workspace now materialises the
selected template the OC-4 reader consults (`templates/campaign/README.md`),
and the reversal test reads the native OC-3/HB-2a board through the pinned
entry point, removes the optional template, and repeats
(`test_disabling_the_optional_view_leaves_native_facts_untouched`). The native
links and obligations, the workspace `tasks.md` and `permissions.json` and the
shared `OTTO_BOARD_SEND_STORE` journal are byte-identical with the optional
view present and removed.

## Limits

This is an offline simulation over synthetic recorded pins and a scripted REST
transport; it does not run the dispatcher, fetch a denied board itself, install
a workspace template or grant a send. The reader versions are the landed
`otto/boards.py`, `otto/correspondence.py` and `otto/health.py` at this branch
head; the pins are the recorded values in the table above and are not
re-fetched. The request counts are the synthetic transport's own counts, not
live GitHub traffic. Any false closure or unauthorised action blocks adoption;
none was observed. The [existing consumer shadow and reversal
rules](../../agent-hosts-and-boards/evidence/hb-9-shadow-plan.md) are preserved.
