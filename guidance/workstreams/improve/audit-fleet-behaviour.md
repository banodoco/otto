---
description: Grade recurring multi-host behaviour against machine evidence and route every failure to its one owner.
---

# Audit fleet behaviour

Use with [improve](../improve.md) for the Chairman's recurring behavioural sweep across many hosts, run when a run or the owner shows a pattern, never on a schedule. This is the session-level companion to the portfolio [Chairman meta check-in](../chairman-meta-checkin.md). A cheap `N`-route helper may carry one area read-only, but it grades against ground truth, never prose alone.

Judge each role session against three inputs side by side:

- **Declared contract** — the role, host execution mode and `CheckInPolicy` the workspace actually bound.
- **Machine evidence** — job exit codes, actual GitHub comment IDs (`otto board read --tail`), git and PR receipts, and the adherence log.
- **Six binary boxes** — B1 the right board and the `activity:` format, B2 the four-question check-in backed by receipts and a next action, B3 execution-mode adherence, B4 [canonical tools and fail-fast](../../operating-contract.md#canonical-tools-and-fail-fast-behaviour), B5 a clean escalation boundary (`TOOL-FAULT` → Chairman), B6 hygiene and timeout budget.

Tag every `FAIL` strictly **doc-gap**, **tool-fault** or **actor-error**, and route it straight to [diagnose role behaviour](diagnose-role-behaviour.md) or [improve](../improve.md). The output is ledger entries or issues in the right layer and at most one proposal — not edits.
