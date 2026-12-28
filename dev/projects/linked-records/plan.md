# Linked records and conversations

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-linked-records; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Linked records and conversations

**Goal:** Let a person or agent follow a claim in an outline, issue or board to the exact conversation and revision behind it, see later corrections, and contribute through the same rules in GitHub, Otto and Hub.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD

**Waiting on:** Lead design review and placement, then agreement on the delivery scope and review allowance.

## Outcome and scope

Try this on a review. From the line “12 blockers” in a brief, open the correction, see the earlier count, jump to the precise task lines reviewed and find the current verdict. A reader should be able to do that in GitHub with ordinary links. Otto should answer “what else relied on that earlier count?” and offer to amend just the affected sentence. No one should have to maintain a list of backlinks, and correcting a number must leave a HOLD intact.

The same tools should let someone keep an undated recollection in their own words, add a later qualification, and draw on both in two different outlines. Neither an issue per sentence nor an invented life story should be the price of capture.

### Where the project ends

This project owns how to recover and contribute context, including which revision a sentence relied on, what corrected it and whose judgement can change the conclusion. [Composable record operations](../composable-record-operations/plan.md) owns the public way to propose and validate an edit. It has a separate test with an outside author. Share one design review and one set of examples. Allow read-only linking to proceed while the write contract is settled.

When a correction arrives, show the authorised briefs that still rely on the earlier statement. Let the owner amend the sentence, retain it as historical evidence or leave the question open. Save any resulting decision with that brief. Derive the affected list from citations. A correction alone cannot change a verdict, open a task or overwrite another author’s account.

### What gets stored

