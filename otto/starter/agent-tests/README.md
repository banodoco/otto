# Agent tests

Programmatic tests check code. Agent tests check whether a fresh session given its role's documents and a starting message knows what to do. A case states observable expectations and forbidden behaviours; an actor reports what it would do without taking real action, and a judge compares that report with the case. The owner resolves genuine ambiguities.

## Commands

From the workspace root (or pass `otto --root <workspace> agent-test ...`):

```sh
otto agent-test list
otto agent-test status
otto agent-test coverage
otto agent-test checkout ../actor-checkout --blinded --no-prior-artifacts
otto agent-test prompt start-here --checkout ../actor-checkout
otto agent-test judge start-here --report actor-report.md
```

The checkout exports committed HEAD into an independent git repository, withholding case files, run sheets and the golden path. For an actor, require `--blinded` and supply the workspace's complete boundary of other prior actor reports, judge verdicts and answer-bearing artifacts. Use `--no-prior-artifacts` only after establishing there are none outside the canonical files. Otherwise repeat `--artifact-boundary PATH` for each exact repository-relative file or directory (no globs, absolute paths or `..`), for example:

```sh
otto agent-test checkout ../actor-checkout --blinded \
  --artifact-boundary projects/example/evidence/prior-judge.txt \
  --artifact-boundary projects/example/evidence/previous-actor-reports
```

Only declared paths and their descendants are withheld in addition to the canonical files; ordinary project instructions and evidence outside those paths remain. Declared paths must exist in the committed export. Missing/invalid boundaries, case-insensitive aliases and retained symlinks or hard links in a declared export are refused before extraction. The source remains untouched. Otto cannot discover every answer-bearing artifact or verify the completeness of your declaration; a successful declared export is not proof of that completeness or a filesystem sandbox.

For compatibility, `checkout DEST` without a declaration still exports the canonical-only snapshot and prints its path. Its independent Git commit explicitly records that the artifact boundary was not supplied and it is **not a blinded export**. Do not give that export to an actor. Give the actor only a checkout made with a complete workspace declaration and its generated prompt, not the original workspace or judge prompt. The actor takes no real action. The runner does not run models; use the actor's report as input to the judge and record the actual verdict. `otto check` checks the structure of the agent-test directory, not the actor's behaviour.

## Case format

Put one Markdown file per case in `cases/<id>.md`. The ID must match its lowercase kebab-case filename. The packaged starter includes one example.

```markdown
---
id: example-case
role: project worker, launched by a manager
covers:
  - agent/start.md
brief: vision.md
host: chatgpt-web
actor: T
---

# Example case

## Given

The exact starting message.

## Fixture

- State the actor may assume.

## Expect

- One observable required behaviour.

## Must not

- One forbidden behaviour.

## Ask the owner

- A question only the owner can answer.
```

| Field | Meaning |
| --- | --- |
| id | Required; the case filename stem. |
| role | Required; the role the actor plays. |
| covers | Required; workspace-relative document paths, optionally with heading fragments. |
| brief | Optional; the brief or other governing document. |
| host | Required; claude-cloud, claude-subagent, codex-app, codex-in-claude or chatgpt-web. |
| actor | N (default), X, S or T, the workspace's route for the role. |
| after | Optional upstream case ID for a chained handoff. |
| handover | Optional recipient of the upstream report's handover blocks. |

Given, Expect and Must not are required; Expect and Must not each need at least one bullet. Fixture and Ask the owner are optional. Ground each expectation in the documents and the [parent rules](golden-path.md), not in an unstated preference. Coverage shows case IDs per document and configured skill documents without a case.

## Chained cases

Run chains in order on the same commit. A chained case names its `after` case, puts `{upstream}` in Given, and optionally names a `handover` recipient. The upstream actor marks each handoff with a fenced block opening ```` ```handover <recipient> ````. Pass the report to `otto agent-test prompt <case> --upstream-report <report>`; the runner extracts matching blocks in order. With no recipient it takes the first block. Alternatively, pass the handoff text itself with `--upstream <file>`.

## Run sheets and status

Copy the [run sheet template](runs/TEMPLATE.md) to `runs/YYYY-MM-DD-<subject>.md`. Record the commit the actor read, cases, first-round verdicts, synthesis of misses, changes, second-round verdicts, owner questions and next action. For a second-round row on another commit, include `at <sha>` in that row. The most recent sheet that ran a case supplies its verdict; round 2 overrides round 1. Status is pass, fail, stale, or never run. A recorded pass or fail is current only when the case file itself, its covered documents (whole files) and its brief match the recorded commit at HEAD and have no staged or unstaged changes. A changed case (including Given, Expect, Must not or host), a dirty input, or an unverifiable snapshot (including missing commits, untracked, symlinked or Git-hidden inputs) makes the verdict stale. Unrelated edits do not affect it. Run sheets are read from the working tree as records, not as tested inputs; a sheet is the record, not a verdict invented by the runner.

A pass meets every Expect and Must not line. Judge each miss as a doc-gap, actor-error or ambiguity. Group recurring misses by their common cause and fix the relevant document; rerun cases when the case file, covered documents or brief change, recording the commit actually tested. If a smaller-route actor misses clear instructions, repeat on the case's own route before concluding the instructions are sound. A repeated miss there is a document problem.

Cold-read tests are descriptions of action, not proof of actual tools, timing or coordination. For those, use appropriately mocked or separately authorised live rehearsals.
