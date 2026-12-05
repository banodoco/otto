# Dispositions — sense check of the record-model proposal

[Proposal](proposal.md) · [Sense check](evidence/sense-check.md) · [Design that follows](design.md)

The [sense check](evidence/sense-check.md) (Codex Astra, verdict HOLD, 12 findings) reviewed [the proposal](proposal.md) at `79f1125c`. The requester verified these load-bearing facts against the source before recording outcomes:

- the AD-1 inventory classifies 119 of 119 `plans/*/tasks.md` as `keep-as-local`;
- the CI-4 ruling was posted at 10:11:59 UTC, before the proposal called it pending;
- Plan 71 has two `R` rows, at lines 22 and 49.

On 5 December 2026 the owner accepted the requester's recommendations below.

| # | Finding | Outcome |
| --- | --- | --- |
| 1 | AD-4 has no first task-table conversion to avoid | **Adopted.** AD-4 stays on its agreed path. The proposal's AD-4 condition is withdrawn. Any later row-format change reuses RD-7's method. |
| 2 | One shared reader does not buy one project | **Adopted.** The three queued projects stay separate. Declarative workspace modelling owns the shared shape contract, and milestones and transitions reference it. |
| 3 | The reader census supports sharing lookup only | **Adopted.** The census is corrected. It is not used as evidence for a universal status or graph identity. |
| 4 | Test the middle option against a real dependency | **Simplified.** Row references are a typed column that resolves owner record, table and key, not graph-wide row records. They are tested first on astrid-dev HP-1 and a milestone prerequisite. "Large" is dropped. |
| 5 | A universal ID column breaks pinned consumers | **Adopted.** Keys are opt-in per table. A leading-token key (today's task reader) is supported. History is exempt. Keys and collisions are previewed before enforcement. |
| 6 | A post ID selects an item; approval belongs to its exact version | **Adopted.** An ID never carries consent. Exact-version approval stays Marketing policy and DT's consent proof. |
| 7 | The Now omission and the piece template need separate decisions | **Adopted.** They are two separate items in the design. The default Now output stays stable through RD-7. |
| 8 | Header bindings and pipeline conformance cover different code | **Split.** *Pipeline:* adopted. Use a separate relation outside the pipeline; no conformance relaxation. *Header bindings:* not adopted as "stays local". The [design](design.md) proposes that Otto covers header-field links, required fields, allowed values and reverse-link views, because the vision promises no local Python for what Otto claims to cover. This needs the second sense check. |
| 9 | Five stale records cannot be fixed by marking five projects running | **Adopted.** The bulk update is struck. Owners reconcile records from accepted transitions and dated evidence within RD-4, RD-6 and RD-7. |
| 10 | A locked file write does not serialize a transition | **Adopted.** No claim of reliable state by transition is made. Conditional writes and partial-operation recovery stay with declared transitions. |
| 11 | Section 4 contains new contract choices | **Adopted.** The design cites the inherited principles and labels its own choices as proposals. Success is measured by retained behaviour, with code counted on both sides. |
| 12 | Two independent decisions can leave the critical path | **Adopted.** The CI-4 point is withdrawn as already ruled. Host wake and board continuation stay with their owners. Guided organisation design may start under its own run decision. |
