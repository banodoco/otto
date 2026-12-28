---
description: Improve something that already runs by running it, fixing what you see and running it again until an agreed bar holds.
skill: true
applies_to: orchestrator, manager
---

# Run a live loop

## When to use

Use this when something already runs, you know what good looks like, and only running it will show what to fix.

If the tasks can be written now, [plan them](plan.md). For one known bug, [iterate](iterate.md). If nothing runs yet, build a first version from ordinary cards. Finish any [battle-test](battle-test.md#entry-bar) before Round 1.

## Outcome

The result meets its bar on real cases, including the hardest one, and the record shows the run that proved it.

## Inputs

An accepted [loop plan](../glossary.md) with `rounds.md`, a way to run the real thing, and the agreed permissions, budget and review allowance. A small loop needs no project: keep the same notes in its issue.

## Procedure

One session can do all of this.

1. **Set the bar.** Name who uses the result and what they must be able to do. Write up to five observable checks, the real cases they must pass on, and a limit. Include the largest or messiest case.
2. **Run it as it is.** Record the commit, command, time and result.
3. **Open a round.** Ask one question and freeze the list of fixes. Other ideas go under Later. A new feature is not a fix.
4. **Fix** each item through [Iterate](iterate.md), with the failing run as its red test. Keep one writer per file. Use [Farm worker tasks](farm-worker-tasks.md) to send work out.
5. **Run it again** the same way, on the landed commit. Passing tests do not close a round.
6. **Decide:** stop, open another round or ask the owner.

`rounds.md` holds what the runs showed. Card state stays on the [task event ref](../roles/manager.md#progress-is-always-current).

### Add a check only when you need it

| Add | When | How |
| --- | --- | --- |
| Shared contract | Several builders need a shape that does not exist yet | Ask its users first. Land names, types and one real example, with no new behaviour. Mark invented values. If it changes, pause the builders who use it. |
| Independent answers | The output states facts that could be wrong | Before reading the output, collect answers from the original sources for the same moment. Take nothing from the tool being tested. Write "unknown" where there is no source. Compare items, not only totals. |
| Fresh readers | Someone must act on the output without help | Give a new `N` session one role and only that role's output. Ask what to do next, what is stuck and who must act, what the output cannot say, and what they guessed. Include a quiet case and one with missing data. Use one reader per role to find problems and three before stopping. |
| Outside check | A choice is hard to undo, evidence contradicts the plan, or you are about to stop | Ask one [sense-check](sense-check.md) question. Before stopping, ask what the loop never looked at. |

A fresh reader's mistake is strong evidence. A pass is weaker, because people skim and models do not.

### Who does what

- Choose builders by the [difficulty rubric](../settings.md#default-execution-route). Fact collectors and fresh readers normally use `N`.
- Use `T` to judge whether people understand the result and act correctly. Use `plan_judgment` for correctness, safety and gaps.
- Nobody grades their own work. Judges read the original runs and answers, not a summary.
- Judges may propose fixes. The manager chooses them. A finding blocks only if it fails the bar or makes the result unsafe; the rest go under Later.
- Judging delivered code uses the [review allowance](review.md#select-review-stop), whatever the check is called.

### When to interrupt a builder

Interrupt only when their unfinished work is wrong, unsafe or blocked by another change. Hold everything else for the next round.

### When to stop

- **Done:** every check passes once if the same input always gives the same result, or in two rounds running if live data changes.
- **Ask the owner:** the limit is reached, two rounds running improve nothing, or the bar or design must change.

## Completion

The final run meets the bar, or the owner has the reason for stopping and the open question. Every Later item has moved to a plan or issue, or been dropped.
