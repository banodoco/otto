# Inputs — Agent test feedback

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** The owner requested a skeleton for reusable agent tests and feedback on 15 December 2026 during the [Astrid handover work](https://github.com/banodoco/astrid-dev/pull/4813). Implementation and consumer adoption remain undecided.

**Prior art:** [Otto's runner](../../../otto/agent_tests.py) already creates blinded checkouts, selects named handovers with `after`, `handover` and `--upstream-report`, generates actor and judge prompts, and checks prior verdicts against declared sources. Its judge takes a report and case. A report alone leaves the actual upstream text and timed actions unverified. Compare [Astrid's judge input](https://github.com/banodoco/astrid-dev/blob/4dc50748d2ccc08e5180fa7e39d87a98bf63a6b6/scripts/agent_tests.py) and [paired transfer cases](https://github.com/banodoco/astrid-dev/blob/4dc50748d2ccc08e5180fa7e39d87a98bf63a6b6/agent-tests/cases/receive-transfer.md). In the motivating failure a preparer could give an intended successor a read-only assessment. Testing a recipient with an ideal launch would miss the error.

**Approach:** Retain existing Markdown cases, named message selection and run sheets. Compare a fixture and recording convention against a small extension to the existing runner. Prefer the convention wherever it gives equivalent reproducible evidence. [Agent hosts and boards](../agent-hosts-and-boards/plan.md) owns real host capabilities. [Issue 113](https://github.com/banodoco/otto/issues/113) covers the broader learning cycle. Keep Astrid’s dispatcher, board and schedule policies downstream.

**Challenge:** Pending. Before defining a new shared interface, independently check whether the existing commands and host receipts already suffice. Test whether a sender's error can be hidden by a corrected prompt or an actor's account.

**Proof and limits:** Require a fresh preparer, separate recipients and an independent judge. A missing trace cannot pass as observed execution. A booked reminder, a fired reminder and a delivered assignment are separate observations. Keep unrelated recipients isolated and keep private logs out of the repository.

**Review rounds:** Pending. Recommend one independent review of the integrated evidence and attribution if shared behaviour changes.

**Run start:** Pending. No run, model expense, live host change, publication or workspace migration is authorised.

## Owner decisions

No current release decision. After the comparison, choose whether to allocate any remaining shared work.

## Source identities

Planning baselines are [Otto 09aced3](https://github.com/banodoco/otto/tree/09aced367d9e8c6491cbc32d9e4bee5033b11d04), Otto dev's v0.4.0 pin at `6587318b` and the Astrid proposal at `4dc5074`. Refresh the installed versions and source revisions before comparing capabilities.

## References

[Improvement gap](../../gaps/improvement-runs-by-hand.md) · [Software development template](../software-development-template/plan.md) · [Host readiness](../workspace-environments/plan.md)
