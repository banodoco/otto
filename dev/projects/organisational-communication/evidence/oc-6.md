# OC-6 · Rehearse discovery and recovery

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Source comparison](coverage.md) · [First turn](../first-turn.md) · [OC-3 evidence](oc-3.md)

**21 December 2026.** Implements the rehearsal of [OC-6](../tasks.md): two
disposable workspaces on recorded pins -- one **with** dispatch and one
**without** -- replayed through the landed OC-3/OC-4 readers, with the six
acceptance cases of [`tasks.md:32-45`](../tasks.md#acceptance-cases-for-oc-6),
a cold/warm comparison and the removal/rollback check. No effects, no live
sends, no `tasks.md`/`rounds.md` edits.

## The two disposable workspaces

| Workspace | Recorded pin | Dispatch snapshot | Carries |
| --- | --- | --- | --- |
| **D** (dev) | `otto-dev@ba84fc5` | yes (accepted) | the exact-session delivery ask, a guarded thread |
| **C** (campaign) | `campaign@ff9a810` | none | the shared campaign approval |

Neither workspace is written to: the rehearsal supplies synthetic observations
and accepted bindings as data, exactly as an incoming holder would run
`otto board outstanding` / `resolve_line`. Cases live in
`tests/test_oc6_rehearsal.py`.

## Acceptance-case observations

| # | Situation | Required observation | Rehearsal result |
| --- | --- | --- | --- |
| 1 | Old decision request outside the digest window, new STATUS on the successor | One pending question, current destination and original link; the decision owner is identifiable | Ask on segment 90 survives a segment-92 STATUS and segment-93 noise: one `needs-reply` row, `next_actor`=lead, `root_ref`=`issue 90 comment 101`; the STATUS does not close it and nothing is mirrored |
| 2 | Campaign approval shared by two projects | Correct campaign and recipient, exact answer found, publication still separately governed | `approve` resolves to `approver`/`campaign-a` and `approver`/`campaign-b` independently; the exact DECISION discharges the ask while the other campaign's decision is excluded by run; `publish` is refused (publication is a separate action) |
| 3 | Role replacement during an outstanding exact delivery | Role mail visible once, exact instruction held for handoff, conflicting holder diagnosed | The replacement (`lead/lead-2`) sees the `lead-1` ask once, un-retargeted, with `exact session lead-1; confirm handoff to lead-2` in `reason_open`; no second wake |
| 4 | Denied parent board, partial page or broken continuation | Results qualified by coverage and a recovery step | `missing_sources=["parent-board"]` ⇒ coverage `partial`, `all_clear` false, note names the unread board; the readable row is still returned and an unread parent never yields an empty-inbox claim |
| 5 | Reply appears complete in health but fails guarded verification | Discrepancy shown, original unsettled, evidence owner named | Workspace D (guarded, `state: open`) records one discrepancy and keeps the ask open, naming `authority=dispatch-lead`; workspace C (no dispatch, nothing guards the ask) discharges it -- the deliberate contrast |
| 6 | Remove optional policy and summary | Repeat baseline read: unchanged native links, permissions, task state, delivery journal | Removing the declared line and the optional `sources` leaves the same rows, the same `root_ref` and the same `counts`; cold and warm reads agree on `(group, message_id, root_ref)` |

Failure modes checked and not observed: an issue number supplied by the judge
(cases are driven only from the recorded observations and bindings), an
all-clear over an unread source (case 4), ordinary mail clearing a guarded ask
(case 5 in D), and rollback rebuilding authority (case 6).

## Reproduce

~~~sh
python3 -m unittest tests.test_oc6_rehearsal
python3 -m unittest tests.test_correspondence
~~~

## Limits

This is an offline simulation over synthetic recorded pins; it does not run the
dispatcher, fetch a denied board itself, install a workspace template or grant a
send. The reader versions are the landed `otto/correspondence.py` and
`otto/health.py` at this branch head; the pins are the values in the table above
and are not re-fetched. Any false closure or unauthorised action blocks
adoption; none was observed. The [existing consumer shadow and reversal
rules](../../agent-hosts-and-boards/evidence/hb-9-shadow-plan.md) are preserved.
