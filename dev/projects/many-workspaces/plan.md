# Many workspaces

**Project:** Many workspaces

**Goal:** One person runs about ten Otto workspaces, and other people run their own, without thinking about the mechanism underneath:
- records refer across workspaces;
- one view shows what needs the owner across all of them;
- an upgrade moves every workspace to a new Otto or template version in one pass;
- a stranger can adopt Otto and a template from public documentation alone.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. Size it at MW-1.

**Waiting on:**
- [declared workspace shapes](../declared-workspace-shapes/plan.md) R;
- [organisation templates](../organisation-templates/plan.md) TM-4 (inheritance and upgrade);
- [agent hosts and boards](../agent-hosts-and-boards/plan.md) HB-4 (board health).

## Outcome and scope

1. **Cross-workspace references.**
   - A record or row can refer to a record in another workspace as `<workspace>:<kind>:<id>`, or to a row address there.
   - References are checked against that workspace's pinned snapshot.
   - **Witnesses:**
     - Otto dev's adoption projects refer to astrid-dev plans;
     - Marketing's campaigns refer to astrid-dev releases;
     - consumers pin Otto.
2. **A view across workspaces.** From a declared list of the owner's workspaces, one generated page shows:
   - owner decisions waiting;
   - blocked and active work;
   - quiet sessions and unanswered asks;
   - upcoming dates.

   It reads each workspace's declared states and Now view, and agent hosts and boards' health signals.
3. **Upgrading many workspaces.** A command and an agent workstream move each listed workspace to a new Otto or template version. Each move is its own pull request, with the preview from `otto upgrade`, the checks and a receipt. A failure in one workspace does not block the others.
4. **Public use:**
   - documentation for someone with no context (install, choose a template, bind it, run, upgrade);
   - a versioned declaration schema with migration notes for each breaking change;
   - public publication of the package and the catalogue templates.

**Adoption:** the owner's own workspaces (Otto, astrid-dev, Astrid Marketing and those that follow) are listed and upgraded together.

**The proof:** an agent with only the public documentation stands up a workspace from a template, runs it, and upgrades it.

**Out of scope:**
- the template mechanism itself ([organisation templates](../organisation-templates/plan.md));
- any template's content;
- hosting or permissions for other people's workspaces, which stay theirs;
- any change to the running release.

**Rule for growth:** a cross-workspace feature enters Otto only when two workspace pairs need it.

## Existing work and decision

- **Origin:** owner context on 5 December 2026:
  - about ten workspaces, several of them development workspaces based on the astrid-dev way of working, plus marketing and community management;
  - other people running their own;
  - the aim of not having to think about the mechanism.

  No existing project owned the many-workspaces layer.
- **Builds on:**
  - declared workspace shapes' references and states;
  - organisation templates' inheritance and upgrade;
  - agent hosts and boards' health;
  - release-lane delivery's package publication (`RELEASING.md`).
- **Related issues:**
  - [#44](https://github.com/banodoco/otto/issues/44) and [#32](https://github.com/banodoco/otto/issues/32) (fresh agents' friction in a new workspace, which public documentation must remove);
  - [#38](https://github.com/banodoco/otto/issues/38) (adopting an existing repository).

## Sequence and readiness

1. **MW-1** sets the contracts.
2. **RS1** reviews them.
3. **MW-2 to MW-5** build.
4. **R** reviews, then a release.
5. **MW-6** runs the public-documentation rehearsal.

Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:** declared workspace shapes, organisation templates, and agent hosts and boards.

**Produces:**
- cross-workspace references;
- the view across workspaces;
- the upgrade-all command and workstream;
- public documentation;
- schema versioning;
- an Otto release.

## Completion

- **References:** a reference into another workspace resolves or fails at its line.
- **The view:** the owner sees every listed workspace's waiting decisions and blocked work on one page.
- **Upgrades:** one command upgrades all listed workspaces, each by its own pull request with a receipt.
- **Public use:** an agent using only the public documentation stands up, runs and upgrades a workspace.
