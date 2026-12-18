# Tasks — Multi-repo delivery

[Plan](plan.md) · [Inputs](inputs.md)

The [plan](plan.md) sets the scope and the branch policy `project/multi-repo-delivery`. Before each `GO`, pin the sources, check the dependency against the actual interface and reserve the permitted paths. A single-repo workspace keeps today's behaviour: nothing here runs unless a project selects it.

**Task ids:** MR-1 to MR-6.

**Critical path:** MR-1 → MR-4 → MR-5 → MR-6. MR-2 and MR-3 run beside MR-4 after MR-1.

**Test inventory:** Otto's check registry and `otto check`; `tests/test_chunks.py`; `tests/test_packaging.py`; the new focused tests named per card; the external multi-repo fixture in MR-6.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| MR-1 **Workspace snapshot lockfile.** Fix the immutable revision of each named repository in one `snapshot.json`, detect drift between the lockfile and the working copies, and check out the pinned revisions before a run. Report a verification failure as an environment fault (`exit 3`, ENV) distinct from a test failure. | N | — | `otto/snapshot.py`, `otto/cli.py` snapshot subcommand wiring, focused `tests/test_snapshot.py`; no record kind and no delivery authority | A pinned checkout reproduces the recorded revisions; a moved working copy is refused as drift; a missing or unverifiable repository exits 3 (ENV) while a failing case exits non-zero as a test failure | [ ] |
| MR-2 **Cross-repo release graph.** Resolve one release's target repositories and branches, verify ancestry with `ls-remote`/API reads rather than local trust, and carry unfinished work forward explicitly. | X | MR-1 | `otto/release_graph.py`, `otto/cli.py` graph wiring, focused `tests/test_release_graph.py`; read-only reads against configured remotes | A recorded release resolves to its exact repository/branch set; a forged local branch is rejected because ancestry is re-read from the remote; carried work is listed, not silently dropped | [ ] |
| MR-3 **Repo-qualified scope enforcement.** Extend the chunk admission and PR-diff recheck so a card's declared scope is proved against the actual changed paths of its pull request per repository. | N | MR-1 | `otto/landing_scope.py` and the multi-repo extension to `otto/chunks.py`, `tests/test_chunks.py` extension, focused `tests/test_landing_scope.py` | A change whose paths match its declared scope in every repository passes; a path outside the declaration in any one repository is refused at its line, naming the repository | [ ] |
| MR-4 **Producer-consumer contract check.** Validate an artifact a repository exports against the downstream repository that consumes it, before publication. | N | MR-1 | `otto/consumer_contract.py`, `otto/cli.py` check wiring, focused `tests/test_consumer_contract.py` | A compatible producer/consumer pair passes; a changed exported shape its consumer cannot read is refused before publish | [ ] |
| MR-5 **Optional release-train template.** Add `templates/release-train/` as a selected template: a final manifest that is immutable once frozen, readiness and chokepoint detection with cycle rejection, and an owner approval gate. It composes MR-2, MR-3 and MR-4. | X | MR-2, MR-3, MR-4 | `templates/release-train/template.toml` and its documents, `otto/templates.py` catalogue/selection as needed, focused `tests/test_release_train.py` | A workspace selects the train deliberately and passes `otto check`; the frozen manifest is re-read immutably; a cycle is refused; publication without the owner approval gate is refused; a single-repo project that selects nothing is unchanged | [ ] |
| MR-6 **External non-Astrid graduation proof.** Complete one cross-repo change on an unrelated multi-repo fixture with zero Astrid-specific code. | N | MR-5 | Fixture repositories and a recorded run under `evidence/`; no product code unless the run exposes a defect | The fixture completes the full mechanism with no Astrid import or checkout; every claim is linked to its recorded run | [ ] |

Card detail is added below the table only where the scope line is not enough. Each proof names the observable result and how to verify it; no card adds a second runner, registry or approval.

MR-2 is rated `X` because correctness depends on difficult ordering, concurrency and carried-work recovery: a wrong ancestry assumption can survive the card's own proof. MR-5 is rated `X` because the manifest-immutability and chokepoint/cycle invariants cross several modules without a single existing test.
