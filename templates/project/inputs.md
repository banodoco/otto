# Inputs — Project name

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

A compact record for a new project's decision. A draft may record pending evidence and the next action; do not invent sources or approval.

**Scope decision:** Pending — The owner has not selected an end state. Next: present meaningful alternatives and record the actual decision.

**Prior art:** Pending — Relevant existing work has not been inspected. Next: trace current behavior and record source identities, reuse opportunities and meaningful negative findings.

**Approach:** Pending — The approach has not been selected. Next: compare alternatives and identify the smallest complete approach.

**Challenge:** Pending — Consequence and risk are not yet clear. Next: obtain an independent simplification critique if warranted, or explain why it would add little.

**Taste / UX check:** Pending — No user-visible surface has been judged yet. Next: name the `T` reader for any user-visible or editorial surface, or record that none is needed; state the outcome it must return.

**Proof and limits:** Pending — Acceptance evidence is not yet known. Next: specify observable results, meaningful failure cases and unresolved assumptions.

**Review rounds:** Pending — Recommend a number suited to the work and say why. Next: record the owner's decision.

**Run start:** Pending — No run is authorized. Next: record the actual start decision, scope, accountable session, permissions, limits and advisor if there is one.

**Phase:** Pending — The phase this pack is working in is not yet declared. Next: name it (for example `build` or `credentials`) and advance it when the phase changes, so a decision row can hold that phase.

## Owner decisions

Record each unresolved decision with options and a recommendation, then the date and actual choice when decided. If there are none, write None and retain the heading.

A decision is one top-level `- [ ]` item. It may carry its neutral binding — the actor who must decide, the card, phase or scope it holds (`blocks`) and its `status` — in one leading directive, read the same way for every organisation type:

`[actor: <role>, blocks: <card, phase or scope>, status: <status>] <the decision, its options and recommendation>`

The `blocks` target names one thing, or several separated by `,`: `project:<project>` for the whole scope, `task:<project>/<card>` for one card (`<card>` alone is the same card), or `phase:<phase>` for a phase. A pack declares the phase it is working in with `**Phase:**` above, and a `phase:` target holds while the pack is in that phase, so a hold on a later phase leaves earlier work unblocked. A target in any other namespace, and a `phase:` target while the pack declares no phase, is refused where it is written, named at its file and line.

The actor is one of the declared roles (`worker`, `orchestrator`, `lead`, `chairman`, `owner`). A typed row whose actor binding is missing or unknown is refused, named at its file and line. A row with no directive keeps reading exactly as before, so every existing row works until it is typed.

## Source identities

Before implementation, record the actual source identities, revisions, retained changes, dependencies and intended integration destination. Distinguish historical snapshots from current source.

## References

Link supporting research, review notes and actual decisions where useful. Keep credentials, private logs and machine-specific data out of shared records.
