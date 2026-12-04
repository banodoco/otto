---
description: Inspect an explicitly requested multi-repository PR queue and return exact, accountable next actions without changing it.
parent: otto:workstreams/merge
applies_to: leader, orchestrator, manager
skill: true
---

# Sweep the contribution queue

## When to use

When an accountable role is assigned an open-PR queue review across one or more explicitly configured repositories, or a governing check-in specifically calls for it. Not a new role, scheduler or ongoing monitoring service.

## Outcome

Every observed item or repository-level failure has an exact identity or explicit identity error, evidence-backed disposition and one accountable next action; no PR is silently dropped.

## Inputs

Trusted explicit repository/branch/workspace-root declarations and source/policy identity, scoped read-only inspection access, canonical project/issue relations, existing custody and local review/required-check rules. Read [route and inspect](merge.md#route-and-inspect) first.

## Procedure

1. Bind the allowed repository set; use Otto's existing read-only inventory on those targets only. Inspect complete paginated open PR data, file/rename evidence and returned per-repository errors; preserve repository identity rather than combining equal PR numbers. Unknown, incomplete, unconfigured or wrong-destination reads are refusals, not an empty or green queue. Never borrow another target's configuration or transport.
2. For each item report repository ID/name, PR number/node, exact head repository/ref/SHA and base repository/ref/SHA, trusted source/policy identity, canonical record or unresolved link, observed author/request owner, required CI/review evidence or missing evidence, actual custody/decision owner, hold/error reason and next action. Report incomplete identity as incomplete, never make one up. Inspect freshness again before using the receipt; a stale result is not proof.
3. Choose a next action without mutation:

| Observed state | Accountable next action |
| --- | --- |
| Read-only eligible own planning PR | Own author or assigned manager follows [land your own change](merge.md#land-your-own-change); shared automation stays unavailable. |
| Another contributor or requested review | Authorized reviewer reads [exact-range review](review.md#exact-range-review); integration remains a distinct delegation. |
| Explicit hold, draft, failed/missing review or CI | Record reason and required owner decision, author action or [focused failure repair](green.md#diagnose-and-repair); no bypass. |
| Stale head/base, changed permission/policy, ambiguous/missing identity | Discard stale eligibility, obtain a fresh trusted snapshot or report the exact inspection blocker to the responsible owner. |
| Superseded or obsolete candidate | Name exact possible replacement, verify evidence and custody with the owner, route separately through [preserve evidence and custody](merge.md#preserve-evidence-and-custody). Age/title match never closes a PR. |
| Missing setup, unconfigured target or unexpected cross-repository destination | Name missing prerequisite or relation, refuse routing/activation, and send to the actual setup or record owner; retain other repository results independently. |

4. Return a compact count by repository/disposition plus the actionable items and unresolved errors. Link the current PR, existing canonical project/task and evidence; no new queue database. Unknown ownership remains an explicit owner question, not an invented assignment. An inventory may observe an outstanding auto-merge request; preserve foreign/unknown requests and route any request to its actual operator. Shared planning enable/cancel/reconciliation remains unavailable.

## Completion

The sweep is a read-only report, not a merge, closure, label, retarget, branch deletion, approval, release, setup change or authorization to perform any of those. Carry out a follow-up only in a separately authorized existing procedure on freshly verified inputs. Record missing access, incomplete pagination and outstanding custody as claims left.
