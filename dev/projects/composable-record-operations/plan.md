# Composable record operations

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-composable-record-operations; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Composable record operations

**Goal:** A workspace or pack author can build a new workflow from declared records and relations, preview its exact effects and commit safely without adding code to Otto or knowing how the records are stored.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD

**Waiting on:** Joint planning challenge with [Linked records](../linked-records/plan.md), Lead placement and agreement on the delivery allowance.

## Outcome and scope

A studio declares that a brief has at most one selected take. The action “choose take B” replaces A with B. Show that change to the user. Reject adding B alongside A before touching the document. An archive can allow many sources for a chapter by changing the declaration alone. A reviewer can create a finding and cite an existing record in one proposal.

These workflows should work through the same public interface. An independent author should be able to ship the studio example without importing Otto internals, writing a Markdown table editor or maintaining a local copy of the validation rules. [Linked records](../linked-records/plan.md) owns how a person follows, interprets and contributes to a conversation. This project owns the smaller reusable edit contract.

### How tools stay aligned

A selected pack declares an action once. The CLI, agent and Hub discover it from the workspace, bind the current record and ask for the missing inputs. They present one validated proposal and recover the same receipt. An author adding an action should never have to patch three clients. [Tool interaction and acceptance cases](tooling.md) traces **Choose take** and **Cite memory** from discovery to readback.

### Proposed author experience

The following is illustrative. Prefer an existing operation wherever the [tests](inputs.md#distinguishing-cases) can prove it sufficient.

```python
edit = workspace.propose("choose-take", request_id=request_id)
edit.unlink(brief, "selected-take", take_a)
edit.link(brief, "selected-take", take_b)
preview = edit.plan()
```

A client displays the proposed difference, affected sources, warnings, external effects and any refusal. A trusted host commits the approved proposal through Otto's existing apply boundary. The caller cannot grant itself permission by supplying a role string.

- **Read.** Resolve one stable reference, query a declared kind or view, follow visible relationships. Return immutable source revisions and coverage. Keep the logical identity separate from filenames, issue numbers and database keys. Resolve old aliases after a move.
- **Compose.** Try create, amend, link and unlink as plain, versioned data. Let a new record be referenced within its proposal. Preserve the difference between clearing a field and omitting it. Use declared transitions for archive, approvals and other changes of state. Reject any operation with no demonstrated use.
- **Plan.** Evaluate guards and validate the resulting records and relationships together. Validate the final state of a replacement, including an exactly-one rule. Reject dangling references and conflicts without writing. Use the same candidate for preview and commit. A caller submits data, never a writer callback.
- **Apply.** Bind the reviewed proposal to its trusted workspace, affected resources, schema version, observed revisions and actor authority. Recheck all dependencies at commit. A stale dependency needs a fresh preview. Retry of the same intent returns its receipt. A changed payload under the same request ID conflicts. Identical edits in different workspaces must stay independent.
- **Deliver.** Keep local changes and external delivery distinct. Use existing send and reconciliation machinery. If GitHub accepts a post but the response is lost, recover the original receipt or stop with an explicit unknown result. Resume only the missing step. Never promise an atomic commit across GitHub and another store.

## Existing work and decision

Extend [declared shapes](../declared-workspace-shapes/plan.md), [guarded transitions](../declared-transitions/plan.md) and [P2](../p2-decision-and-commit-boundary/plan.md). The [ownership table](inputs.md#source-identities) identifies where each change belongs. No parallel graph, transaction engine, plugin registry, new expression language or permanent service. The delivery scope excludes a production database migration, a fleet-wide document rewrite and direct third-party access to storage.

## Sequence and readiness

[Tasks](tasks.md) starts with the failing examples and a decision on whether a smaller extension suffices. Publish versioned examples and expected refusals after the contract review. That is the earliest useful handoff to LR-4. Read-only linking and research can proceed independently. Build one local write first, then prove portability and outside use. Coordinate shared files and obtain the P2 owner's evidence before any live write. A queued draft grants no authority.

## Interfaces and handoff

The released artifact includes the public declarations and call surface, documented examples, test fixtures runnable by an outside author, compatibility rules and migration guidance for existing operations. Bind each to an immutable Otto revision and the tested pack versions. Extend the existing checks and help so CLI, Hub and agent clients expose the same choices and refusal reasons. Keep storage translation and authority inside trusted implementations.

## Completion

A fresh author implements a studio selection workflow with published primitives alone. Run the same proposals and negative cases against Markdown and a second adapter with different keys. Show one accepted result after a retry, independent workspaces, safe replacement, old aliases, an unchanged private audience and zero writes on an invalid proposal. Demonstrate the [100-project upgrade](inputs.md#distinguishing-cases) and rollback. Link the released version, proof and removed duplicate paths. Consumer rollout is tracked once in [Linked records](../linked-records/tasks.md).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:guards-not-in-the-package | supporting |
