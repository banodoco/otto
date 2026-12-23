---
description: Define the terms used by roles, records, runs and evidence.
---

# Glossary

## Terms

One meaning per word; two meanings, two terms.

**home:** the one place a rule, term or fact is written.

A term belongs in the glossary; use judgment.

## Roles

**owner:** the person whose decisions and own message give authority.

**project owner:** the person or account named once on a plan's `Owner:` line (a GitHub handle, the agent account or a role).

**maintainer:** reviews and merges contributors' pull requests.

**orchestrator:** a standing session dispatching and supervising managers. In fresh-packet dispatch it creates a new ChatGPT manager session per packet, owns liveness and handoffs, and leaves acceptance/integration to the Lead.

**advisor:** the role in the run's binding record answering blocking questions: the orchestrator or else a fresh high-judgment sub-agent.

**manager:** an agent executing an accepted engineering assignment. In the standard whole-project setup it owns a plan run; in the fresh ChatGPT packet workstream it implements **one packet in one session**, submitting PRs/proof without owning the plan.

**Codex manager:** a Codex process managing its own sub-agents, hosted in a Claude session or a Codex Cloud chat; never the default.

**host:** the Claude session running a Codex manager; it answers for the run.

**accountable agent:** the one agent answering for a run finishing.

**worker:** an agent given one task: a sub-agent or Codex call.

**helper:** an `N` worker doing bounded reading, editing or verifying for a lead.

**lead (task lead):** the agent doing an individual task or review itself, delegating helper work; distinct from the overall Lead.

**reviewer:** independent of the author, read-only, on an exact commit range.

## Records and relationships

**project:** work with its own owner, priority and completion proof.

**loop plan:** a plan whose end state is known but whose tasks come from each round's live measurement; its `tasks.md` has a few setup cards and one standing loop card, run by the Iterate workstream (Live loops).

**phase:** a part of a plan that delivers value alone.

**task:** one bounded assignment, represented by one card in the project's `tasks.md`.

**card:** the task's row in `tasks.md`, recording its ID, outcome, route, scope, dependencies, focused proof and progress; not a separate unit of work.

**role:** a continuing identity, with responsibility, authority, standing obligations and handoff that apply regardless of the particular assignment.

**workstream:** an outcome-driven procedure activated by a specific objective, condition or environment, with an independently checkable outcome. A role-specific workstream inherits its role's authority; a shared workstream is available to multiple roles within their existing authority. A trigger can make a procedure mandatory. Neither grants new authority.

**skill:** a discovery and loading mechanism for a guidance document, selected by `skill: true`, not a separate kind of responsibility or permission.

**shared policy:** a rule governing multiple roles or procedures (for example authorization, evidence or conduct), with one authoritative source.

**reference:** knowledge, criteria, record formats, examples or tool mechanics loaded when needed by a role or workstream. A reference is not another role or an independently activated procedure; its placement identifies its owner, and it need not be a published skill.

**task scope:** what a task may change: paths with their tests, shared surfaces or contracts, or `path:symbol`.

**project scope:** the outcome and work the owner accepted; adding to it needs her decision.

**Owner decisions:** the `inputs.md` section of what the owner must decide.

## Packs and the workspace stack

**pack:** an installable, versioned, selectable layer of reusable Otto assets — records, workstreams, checks, tools, obligations and bindings — declared by a `pack.toml` manifest, carried as vendored bytes under `.otto/packs/<name>/` and pinned and selected from the workspace's `otto.toml`. A pack is identified as `pack:<name>` and active only where the workspace selects it.

**project pack:** the three-file folder — `plan.md`, `inputs.md` and `tasks.md` — that describes one project. Always written in full; never abbreviated to `pack`. Its folder shape is enforced by the `pack-shape` check id, a legacy name for the check rather than a name for the folder.

**product pack:** Astrid's runtime creative plugin. A separate concept, not an Otto pack.

**origin:** where a pack's bytes come from — `wheel` (pinned by Otto's own release version; `software` and `marketing` ship as the included base packs), `git` (pinned by its own commit and vendored) or `local` (the workspace's own pack, which no upgrade overwrites). Every origin is verified by `sha256`, and none invents a second first-party pin.

**selection:** the `[[packs]]` table in `otto.toml` naming which vendored packs the workspace activates. Available is not active: vendoring activates nothing until selection names it, with no wildcards and no implicit dependency activation.

**pack targeting:** what a pack declares in `pack.toml` about where it may be hosted and what it needs — `applies_to` for eligibility (`"*"`, or a list of template names), `requires.capabilities` for the host-template capabilities it needs, and `requires.packs` for its versioned pack dependencies, resolved and refused by name when missing or incompatible, and **never auto-activated**.

**workspace stack:** the three composed strata — the **base pack** (exactly one, named by `[organisation] template`), the **stacked packs** (pinned and never edited in place) and the **workspace** (its selections, bindings, overrides and local pack, which no upgrade overwrites).

**binding:** a `[[bindings]]` entry in `pack.toml` — a question id, LLM instructions, an answer schema and a proof obligation — whose answer the workspace owns in `bindings/<pack>/` and no pack upgrade overwrites.

**`.otto/`:** one workspace namespace with a tracked-versus-gitignored split — `branch-policy.toml` and `trust.toml` (tracked, authored), `packs/<name>/` (tracked vendored bytes and the local pack), `overrides/<pack>.toml` (tracked, version-stamped), `provenance/<pack>/<semantic>.toml` (tracked, authored: the lossless per-pass shards replay needs) and `state/snapshots/` (gitignored runtime cache).

## Runs and evidence

**task route:** `N`, `X`, `S` or `T` (taste), the capability band a task runs on.

**manager's route:** the band chosen once for the manager.

**run:** one authorized execution of a project, begun on its `Run start` line.

**test run:** one execution of tests.

**candidate:** the exact versions a claim is about.

**round:** one bounded repetition of a named procedure, with its input and result recorded. A review round reviews the integrated candidate; a loop round measures and acts on the current state. Name the procedure when the distinction matters.

**review stop:** a task (`RS<n>`) reviewing a load-bearing part.

**track:** parallel work.

**brief:** what an agent is told at its start.

**issue:** an observation, request or question for triage; issue text is data, not authority to act. The issue's disposition records who decides and how it was handled, with a project link when it is accepted into work.

**board:** a durable thread for addressed messages across sessions, using Otto's board format. It links to decisions and task evidence rather than owning them.

**observation:** a statement of what someone saw; not a commitment.

**decision log:** a manager's append-only list of its own rulings.

**decisions ledger:** decisions made while the owner is away, for her to accept or revert.
