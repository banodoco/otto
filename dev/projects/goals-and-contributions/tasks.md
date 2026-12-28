# Tasks — Goals and contributions across workspaces

[Plan](plan.md) · [Inputs](inputs.md) · [Proposed mappings](commitments.toml)

**Task ids:** GC-1 through GC-6, RS1 and R. All work is queued. Approval of this proposal alone starts no task.

**Critical path:** GC-1 → GC-2 → RS1 → GC-3 and GC-4 in parallel → GC-5 → GC-6 → R. GC-1 can recommend stopping. A missing source contract returns to its owner before any dependent work.

**Test inventory:** Recheck the named files at assignment. Preserve existing readers and examples. New test files below are proposed. No current assertion is expected to change. List any incompatible assumption and its affected fixtures at GC-2 before proceeding.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| GC-1 Reproduce one week with today’s tools | N | — | Disposable copy of [Lantern walk](../../../examples/dated-work/README.md), fictional library, project evidence only | Rehearse [four questions](plan.md#first-useful-case) with fixed dates. Compare with `tests/test_dated_work.py` and `tests/test_time_snapshot.py`. Name the first unsupported answer and its source owner. | [ ] |
| GC-2 Specify the minimum evidence for each claim | S | GC-1 | Freeze the source and shared contracts, common fixtures and disjoint GC-3 and GC-4 files before RS1. | Trace permitted facts against `tests/test_dated_portfolio.py`, `tests/test_relationships.py` and `tests/test_task_events.py`. Check acceptance, version, late entry and withheld results. Hold each unsupported join with its producer. | [ ] |
| RS1 Review the proposed contract, one round requested | S | GC-2 | Independent read of identity, time, audience and producer boundaries | Record exact contract, examples, verdict and dispositions. A wrong join could disclose a restricted goal or misattribute a result. Hold dependent tasks on unresolved findings. | [ ] |
| GC-3 Connect goals, projects and dated results | N | RS1 | Local declarations and `tests/test_goal_contributions.py`. Try the existing marketing and dev fixtures in `tests/test_pipelines.py` first. | Read a dated and an ongoing goal, a direct link and a path via a gap. Change rank, move a project and break a link. Preserve `tests/test_dated_priority.py`, detect cycles and distinguish two paths to one result from matching IDs in two sources. | [ ] |
| GC-4 Reconcile responsibility and actual results | X | RS1 | Local evidence reader and `tests/test_contribution_history.py`. Late events and changed holders can disagree across sources. | Reassign, repeat a receipt, replace a version and reopen a task. Preserve the earlier performer, exclude an unverified claim and reproduce the original cutoff separately. | [ ] |
| GC-5 Join the permitted period review | X | GC-3, GC-4 | Sole integration writer for the permitted review and `tests/test_contribution_review.py`. | Reconcile day, week, month and year at a time-zone boundary. Distinguish an empty source from a missing mapping or input. Reject an expired grant at current observation. Revoke and refresh. Compare output and errors with and without a hidden link. Preserve permitted siblings. | [ ] |
| GC-6 Rehearse adoption and removal | N | GC-5 | Example, guide and `tests/test_contribution_adoption.py` | A fresh reader gets the expected answers, traces evidence and distinguishes a proposed change from an accepted result. Compare source bytes before and after reads. Remove the workflow and rerun the previous local checks. | [ ] |
| R Review the integrated candidate, one round requested | S | GC-6 | Independent exact-range review of the two consumers and cross-source privacy | Record candidate revisions, reproduced totals, leak checks, findings and limits. A disagreement about credit or access blocks acceptance. | [ ] |

At the join, run both local suites against the same approved contract and recheck [the source grant rules](../../../docs/dated-portfolio.md). Integration depends on verified producer support. No task owns changes to another project, a shared engine or a live consumer.
