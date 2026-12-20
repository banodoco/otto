# What belongs in a role's correspondence

[Plan](plan.md) · [First turn](first-turn.md) · [Implementation references](evidence/coverage.md)

This is the proposed behaviour for a reader. The examples describe outputs and decisions. They introduce no new command, file format or durable record.

## Start with an assignment

Resolve one workspace and governing scope at an identified revision, then one role in that scope. Qualify the view by run. A template defines a role, the assignment fills it, an actor holds it for a generation and a host may observe a session. Show the sources and times separately. An absent observation means **unknown**. Only an authoritative absence means **vacant**. Conflicting holders prevent targeting either one.

1. Find the role's own or explicitly shared board and the parent or peer boards required by the selected reporting lines. Check read permission before fetching. Follow only declared relationships and selected subscriptions. A viewer cannot learn private board names or counts through an aggregate.
2. Start from the accepted logical binding and root. Traverse reciprocal issue-body continuations for the same repository, run and logical board. Deduplicate shared board reads within the same credential and trust scope. Preserve per-recipient classification. Stop on a gap, cycle, fork, bound or identity mismatch.
3. Reconcile open items from the complete relevant history or an equivalent verified snapshot plus subsequent events. Include questions older than the last check-in, tail or scan cursor. A complete chain and an incomplete set of assigned boards still mean partial coverage.
4. Return the reader's work first, their unanswered outgoing requests next and subscribed reports last. Within each group show urgent exceptions first, then oldest open item, then stable identity to break ties. Show one row per obligation, expandable to the original exchange. Offer filters by scope, role, direction, type, unresolved state, urgency and time **after** resolving the thread. A filtered empty view must identify its filters and coverage.

The first version can take trusted bindings directly from the caller. A declared board without a current wake route remains readable within policy. If no parent or shared board is needed, its absence is harmless. If one is required but missing, show the gap and the role that maintains the binding. Do not query every issue to guess.

## One exchange, one accountable answer

Use workspace, run, logical board and opening message ID for correspondence identity, preserving the original native reference and provenance. Use the existing event reference and evidence mapping for dispatch. Never infer that two IDs from different systems coincide. Add the addressed role and any exact session constraint to identify the obligation. A receipt belongs to a delivery attempt, never to the question as a whole.

| Evidence | Display and next action |
| --- | --- |
| Ordinary addressed REQUEST | Show it immediately in the recipient's needs-reply list and the sender's waiting list. One opening, two views. A broadcast informs readers. Require separate addressed asks when independent decisions are needed. |
| STATUS, observed delivery, ACK if configured, work in progress | Show progress without clearing the ask. A delivery receipt proves only the corresponding transport fact. A missing reply proves no host failure. |
| Ordinary answer | Use the workspace health settings and exact matching rules. Defaults accept DECISION or DONE directed back to the original asker in the same run with the right reply ID and session constraints. Show answered, with any linked work still open. |
| Dispatch ask or fault | Use the accepted scope signal and its resolution. An apparent answer without verified cause, actor and required evidence cannot clear it. A typed fault takes repair or authorised disposition. A typed ask takes answer, withdrawal or supersession. |
| Withdrawal, correction or replacement | Preserve the original and append an explicit reference. For dispatch, only the authorised opening role can withdraw or supersede. Supersession references a distinct verified open ask in scope. For ordinary mail use the configured supersession predicate. |
| Decline or blocker | Show the reason, next responsible role and next trigger. Only an allowed disposition clears the question. A refusal may settle permission while the actual blocker remains. |
| Late, edited, missing or conflicting evidence | Preserve any last verified state with a warning. Exclude disputed content from actionable results. If the required provenance cannot be established, say what cannot be verified. |

**Precedence matters.** A DECISION may match the health reader's reply rules yet fail dispatch validation. When the source is a guarded thread, display the dispatch result. If the dispatch reader rejects it or its coverage is missing, show the discrepancy for reconciliation. Never retry it as ordinary mail. For a plain board avoid invoking dispatch or requiring task records. A short-window Lead digest may draw attention to a message but cannot close it.

### Trace a handoff

| Observation | Role-addressed question | Exact session instruction |
| --- | --- | --- |
| Root 90 carries the original. Session A is current. | Role owes one reply. | A alone is addressed. |
| Segment 91 continues 90. A posts STATUS. | Same obligation and evidence link. | Still waiting on A. |
| Session B takes over with a verified new generation. | Show the question to B. Recheck current authority before any response. | Show as handoff needed to entitled readers. Never retarget, replay or silently drop A's instruction. |
| A late reply arrives after replacement. | Keep historical evidence. Check authority at the event and distinguish an earlier valid answer from a stale post. | Preserve exact matching for the historical thread. A historical answer cannot authorise B to act. |
| The governing run or repository changes. | Require an approved predecessor reference and a disposition for each outstanding item. | Retain the old address. Reissue under the new authority only if needed. |

Closing a full issue leaves the logical board alive. An archived board retains readable history under access policy. A closed or retired assignment permits no fresh action through that assignment. Direct GitHub links cannot redirect a new native comment. Surface late posts on an old segment for reconciliation when observed. Never rewrite their origin.

## One board per continuing scope

A board exists only where a role holds continuing accountability. Resolve it from the sender's scope, never from a title, the last poster or the nearest issue number.

| Scope | Board | Lifetime |
| --- | --- | --- |
| Chairman | One across the portfolio, distinct from personal owner intake | Never; portfolio |
| Initiative Lead | One durable board per workspace | The scope retires |
| Release Lead | One per active release, only when two or more releases run concurrently | The release ships |
| Lane Orchestrator | One per active lane | The lane retires |

A bounded worker or bounded plan manager reads and posts on its assigned lane or project board and owns none of its own. A reader that finds no board for a scope invents none: it names the scope that maintains the binding and shows the gap. A retired scope's board is closed, not reused, and its history stays readable under access policy.

## From reading to a response

Before adding any declaration, try resolving **report**, **ask** and **exception** through existing relationships. If two permitted recipients remain, the smallest useful template choice specifies the relative recipient and destination for that purpose. Reuse existing type names, forms, escalation policy and schedule. For example, an editor's approval question goes to the campaign approver on the campaign board, while a rights incident goes to the responsible rights lead. A template that lacks either line cannot invent one from free text. Reject unknown forms, ambiguous overrides, self-escalation and cycles. Preview changed destinations on a pin upgrade.

A later composer can present a draft with destination, recipient constraint, type, reply reference, evidence and required fields. Re-resolve the binding, active generation, writable tail and authority before sending. If any fact changed, invalidate the preview. Use existing guarded transitions or checked board posts. Reconcile unknown outcomes with the same stable ID before retrying. Never advance delivery state through a read, retry under a fresh ID or post to two boards to increase visibility.

**Check-in example.** One own-board report might read “Waiting on the captions ruling since delivery-1. Preview tests passed. Manager can finish packaging. Lead decides release at the next review. Read through 91/103, parent unavailable.” Include the workspace's required activity, cursor and evidence fields in the actual form. Derive counts from covered sources, leaving impact and recommendation to the agent. A brief no-change line suffices at the agreed cadence. Bounded workers report milestones.

**Exception example.** If the same transport fault affects two projects, retain both evidence links under one fault reference and route it once to the responsible machinery owner. Escalate again only for a material change or an explicit follow-up rule. Track the original, target and outstanding decision, and stop if a proposed hop revisits a recipient for that same decision. Use the existing runtime's deduplication and timing. Silence alone cannot turn a report into an urgent owner notification.
