# Select release delivery

Release delivery is opt-in. Ordinary workspaces keep their existing project templates and backlog. The package supplies `release.md`, `lane.md`, `declarations.toml`, `delivery.toml` and `navigation.md` in this directory; it does not add another project template inventory or authorize a run.

Use the installed `otto.delivery.delivery_setup` consumer of the same `otto.cli.preview_setup` and `apply_setup` used by workspace setup. First create a fresh workspace with `otto new` (or select an existing Git workspace) and create any genuinely new projects with `otto.templates.create_project`. Existing projects are never recreated. For a populated repository, choose its actual Git root and workspace root separately, plus existing owner/intake records and independently confirmed context/custody references.

- Pass `release`, `lane` and `projects` as canonical identity strings. The default adopts existing records in place, including a continuing lane at its original path; their membership must match the selected projects. The explicit `create_records=True` selection creates only a new release and lane at `releases/<release>.md` and `releases/<release>/briefs/<lane>.md`, or skips exact matching bytes on a retry. It never replaces authored records. Projects must already have their canonical pack.
- The default declaration is append-only for compact `kinds`. A workspace with a complete compatible release/lane declaration keeps its own paths, vocabulary and other local policy. Partial/incompatible delivery declarations and undeclared legacy layouts need a separately reviewed local mapping; no conversion or replacement is inferred. Existing local navigation is preserved. The `delivery` pipeline uses the declared pipeline directory, and an equivalent existing pipeline retains its bytes.
- A changed `otto.toml` is a create-only conflict until the caller supplies the exact F-3 `reviewed_updates` entry, containing its observed prior file identity, governing owner and actual authority receipt. The composer accepts reviewed updates only for this file, not release/lane/project records or other local policy. Review the exact appended resource before authorizing that change. Candidate mode (`candidate=True`) is explicit and unqualified; otherwise the installed release must match the declared verified pin.
- With no `preview_id`, `delivery_setup` is read-only. After independent authority/custody verification, apply only the exact returned `preview_id` with the same selection and reviewed update. Refresh if source, selection or package changes. Inspect F-3's refusal/partial/no-op receipt and use its recovery rules; no global rollback or external effects are inferred.

## Task review

Apply [one authoritative home](../../guidance/operating-contract.md#one-authoritative-home) at handoff; the task's Scope is a forecast. At acceptance compare the actual change with the outcome, the author's explanation and the proof. Surface additional paths from `recheck_pr_scope` in the existing review via `advisories`. Only `reasons` indicate a failed check. A path mismatch alone never withholds a candidate or creates another review round. Repository authority, custody, protected paths and independent proof retain their own checks.

Example of the installed API (identity strings and authority references here are examples, not real authority):

~~~python
from pathlib import Path
from otto.delivery import delivery_setup

repo = Path("/actual/repository")
workspace = repo / "workspace"
options = dict(release="next-release", lane="continuing-lane",
               projects=("existing-project",), owner="README.md",
               intake="agent/triage.md", context={"custody": "actual receipt reference"})
preview = delivery_setup(repo, workspace, **options)
# If configuration needs an update, reconcile the refused preview with its
# owner. Only after reviewing the exact delta supply the observed identity,
# owner and authority as options["reviewed_updates"] for workspace/otto.toml.
# Preview again, then apply only its accepted ID with the identical options.
~~~

After an accepted scratch apply, inspect `otto pipeline show delivery release:next-release` and the actual records, not a new task ledger. Regenerate existing views/skills only through their normal separately authorized commands. Structural membership is not active ownership or start authority; RD-4/RD-5 add guarded delivery invariants and qualification, and RD-6/RD-7 own the integrated installed rehearsal and actual adoption.
