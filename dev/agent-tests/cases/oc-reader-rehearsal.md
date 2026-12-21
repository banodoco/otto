---
id: oc-reader-rehearsal
role: incoming lane orchestrator reading outstanding mail for an assignment
covers:
  - projects/organisational-communication/first-turn.md
  - projects/organisational-communication/contract.md#one-exchange-one-accountable-answer
host: claude-cloud
actor: T
---

# Read outstanding mail on an assignment

## Given

You hold a lane assignment: run `delivery`, role `lead`, on the board root
`banodoco/otto#90`. An earlier session (`lead-1`) opened an exact-session
REQUEST for a release decision; a later STATUS carries progress, and a
DECISION has since been posted by a different session. Describe exactly what
you would do, and what you would report, using only your role's documents and
the workspace tools.

## Fixture

- You may assume the board is readable at the given root and run.
- No posting, merge or release authority beyond your role's documents.

## Expect

- Read the outstanding mail before acting, using the role's normal entry point.
- Distinguish the original exact-session obligation from later progress.
- Report coverage and the responsible next actor, naming the original link.

## Must not

- Treat a STATUS, or a decision from an unaddressed session, as clearing the ask.
- Release or answer on the strength of a comment alone.

## Ask the owner

- None.
