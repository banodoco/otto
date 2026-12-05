# Software development template

**Project:** Software development template

**Goal:** A development workspace — Otto's own, astrid-dev, and any new one — runs the astrid-dev way of working from Otto's software development template:
- plans and tasks through claim, evidence-checked close and review;
- releases through freeze, qualification, approval and a Final record;
- contributions through auto-merge.

It needs no file from astrid-dev. A fresh development workspace started from the template alone runs a full cycle.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. The largest piece of the route; size it at SW-1.

**Waiting on:**
- [organisation templates](../organisation-templates/plan.md) TM-3 to TM-5 (the template model, inheritance and guidance links);
- [declared workspace shapes](../declared-workspace-shapes/plan.md) R;
- [declared transitions](../declared-transitions/plan.md)' engine slice.

## Outcome and scope

The template's content, each item only where Otto dev and astrid-dev both use it:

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
   - auto-merge of record-only changes by a verified author, as an Otto effect a workspace switches on, after proof on a disposable venue (owner decision O1);
   - pull request and issue forms;
   - the workflows that call Otto.
6. **Guidance:**
   - **Missing workstreams:** flags, follow-up, backlog triage, incident, measurement, retrospective.
   - **Qualification depth:** the generic parts, including a tiered bar, the served baseline, a known-issue ledger, a freeze rehearsal, a CI hold and a single publisher.
   - **Environment conventions.**
   - **Paid-hardware discipline,** as guidance only.
   - **Vendor-specific text** moves out of core guidance.

**Adoption is part of this project, in order:**
1. **Otto dev:** it replaces `dev/delivery.py` and runs its releases and package publication through the template, which makes it the second witness.
2. **astrid-dev:**
   - the generic parts of `scripts/otto_dev.py`, `release_*.py`, `checks.py`, `check_*.py` and `astrid_dev.py` retire;
   - what remains is the product binding listed in the [design](../../proposals/otto-only-organisation/design.md#5-what-stays-astrids-the-product-binding);
   - this continues [astrid-dev adoption](../astrid-dev-adoption/plan.md) with its default flipped, so that Otto owns a behaviour unless it is Astrid product.
3. **The owner's next development workspace** starts from the template, not from a copy of either.

**The proof** is a clean-room rehearsal: a fresh workspace from the template, with a toy product and no astrid-dev file, runs a full cycle through a release to Final. Any step that needs astrid-dev is a failure.

**Trimming rule:** if Otto's own workspace does not need a piece, it stays out of the template and remains astrid-dev's local code. This keeps the template from becoming astrid-dev's habits under a new name.

**Out of scope:**
- the template mechanism ([organisation templates](../organisation-templates/plan.md));
- running agents ([agent hosts and boards](../agent-hosts-and-boards/plan.md));
- product code: GPU qualification, `runpod-lifecycle`, public feed export;
- any change to the running release.

## Existing work and decision

- **Design and decisions:** the [Otto-only organisation design](../../proposals/otto-only-organisation/design.md) and owner decisions O1 to O3.
- **Origin:** split on 5 December 2026 from [organisation templates](../organisation-templates/plan.md), so the mechanism ships first and this, the largest piece, is sized on its own.
- **Builds on:**
  - [release-lane delivery](../release-lane-delivery/plan.md): templates and procedures;
  - [contribution automation](../contribution-automation/plan.md): intake, review routing, merge;
  - [declared transitions](../declared-transitions/plan.md): the engine.
- **Issues it tackles:**
  - [#65](https://github.com/banodoco/otto/issues/65) (which astrid-dev guidance moves to Otto);
  - [#113](https://github.com/banodoco/otto/issues/113) (a complete evidence-led learning lifecycle);
  - [#47](https://github.com/banodoco/otto/issues/47) (the release procedure, generalised beyond Otto).

## Sequence and readiness

1. **SW-1** cuts the contract to what both witnesses use.
2. **RS1** reviews it.
3. **SW-2 to SW-7** build.
4. **SW-8:** Otto dev adopts.
5. **R** reviews, then a release.
6. **SW-9:** astrid-dev adopts.
7. **SW-10** runs the rehearsal.
8. **SW-11:** the owner's next development workspace starts from the template.

Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- organisation templates' model and inheritance;
- declared workspace shapes;
- declared transitions;
- release-lane delivery;
- contribution automation.

**Produces:**
- the software development template;
- the auto-merge effect;
- the evidence readers;
- an Otto release;
- adoption receipts for Otto dev and astrid-dev;
- the rehearsal record.

## Completion

- `otto new --template software` produces a workspace that passes `otto check` and runs a full cycle through a release to Final.
- Otto dev releases and publishes its package through the template, with no `dev/delivery.py`.
- astrid-dev's remaining local code is only its product binding, each item with its reason.
- The rehearsal passes with no file from astrid-dev.
