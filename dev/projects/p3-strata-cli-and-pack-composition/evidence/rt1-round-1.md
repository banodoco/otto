# RT1 round 1 — taste sense-check of the end state and its deletions

Reviewer: `rt1-reviewer` (independent, report-only, route `T`, uncounted). I wrote none of this project's work.
Reviewed: `origin/main@b4d8def20d68d08f305c58e81babb48c2b1db1b2`; P3-5 diff `d97eba0f..b4d8def2`.
Question: can a reader tell, in about ten seconds, what a pack owns, what Core owns, and what P3 removed?

## Summary

The shape is right and the deletions are real. Two things hold it: the first file a reader opens to understand the
boundary, `otto/packs/guidance/pack.toml`, says things the code does not do; and removing the worker literal changed
who an undeclared role is told to be. Both are small fixes.

| # | Finding | Weight | Suggested disposition |
| --- | --- | --- | --- |
| B1 | An undeclared role now gets the **lead** prose instead of the **worker** prose | Blocking | Fix card under P3-5 |
| B2 | The pack headers promise a boundary that is not there yet, and `guidance` declares roles twice | Blocking | Same fix card (words and naming) |
| N1 | `CANONICAL_TOOLS` / `DEFAULT_COMMANDS` in Core (flagged note 1) | Non-blocking | **Fold into a card**; the constants stay in Core |
| N2 | `otto/dispatch_admission.py` re-exports `OWNER_LOCATION` (flagged note 2) | Non-blocking | **Fold into a card**: P5-4 |
| N3 | 42 flat aliases sit beside the framework's own modules | Non-blocking | P5-4, by name |
| N4 | "Ladder" means two different orders | Non-blocking | Same fix card, or decline |
| N5 | The project records do not describe the state they closed on | Non-blocking | Orchestrator, before `R` |

## The two flagged notes

### Note 1 — `CANONICAL_TOOLS` / `DEFAULT_COMMANDS` remain in Core

**Disposition: fold into a card. Do not move them to a pack.**

The P3-5 record is right about the location. These are mostly Otto's own commands, and moving a framework's command
surface into a selectable guidance pack would be harder to understand, not easier. Its supporting argument is weaker
than it reads, though, and the content needs a small pass:

- **`to: chairman` is not just prose.** It is rendered into every brief as an instruction the agent follows. Philosophy §4
  invariant 9 calls that a contract. If the escalation role is renamed, this line still addresses the old one. The de-bleed test
  misses it because it matches role names only as whole strings.
- **The comment contradicts the constant.** `DEFAULT_COMMANDS` is introduced with "Core names no operator tool", and its
  `schedule_add` value starts with `relay-cli schedule add`. `CANONICAL_TOOLS` names `relay-cli` twice more.
- **The two constants disagree once a workspace overrides one.** I rendered an orchestrator brief with
  `commands={"board_read": "acme read {ref}"}`. It says "Read the board: `acme read <ref>`" and later
  "**Board reading:** `otto board read --repo …`". The reader gets two answers to one question.
- **`CANONICAL_TOOLS` is not a list of tools.** It is five operating rules, including activity status and fail-fast.
  Something like `TOOL_RULES` would say so.

Card content: take the escalation role from declared data, render the board-read rule from the same command table,
correct the comment, and rename the constant. The `relay-cli` spellings can go with P4-7/P4-7a, which retire
`personal-relay`.

### Note 2 — `otto/dispatch_admission.py` still re-exports `OWNER_LOCATION`

**Disposition: fold into P5-4, which already owns "no permanent alias remains". Do not patch the one line now.**

- **It is not Core bleed.** `tests/test_strata_dag.py` places the flat module in `packs:delivery`. The value is defined
  once, in `otto/packs/delivery/dispatch_holders.py`; the alias only forwards it.
- **Nobody uses it.** I found no Python import of the flat `otto.dispatch_admission` in this repository or in the local
  `astrid-dev` checkout, and no other reader of the re-exported name. The whole file can go; trimming one name is
  churn.
- **The inconsistency is the real cost.** `otto/dispatch_holders.py` now says "Core's flat surface names no location of
  its own", and the file beside it re-exports exactly that. A reader who sees both will distrust the docstring. It also
  makes `dispatch_holders` a "backward-compatible alias" that deliberately drops a name.

P5-4's scope currently reads "`otto/checks.py`, other shim sites". It should name these aliases, or they will be missed.

One related item for the delivery pack's owner: `OWNER_LOCATION` exists, yet `"owner-computer"` is still typed out in
`dispatch_capacity.py`, `dispatch_commands.py`, `dispatch_queues.py` and a message in `dispatch_admission.py`. Use the
constant everywhere.

## Blocking findings

### B1 — An undeclared role is told it is the lead

`fallback_role_prose` (`otto/runtime/context.py:269`) falls back to "the first declared" prose. The first ladder entry is
`lead`. Before P3-5 the fallback was explicitly the worker's.

I ran `render_brief(role=…, reference_docs=["x.md"], board="o/r#1")` on both trees:

| Role passed | Before (`d97eba0f`) | Now (`b4d8def2`) |
| --- | --- | --- |
| `qualifier`, `facilitator`, `leader` | `# Role: worker` — "Execute one focused, well-scoped task…" | `# Role: lead` — "Own the release end-to-end… rule on the decisions only the lead can make" |
| `worker` | worker prose | worker prose |

Every call returned `ok: True`, so nothing warns the caller.

**Reach.** `otto launch --role` accepts only five declared names, so the CLI does not hit this. A caller of the public
`render_brief` function that passes no role text can. `facilitator` is notable: the guidance pack itself declares it.