- **Record.** Give something its own address when it needs independent retrieval, discussion, ownership or a lifecycle. Use a GitHub issue when a durable thread is useful, a Markdown record when the value is its authored structure, and a contribution to an existing thread for a detail that belongs there. A board can host many conversations. An outline selects and orders evidence. The same source can inform many outlines.
- **Post.** Treat an opening and a comment as contributions with the same readable content and provenance. Preserve their actual location and capabilities. A post has one home, at most one explicit reply target and any number of references. A reply points to one conversational parent. One authenticated check-in can explicitly acknowledge several other messages. Resolve each through existing board IDs and leave the underlying requests open until individually disposed of. A citation in another brief points to it without joining the exchange. Promoting a comment into a new topic keeps a link to the original and its author.
- **Meaning.** A workspace declares the kinds it needs through the existing shape and template machinery. Keep record kind, optional purpose of a post, topic labels, lifecycle and author authority separate. For instance, an open topic can remain unresolved without becoming a task. A plain comment needs no type. Add a purpose only where it changes a real view or validation. Keep existing typed board messages and their validation. A label, quote or plausible-looking header grants no authority.
- **Reference.** Store the assertion once at its source. Use existing relation rows for declared record relationships. For prose, test one readable convention such as “Corrects [the earlier count](https://github.com/banodoco/astrid-dev/issues/5678#issuecomment-8011504107)” followed by the reason. Preserve ordinary links as mentions. An explicit correction names the precise claim affected and can coexist with disagreement. Derive incoming links from visible sources. Never manufacture a reverse comment or infer a decision from the latest post.

### The interaction to design and test

Start with the same four user actions everywhere. Names below describe a proposed interaction, subject to the [design challenge](inputs.md#planning-evidence).

| Intent | In GitHub | In the CLI, agent tools and Hub |
| --- | --- | --- |
| Find and inspect | Paste a URL, use `#N` locally or `owner/repo#N` across repositories. | Resolve text or a pasted link in the active workspace. Show the matched title, exact source, kind, audience and freshness. Disambiguate collisions. |
| Cite | Use a comment permalink, PR, commit or file link. Choose a moving document/heading for navigation or a full commit and line range for evidence. | A single picker or formatter offers “follow latest” and “pin what I saw”. Preview the ordinary Markdown and its destination before insertion. Flag an audience mismatch before sharing. |
| Follow context | Read the sentence, source, reply and named corrections independently. | Show incoming and outgoing links with a short reason, then expand selectively. Return sources, revisions, coverage, truncation and uncertainty with a bounded, cycle-safe answer. A stale snapshot cannot establish that nothing else exists. |
| Contribute | Add a comment, edit an outline, or open a topic with a source link. | Ask whether the writer wants to reply, cite here or start a topic only when ambiguous. Preview the actual diff or addressed message and any side effects. Submit via the existing checked writer. Keep a workflow transition a separate explicit action. |

Use the [shared tool contract](../composable-record-operations/tooling.md). Show **Cite here**, **Reply** or **Start topic** when relevant. Bind the open document, expose only missing inputs and show the audience and exact effect. Reuse board commands and public reads. Keep one discovery path for CLI help, agent actions and Hub. A person pasting a GitHub link should never need to learn a second identifier syntax. Manual edits in GitHub must round-trip on the next authorised refresh, including older untyped comments.

## Existing work and decision

Extend Otto's existing identities, relationships, provenance and checked writers. The new work connects precise contributions and file revisions to those records and exposes a shared interaction across clients. [Inputs](inputs.md#source-identities) identifies the modules, adjacent projects and alternatives. Follow [Otto’s technical philosophy](../../technical-philosophy.md). Put workspace-specific behaviour in packs. Keep GitHub and authored files canonical. No global ontology, automatic rewrites of history, additional service or database migration is proposed.

## Sequence and readiness

1. DeepSeek traces prior art and actual consumer paths. Opus 5.6 independently tests both proposals from the perspective of a workspace author and a person using GitHub, including deletion of unnecessary surfaces. Resolve the findings and establish placement with the Lead. This is planning work.
2. On authorisation, prove one read-only journey on fixed inputs in Otto dev. Freeze the smallest interoperable examples. Coordinate shared module ownership before touching CLI or write paths.
3. Start write design against the accepted operations examples. Use CO-3 and CO-8 for isolated integration and CO-7 for publication. Add guarded creation and amendment through the same declared operations, test full journeys on candidate consumers and publish through normal release channels. Adopt the released version in each affected repository, verify on its normal entry point and retire duplicate behaviour.

[Tasks](tasks.md) sets out the joins and proof. This queued record confers no launch, merge, spend or cross-workspace authority.

## Interfaces and handoff

- **Identity and time.** Retain Otto record identity and distinguish repository identity, issue number, comment identity, board message ID and revision. Preserve alias history on moves. A comment URL identifies an editable post. For evidence, retain its observed revision or digest and retrieval time under the source's retention rules. Mark changed or unavailable content explicitly. Keep time experienced, time recorded and time revised distinct, allowing approximate or unknown dates.
- **One result across clients.** Define versioned examples of a resolved target, visible links, coverage, proposed effect and refusal. CLI text and JSON, agent calls, Hub previews and generated views consume the same operations. Run identical cases against all adapters, including a manual GitHub edit followed by refresh. Expose allowed kinds and relations from the workspace definition. Reuse these examples in help, generated guidance and checks.
- **Reads and writes.** Refresh through the existing authorised read boundary. Resolve, render and check offline from pinned inputs. Recheck audience on every hop and on export. Hide even private titles, counts and existence from unauthorised viewers. Never feed untrusted post text into control handling. Check actor, destination and expected revision again at apply. Reconcile ambiguous sends by operation identity. A stale preview requires a new diff. Reading, quoting or linking cannot wake a role, claim work, resolve correspondence or close an issue.
- **Portability.** Rebuild the index from source. Replay the same records, post placements, replies, typed links and source aliases through a second in-memory adapter with different storage keys. Compare visible answers and refusals after round-trip. This tests a future PostgreSQL move without committing to a storage engine or creating a second writer.

## Completion

A fresh reader can reproduce the review and private-fragment journeys, trace each claim both ways within their scope, see what is incomplete and safely amend one source. A conflicting edit, inaccessible target, fabricated board message and ambiguous retry each produce the expected refusal or reconciliation. Rebuilding the index reproduces the visible answers without duplicate delivery. A new pack action appears across the CLI, agent and Hub through the shared description alone. Each shows equivalent changes, blocks the same invalid write and resolves the same pending or completed receipt.

Show the shipped Otto revision, consumer changes, live entry-point evidence, rollback and old-path disposition for every affected repository. Keep restricted evidence with its owner. A released library or a successful demo in Otto alone leaves the project open.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
