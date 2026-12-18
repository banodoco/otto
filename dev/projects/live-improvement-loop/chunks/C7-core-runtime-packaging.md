# Chunk C7 — core runtime packaging: promote the relay's primitives into Otto

[Plan](../plan.md) · [Tasks](../tasks.md) · [Rounds](../rounds.md) · [Chunk check rubric](../../../../templates/contribution/chunk-check.md)

**Chunk:** C7 · **Class:** complex · **Target repository:** `banodoco/otto` · **`pr_base`:** `main` · **Branch:** `loop/c7-core-runtime-packaging`

**Admission:** `ACCEPT` — receipt `chunk_sha256` `b04a3eec0e09416b1cc0fa5e8bcc6a8ea9d6a3141125a62c7e95397b2f18c546` bound to this page's canonical text with this line removed ([Classification](#classification)); the class, `pr_base` and rows above and below are covered.

One chunk, one page, one pull request: the loop's distribution step. The runtime primitives the loop proved in the relay move into Otto core, so `personal-relay` becomes a thin host wrapper and every adopting workspace inherits the improvements by `otto upgrade` instead of by copying files. The six lines below are answered in place; the classification is mechanical, not asserted.

**1. Prior art.** Inspected `otto/` and the relay: the primitives already exist and are proven — `personal-relay/otto_tools/brief.py` (one deterministic four-layer launch renderer), `personal-relay/otto_tools/lead_digest.py` (`kind: "lead-digest"`, the Lead's one check-in and workspace rollup) and `personal-relay/relay/lanes.py` (the single-writer supervisor with a `usd_per_hour` cap and a `3×` repeat-failure pause). Otto core already ships the org-template machinery (`otto/templates.py::ORGANISATION_CATALOGUE`, whose `software` entry composes `templates/delivery/*` and `templates/dispatch/*`) and `compose`/`upgrade`. What is missing is the promotion: the primitives live outside the package, so no consumer inherits them, which is the "same improvement, copied by hand" the loop exists to delete.

**2. Layer home.** Core and template, per `otto:workstreams/building-on-otto`: the promoted mechanisms are workspace-neutral and read-nothing beyond the observations the caller supplies (`otto/brief.py`, `otto/lead_digest.py`, `otto/lanes.py`), and the `software` organisation template is the packaged opinion that ships them (`otto/templates.py::_SOFTWARE_V1`). No repository, workspace or operator command is named in core; the workspace supplies its own lanes, boards and metric contract. Path matching and the digest's `summary` contract are reused, not re-declared.

**3. Lane / project home.** No new lane and no new project. The chunk is the loop's own distribution ([plan.md](../plan.md), standing task IL-0) and lands as rows under the existing `N` route in [tasks.md](../tasks.md). Its consumers are every workspace that selects the `software` organisation template; the relay keeps custody of its host wrapper only.

**4. Bounded scope.** Target repository `banodoco/otto`, `pr_base` `main`, branch `loop/c7-core-runtime-packaging`, one PR. Three rows, no dependency outside itself. Non-goals: no move of any consumer pin; no release, tag or package publication; no change to the `lead-digest` `schema_version` or its `summary` keys; no new hosted service; and no other worktree or running process.

**5. Authority and invariants.** Trusted `main` only; one writer on `otto/brief.py`, `otto/lead_digest.py`, `otto/lanes.py` and `otto/templates.py`. The promoted code keeps its behaviour and its contract; the template only adds the documents and a `software` wiring entry, and a pin still previews before it applies. Permissions do not widen: the supervisor is still the only writer and still holds the one writer lock. Owner gates unchanged — no spend, no publication, no release, no tag. Core names no consumer; `personal-relay` is not modified here.

**6. Proof and rollback.** Focused proof: `python3 -m unittest tests.test_brief tests.test_lead_digest tests.test_lane_supervisor` green, and `otto new --template software` previews the promoted documents while `otto check` stays green in `dev/`. Rollback is one PR revert — the change is additive and the relay keeps its copy until a later consumer step. Loop delta: a primitive improved once reaches every workspace by `otto upgrade`; [rounds.md](../rounds.md) records the round.

## Proposed tasks.md rows

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| C7-1 **Promote the brief renderer.** Move `otto_tools/brief.py`'s four-layer launch renderer into core as `otto/brief.py`, keeping its output byte-for-byte and its routes. | N | — | `otto/brief.py`, `tests/test_brief.py` | `python3 -m unittest tests.test_brief` green; the rendered brief is unchanged against the relay's fixture. | [ ] |
| C7-2 **Promote the digest and the supervisor.** Move `otto_tools/lead_digest.py` and `relay/lanes.py`'s supervisor into core as `otto/lead_digest.py` and `otto/lanes.py`, keeping `schema_version`, the `summary` keys and the writer lock. | N | — | `otto/lead_digest.py`, `otto/lanes.py`, `tests/test_lead_digest.py`, `tests/test_lane_supervisor.py` | Focused tests green; the digest's `summary` keys are unchanged; one writer lock is still enforced. | [ ] |
| C7-3 **Wire the `software` template and record the chunk.** Add the promoted documents to `_SOFTWARE_V1` so `otto upgrade` inherits them, and record this chunk. | N | C7-1, C7-2 | `otto/templates.py`, `tests/test_software_org_template.py`, `dev/projects/live-improvement-loop/chunks/C7-core-runtime-packaging.md` | A `software` preview lists the promoted documents; this page classifies as `complex` and its `chunk_sha256` recomputes; `otto check` stays green in `dev/`. | [ ] |

## Classification

The classifier's inputs, exactly:

```toml
touched_paths = [
  "otto/brief.py",
  "otto/lead_digest.py",
  "otto/lanes.py",
  "otto/templates.py",
  "tests/test_brief.py",
  "tests/test_lead_digest.py",
  "tests/test_lane_supervisor.py",
  "tests/test_software_org_template.py",
  "dev/projects/live-improvement-loop/chunks/C7-core-runtime-packaging.md",
]
repos = ["banodoco/otto"]
lanes = ["live-improvement-loop"]
deleted_lines = 0
changes_authority_or_schema = false
```

`classify_chunk` returns `complex`: `otto/brief.py`, `otto/lead_digest.py`, `otto/lanes.py` and `otto/templates.py` match `otto/**`, the protected paths that carry the package's mechanism and the organisation catalogue. It is a single-repository, single-lane, additive change and it is still `complex`, which is the point of proving the class mechanically instead of arguing it.

The record cannot carry a SHA-256 of itself. The immutable chunk SHA is recorded in the `**Admission:**` line above (`chunk_sha256`), taken over this page's canonical text with the admission line removed — reproduce it with `python3 -c "import sys; from otto.chunks import chunk_sha256; print(chunk_sha256(''.join(l for l in open(sys.argv[1]) if not l.startswith('**Admission:**'))))" dev/projects/live-improvement-loop/chunks/C7-core-runtime-packaging.md`. Any later material edit invalidates that acceptance. Admission is not activation, integration, publication or deployment authority.