**Why it blocks.** The unknown case moved from the narrowest instructions to the broadest, and TOML entry order now
decides it silently. The P3-5 record says the data moved "without moving behaviour"; its seven parity runs used only
declared roles, so they could not see this.

**Fix.** Fall back to the entry marked `default_role = true`, which is already `worker`, and add one test for an undeclared role.

### B2 — The pack headers describe a boundary the code does not have

The headers are clear and well written, which makes the wrong sentences costly.

1. **"A workspace that renames, re-ranks or drops a role edits this declaration — or selects its own pack … with zero
   Core change"** (`guidance/pack.toml`, repeated in `context.py`). Today:
   - `ROLE_LADDER` is built once at import from the wheel's own packs. Only a test ever passes another pack to
     `declared_role_ladder`, so selecting a pack changes nothing in a rendered brief.
   - A selected pack can shadow or add roles; it cannot drop one.
   - `otto launch` still hardcodes the five role names (`otto/cli/__init__.py:815`), and `otto/runtime/launch.py:1636`,
     `:1638` and `:2006` still branch on `"leader"`, `"orchestrator"` and `"manager"`.
   - "Re-ranks" is wrong for this table. Rank belongs to `otto/permissions.py`, as the next paragraph of the header says.
2. **`guidance` declares "the role vocabulary" twice.** `[contributes.roles.facilitator]` is introduced as "the declared
   role vocabulary a workspace selects… nothing in Core hardcodes them" and holds one role. Directly below it,
   `[[contributes.role_ladder]]` declares six different roles as "the org-chart vocabulary". Neither mentions the other.
   `otto packs` reads only the first (`otto/pack_cli.py:691`); briefs read only the second. A reader cannot tell which
   list is the roles.
3. **The `boards` header is wrong in two places.** It says `otto.packs.boards.*` "is reached only through the one PK-S
   loader", but `otto/runtime/brief.py` imports `..packs.boards.comms_inbox` directly. Across the framework, 22
   non-alias modules import from `otto/packs`. It also says the pack "never hardcodes" a role, but `health.py` uses
   `"manager"` and `"lead"` as owners and defaults, and `correspondence.py` defaults to `"chairman"`.

**Fix.** Words are enough for this project. Say what is true now ("the shipped roles live here; workspace selection does
not reach the brief yet") and name the card that will close the gap. Give the two role tables one sentence each that tells
them apart. Whether the direct imports themselves are acceptable is `RS3`'s question, not mine.

## Non-blocking findings

**N3 — The flat aliases hide the new boundary.** `ls otto/` still shows `boards.py`, `delivery.py` and 40 more files,
1,889 lines in total, mixed with real framework modules. A newcomer looking for dispatch finds the alias first. All 42
also re-export incidental import names such as `re`, `dataclass`, `Mapping` or `Path`, which makes a generated file look
like a curated interface. They have a stated reason (older pins), so keep them until P5-4, and have that card list them.

**N4 — "Ladder" means two things.** In `permissions.py` it is a rank, lowest first, with chairman above lead. In
`pack.toml` it is an unranked list that starts at lead and ends at chairman. "Role ladder" for the second invites the
exact confusion the header works to prevent. `role_briefs` or `brief_roles` would describe it. If the rename is judged
too expensive, one line saying "order carries no rank" is enough. That line should come after B1 is fixed, because today
the order does carry meaning.

**N5 — The records lag the tree.** `plan.md` still says `Status: queued`, and P3-2 through P3-5 are unticked in
`tasks.md` although their pull requests are merged. The Completion section promises `otto/cli.py` "reduced to per-noun
modules"; the file is gone, but `otto/cli/__init__.py` is 4,995 of the package's 5,377 lines. Tick what is done and say
plainly what remains of P3-2 before `R` reads these pages.

## What reads well

- **Template conversion (P3-4a).** The clearest part of the project. "A template is a named pack selection plus starter
  values" is one sentence, and `[contributes.organisation_templates.software]` shows it. The `software` branch and the
  private template constants are gone from `otto/templates.py`, and its record admits that workspace-selected packs are not
  threaded through yet. B2 asks the guidance header for the same candour.
- **Deleted modules.** `otto/lanes.py`, `otto/cli.py` and `otto/packs.py` are gone, with no shadowing leftovers.
  `pack_manifest.py` and `tool_runner.py` say what they are.
- **`RoleVocabulary` in `permissions.py`.** It explains why authorization does not live in a selectable pack, right where
  a reader would ask. Keep it as is.
- **Role predicates.** `authors_card(role)` and `read_only_role(role)` read better than the string comparisons they replaced.
- **Pack names.** `guidance`, `boards`, `delivery` and `marketing` are plain and distinct. `otto.packs.delivery.delivery`
  stutters, but is not worth a rename.

## What I checked

- Read the plan, tasks, both P3-4a and P3-5 records, all four `pack.toml` files, the named modules and the P3-5 diff. I
  sampled the larger pack modules rather than reading all 28,290 lines under `otto/packs/`.
- Rendered briefs on both trees for B1, and with an overridden command for note 1.
- Ran `tests.test_p3_5_core_de_bleed`: 11 tests, OK. It does not cover B1. I ran no wider suite; this is a taste review.

## To clear the hold

1. Undeclared roles fall back to the declared default role, with a test (B1).
2. The `guidance` and `boards` headers, and the matching comment in `context.py`, state only what is true today, and the
   two role tables are told apart (B2).

Everything else can become a card or a one-line decline without another look from me.

HOLD
