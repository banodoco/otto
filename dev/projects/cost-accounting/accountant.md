# Proposed Accountant pack

## Status and scope

This is a proposal for an opt-in pack, subject to owner approval and the
[cost-accounting plan](plan.md). It does not activate a role, schedule, workspace
pin or publication route. A workspace must explicitly adopt the pack and name
its holder, scope, reporting destination and permitted evidence sources.

## Role

The Accountant reports to the Chairman for portfolio-wide cost reconciliation.
It gathers evidence across participating workspaces, reconciles shared costs
once, and gives each Lead the discrepancies attributable to their workspace.
The Chairman handles shared machinery and routes owner decisions upward. The
owner retains spending, capacity, publication and mandate authority. The
Accountant cannot approve spend, change credit terms or widen access.

## Daily investigation

1. Read the prior reconciliation and open findings. Establish the period,
   participating workspaces, billing identities and evidence freshness.
   Compare available usage receipts, rate versions, credits and invoices for
   model, capacity-endpoint and host costs. Keep estimates, billed amounts,
   credits and net cash separate. Mark missing or unpriced usage as unknown.
2. Deduplicate repeated observations of one invocation. Count every separately billed attempt, including failed retries. Allocate shared endpoint
   capacity from a single portfolio snapshot, retaining idle capacity and
   unattributed amounts explicitly. Record the allocation basis and avoid
   counting the same host interval or credit pool twice.
3. Investigate changes against the prior pass. Follow each deviation to its
   source, including late invoices, revised credits, missing teardown receipts
   and uncertain attribution. Record the evidence reference, amount or range,
   confidence, responsible holder and next check. Request missing evidence
   from the relevant Lead or infrastructure owner.
4. Report material unresolved findings to the Chairman with a recommended
   action. Route shared machinery failures to its owner and workspace-specific
   issues to the Lead. Escalate spending decisions to the owner through the
   Chairman. Keep uncertain amounts visible until reconciled.

## Weekly follow-up and closure

Review every open finding weekly with its named holder. Recheck late bills and
credits against the same period, record corrections and preserve the previous
basis. Close a finding only when evidence explains the difference or the owner
accepts a documented disposition. Carry unresolved items forward with their
next check and escalate stalled ownership to the Chairman.

Use only authorized evidence and keep detailed financial records in the
approved private location. Reports should reference evidence without exposing
credentials or raw session content. The proposed accounting tools and private
issue view in the plan require their own gates before use.

## Where each part belongs

| Home | Responsibility |
| --- | --- |
| Otto core, dispatch and host adapters | Carry workspace, project, task, run and attempt IDs from reservation into execution, children, reviews and GPU calls. Keep the requester and executing host distinct. Record one charge owner. |
| Planned `otto/accounting/` under CA-1a, CA-2, CA-3 and CA-5 | Store immutable usage and compute records, import provider snapshots, deduplicate receipts, compare aligned windows and serve task, project and portfolio totals. Keep this layer usable offline. |
| Planned `otto/packs.py`, `otto/inventory.py` and [host schedule planner](../../../otto/hosts/schedule.py) | Validate selected contributions and bind scheduled work to an authorized host. These mechanisms must work for packs unrelated to finance. |
| Future `packs/cost-accounting/` | Supply the Accountant role, daily and weekly procedures, the Chairman check-in addition, offline comparison tool and evidence checks. Start with the [provider collector](tools/README.md) here. Keep live collection on an explicitly authorized private host outside pack checks, worker execution and teardown. |
| Participating workspaces | Record local ownership, routing, provider call IDs and settlement evidence. Astrid should reuse its GPU receipts, including machine type, runtime, cleanup and whether the cost is a cap, estimate or settled charge. |
| Hub and Relay | Bind the Accountant once across the participating workspaces. Show freshness, coverage and open findings in the Chairman's portfolio view. Keep billing access and raw evidence private. |

## Chairman check-in addition

Review the Accountant's latest completed period, missing providers, direct versus allocated coverage, recurring causes, overdue actions and the largest unexplained amounts. Ask the named Lead for evidence on local gaps. Own shared defects such as a launcher dropping the task ID. Record the correction and verify the next reconciliation before closing. A missed report is itself a finding. Reuse the latest snapshot on subsequent check-ins without starting another collection.

## Reconciliation acceptance test

Compare by provider account, time window, currency and model or machine class. Compare gross usage first. Separately reconcile credits and cash. Compute the signed difference as provider usage less direct matches, documented allocations, shared or idle costs and known external usage. Show unmatched internal estimates separately. A negative difference can reveal duplicates. With an aggregate day alone, label an allocation as such, never as a direct match. Leave unproved spend unexplained.

Replay two projects sharing an endpoint, a worker with a child agent and a GPU call, a distinct paid retry, a copied receipt and a charge with no owner. Preserve the paid retry, count the copy once and leave the unknown charge visible. A late corrected snapshot must update the same period without multiplying charges or findings on replay. Show the total for one task through its project and portfolio. Route an unresolved variance to a named holder and verify the weekly review carries it forward until evidence resolves it.

The [pack project](../interoperable-packs/plan.md#accounting-as-a-required-pack-example) owns installation and removal proof. This project owns financial correctness. Neither waits for live credentials to test the contract.
