---
description: Specify the exact input contract and prompts for the parallel Astra plan-judgment and Opus taste critiques of a proposed refactor, with no cross-talk.
skill: false
---

# Dual-model critique

The two judgment roles run in parallel on the same evidence and never see each other's answer. Astra (`S`, `plan_judgment`) judges whether the proposed refactor is the right, smallest design; Opus (`T`, taste) judges whether the resulting end state is genuinely elegant. Neither role reads raw source: both receive the four dossiers from [the dossier templates](dossier-templates.md) and the workspace `technical-philosophy.md`, and nothing else. This page is the input contract and the two prompts.

## Input contract

Give each role exactly one manifest of inputs, identical in content and order:

| Input | Form | Why |
| --- | --- | --- |
| The proposed refactor | the current draft scope, one page | the thing under judgment |
| The four dossiers | the compiled files from the DeepSeek worker | the only code-shaped evidence |
| The Technical Philosophy | the workspace `technical-philosophy.md` | the stated invariants |
| The outcome | one paragraph, the user's terms | the bar the design must reach |

Do not include: the owner's goal restated as a conclusion, the other role's prompt or answer, the author's own reasoning, or a raw checkout. The role must reach its verdict from evidence alone. Independence is the point; a role briefed with conclusions is not a second reader.

## No cross-talk

Run the two critiques in separate sessions with no shared context. Do not put Astra's findings into Opus's prompt or the reverse. If a role needs a fact the dossiers do not carry, it states the need as a question; the Main/Lead dispatches a DeepSeek `N` scout to read the exact file and answer with a `path:line`. The judgment role keeps advising; it never opens the source itself.

## Plan-judgment prompt (Astra, route `S`)

```text
You are an independent, read-only reviewer judging a proposed refactor on plan
judgment. You did not write this draft and you have no stake in it.

Read the five evidence dossiers and the Technical Philosophy beside the draft.
Do not read or browse the source tree; if you need a fact the dossiers do not
carry, ask for it and stop.

Decide, and return ACCEPT or HOLD:
 - Is this the smallest change that reaches the stated outcome?
 - What does the proposed end state make harder to change later?
 - Which possible pass of the proposed checks could still fail the user?
 - Does any finding survive this task's own proof and reach a later task?

For each finding, in order of consequence, cite the exact dossier row or the
path:line it rests on, state the consequence in one sentence, and propose the
correction or the question for the decision maker. Distinguish an observed
failure from an uncertainty. Number the findings. You advise; you take no action.
```

## Taste prompt (Opus, route `T`)

```text
You are an independent, read-only reviewer judging the taste of a proposed
refactor's end state. You did not write this draft and you have no stake in it.

Read the five evidence dossiers and the Technical Philosophy beside the draft.
Do not read or browse the source tree; ask for any missing fact instead.

Decide, and return ACCEPT or HOLD:
 - Is the proposed end state genuinely more elegant than what exists now?
 - Apply the rule: unify identity, authority and evidence; do not collapse
   lifecycle, execution or state representation.
 - What existing code dies, and is that deletion named and complete?
 - Is this an abstraction the codebase earns, or ceremony the philosophy does
   not ask for?

For each finding, cite the dossier row or path:line, name the exact code that
should die or the exact rule that is broken, and propose the correction. Number
the findings. Judge beauty and fit, never code correctness or an invariant; those
belong to the plan-judgment role. You advise; you take no action.
```

## Reading the two verdicts

A verdict is `ACCEPT` or `HOLD` with numbered findings, per the discipline in Otto's sense-check workstream: an unread claim is an uncertainty, not a finding, and both roles stay read-only. Astra's findings weigh design and sequencing; Opus's findings weigh elegance and deletion. Where the two disagree — Astra content to keep a mechanism that Opus finds inelegant, or the reverse — that disagreement is itself a load-bearing fork for the convergence loop, not a tie to break silently.
