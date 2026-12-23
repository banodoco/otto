# P1-6 — Read-model neutrality proof

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md)

**Card:** P1-6 — *Neutrality proof: two vocabularies (one non-dev) + missing-binding refusal, tied to the P1-2/P1-3 subtraction.*
**Route:** X. **Depends on:** P1-5 (merged, [#769](https://github.com/banodoco/otto/pull/769)).

**Verdict:** pass. One neutral read model runs two distinct domain vocabularies — one a
non-dev art organisation carrying zero Python — and refuses a declaration that
omits a required binding through the single `P1-0b` channel, *because* the
unified projection is the only definition.

## What is proved

The proof is one new test module, `tests/test_read_model_neutrality.py`, over
three fixtures. It makes three falsifiable claims.

### 1. Two vocabularies, one read model (green)

| Vocabulary | Fixture | Domain | Python |
| --- | --- | --- | --- |
| Non-dev art org | `tests/fixtures/art` | `piece`, `series`, `channel`, `campaign` + `belongs-to` / `airs-on` / `presents` | **none** |
| Adapter-backed dev org | `tests/fixtures/marketing` | `goal`, `project`, `campaign`, `issue`, `idea` | `scripts/workspace.py` |

Both resolve through `workspace.resolve` → `views.plan` → `application.describe`
with `ok=True` and no view errors. The vocabularies are genuinely different
(the dev org declares kinds — `goal`, `project`, `issue`, `idea` — that the art
org never mentions), so no single domain's vocabulary is baked into the core.

`test_non_dev_org_carries_no_python` pins the non-dev property mechanically: the
art fixture contains no `*.py` at all and its `otto.toml` binds no
`[adapters]`, `[checks]`, `[views]` or `[transitions]` Python.

### 2. A missing binding is refused (red)

`tests/fixtures/art-missing-binding` declares the `piece` record kind with **no**
`[ids.piece]` policy — a required binding. `workspace.resolve` returns a refused
`Outcome`: code `located-error`, detail `missing ID policy for kind piece`, and a
non-`None` `where` locating it in the declaration. `raise_if_refused()` raises
the one `Refused` base.

The refusal is *caused* by the missing binding, not the fixture: appending the
`[ids.piece]` policy turns the same tree green (verified out-of-tree).

### 3. It fires because the unified projection is the **only** definition

This is the tie to the P1-2/P1-3 subtraction.

- **One verdict across every seam.** `workspace.resolve`, `views.plan` and
  `application.describe` all return the *identical* `(ok, code, detail)` for the
  same bad declaration. A second, divergent definition would let one seam accept
  what another refuses; they cannot disagree.
- **One home per parser (P1-2).** An `ast` scan of `otto/**/*.py` finds
  `matches`, `parse`, `REPO`, `REPO_PATTERN` and `FENCE` defined **only** in
  `otto/core/documents.py`.
- **One `Finding` projection (P1-3).** The same scan finds `project_finding`
  defined **only** in `otto/health.py`, and
  `otto/dispatch_types.Finding.to_dict` reads through it.

## Proof (this host, candidate head)

```
python3 -m unittest tests.test_read_model_neutrality   # 6 tests OK
```

Each claim also fails closed if the invariant is broken (the test is not
vacuous): binding the missing policy flips claim 2 green, and adding a second
parser or projection definition fails claim 3.

## Limit

P1-6 proves the read model only. It does not prove write authority (P2's) and
does not remove CLI sprawl (P3's). The `astrid-marketing` two-part deletability
test is completion item 4 of the plan and is tracked separately.
