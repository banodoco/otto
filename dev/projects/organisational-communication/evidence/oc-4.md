# OC-4 · Resolve only ambiguous lines

[Plan](../plan.md) · [Proposed contract](../contract.md) · [Reader](oc-3.md) · [Source comparison](coverage.md)

**21 December 2026.** Resolves a sender's *purpose* to one relative recipient and
destination against the sender's scope, using the selected relationship and
template readers first. Only a genuine tie consults a declared line, so no
schema, command or file format is added ([contract](../contract.md): *"They
introduce no new command, file format or durable record"*).

## What landed

- `otto/correspondence.py` — `Recipient`, `Line`, `Resolution` and
  `resolve_line(purpose, *, scope, candidates=(), declared=())`. The sender's
  `scope` supplies `role`/`board`, a `roles` table of relative recipient terms
  (`self`, `parent`, `peer:<name>`), a `boards` table of destination rules
  (`own`, `parent`, `campaign`) and `governs`, the boards the sender may address.
  `candidates` are the pairs the relationship and template readers yield for the
  scope; `declared` are optional lines. Nothing posts or reads the network.

Resolution is **derivation-first**: exactly one derived pair resolves from the
relations alone; a declared line is consulted only to break a tie; no pair and
no line returns `None` (prior behaviour). Refusals keep the responsible source:
an unknown relative term, two competing recipients (ambiguity), a line that
escalates to the sender itself (a cycle), a reserved relative term the scope's
tables do not map, an explicit empty `governs`, and a destination outside the
sender's governed boards (authority widening) each raise a
`CorrespondenceError` naming the authored location.

## The two routes (stop condition)

Both routes in [the plan's line table](../plan.md#proposed-communication-lines)
resolve through existing relations, so the schema is left alone:

| Purpose | Relative recipient | Destination rule | Result |
| --- | --- | --- | --- |
| `report` | `parent` (the roster's continuing role) | `own` (the sender's own board) | Derived; no declaration needed. |
| `approve` | `approver` (the campaign's own approver role) | `campaign` (the sender's campaign board) | The same role name resolves per campaign scope. |

## Focused proof (from [tasks.md](../tasks.md#when-to-stop))

| Case | Result |
| --- | --- |
| Two campaigns with the same approver role resolve independently | One declared line resolves to `campaign-a` and `campaign-b` for their own scopes |
| Removing the line restores prior behaviour | No candidate and no line ⇒ `None`; an unambiguous derivation ignores a declared line |
| Ambiguity fails with the responsible source named | Two derived pairs ⇒ refusal naming both authored locations |
| A cycle fails with the responsible source named | `ask` resolving to the sender ⇒ refusal naming the source |
| Widening authority fails with the responsible source named | A destination outside `governs` ⇒ refusal naming the source |
| A reserved relative term the tables do not map is refused | Unmapped `parent` (recipient) and `campaign` (destination) ⇒ refusal naming the source |
| An explicit empty `governs` is refused | `governs: ()` addresses no board, so any destination ⇒ refusal naming the source |

Cases live in `tests/test_correspondence.py::LineResolutionTests`.

## Limits

This is a pure resolver over caller-supplied bindings; the caller still reads
the relationship and template sources and checks read permission. It does not
authenticate a sender, fetch a template, install a workspace or grant a send.
