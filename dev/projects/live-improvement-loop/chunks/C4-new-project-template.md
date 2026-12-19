# Chunk C4 — `otto new project <slug> --template <name>`

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C4 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c4-new-project`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `d29bd0c986ec29c06d92584f6b9b317ba0f641d65961c6b63f20c69a898020ba` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's create-by-command chunk, carrying IL-6 ([tasks.md](../tasks.md)) as its execution truth. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Searched `otto/` and `templates/`: the mechanism already exists and is only unexposed — `templates.py::project_template_files` renders a pack from a selected manifest without writing, and `templates.py::create_project(workspace, folder, *, template="standard", ...)` materialises it with destination and identity refusals before any write. `cli.py`'s `new` verb creates a *workspace* (`_new_workspace`) and names no project; `templates/project/` (the `standard` pack) and `templates/loop/` (the `loop` pack) are both already selected by `project_templates = ("standard", "loop")`. Nothing exposes `create_project` on the command line, so this chunk adds the verb, not the mechanism.

**2. Layer home.** Core and template, per `otto:workstreams/building-on-otto`: the verb is package code (`otto/cli.py`, `otto/templates.py`), and the packs it renders are the packaged templates (`templates/project/`, `templates/loop/`). The workspace supplies its own declared pack root and locator through `otto.toml`; core names no workspace. No new template file is added.

**3. Lane / project home.** No new lane and no new project. The chunk lands as rows under the loop's `N` route in [tasks.md](../tasks.md), carrying IL-6, and closes the loop-template tie: a loop pack is created by the same command that creates any pack.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c4-new-project`, one PR. Two rows, no dependency outside itself. Non-goals: no change to `create_project`'s or `project_template_files`'s contract beyond exposing them; no new template, no network, no GitHub credential; no overwrite or migration of an existing pack; no release, tag or consumer pin; no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/cli.py`, `otto/templates.py` and `tests/test_builtin_templates.py`. The creation seam keeps its refusals: a destination that exists, a slug that is not one safe path component, and an identity that already exists all refuse before any write, exactly as `create_project` already does. Permissions do not widen and the verb infers no work or authority from a title. Owner gates unchanged — no spend, no publication, no release, no tag.

**6. Proof and rollback.** Focused proof: `otto new project sample --template loop` writes the pack with `**Template:** loop`, and `python3 -m unittest tests.test_builtin_templates` green; a repeated slug is refused. Rollback is one PR revert — the change is additive and exposes an existing function. Loop delta: the loop creates its next pack by command instead of by hand; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C4-1 **`otto new project` verb.** Expose `create_project`: parse `otto new project <slug> --template <name>`, resolve the workspace's declared pack root and locator, and keep every creation refusal. | N | — | `otto/cli.py`, `otto/templates.py` | `otto new project sample --template loop` writes the pack with `**Template:** loop`; an existing slug is refused before any write. | [ ] |
| C4-2 **Pack tests and chunk record.** Prove the verb over the shipped `standard` and `loop` packs and record this chunk. | N | C4-1 | `tests/test_builtin_templates.py`, `dev/projects/live-improvement-loop/chunks/C4-new-project-template.md` | `python3 -m unittest tests.test_builtin_templates` green; this page classifies as `complex` from the block below and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/cli.py",
  "otto/templates.py",
  "tests/test_builtin_templates.py",
  "dev/projects/live-improvement-loop/chunks/C4-new-project-template.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/cli.py` and `otto/templates.py` match `otto/**`, the protected paths that carry the package's command surface and its template mechanism. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C4-new-project-template.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
