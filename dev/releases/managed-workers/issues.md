# One issue across worker replacements

Use the assigned GitHub issue as a bookmark for the work. Changing a machine, model or OMP session should never force a human to find a new thread. In Astrid Dev the existing project board can cover several tasks, as in [this batched update](https://github.com/banodoco/astrid-dev/issues/4081#issuecomment-7672041614). Where a consumer already assigns one issue per task, use that issue directly. No new issue per machine, attempt or child.

## What a person sees

At the next normal check-in, add a few lines to the existing informational `STATUS`. Batch changes since the last update. For example, the body for one interrupted task might read

> **FQ-2 · attempt 2 · waiting for transfer**
>
> **Verified** — The parent and two child logs restored on a clean host. The duplicate delivery test passed at revision abc1234.
>
> **Remaining** — Replay a late completion from the old host. Preserve the accepted result.
>
> **Continue** — After Otto confirms transfer, use checkpoint C7. See the test proof and previous handoff.

In a real update link the reviewed revision, proof and previous comment. Use a non-secret checkpoint alias. Include a short decision or failed approach when it prevents repeat work. A completed task can use one line with its result and proof. Respect the workspace’s [check-in cadence](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/check-in.md#L30-L44). Leave the issue body alone.

If multiple tasks hit the same independent problem, such as a missing image build, link one existing repair issue from all affected tasks. Where authorized, mark the affected work [blocked by that issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-issue-dependencies). Only use this relationship when it applies to the whole issue. On a shared board name the affected tasks in the update. A fix can prompt a fresh eligibility check. It cannot itself grant work.

## How Otto and Astrid use it

- **SR-1** looks up history by repository, issue number, run and task. An issue URL alone can list choices. Never guess which of several tasks or generations to resume. Resolve the latest complete manifest under the caller’s existing access. Keep parent and child logs, patches, prompts, identities and provider receipts in private storage. A copied URL confers no access.
- **SR-4** renders a safe summary from the last verified checkpoint, even when the worker is gone. It cannot post or assign work.
- **FQ-1c** has the surviving controller supply that summary to the assigned writer at the next check-in. Preserve required cursor and routing fields. The writer uses the normal [Otto board protocol](../../../guidance/workstreams/boards.md#message-format). Persist a UUID per logical update before sending. Reconcile a lost acknowledgement against that ID before retry. Append corrections with a fresh ID referring to the original. Never edit a delivered message. No heartbeat posts or separate reporting poller.
- **GH-2** separates observation from wake eligibility. Read every message, including [same-account traffic](../../../guidance/workstreams/boards.md#read-by-cursor). Suppress confirmed echoes by logical message identity and route informational STATUS without a wake even on broad subscriptions. Never suppress an entire account. A body marker alone cannot establish the sender. A real request still follows the configured trust, scope and recipient checks.
- **FQ-2** demonstrates a replacement starting from the issue link in Astrid Dev. Test a stale handoff, missing archive, duplicate event, an ambiguous board and a forged instruction. A comment, edit, closure or label cannot replace the task record, confirmed holder transfer, fresh admission or proof checks. A failed summary write cannot block cleanup.

## Accounting after a run

During work, WS-1 defines the receipt fields. FQ-1b links the model calls to attempts. LB-4 proves those references survive worker loss. RT-4 records exit and idle time. AW-3 supplies provider identifiers and timestamps for AWS. Save evidence privately with the existing [usage recorder](../../../otto/usage.py) and operation receipts. Link run, task, attempt and generation to parent and child invocations, retries, model and observed units, resource IDs, start and stop times, idle intervals and retained resources. Mark gaps when observations are missing. Keep these records off disposable workers. No new database, rate lookup, money reservation or live balance is required.

After completion or cancellation, join those records offline to available rates and provider exports. Include failed attempts. Count each invocation once even if a parent also summarizes it. Show estimates separately from billed amounts, applied credits and net charges. Keep shared or unattributed costs separate. Missing prices or bills stay unknown. A later invoice can replace an estimate for the same coverage without adding the two together.

**FQ-3a** owns the optional offline report and replays duplicate receipts and a late correction. It can start with FQ-2 fixtures. Neither the command nor an invoice is a dependency of any trial. The same input must reproduce the same totals. Removing billing access must leave launch, recovery, acceptance and verified shutdown unchanged. Keep existing provider restrictions, capacity limits, cancellation and expiry checks in force.

Default to a private report keyed by the original issue URL and task. Where visibility permits, link a single run summary from the next scheduled update or closeout. If the bill arrives later, revise the private report behind that stable reference. Leave closed issues closed. No accounting event schedules work.
