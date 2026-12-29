# Provenance — the `astrid-dev` witness fixture

The LS-6 cross-workspace oracle needs a **second real software workspace** as a
witness, and `dev/strategy.md` plus the Templates lane's standing ruling
("a piece enters a template only when Otto dev and astrid-dev, or two other real
workspaces, both use it") name **astrid-dev** for it. A committed test cannot
clone an external repository, so this fixture is that real workspace **made
reproducible**. It is not an unspecified synthetic fixture.

| Item | Value |
| --- | --- |
| Source repository | `https://github.com/banodoco/astrid-dev` |
| Source revision | `6641fd2447ee5e53f801bd7a043694daf1f10947` (2026-12-20, the merge of `#5154`) |
| Source checkout | `/home/ec2-user/astrid/astrid-dev` (the orchestrator's real checkout) |
| Otto revision this fixture was derived and executed against | `banodoco/otto@792258ae1342d97c5e2604368c2b8f7d14efae1c` |

## Files carried verbatim

Each of these is the file's exact bytes at the source revision (copy them back
with `git -C <checkout> show 6641fd24:<path> > <fixture>/<path>`):

- `strategy.md`
- `pipelines/delivery.toml` — byte-identical to the package's
  `templates/delivery/delivery.toml`, which is what makes astrid-dev a
  *delivery-selected* workspace in the package's own terms.
- `releases/12.md` — one real release record, so the declared `release` kind
  reads a real record rather than an empty root.
- `templates/project/` — the workspace's own project starter
  (`inputs.md`, `plan.md`, `tasks.md`, `qualification/`, `speed/`, `sweep/`).
- `plans/100-language-independent-foundation/` — one real pack
  (`plan.md`, `inputs.md`, `tasks.md`); its `inputs.md` carries exactly one
  `## Owner decisions` section, which is the decision surface the oracle reads.

## `otto.toml` — derived, not verbatim

`otto.toml` is astrid-dev's own declaration at the recorded revision, narrowed
to the surfaces the oracle reads and re-expressed with the **package's own**
declaration schema. The translation is forced, and every step is listed here:

1. **The executable hooks are removed** — the `[adapters]`, `[checks]`,
   `[transitions]`, `[views]` and `[skills]` tables. They point at
   workspace-local code (`scripts/otto_dev.py`, ~450 KB) pinned to a different
   Otto revision that the current source cannot import; they are the
   workspace's own code, not the declaration semantics under test.
2. **`[paths]` is narrowed** to the directories this fixture carries
   (`pipelines`, `templates`, `pack_templates`, `projects`, `releases`), each
   keeping astrid-dev's own value. The dropped keys (`agent`,
   `skills_output`, `vision`, `gaps`) name directories whose roots
   (`releases/`, `plans/`, `vision/`) are tens of megabytes in the real
   checkout and are not read by any clause.
3. **The `[[record_kinds]]` readers are re-expressed** — `reader = "adapter"`
   becomes the package's native `reader = "headers"` — and the six declared
   kinds are narrowed to the four the oracle reads (`project`, `release`,
   `lane`; `goal`, `gap` and `issue` are dropped with their roots). The
   corresponding `[ids.*]` policies keep astrid-dev's own `policy` and
   `pattern`, with `source = "adapter"` re-expressed as the native `parent`
   (one pack folder per project) or `stem` (the file's own name).
4. **The `[[relation_kinds]]` tables are verbatim** — `has-lane` and
   `includes-project` are exactly astrid-dev's declarations, which are exactly
   the canonical pair the software organisation template selects.

Nothing else is added: no field bindings, no checks, no views, no policy.
What remains of the declaration is astrid-dev's, and the fixture is
delivery-selected on the same terms Otto dev is — which is the property the
oracle's software-behaviour clause reads.
