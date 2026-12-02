# Declared transitions

**Project:** Declared transitions

**Goal:** Any Otto workspace declares its guarded commands in configuration, built from Otto's proven primitives: what must be true, what changes, what gets posted. astrid-dev's workflow commands and an Astrid Marketing campaign launch both run that way, with workspace Python only for genuinely local named rules.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** About 6 engineering days (5–8): 1 for the inventory and contract, 3 for the Otto layer and adapters, 1.5 for the astrid-dev migration, 0.5 for Marketing; re-estimate after RS1.

**Waiting on:** astrid-dev Plan 117 landing on astrid-dev `main` (its transitions are this project's specification); the owner's decisions D1–D4 in [inputs](inputs.md#owner-decisions); an Astra sense check of this plan.

## Outcome and scope

Today a workspace that wants a checked command ("close this task", "launch this campaign") writes Python against Otto's transition engine (v0.3.0). astrid-dev's Plan 117 did that and needed about 2,700 lines in `scripts/otto_dev.py`; Astrid Marketing needed about 350 lines in `scripts/workspace.py` for rules and views. This project makes such commands declarations over a fixed, tested vocabulary, so a new workspace gets them by configuration and every improvement reaches it by a pin bump.

**Included:**

- **A declaration format.** One file per transition under a configured folder (default `transitions/*.toml`). Each declares name, description, arguments and the record they select, the role that may run it, guards, effects and the receipt. `otto transition list` and `show` read them; a malformed declaration fails `otto check`.
- **A fixed vocabulary of primitives.** Each one is documented in Otto's contract, has its own tests and takes parameters only. There are no expressions.
  - **Selectors:** a plan, a task row, a campaign or piece record, and a field or table row of one of them.
  - **Roles:** where a role's holder is recorded, and a guard that the running session is that holder. This is recorded, not authenticated.
  - **Guards:** record state and fields (`status`, `fields-present`, `row-open`, `holder-free`), declared formats (`format-complete`), approvals (`approved`), time (`weekday`, `date-window`), and evidence:
    - a board comment by the holder;
    - an Actions run that proves named selectors on an exact SHA;
    - git ancestry against a recorded branch;
    - a merged PR that contains a SHA;
    - a verdict with its findings;
    - the reviewed tree equal to the merged tree.
  - **Effects:** Otto's existing create-from-template, table-row update and tick, and board issue and comment with markers, plus set-field, append-row, closed-line and catalog refresh.
  - **Outbound posts:** a small adapter seam with two first adapters, a Discord webhook and X. Credentials come only from named environment variables or CI secrets, never Git. Each post carries an idempotence marker or a recorded result, so a retry never posts twice.
  - **Formats:** message formats declared as data (fields, governing rule, example), generalising Plan 117's `templates/submit-formats.json`.
- **Named local rules.** A workspace can register a Python predicate or effect by name and call it from a declaration. This is the escape hatch for genuinely local policy, such as astrid-dev's `release-carry` and `review-limits`. It is not a second engine.
- **Migrate astrid-dev.** Plan 117's commands become declarations: `plan new`, `plan ready`, `plan claim` and its alias, `task claim`, `task close`, `submit`, `review start`, `review verdict`, `plan complete` and `plan move`. The Python they replace is deleted; what remains is local named rules only. The same transition test file passes with its assertions unchanged, which is the parity proof.
- **Adopt it in Astrid Marketing.** A `campaign-launch` transition that only runs on a Friday, requires the recorded approval and a real channel handle, posts to X and Discord, marks the campaign active and records the posts. Also a `piece post` transition replacing the matching part of `scripts/workspace.py`.
- **Guidance.** An Otto guidance page, "declare a command", plus a stand-up pointer. The principle-8 rule for growing the vocabulary: a new primitive needs two consumers or a recorded failure.

**Not included:**

- An expression or conditional language. Anything conditional is a named local rule.
- A scheduler. A CI cron that runs a transition is documented as an example only.
- Concurrency safety within one checkout (astrid-dev #2619).
- Session authentication.
- Platform-specific campaign tooling beyond the two adapters.
- Granting any posting authority: the `approved` guard checks a recorded go, it does not give one.

## Existing work and decision

The engine already exists: Otto v0.3.0's runner checks every guard before any effect, then writes a receipt, supports dry-run and is idempotent (Plan 117 WF-1, WF-2, RS1). Plan 117 WF-3 deliberately wrote astrid-dev's transitions as module-level data tables plus named resolvers, so extraction moves data, not logic. Its final review (round 1, HOLD #7334783679) hardened exactly the guards this vocabulary needs. Astrid Marketing's `scripts/workspace.py` and Otto issues #40, #45 and #48 record the same gaps from a non-code workspace. Otto's release-lane-delivery RD-4 needs "registered transitions" for every workspace "without workspace-specific framework Python".

**The key decision, and why now.** On 1 December an independent critique advised against a declarative format, because astrid-dev was the only consumer and TOML would drift toward an expression language. That has changed: astrid-dev, Astrid Marketing, Otto's own `dev/` and RD-4 now need the same commands. The critique's risk is answered by a fixed parameterised vocabulary plus named local rules, with no expressions. See [inputs](inputs.md#planning-evidence) for the alternatives.

## Sequence and readiness

**DT-1 inventory and contract** (read-only), then **RS1**, which reviews the contract because everything after builds on it. Then three tasks in parallel on disjoint modules:

- **DT-2:** loader and schema.
- **DT-3:** guards and evidence.
- **DT-4:** effects and outbound adapters.

An Otto release follows, and the owner pushes the tag. Then **DT-5** (astrid-dev migration) and **DT-6** (Marketing) run in parallel, **DT-7** adds guidance, and the final **R** closes the plan. See [tasks](tasks.md).

Prerequisites:

- **DT-5** waits for Plan 117 to land on astrid-dev `main`.
- **DT-6** needs a Discord webhook for a scratch channel. X stays dry-run unless the owner provides API access (D4).

Recording this plan authorizes no implementation, release, post or repository change.

## Interfaces and handoff

**Consumes:**

- Otto `v0.3.0` (`2c444949`): transitions and effects.
- astrid-dev Plan 117's merged transition tables and tests, at the landed `main` SHA recorded at DT-5 dispatch.
- Astrid Marketing `main` (`c9a62f9a`) records and `scripts/workspace.py`.
- RD-4's delivery invariants.

**Produces:**

- The declaration format and vocabulary in Otto's contract and guidance, in a released Otto version.
- astrid-dev and Astrid Marketing pinned to that version, with declarations in place of the Python they replace.
- The vocabulary that release-lane-delivery RD-4 consumes for its delivery guards. RD-4 should declare through it rather than add its own registration path; coordinate with that lane.

## Completion

1. In a fresh `otto new` workspace, an agent declares a new guarded command without writing Python. The command refuses with every missing item and makes no change, previews in dry-run, applies once and is a no-op on retry. A malformed declaration fails `otto check`.
2. **astrid-dev parity:** its transition tests pass against the declarations with unchanged assertions, and the replaced Python is deleted. The final line count of local rules is recorded; the target is under 500 lines, from about 2,700.
3. **Astrid Marketing `campaign-launch`:**
   - it refuses on a non-Friday, without recorded approval, and on a placeholder handle;
   - on an approved Friday it posts to a scratch Discord channel live (X live only if D4 allows), records the post links and marks the campaign active;
   - a retry posts nothing.
4. Otto's suite and the agent-test cases for "declare a command" pass. One final review accepts, or closes at its limit with blocking rows done.

**Limits:** recorded identity, not authentication; no concurrency safety within one checkout; outbound adapters are proven only against the channels named in the proof.
