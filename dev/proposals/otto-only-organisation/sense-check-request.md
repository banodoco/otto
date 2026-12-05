# Sense-check request — An organisation from Otto alone

[Design](design.md) · [Independent map](evidence/independent-map.md)

**For:** Codex Astra, phase 2 of the session that wrote the [independent map](evidence/independent-map.md). Procedure: astrid-dev's [sense check](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/sense-check.md). The owner weighs findings: separate what blocks the goal from refinements, and do not pad.

**Kind and question:** a design and fit check. The owner's goal is in [design.md](design.md#1-the-test): someone can start an organisation that works exactly like astrid-dev, from releases to running agent sessions, using only Otto plus their own product binding, with no file from astrid-dev. Does the design:
- reach that end state;
- put each behaviour at the right abstraction and home;
- fit the running and queued Otto projects?

**Since phase 1:** the owner made decisions O1–O3 (design section 7), narrowed custom-code support to kinds witnessed in two workspaces (section 4), and created the two new projects as queued plans: [organisation templates](../../projects/organisation-templates/plan.md) and [agent hosts and boards](../../projects/agent-hosts-and-boards/plan.md). Check those plans too. The owner's one stated worry: the software development template could become a heavy framework inside a template. Say whether it does, and what to cut.

**Ask specifically:**

1. **Coverage.** Compare the design with your independent map, row by row:
   - Which astrid-dev behaviours does the design miss, misplace or mislabel as product-specific?
   - Which does it pull into Otto that should stay product-specific?
2. **Abstractions.** For releases, the project and task lifecycle, decision-evidence gates and running agents:
   - Is each abstraction stated product-neutrally and correctly?
   - Would a second software organisation actually use it?
   - Test against Otto's own `dev/` workspace as the second witness.
3. **Layers.** The owner has decided (section 7):
   - `otto new` ships empty;
   - Otto offers a catalogue of chosen templates (software development, marketing);
   - auto-merge ships as an Otto effect.

   Within those decisions:
   - Is the mechanism, templates and binding split sound?
   - What exactly should "empty" contain? Compare with Foundation's base roles, workstreams and guidance, which every workspace inherits today. Should those stay in the base or move into the templates?
   - Is there a smaller way to pass the clean-room test?
4. **Custom code.** The owner wants support only for kinds of custom code witnessed in two workspaces; people can still run any code. Check section 4 against all three workspaces: are the witnesses real? Is a kind missing, or a hook proposed with one witness? Is anything in section 5 not expressible through the hooks listed?
5. **Projects.** Check section 6 against the running and queued plans:
   - Do the additions to release-lane delivery, declared workspace shapes and declared transitions fit those projects' scope and timing?
   - Are the two new projects (reference operating model; agent hosts and boards) the right cut?
   - Is the order right?
   - Is anything owned twice or by nobody?
6. **The test.** Is the clean-room rehearsal a sufficient proof? What would it fail to catch?
7. **Owner decisions.** O1 and O3 are decided, and O2 is partly decided; do not re-argue them, but flag any consequence they have that the design misses. Are O2's open part and O4 the real remaining decisions? Are any missing?

**How to work:** you run this review. Deploy Codex Luna subagents (`gpt-6-luna`) in parallel, each on an area you assign. Verify every load-bearing claim yourself before it becomes a finding. Where useful, test a claim in scratch directories; do not push prototypes.

**Report:** ACCEPT or HOLD, with every finding numbered. For each finding give:
- what is wrong (file and line, or commit);
- the impact;
- the smallest fix;
- whether it blocks the goal.

Land it at `dev/proposals/otto-only-organisation/evidence/sense-check.md`. Run `otto check` from `dev/`, commit only the report, and push to `claude/peaceful-galileo-p1rcvr`. Change nothing else.
