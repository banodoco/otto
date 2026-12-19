# Chunk C7b — `software` template adoption and relay thinning

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C7b · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c7b-software-template-adoption` · **Depends on:** [C7a](C7a-core-runtime-extract.md)

**Admission:** `ACCEPT` — receipt `chunk_sha256` `d261cc8e7e466e6f55b85954f158f71dc47f6492650634550481e06b42550fd6` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the second half of the distribution step. The primitives that [C7a](C7a-core-runtime-extract.md) extracted into core are wired into the `software` organisation template, so every adopting workspace inherits them by `otto upgrade`, and `personal-relay` is migrated to a thin CLI consumer. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Inspected `otto/templates.py` and the relay: Otto's catalogue already composes the `software` entry (`_SOFTWARE_V1`) from `templates/delivery/*`, `templates/dispatch/*` and the contribution forms, and `compose`, `preview` and `upgrade` already move packaged bytes into a workspace. The relay keeps `otto_tools/*` and `relay/*` copies of the primitives [C7a](C7a-core-runtime-extract.md) promotes. What is missing is the wiring: a `software` workspace inherits nothing of the runtime today, and the relay is still a second home. Both are new.

**2. Layer home.** Template and workspace, per `otto:workstreams/building-on-otto`: the `software` organisation template is the packaged opinion that ships the promoted documents (`otto/templates.py::_SOFTWARE_V1`), and the relay's thinning is a consumer migration that keeps its own host wrapper. Core names no consumer; the relay is changed by its own step, not by core.

**3. Lane / project home.** No new lane and no new project. The chunk lands as rows under the loop's `N` route in [tasks.md](../tasks.md). Its consumers are every workspace that selects the `software` organisation template.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c7b-software-template-adoption`, one PR. Two rows, depending on C7a. Non-goals: no change to the extracted primitives' contract; no release, tag or package publication; no move of any consumer pin; the `personal-relay` migration is a consumer step that keeps a thin wrapper and is proven separately; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/templates.py` and its test. The template only adds the promoted documents and a `software` wiring entry; a pin still previews before it applies, and an existing workspace is never silently rewritten. Permissions do not widen and the supervisor is still the only writer with the one writer lock. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `otto new --template software --preview` lists the promoted documents and `python3 -m unittest tests.test_software_org_template` green; after the consumer step, `personal-relay` imports the core primitives and its own copies are gone. Rollback is one PR revert — the change is additive and a workspace that has not upgraded is untouched. Loop delta: a primitive improved once reaches every workspace by `otto upgrade`; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C7b-1 **Wire the `software` template.** Add the C7a documents to `_SOFTWARE_V1` so a `software` workspace inherits the runtime and an `otto upgrade` moves it into an existing workspace. | N | C7a | `otto/templates.py`, `tests/test_software_org_template.py` | `otto new --template software --preview` lists the promoted documents; focused tests green; an un-upgraded workspace is unchanged. | [ ] |
| C7b-2 **Thin the relay.** Migrate `personal-relay` to import the core primitives and keep only its host wrapper, removing its second copy. | N | C7b-1 | `personal-relay` consumer step (own custody) | The relay imports `otto.brief`, `otto.lead_digest` and `otto.lanes`; its duplicated copies are gone; the relay's focused tests are green. | [ ] |
| C7b-3 **Chunk record.** Record this chunk: the six rubric lines, its rows, its classification inputs and its ACCEPT receipt. | N | C7b-1 | `dev/projects/live-improvement-loop/chunks/C7b-software-template-adoption.md` | This page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/templates.py",
  "tests/test_software_org_template.py",
  "dev/projects/live-improvement-loop/chunks/C7b-software-template-adoption.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/templates.py` matches `otto/**`, the protected path that carries the organisation catalogue. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C7b-software-template-adoption.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
