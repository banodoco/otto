---
description: Concrete routing guardrails for Astrid frictions: custody splits, branch targets, quarantines, forward joins and the refutation discipline that keeps one home per entry.
---

# Routing matrix

Routing is where a friction is won or lost. These are the guardrails our runs actually needed; each one exists because the obvious reading of an entry was wrong.

## Custody split: mergeable fixes and operator pins

Two things look like "the fix" and are owned by different people.

| | Mergeable fix (`1a-i`) | Operator pin (`1a-ii`) |
| --- | --- | --- |
| What it is | A defect inside one repository's open release, provable by a focused test | A step an operator performs and never commits: a pin bump, an environment export, a priced dry run, a host approval |
| Evidence | Red test or command against the base commit, then green | The command, its output and the value the operator set |
| Home | The repository that owns the file, filed as an issue and fixed by a lane | The run's own record, plus a note on the owning plan |
| Failure mode | Filed against the wrong release, or filed twice | Promoted into a merge candidate, which then blocks a release on work nobody wanted in the tree |

Decide this first. An entry routed to the wrong side of this table will be re-routed by the next reader, and the re-routing costs more than the fix.

## Branch and lane targets

- Integration and product fixes target the **product release branch** (`release/<N>/main`) or the repository's default branch, whichever the owning plan declares; the plan record is the authority, not the run's convenience.
- Procedure, guidance and agent-behaviour fixes target the **`astrid-dev` `main`** tree. A guidance change is not a product fix, and squashing it into a release branch is what makes the release unreviewable.
- Bootstrap and environment changes target the repository that owns the script — usually the same tree the operator ran, which is exactly why they get mis-filed under the release that ran it.
- A records-only pass (a ledger, referrals, board actions) keeps the product tree untouched. When a request carries both records and code, split it, because the two are reviewed by different owners at different speeds.
- Cross-release findings target the **single front door** (`banodoco/astrid-dev#5476`), never a release or lane board and never a plan's `inputs.md`; see the next section.

## Cross-release findings go to one front door

A friction that spans more than one release or lane, or that no single release owns, has no honest owner among the release boards. Its one home is the active Astrid Initiative Lead board — resolved at run time from the workspace board roster (`otto board health --json`) or `personal-relay` (`relay-cli board read`, `relay-cli lead-digest`) where those are available, and verified as [`banodoco/astrid-dev#5476`](https://github.com/banodoco/astrid-dev/issues/5476) when they are not. Never take the board from its `board:` title prefix alone: the prefix matches neither the workspace scope nor release membership, so a board renamed for another workspace or another release still matches.

- File it **exclusively** on that one board, and hand it over as **one addressed `type: REQUEST`** to the Initiative Lead, linking every issue the pass filed. `REQUEST` is an interrupt type that wakes the Lead; `type: NOTE` waits for the next scheduled tick, so an intake hand-off is never a `NOTE`. Spraying the same finding across several release or lane boards does not route it; it inflates the ledger with the duplicate entries this matrix exists to prevent. Immediate **harm** is the one exception: it goes straight to the Release Lead through [release-contribution.md](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/release-contribution.md), even before a fix exists.
- Never write a contributor proposal into a `plans/*/inputs.md`. A plan's inputs file is its owner's record, not an inbox; a plan that takes the proposal on writes its own copy, and the front door remains the entry's home.
- The entry keeps its id, severity and evidence. Every other mention is an alias that points at the front door, never a second home.
- A finding that genuinely belongs to one release stays in that release's bucket above; only the cross-release ones land on the front door.

## Quarantined lanes

A quarantined lane is fenced for a reason that is invisible from the friction.

- Read the quarantine list before routing, and treat it as a hard boundary, not a preference.
- An entry whose fix falls inside a quarantined lane is filed as a **request** with its evidence, addressed to the lane's owner, and the request says explicitly which fenced file it concerns.
- Never post work to a quarantined board, and never patch a fenced file "just to unblock the run". The run's bypass is recorded as a bypass.
- A quarantined entry still gets its id, its severity and its home. Quarantine changes when a thing is done, not whether it was found.

## Friction-sweep intake is conditional

A release friction sweep is the cheapest home for triage-only frictions — a stale label, a wrong help string, a small honesty defect — but only while it is open, and only with a regression.

- Check the sweep's intake state before routing. A closed sweep gets a dated referral note, and reopening it is its owner's call.
- Every entry admitted to a sweep arrives with a hosted regression that fails before the fix. Triage without a regression is a wish.
- An entry that needs a design decision is not sweep work, however small it looks. Route it to the plan that owns the file.

## One-way forward joins

When a friction in release `N` can only be fixed in release `N+1`, the hand-off is one-way and it records what it consumed.

- The next release's owner is the sole writer of its plan, registry and records. The current run writes a referral to that plan; it never edits the plan's own tables.
- The referral records the **commits consumed** — the exact SHAs the finding was derived from — so the next release can prove what it inherited even after the current branch is gone.
- The join is forward-only. Back-porting the next release's decisions into the current one recreates exactly the two-owner problem the join exists to remove.
- A pin that only one side must move is still a pin: name the branch that owns it and let the other side read it.

## Refutation discipline

Every run produces observations that are not bugs. Refuting them is a result, and it has to be written down as carefully as a fix.

- Record the **mechanism** of the refutation — the flag's actual meaning, the specification, the runtime behaviour — not just the verdict.
- Keep the entry and its evidence. Deleting a refuted observation loses the proof that it was checked, and the next agent will re-raise it.
- Distinguish `refuted` from `design_boundary`: "the behaviour is wrong and this is not it" is a different claim from "the behaviour is deliberate".
- Distinguish product causes from `external` ones before opening anything. A harness, a hosted model or a third-party library is named as the owner of the entry, and no product issue is opened for it.
- An agent-caused friction is fixed in the brief or the skill that allowed it, and the entry names which. These entries prevent the same expensive mistake on the next run, which is why they are worth more than their severity suggests.
