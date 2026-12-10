# DS-1 branch-only experiment and manager proof

Keep this directory on the task branch. Only `../evidence/ds-1.md` may be
landed; use its immutable task-commit links to inspect these files afterwards.
This is an executable experiment awaiting manager execution, not a released
Otto schema or a consumer migration.

## Inputs and installation boundary

The manager needs Python 3.11 or later, Git, venv/pip and a locally available
setuptools/wheel build backend. The observed working venue is Python 3.11.18
with setuptools 84.2.1 and wheel 0.48.0. Select its interpreter explicitly;
Python 3.14.3 without that backend failed and remains failed evidence. The runner installs without an index, dependency
download or build isolation. An unavailable prerequisite is a recorded failure,
not permission to fetch or silently substitute a package.

Supply three existing local clones containing these exact objects:

| Clone | Required object |
| --- | --- |
| Otto | Task SHA from READY-PROOF, descendant of `737ceadf7a0b139d3eed51942d23de548d83f7f8` |
| Otto | v0.3.0 `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| Otto | v0.3.1 `c9769e72a1339ca8dcfd9b360374b27e7bab82f9` |
| Otto | v0.4.0 `6587318bf07f201d215f6ca859b29c3777e3d076`, the actual task dev workspace pin |
| Marketing | `ff9a8107951c5619404c9fd6dac80c02191f2b08`, pin v0.3.0 |
| astrid-dev | `c261c5ab845b490e96a41ac0b8f6780bef8e020a`, pin v0.3.1 |

The planning Marketing/Dev SHAs are witnesses of earlier behavior, not
migration bases. Current witness identities, source hashes, counts and the
AD-1 inventory pin are in `fixtures/source-locks.json`. No raw consumer
snapshot is embedded here. `fixtures/ad1-script-map.json` classifies every
one of the 41 individually named retained scripts/tests and the wider 352-path
retained script closure. None is authorized for deletion by DS-1.

## Exact-head commands

Set `DS1_HEAD` to the full SHA in the author's READY-PROOF and set the three
source paths. Do not resolve a later branch tip and silently substitute it.
These are the complete manager entry commands:

```bash
DS1_PYTHON="$(command -v python3.11)"
DS1_OTTO=/absolute/path/to/otto
DS1_MARKETING=/absolute/path/to/astrid-marketing
DS1_ASTRID=/absolute/path/to/astrid-dev
: "${DS1_HEAD:?Set DS1_HEAD to the full READY-PROOF SHA}"
DS1_BOOTSTRAP=$(mktemp -d)
DS1_RUN="$DS1_BOOTSTRAP/proof"
"$DS1_PYTHON" --version
git -C "$DS1_OTTO" show "$DS1_HEAD:dev/projects/declared-workspace-shapes/prototype/run_manager.py" > "$DS1_BOOTSTRAP/run_manager.py"
"$DS1_PYTHON" "$DS1_BOOTSTRAP/run_manager.py" \
  --otto-source "$DS1_OTTO" --marketing-source "$DS1_MARKETING" \
  --astrid-source "$DS1_ASTRID" --run-dir "$DS1_RUN" \
  --head "$DS1_HEAD" --python "$DS1_PYTHON" --list-commands > "$DS1_BOOTSTRAP/commands.json"
"$DS1_PYTHON" "$DS1_BOOTSTRAP/run_manager.py" \
  --otto-source "$DS1_OTTO" --marketing-source "$DS1_MARKETING" \
  --astrid-source "$DS1_ASTRID" --run-dir "$DS1_RUN" \
  --head "$DS1_HEAD" --python "$DS1_PYTHON"
