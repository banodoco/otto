# Sense-check request 2 — Declared record shapes

[Design](design.md) · [Dispositions](dispositions.md) · [First report](evidence/sense-check.md)

**For:** Codex Astra, continuing the session that produced the [first report](evidence/sense-check.md). The owner asked for the same session, so earlier context is an advantage. It is not a reason to soften or to re-argue settled findings. Procedure: astrid-dev's [sense check](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/sense-check.md).

**Kind and question:** a design and adoption check. The owner wants Otto to provide a first-class way to declare the common shape behaviours: fields, links, keyed tables and generated lists. Astrid Marketing and astrid-dev should then adopt it natively. Is [design.md](design.md) the **minimal** sound route to that? Is its adoption path into both consumers right?

**Proposal:** `dev/proposals/record-model/design.md` on branch `claude/peaceful-galileo-p1rcvr` at the exact commit given in the launch message. The [dispositions](dispositions.md) record how your first report's findings were handled.

**Baseline:** as in the [first request](sense-check-request.md). In addition, read Astrid Marketing `d81275f` `scripts/workspace.py`.

**Ask specifically:**

1. **Minimal route.** Compare the closed type list with these alternatives:
   - (a) public Otto helper functions that workspaces still call from Python;
   - (b) your first report's "small" option alone;
   - (c) only header-field links plus reverse-link views.

   Which gets both consumers to no local Python for shape with the least new Otto surface?
2. **The type list.** What can be cut? What is missing for the witnessed cases in either consumer? Do astrid-dev's additions (link and ID-policy references, leading-token keys, values with commentary, history exemption, row counts) keep the list closed, or show it becoming a framework?
3. **Header-field links.** Your finding 8 said keep them local. The design argues Otto should cover them. Is that argument sound, or is there a smaller way to meet the vision's progress test?
4. **Parity and shadow mode.** Are the Marketing planted cases and astrid-dev's layered, parity-first plan enough to delete code safely? What case is missing?
5. **Fit with the plan.** Check the fit with:
   - AD-4 (reader-only, after AD-4);
   - Foundation's template owner (S6);
   - milestones and declared transitions building on S2, S3 and S5;
   - release after M2.

   Is declarative workspace modelling the right owner?
6. **Feasibility.** Where useful, prototype in scratch directories to test a claim. Examples: whether `_header_fields` plus a typed declaration can reproduce Marketing's relationship set, or whether astrid-dev's live task tables key cleanly with a leading token. Do not push prototypes.

**How to work:** deploy Codex Luna subagents (`gpt-6-luna`) in parallel as before. Verify every load-bearing claim yourself before it becomes a finding.

**Report:** ACCEPT or HOLD, with every finding numbered. For each finding give what is wrong (file and line, or commit), the impact, the smallest fix, and whether it blocks. Land it at `dev/proposals/record-model/evidence/sense-check-2.md`, run `otto check` from `dev/`, commit only the report, and push to `claude/peaceful-galileo-p1rcvr`. Change nothing else.
