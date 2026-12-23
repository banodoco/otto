# R round 1 — Completion and landing verification

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md)

**Verdict: ACCEPT.** P1 (read model and document spine) is complete on
`origin/main`: every card's landing is an ancestor of the integrated head, the
read model verifies on that integrated head, no post-RS fix is outstanding, and
the adoption-proof bundle is assembled with its consumer-owned handoffs named.
One round is consumed (`rounds used: 1 of 1`). No blocking finding is open, and
no new card is opened.

**Reviewer:** `transitions-dispatch-orchestrator` (read-only wake), on the
Mycelial fleet. The reviewer wrote none of P1's product, tests or project
records. This stop re-derived every claim from the landed code at the reviewed
head; it did not rely on the card authors' summaries.
**Date:** 23 December 2026.
**Route:** S.
**Review budget:** R round 1 of 1. This report adds no round.
**Repository:** `banodoco/otto`.
**Reviewed head (the integrated landing):** `origin/main` @ `e1ae2286`
(`#841` records tick; `#840` P1 RS1 verdict merged).
**Authority:** the [lane brief](../../../releases/architecture-consolidation/briefs/architecture-consolidation.md)
and [release master](../../../releases/architecture-consolidation.md). P1 `R`
is the project-closing stop (`depends on RS1`, route `S`, read-only); RS1's own
evidence names it the next card. Card table:
[`tasks.md`](../tasks.md).

## 1. Integrated landing

Range: every P1 card's landing is an ancestor of the reviewed head
(`git merge-base --is-ancestor <merge> e1ae2286` → true for all twelve).

