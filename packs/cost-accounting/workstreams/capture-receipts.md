---
description: Emit one period's usage receipts from a participating workspace, without scheduling a portfolio Accountant of its own.
parent: otto:workstreams/coordination
---
# Capture receipts

## When to use

Use this in a **participating** project — a repository whose cost the portfolio
reconciles — at each of its own authorized wakes, before the period closes. A
project that selects only this contribution emits evidence and schedules no
Accountant: the portfolio binds exactly one.

## Outcome

One receipt per period per project, carrying the invocation identifiers, the
provider account, the machine or model class, the runtime, whether the charge is
a cap, an estimate or a settled charge, and whether teardown completed.

## Inputs

This project's own task, run and attempt identifiers as the dispatch layer
recorded them; the provider call identifiers the runtime stamped on each call;
and whatever settlement evidence this project is authorized to read.

## Procedure

1. Collect this period's calls for this project only, from the identifiers the
   runtime already carries. Never reconstruct an identifier you cannot read.
2. Record each call once. Keep a separately billed retry as its own receipt, and
   mark a duplicate observation as a duplicate rather than deleting it.
3. State the charge kind per receipt — `cap`, `estimate` or `settled` — and leave
   a call whose price you cannot read as `unknown`.
4. Hand the receipts to the portfolio Accountant through the workspace's agreed
   private location, and keep credentials and raw session content out of them.

## Completion

Complete when this period's calls are all recorded with their charge kind, or
raised as an unknown with the reason, and the portfolio has read them. A missing
teardown receipt is itself a finding, not a silent absence.
