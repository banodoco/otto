# Operating layer — the organising decision for the foundation

Workspaces orchestrator, 2 December 2026. The owner asked for this design on 2 December, accepted its central change, and handed it to this project as its organising decision (decision [D-operating-layer](../inputs.md#owner-decisions)). An independent critic reviewed the first draft against the source: [review](operating-layer-review.md), ACCEPT WITH CHANGES. This version includes those changes. No guidance has moved yet.

## The problem and its parent idea

Otto and astrid-dev sort agent guidance by one question: *is this owned by one role, or shared?* Role-owned material went into roles and their workstream folders. Everything shared went into the **run contract**: `guidance/run-contract.md` in Otto, and an overlay of about the same size in astrid-dev. It now holds laws, tunable settings, triggered procedures, role duties and reference mechanics, all in one page. The owner called it a smorgasbord.

**Parent idea:** several sources govern one run, and each answers a different question. A role answers *what is mine to do and decide*. A workstream answers *what happens when this is triggered*. The accepted brief answers *what this run chose*, within the owner's go. Safety, proof and permission rules hold whatever a brief says. Nothing today says this once, so precedence is restated, case by case, across roles, workstreams and both contracts. That is also how Otto and astrid-dev drifted apart ([#66](https://github.com/banodoco/otto/issues/66)).

## The structure

| Kind | Answers | Home | Owned by |
|---|---|---|---|
| Principles | why the system is shaped this way | `guidance/principles.md` | Otto; a workspace overlay keeps its own failures and examples |
| **Operating contract** | which source wins; the few laws; who decides what | `guidance/operating-contract.md`, one short page that replaces the run contract | Otto; a workspace may add local laws, never weaken Otto's |
| **Settings** | the current value of a tunable choice | `guidance/settings.md`, one anchored entry each | Otto defaults; a workspace page overrides values by the same anchor |
| Roles | who you are, what you decide, what you hand over | `roles/<role>.md` | Otto generic roles; workspace roles |
| Workstreams | what to do when triggered, with a checkable outcome | `roles/<role>/` or `shared/workstreams/`, with an optional `parent` | Otto generic; workspace local |
| References | facts, definitions, forms, tool mechanics | beside their owner, or a named shared reference home | either layer |

- **The operating contract** has three parts: precedence (above, in one statement), the laws, and the authority table ("who decides what"). It links to every setting and workstream it governs, and copies none of them. A law is something every holder of an assignment obeys: authority for scope and publication, evidence for the exact claim, work from commits, never weaken a check. Each law links to the principle behind it rather than restating it.
- **No base role.** A base role would gain a role identity, required role sections and a place in role discovery only to deliver common reading. Every role links the operating contract once instead.
- **Settings start as a page, not a data file.** Each entry has a stable heading, its value, a one-line meaning and the rule or failure behind it. A value moves to configuration only when a check, a view or a declared transition actually reads it, and moves with that reader. Keep settings distinct even when they look alike. For example, astrid-dev's "nudge at two hours, act at three" is a different setting from its board report's "quiet at two hours, stale at 24".
- **References stay references.** These include the glossary, domain map, pipeline overview, release provenance, record forms, run templates, the board mailbox tool and host mechanics. Each sits beside the procedure that owns it, or in a named shared home. The test is not that the run contract dissolves with nothing left over. Every *decision* in it reaches one home, and supporting material sits beside its owner.

## The role folder

```
agent/
  start.md                      front door: route by situation
  operating-contract.md         workspace overlay only if it has local laws
  settings.md                   workspace values, by Otto's anchors
  roles/
    leader.md                   Responsibility · Authority · Responsibilities · Handoff, plus generated
    leader/
      lane-orchestrators.md     a workstream only this role runs
      lane-orchestrators/       references owned by that workstream (forms, examples)
  shared/
    workstreams/
      coordination.md           a parent workstream: owns the shared protocol
      check-in.md               parent: coordination
      release.md                parent of scope, move and qualify
      release/sources.md        a reference owned by release
    references/                 glossary, domains, pipeline, environments/
```

This uses Otto's existing discovery rule: a role's direct folder members are its workstreams, and anything deeper is a reference ([documents.py](https://github.com/banodoco/otto/blob/598f66be/otto/skills/documents.py#L83)).

- **A role page is short.** Its authored sections are Otto's required four: Responsibility, Authority (what it alone decides), Responsibilities and Handoff. Three generated sections follow:
  - **your workstreams:** the role's own, plus shared ones, grouped by parent;
  - **also binds you:** operating-contract clauses and shared workstreams whose `applies_to` names this role;
  - **settings you use:** settings whose `applies_to` names this role.
- **A role folder holds only** the workstreams that this role alone runs, and below each, the references that workstream owns. It holds no laws, no settings, no shared procedures and no copies.
- **Promotion rule:** when a second role starts running a workstream, it moves to `shared/workstreams/` in one change, and every link is updated. A role-owned workstream may still declare a shared `parent`.
- **Hosts.** A workstream for a host keeps its triggered steps, for example "start a manager in the Codex app". Tool names, arguments and limits go in `shared/references/environments/`.

## Links between the parts

| Link | Declared by | Generated |
|---|---|---|
| role → operating contract | one authored link in every role | — |
| child → parent workstream | `parent: <id>` in the child's front matter | the parent's child list; grouping on role pages and in `otto workstreams` |
| item → role | optional `applies_to: <role ids>`, beside each clause or setting, or in a workstream's front matter | "also binds you" and "settings you use" on the role page |
| text → setting or clause | an ordinary link to its stable anchor | — |

- **Ownership comes from the folder.** `applies_to` is only for shared items that deserve a particular role's attention, never "all".
- **Conditions stay in the text.** A condition such as "in a lane" or "the Qualifier" stays in the owning text. The Qualifier is a manager on a qualification plan, not a separate role.
- **One selector serves both readers.** It feeds role pages and `otto workstreams --role`, so the two cannot disagree.
- **Checks reject:**
  - unknown roles;
  - missing, ambiguous or cyclic parents;
  - duplicate ids;
  - broken anchors;
  - stale generated sections.

  A check catches a misspelled role. Only an agent test catches a valid but wrong one.
- **The tree is shallow.** One level of parents, declared in metadata; files keep their paths. A parent owns content only when it has its own trigger, outcome and decisions. Otherwise it is an index. A workstream with several callers stays independently callable. Examples: sense-check, green, gpu-validate, measurement, bugfix.

| Parent | Children | What the parent holds |
|---|---|---|
| coordination | boards, start-session, check-in, flags, hand-over, follow-up, the owner-unavailable ledger | the shared protocol for messages, decisions and hand-over |
| release | scope, move, qualify; links GPU validation | the integrated outcome and the publish decision |
| delivery (index) | plan, iterate, close-task, review, land, merge | — |
| improvement (index) | improve, triage, agent tests | — |

## Generalisation: Astrid Marketing

- **Roles and workstreams.** A producer runs produce-piece against a piece linked to its series and campaign. An editor reviews it. A publisher runs launch-campaign against approved pieces and their channel records.
- **Records are not workstreams.** Series, campaigns and channels are records, and none becomes a parent workstream.
- **Settings.** Posting days and timezone are settings until the launch guard reads them. At that point they become configuration under [declared transitions](../../declared-transitions/plan.md).
- **Channels and approval.** Channel destinations live on channel records. Approval binds the exact copy, destination, account and poster.

## Proof and order

1. **Inventory and baseline (F-1).**
   - Map every decision in both run contracts to its new home, and every live link and anchor to that decision. This covers templates, the starter, scripts, fixtures and agent-test `covers` lines.
   - The link count at astrid-dev `73cc0360`: 167 links to its own run contract, 29 to Otto's, and 23 of 41 agent-test cases that cover it.
   - Record each Otto–workspace conflict and how it is resolved. The first two were resolved in Otto with this change ([#66](https://github.com/banodoco/otto/issues/66)).
   - Record baseline actor verdicts for owner-go refusal, Lead check-in, worker hand-off and review-stop selection.
2. **Mechanism (F-2).** Add the reader for `parent` and `applies_to`, the one selector, the generated role sections and the checks above.
3. **Otto's own guidance (F-6).** Prove coordination first, as a vertical slice. A Lead goes from its role page to check-in, host instructions and board cursor. A worker goes from the same start to its milestone hand-off. Then move one decision at a time. Each change deletes the old text and updates every link. The run contract is deleted at the last move, with no redirect and no stub. Otto dev's own front door keeps pointing at its installed pin's page until RD-7 adopts the release.
4. **Consumers adopt at their pin bump.** astrid-dev deletes its run-contract overlay. It keeps only its setting values, local laws, local workstreams and overlays. This is an astrid-dev plan, not part of this project.

**Generated copies.** A generated copy of one home is not a shim: it cannot drift, and a check fails when it is stale. Role pages still link the authority table instead of carrying a copy, because a role page is read with the repository at hand. A packet handed whole to a session that cannot open the repository may keep a generated copy. An agent test decides which packets need one.

## How the five Otto projects fit together

This is not a sixth project. Foundation's goal already says agent guidance is one system. This decision gives that system its shape. F-1 decides the shape and F-2 builds its mechanism. One added task, F-6, moves Otto's own guidance into it. A separate project would race foundation on the same identity contract and the same files (`otto/skills/documents.py`, `otto/views.py`, `guidance/`) and would need the same review.

| Project | Relation to the operating layer |
|---|---|
| Foundation | owns the shape (F-1), the mechanism (F-2) and Otto's own guidance (F-6) |
| Release and lane delivery | RD-3's cross-level procedures publish into the shape, under the release parent; RD-7 imports Otto dev into the finished structure |
| Contribution automation | CA-5's land, merge, review and green guidance publishes into the shape, under the delivery index |
| Declared transitions | outside the lane (its D2). It is the first reader that moves a setting into configuration; its DT-4 page is asked, not bound, to publish into the shape |
| Change-aware validation | independent. The guidance move changes its census, which CI-5 already refreshes against the candidate |

The content projects may draft as soon as their own review accepts their contract. Their final guidance publication joins the shape accepted at foundation RS1, and their generated sections join F-2. The lane brief records this join for RD-3 and CA-5, and the declared-transitions inputs record the request.

## Review dispositions

The [review](operating-layer-review.md) findings, and what this version does with each:

| Finding | Disposition |
|---|---|
| 1. The parent is "the operating contract for a run", not "classify by kind" | Accepted, and the owner agreed: the run contract shrinks to the operating contract |
| 2. Settle Otto–workspace conflicts first | Accepted. The two known conflicts are resolved in Otto now ([#66](https://github.com/banodoco/otto/issues/66)); the rest go into the F-1 inventory |
| 3. A short charter page, no base role; worker not tied to iterate; review stays an assignment | Accepted |
| 4. Settings start as an anchored page; configuration only with a reader | Accepted |
| 5. A shallow tree by metadata; keep filenames | Accepted |
| 6. Keep references; drop the "nothing left over" test | Accepted |
| 7. Smallest link vocabulary; per-clause audience | Accepted |
| 8. Budget a reader, a selector and checks | Accepted, as F-2 scope |
| 9. Corrections to the helper maps | Accepted; the maps are not used as a move list |
| 10. Marketing holds if records stay separate | Accepted |
| 11. Migrate by decision and consumer, not by path | Accepted, as the proof order above |

**Handoff check.** A second independent read of this handoff, 2 December 2026, returned HOLD with six findings. All six are fixed in the same change:
- F-6's zero-reference check is scoped to candidate guidance, and Otto dev's own pointer moves at RD-7;
- F-6 joins F-5 in the lane brief;
- declared transitions receives a request, not a gate;
- the role example keeps Otto's four required sections;
- F-1 records the baseline actor verdicts;
- the execution bootstrap records that the review conflict is resolved.
