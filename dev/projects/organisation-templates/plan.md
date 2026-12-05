# Organisation templates

**Project:** Organisation templates

**Goal:** Otto ships empty. A person who wants a complete way of working chooses an organisation template at `otto new`, and gets the whole operating model built only from Otto's mechanism: software development (the astrid-dev way of working, releases included) or marketing (the Astrid Marketing way). Someone can then run an organisation like astrid-dev without any file from astrid-dev.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. This is the largest piece of the [Otto-only organisation](../../proposals/otto-only-organisation/design.md) route. Size it after declared workspace shapes' DS-1 prototype and declared transitions' first slice.

**Waiting on:**
- the independent sense check of the design, which may change this scope;
- the running workspace-delivery release's M2;
- declared workspace shapes (R) and declared transitions (the engine slice).

## Outcome and scope

**The base stays empty.** `otto new` creates a workspace with no operating model. TM-1 settles exactly what "empty" keeps, with the Foundation template owner. The question is whether Foundation's inherited roles and workstreams stay in the base or move into the templates.

**A template catalogue:**
- `otto new --template <name>` adds a whole operating model: declarations, guidance, forms, workflows, setup script and settings.
- Any part can be overridden by declaration, or left out.
- Template content enters Otto only when two workspaces use it.

**The software development template** carries what astrid-dev built by hand:
1. **Lifecycle commands,** as declared transitions with built-in guards:
   - `project new / ready / claim / complete / move`;
   - `task claim / close`;
   - `review start / verdict`.

   It also defines what "ready" means.
2. **Evidence readers** behind a GitHub source:
   - a CI run result;
   - merge ancestry;
   - a tree match;
   - ready-proof parsing;
   - a record citing a run as evidence.
3. **Decision-evidence gates.** One check type: "when record X changes in way Y, the pull request shows evidence Z". It covers completion, gap boundaries and planning evidence, plus the review-round budget.
4. **The release model:**
   - Draft → Final, with the Final record immutable;
   - freeze of generated sections;
   - a publication-payload slot checked by a named local function. Otto's own is its package tag and wheel; Astrid's is its App/Agent/Runtime tuple;
   - carry and move;
   - issue-ledger refresh and freeze;
   - branch allocation and verification;
   - owner approval on the exact head;
   - fix-release numbering;
   - direct release → project membership and packaged delivery guards, if [release-lane delivery](../release-lane-delivery/plan.md) hands them on.
5. **Contribution:**
   - auto-merge of record-only changes by a verified author, as an Otto effect a workspace switches on, after proof on a disposable venue (owner decision, 5 December 2026);
   - pull request and issue forms;
   - the workflows that call Otto.
6. **Guidance:**
   - **Missing workstreams:** sense check, flags, follow-up, backlog triage, incident, measurement, retrospective.
   - **Qualification depth:** the generic parts, including a tiered bar, the served baseline, a known-issue ledger, a freeze rehearsal, a CI hold and a single publisher.
   - **Environment conventions.**
   - **Paid-hardware discipline,** as guidance only.

**The marketing template** is taken from Astrid Marketing's declarations and guidance once it has adopted declared workspace shapes (DS-9).

**Adoption is part of this project:**
- **Otto dev first.** It replaces `dev/delivery.py` and runs its own releases and package publication through the template. That makes it the second witness.
- **astrid-dev.** Retire the generic parts of `scripts/otto_dev.py`, `release_*.py`, `checks.py`, `check_*.py` and `astrid_dev.py`. What remains is the product binding listed in the [design](../../proposals/otto-only-organisation/design.md#5-what-stays-astrids-the-product-binding).
- **Astrid Marketing** confirms the marketing template reproduces it.

**The proof** is a clean-room rehearsal:
- a fresh workspace from the software development template, with a toy product and no astrid-dev files, runs a full cycle through a release to Final;
- a fresh marketing workspace runs one production.

Any step that needs astrid-dev or Astrid Marketing is a failure.

**Out of scope:**
- mechanism owned by [declared workspace shapes](../declared-workspace-shapes/plan.md) and [declared transitions](../declared-transitions/plan.md);
- running agents ([agent hosts and boards](../agent-hosts-and-boards/plan.md));
- product code: GPU qualification, `runpod-lifecycle`, public feed export;
- any change to the running release.

**Rule for growth:** custom code that only one workspace uses stays that workspace's code on Otto's public API.

## Existing work and decision

- **Design and decisions:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md) and its owner decisions O1 to O3 (auto-merge ships, Otto ships empty, templates are chosen).
- **Builds on:**
  - [release-lane delivery](../release-lane-delivery/plan.md): templates and procedures;
  - [contribution automation](../contribution-automation/plan.md): intake, review routing, merge;
  - [complete workspace foundation](../complete-workspace-foundation/plan.md): roles, workstreams, settings.
- **[astrid-dev adoption](../astrid-dev-adoption/plan.md)** moves astrid-dev onto the running release. This project continues it for the templates, with astrid-dev adoption's default flipped: Otto owns a behaviour unless it is Astrid product.
- **Issues it tackles:**
  - [#65](https://github.com/banodoco/otto/issues/65) (which astrid-dev guidance moves to Otto);
  - [#27](https://github.com/banodoco/otto/issues/27) (core guidance diverging from astrid-dev's overlay);
  - [#113](https://github.com/banodoco/otto/issues/113) (a complete evidence-led learning lifecycle);
  - [#46](https://github.com/banodoco/otto/issues/46) (the starter's pin and CI check, settled in TM-1).
- **Related:** [#44](https://github.com/banodoco/otto/issues/44) and [#32](https://github.com/banodoco/otto/issues/32) (starter friction), [#108](https://github.com/banodoco/otto/issues/108) (roles without a fixed hierarchy: templates must not impose one), [#47](https://github.com/banodoco/otto/issues/47) (release procedure).

## Sequence and readiness

1. **TM-1** settles the empty base, the catalogue mechanism and the rehearsal fixture with the Foundation template owner.
2. **RS1** reviews it.
3. **TM-2** builds the catalogue.
4. **TM-3 to TM-8** build the software development template on declared workspace shapes and declared transitions.
5. **TM-9** builds the marketing template.
6. **TM-10:** Otto dev adopts.
7. **R** reviews, then a release.
8. **TM-11:** astrid-dev adopts.
9. **TM-12** runs the clean-room rehearsals.

Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- declared workspace shapes' declarations, named local functions and public API;
- declared transitions' engine and declaration bodies;
- release-lane delivery's templates and procedures;
- contribution automation's intake and merge.

**Produces:**
- the template catalogue and both templates;
- the auto-merge effect;
- the evidence readers;
- an Otto release;
- adoption receipts for Otto dev and astrid-dev;
- the clean-room rehearsal record.

[Agent hosts and boards](../agent-hosts-and-boards/plan.md) supplies running agents; both templates name it as a recommended part.

## Completion

- `otto new` with no template creates an empty workspace.
- `otto new --template software` and `--template marketing` each produce a workspace that passes `otto check` and runs its cycle.
- **Otto dev** runs its releases and package publication through the software development template, with no `dev/delivery.py`.
- **astrid-dev's** remaining local code is only the product binding, each item with its reason.
- **The rehearsals** pass with no file from astrid-dev or Astrid Marketing.