| Card | PR / commit | Merge commit | On `e1ae2286` |
| --- | --- | --- | --- |
| P1-0b — one outcome & refusal channel | `ab4b1f12` | `ab4b1f12` | ✓ |
| P1-1 — read-model baseline freeze | [#723](https://github.com/banodoco/otto/pull/723) | `45ab2ec3` | ✓ |
| P1-2 — one home per parser | [#736](https://github.com/banodoco/otto/pull/736) | `1554ccd7` | ✓ |
| P1-3 — one `Finding` projection | [#741](https://github.com/banodoco/otto/pull/741) | `7c620726` | ✓ |
| P1-4 — four public read seams | [#762](https://github.com/banodoco/otto/pull/762) | `d5da868e` | ✓ |
| P1-5 — cut the backedges / private reaches | [#769](https://github.com/banodoco/otto/pull/769) | `7e6806b0` | ✓ |
| P1-6 — neutrality proof | [#774](https://github.com/banodoco/otto/pull/774) | `807cc167` | ✓ |
| P1-7 — executable-prose floor | [#759](https://github.com/banodoco/otto/pull/759) | `3e3496fa` | ✓ |
| P1-7a — grammar-as-data (core) | [#724](https://github.com/banodoco/otto/pull/724) | `ba23df68` | ✓ |
| P1-7a — Part 2b | [#818](https://github.com/banodoco/otto/pull/818) | `96bd053a` | ✓ |
| RS1 — read-model contract review | [#840](https://github.com/banodoco/otto/pull/840) | `237a55a9` | ✓ |
| R — this stop | this report | — | — |

`P1-0` is **waived/superseded** (owner, 22 December 2026) and is not a card
(`integrations/issue-channel/` stays in-repo).

**The reviewed head moved since RS1.** RS1 reviewed `54e01d95`; `main` is now
`e1ae2286`. The intervening landings are sibling-lane work — `#834` (SP-1, adds
`otto/permissions.py` and classifies it in the workspace stratum), `#837`/`#838`
(docs/records) — plus RS1's own evidence (`#840`) and records (`#841`). None
touches P1's read-model product, so §3 re-runs P1's proof on the integrated head
rather than trusting the reviewed ref.

## 2. Post-RS fixes

**None.** RS1 returned **ACCEPT** with zero blocking findings; its three
observations were each declined in one line (D1 structural carrier match in
`health.project_finding`; D2 out-of-scope `owner/name` regexes in
`calibration/`/`hosts/`; D3 non-iterable `CODES`). None opens a card, and R
confirms none has since become blocking.

## 3. Re-verification on the integrated head (`e1ae2286`)

| Check | Command | Result |
| --- | --- | --- |
| Isolation (P1-5) | `python3 -m unittest tests.test_read_seams_isolation` | Ran 10 · **OK** |
| Public seams (P1-4) | `python3 -m unittest tests.test_public_seams` | Ran 10 · **OK** |
| Neutrality (P1-6) | `python3 -m unittest tests.test_read_model_neutrality` | Ran 6 · **OK** |
| Grammar (P1-7a) | `python3 -m unittest tests.test_grammar` | Ran 28 · **OK** |
| Outcomes (P1-0b) | `python3 -m unittest tests.test_outcomes` | Ran 19 · **OK** |
| Parser spine (P1-2) | `python3 -m unittest tests.test_core_documents` | Ran 6 · **OK** |
| Views (P1-4) | `python3 -m unittest tests.test_views` | Ran 24 · **OK** |
| Strata-DAG ratchet (P3-1) | `python3 -m unittest tests.test_strata_dag` | Ran 15 · **OK** |
| Dead-verb/flag lint (P1-7) | `python3 -m otto.cli --root dev check` | no dead verb or flag; only the pre-existing `skill-packages-current` gap (no generated packages on this host) |
| Grammar regen (P1-7a) | `python3 -m otto.cli --root dev docs grammar --check` | `generated tables are current` |

**Mechanical completion checks.**

- **One home per parser (item 1).** A module-level AST scan of `otto/**/*.py`
  finds `matches`, `parse`, `REPO`, `REPO_PATTERN`, `REPO_SEGMENT` and `FENCE`
  defined **only** in `otto/core/documents.py`. The former sites now *import* the
  one home (`otto/checks.py:11` imports `matches as _matches, FENCE as _FENCE`;
  `otto/repos.py:28` imports `REPO_PATTERN as REF_PATTERN`) — no second
  definition remains, so the glyph in a reader is not a duplicate.
- **One `Finding` projection (item 2).** The same scan finds `project_finding`
  defined **only** in `otto/health.py`.
- **Private reaches (item 5).** No framework module imports
  `_capture_workspace_inputs`, `_suspend_workspace_input_capture`,
  `_block_regions` or `_live_lines` across a module boundary. The two remaining
  private names are **deprecated local aliases** at their own home
  (`otto/views.py:736 _block_regions = block_regions`,
  `otto/records.py:120 _live_lines = live_lines`) retained so a pre-publish
  consumer adapter keeps working unchanged (invariant 8); the public names are
  `block_regions` / `live_lines`.

## 4. Adoption-proof bundle

P1 proves **deletability**, not the consumer deletion (lane standing ruling 6;
release master *Qualification and handoff*). The bundle this stop assembles:

| Consumer row (release master) | Framework-side delta P1 lands | Handoff owner |
| --- | --- | --- |
| Read model | public `workspace.resolve()` / `application.describe` / `documents.parse()` / `views.plan()` over one `Outcome`/`Refused` channel | P1 manager (framework) |
| `astrid-marketing` v0.5.0 (`31249c4d`, Otto pin) | public seam `block_regions` + retained `_block_regions` alias → adapter's reach is deletable and rewires to the public name | `astrid-marketing` maintainer |
| `astrid-marketing` v0.3.0 (`2c444949`, Otto pin) | public seam `live_lines` + retained `_live_lines` alias → same | `astrid-marketing` maintainer |
| `otto/dev` parity | P1's own workspace resolves through the new seams (`workspace.resolve('dev').ok is True`) | `otto/dev` maintainer |
| `astrid-dev` parity | declared transitions consume the same public resolve seam | `astrid-dev` lane |

**Proof limit (explicit).** The consumer-side half of the two-part rule — a
throwaway proof branch of each checkout at its pinned SHA with the reaches
deleted and parity run — executes as a **consumer-owned adoption handoff** on the
release master's qualification table; the framework card proves only the code is
deletable. This host carries neither consumer checkout, so R does not claim that
parity run; it records the handoffs and their owners above.

## 5. Package identity

- Package: `banodoco-otto`, version `0.6.0` (`otto.__version__`).
- Framework commit (the landing): `e1ae2286` (`otto/` tree
  `11986501bc9a2debd8f4ec7264f57c7b86da732b`).
- Pin tuple `(otto_sha, workspace_sha, pack_hashes, state_schema)`:
  - `otto_sha` = `e1ae2286…`.
  - `workspace_sha` = `dev/otto.toml` @
    `03f4b3336ff0c1b1305c0142cdc65a2509a64d3de0d3c3fb8744e3104a601dfe`
    (the workspace this repo checks with pins Otto `31249c4d…`, tag `v0.5.0`).
  - `pack_hashes` = n/a — no in-wheel packs exist at P1 (`otto/packs/` is
    `P3-4`'s; the workspace declares no pack selection).
  - `state_schema` = declaration `version = 1`, validated by P1-7a.

## Verdict

**ACCEPT.** P1's plan completion items 1–3 and 5–7 hold on the integrated head
`e1ae2286` and are re-verified here; item 4 (two-part deletability) is delivered
as the framework-side deletability proof plus the named consumer-owned handoffs,
with its parity run stated as the handoff's, not this card's; item 8 is the
stated limit. R consumes its single round (`rounds used: 1 of 1`). P1 is complete
on `origin/main` at `e1ae2286`; the lane may proceed to `P2`, which opens on this
landing SHA.

**Limit.** This proves the read model only. It does not prove write authority
(`P2`'s), does not remove CLI sprawl (`P3`'s), and does not execute the consumer
deletions, which are consumer-owned adoption handoffs.