```

Stop the bootstrap if `git show` fails. `--list-commands` has no side effects
and emits every ordered inner command, working directory and prerequisite.
The run creates new disposable clones and four isolated package environments;
the source checkouts are read-only. No remote clone/fetch/push, issue request,
astrid-dev CLI or product runner is invoked. Prepare uses local Git
`rev-parse`, `clone --no-hardlinks --no-checkout` and detached checkout of
the selected SHA for each baseline/candidate/rollback role.

The runner applies and records `ASTRID_DEV_REPOSITORY=banodoco/astrid-dev`
in every command environment; local-clone origins cannot supply GitHub identity.
No manual outer export is needed. The interpreter, backend versions and installed
package paths are recorded by explicit preflight/provenance commands.

The runner writes `report.json` and one log per command under `DS1_RUN`.
A dependency failure produces `NOT_RUN` with its reason; an attempted
nonzero command produces `FAIL`. The outer exit is nonzero unless every
step returned zero. Initial check failures remain in the report even if a
later disposable generation succeeds. Never turn a missing dependency,
skipped unittest or unavailable checkout into a pass.

## Complete inner-command inventory

The exact absolute argv are emitted by `--list-commands`. This table names
all 69 steps and their purposes. `P` means the prototype directory in the
exact-head disposable Otto checkout; each Python/CLI comes from the indicated
candidate, v0.3.0, v0.3.1 or v0.4.0 environment.

| Step IDs | Command and proof boundary |
| --- | --- |
| environment-preflight | Explicit interpreter `-c ENVIRONMENT_PROBE`: Python version, local setuptools.build_meta availability and setuptools/wheel/pip versions |
| verify-task-object | `git cat-file -e SHA^{commit}` |
| verify-base-ancestry | `git merge-base --is-ancestor BASE SHA` |
| clone-candidate; clone-pin030; clone-pin031; clone-pin040 | Local `git clone --quiet --no-hardlinks --no-checkout`, four new directories |
| checkout-candidate; checkout-pin030; checkout-pin031; checkout-pin040 | `git checkout --quiet --detach SHA`, exact object for each |
| venv-candidate; venv-pin030; venv-pin031; venv-pin040 | `python -m venv --system-site-packages`, four new environments |
| backend-candidate; backend-pin030; backend-pin031; backend-pin040 | Each new environment `python -c ENVIRONMENT_PROBE`, before its offline install |
| install-candidate; install-pin030; install-pin031; install-pin040 | `python -m pip install --no-index --disable-pip-version-check --no-deps --no-build-isolation CHECKOUT` |
| package-candidate; package-pin030; package-pin031; package-pin040 | Each installed environment `python -c PACKAGE_PROBE SHA`: records version/import path/checkout identity; refuses an import outside the selected venv |
| clone-otto-dev-pinned; checkout-otto-dev-pinned | Local clone and exact task-head checkout for the declared-pin Otto workspace check, separate from the source-package workspace |
| prepare-marketing; prepare-astrid | `python P/manager.py prepare --consumer NAME --source CLONE --sha SHA --target NEW` |
| prototype-fixtures | `python -m unittest discover -v -s P -p test_*_cases.py`: 54 synthetic tests |
| static-payload | `python P/static_check.py`: syntax, complete script-map coverage, measured line counts |
| existing-heading-locator | `python P/heading_locator_probe.py OTTO ASTRID_BASELINE`: unchanged source helpers, seven headings |
| otto-dev-skills-source; otto-dev-check-source | Candidate `otto --root OTTO_CANDIDATE/dev skills build`, then `otto --root OTTO_CANDIDATE/dev check` |
| otto-dev-skills-pin040; otto-dev-check-pin040 | v0.4.0 `otto --root OTTO_DEV_PINNED/dev skills build`, then `check` on the same task head in its separate copy |
| marketing-old-tests | v0.3.0 `python -m unittest discover -v -s tests -p test_made_with_astrid_posts.py`: six existing tests |
| marketing-baseline-skills; marketing-candidate-skills; marketing-rollback-skills | Each copy/package `otto --root COPY skills build`, required before checks |
| marketing-baseline-check-initial; marketing-candidate-check-initial; marketing-rollback-check-initial | `otto check` after required skills build and before view generation on each prepared copy |
| marketing-baseline-generate; marketing-candidate-generate; marketing-rollback-generate | `otto views generate` on each prepared copy |
| marketing-baseline-check-generated; marketing-candidate-check-generated; marketing-rollback-check-generated | `otto check` after generation on each prepared copy |
| marketing-baseline-snapshot; marketing-candidate-snapshot; marketing-rollback-snapshot | `python P/manager.py snapshot --root COPY --output REPORT` |
| producer-disabled | `python P/manager.py audit --root MARKETING_CANDIDATE` |
| marketing-baseline-diagnostics; marketing-candidate-diagnostics | Separate package/provider processes: `python P/diagnostic_cases.py --root COPY --output REPORT`, 13 paired cases each |
| marketing-diagnostic-parity | `python P/manager.py diagnostics-compare --baseline REPORT --candidate REPORT` |
| marketing-parity | `python P/manager.py compare --baseline baseline.json --candidate candidate.json` |
| marketing-second-generate | Candidate `otto views generate` again |
| marketing-second-snapshot | `python P/manager.py snapshot --root MARKETING_CANDIDATE --output candidate-second.json` |
| marketing-noop | `python P/manager.py compare --baseline candidate.json --candidate candidate-second.json` |
| marketing-revert | `python P/manager.py compare --baseline baseline.json --candidate rollback.json` |
| astrid-baseline-check | v0.3.1 `otto check` in prepared astrid baseline |
| astrid-baseline-snapshot | v0.3.1 `python P/manager.py snapshot --records-only --root ASTRID_BASELINE --output REPORT` |
| astrid-independent-slice | Candidate `python P/manager.py astrid-slice --root ASTRID_CANDIDATE --baseline REPORT --output REPORT` |
| astrid-pinned-source-check | v0.3.1 `otto check` in prepared astrid candidate, preserving the unadopted consumer's actual package/registrations |
| retained-domain-fixtures; retained-domain-fixtures-candidate | Respective package `python P/retained_checks.py --root ASTRID_COPY`: the same 16 unchanged domain tests in both environments |

## Interpretation of results

Marketing's candidate declares only the experimental provider; its former
`scripts/workspace.py` is renamed to `workspace.py.disabled`. It cannot
satisfy the new provider's check or view generation. The baseline and rollback
retain the selected old pin/config/adapter. Compare complete record identities,
raw fields and locations, the sorted multiset of located edges, all 17 view
names/regions and exact output-byte SHA-256 values. The second generation and
rollback must reproduce those bytes. Stale output must fail. Full wording from
each diagnostic producer is retained; outcome and primary authored line must
match, except the explicit impossible-date tightening.

Both diagnostic copy stages preserve symlinks: prepared disposable to seed,
then seed to each case workspace. Generated skill packages and their regular
files are retained; their `repo` links are copied as links, with target text
unchanged, never recursively dereferenced. Absolute links are not rebased.
Only `.git` and `__pycache__` are omitted, as before. The harness writes the
planted document in each private workspace, never through a generated link.
Unplanted configured-provider preflight, adapter containment and all 13 paired
cases remain mandatory. Full generated-package validity is still checked by
the separate real skills-build and Otto-check steps above.

The Dev slice uses the baseline adapter's canonical identities and source
locations as the registry. The candidate independently reads the authored
headers, task tables and ledgers; it never copies old derived edges as output.
It compares 127 plan headers' binding availability, 165 project-gap edges,
131 frozen memberships/issue identities and selected rows in plans 66, 67, 70,
107 and 123. HP-1 must resolve its four row addresses. This is not readiness:
the current CC-7d is ticked and CS-13 remains an open carry.

`astrid-pinned-source-check` uses the existing Dev adapter and its declared
v0.3.1 package. It proves stock consumer validity on that pin. The independent
slice uses the task package and is the separate declaration proof. The manager
observed duplicate leader and inactive delivery-guard failures when the whole
unadopted Dev workspace was checked under later defaults; that incompatibility
remains explicitly recorded, not relabelled as a pass. Retained tests preserve
catalog ordering/regions, Draft refresh, Final immutability, carry rendering,
stale detection and gap/ledger checks. They do not prove every current live
Dev catalog/status/carry byte after an adoption; DS-10 must repeat that complete
consumer comparison at its actual owner-authorized adoption head.

Record the exact task head, source/pin identities, every exit and every
`NOT_RUN` reason on board #130. Keep raw private consumer data in the
manager's proof workspace. Findings 1–9 map to methods, front doors, expected
results and explicit author `NOT_RUN` results in
`fixtures/finding-results.json`. Do not edit this receipt to imply that
syntax parsing executed tests.

## Experiment limits and next cards

`marketing.toml` and `astrid.toml` are sidecar transport, not accepted
stock Otto config. DS-2 must bind shapes after one canonical record load, then
pass the bound batch to the graph, checks and views. The Marketing bridge is
edges-only because the current additive adapter API cannot replace generic
record objects. Dev is intentionally supplied adapter identities separately.
The core experiment uses public Otto types/helpers; private consumer parsing
is absent from the candidate bridge.

Row writes return proposed text only. No locks, writes, compare-and-swap,
publication, live GitHub lookup, task dispatch or readiness is claimed.
Grandfathering proves an exact-byte predicate; DS-4b owns real base/diff and
inventory integration. Stable post IDs and a digest equality seam do not
authorize a send. Owner-approved exact item/version/account/destination
evidence remains Marketing/DT policy.

No section kind is needed for the witnessed aspiration headings: existing
section/anchor helpers plus SourceLocation and IdResolver suffice. The wider
structured schema, installed wheel/root/nested proof, milestone evaluation and
consumer migrations remain the later cards named in the mergeable contract.

## Manager proof return and repair history

[Manager return](https://github.com/banodoco/otto/issues/130#issuecomment-7574346624)
exercised the original head `5f6c059d8526debbc08591cd1af6207d0be89c9f`. Its three
venues, passing evidence and real failures remain in
`fixtures/manager-proof-return.json`; raw logs remain in the manager's named
local directories. The author has not read those local logs or rerun runtime
proof here. Original 40-fixture and snapshot successes do not imply that the
repaired 52-fixture suite or formerly blocked steps passed.

The invalid v0.3.1/current-Otto-dev pairing is replaced by the package actually
declared in that workspace: v0.4.0. Source and declared-pin jobs each build
skills in a separate task-head copy. Stock Dev checks stay on its actual v0.3.1
pin; candidate shape computation and both retained-fixture environments remain
separate. No guidance replacements, fictitious lanes or guard suppression are
introduced to simulate a whole-consumer upgrade.

Candidate repairs select only the gap-document link family before canonical
resolution, attribute orphan rows to their selected/omitted table context, and
keep event-relative campaign prose without inventing dates. Concrete campaign
ranges remain validated. Diagnostic containment canonicalizes temporary roots
and retains escape, missing-provider and enabled-legacy refusals. The original
13 paired cases remain unchanged; six harness boundary tests, four campaign
tests and two gap/table regressions extend the synthetic suite to 52.

The next manager recovery run at `1e6608c3b41f6fd8e1d2fe421d6af8a487b7d082`
completed the 69-step runner with outer exit 1: **66 PASS, 2 FAIL, 1 NOT_RUN**.
The manager's repair notice was relayed into this author chat; its report and
logs are preserved at `/tmp/bhm-ds1-recovery.g3eVFr/proof`. The author has not
read those manager-local files. Both diagnostic producers failed during copy
setup with `shutil.Error` / `Errno 28`, before the unplanted preflight or any
paired case, because generated repo symlinks were followed recursively.
Diagnostic parity consequently did not run. These remain failed/unrun gates.

All other 66 steps passed at that exact prior head, including the 52 synthetic
tests, Marketing snapshot parity/no-op/revert, Dev pinned checks/independent
slice/both retained 16-test environments, and source/declared-v0.4.0 Otto checks.
The new two-role copy regression raises the current suite to 54 tests. It
exercises the real harness/evaluator with tiny synthetic contained providers,
asserts preflight plus all 13 authored cases execute, preserves generated
files and relative/absolute nested links, and guards against traversal before
a broken copy can exhaust disk. The synthetic providers deliberately refuse
planted documents; the regression expects a failing diagnostic report, not a
consumer-parity pass. Real old/candidate parity remains the existing separate
gate. No runtime test has run in this author venue on the revised head.

Rerun the same full 69-step command inventory on the new READY-PROOF head in a
fresh run directory. Preserve the prior report/logs; do not reuse reclaimed
consumer copies or touch a consumer source checkout or HB-2a's preserved worktree.

After the accepted contract-only landing, the manager must build skills and run
`otto check` on the merged project head with its declared pin and source
package, retaining exact identities and any failures. This author does not merge.
