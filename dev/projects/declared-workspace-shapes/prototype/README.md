# DS-1 branch-only experiment and manager proof

Keep this directory on the task branch. Only `../evidence/ds-1.md` may be
landed; use its immutable task-commit links to inspect these files afterwards.
This is an executable experiment awaiting manager execution, not a released
Otto schema or a consumer migration.

## Inputs and installation boundary

The manager needs Python 3.11 or later, Git, venv/pip and a locally available
setuptools/wheel build backend. The runner installs without an index, dependency
download or build isolation. An unavailable prerequisite is a recorded failure,
not permission to fetch or silently substitute a package.

Supply three existing local clones containing these exact objects:

| Clone | Required object |
| --- | --- |
| Otto | Task SHA from READY-PROOF, descendant of `737ceadf7a0b139d3eed51942d23de548d83f7f8` |
| Otto | v0.3.0 `2c444949cf8a691431345c2199ca7df08ca8b65c` |
| Otto | v0.3.1 `c9769e72a1339ca8dcfd9b360374b27e7bab82f9` |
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
DS1_OTTO=/absolute/path/to/otto
DS1_MARKETING=/absolute/path/to/astrid-marketing
DS1_ASTRID=/absolute/path/to/astrid-dev
: "${DS1_HEAD:?Set DS1_HEAD to the full READY-PROOF SHA}"
DS1_BOOTSTRAP=$(mktemp -d)
DS1_RUN="$DS1_BOOTSTRAP/proof"
python3 --version
git -C "$DS1_OTTO" show "$DS1_HEAD:dev/projects/declared-workspace-shapes/prototype/run_manager.py" > "$DS1_BOOTSTRAP/run_manager.py"
python3 "$DS1_BOOTSTRAP/run_manager.py" \
  --otto-source "$DS1_OTTO" --marketing-source "$DS1_MARKETING" \
  --astrid-source "$DS1_ASTRID" --run-dir "$DS1_RUN" \
  --head "$DS1_HEAD" --list-commands > "$DS1_BOOTSTRAP/commands.json"
python3 "$DS1_BOOTSTRAP/run_manager.py" \
  --otto-source "$DS1_OTTO" --marketing-source "$DS1_MARKETING" \
  --astrid-source "$DS1_ASTRID" --run-dir "$DS1_RUN" \
  --head "$DS1_HEAD"
```

Stop the bootstrap if `git show` fails. `--list-commands` has no side effects
and emits every ordered inner command, working directory and prerequisite.
The run creates new disposable clones and three isolated package environments;
the source checkouts are read-only. No remote clone/fetch/push, issue request,
astrid-dev CLI or product runner is invoked. Prepare uses local Git
`rev-parse`, `clone --no-hardlinks --no-checkout` and detached checkout of
the selected SHA for each baseline/candidate/rollback role.

The runner writes `report.json` and one log per command under `DS1_RUN`.
A dependency failure produces `NOT_RUN` with its reason; an attempted
nonzero command produces `FAIL`. The outer exit is nonzero unless every
step returned zero. Initial check failures remain in the report even if a
later disposable generation succeeds. Never turn a missing dependency,
skipped unittest or unavailable checkout into a pass.

## Complete inner-command inventory

The exact absolute argv are emitted by `--list-commands`. This table names
all 49 steps and their purposes. `P` means the prototype directory in the
exact-head disposable Otto checkout; each Python/CLI comes from the indicated
candidate, v0.3.0 or v0.3.1 environment.

| Step IDs | Command and proof boundary |
| --- | --- |
| verify-task-object | `git cat-file -e SHA^{commit}` |
| verify-base-ancestry | `git merge-base --is-ancestor BASE SHA` |
| clone-candidate; clone-pin030; clone-pin031 | Local `git clone --quiet --no-hardlinks --no-checkout`, three new directories |
| checkout-candidate; checkout-pin030; checkout-pin031 | `git checkout --quiet --detach SHA`, exact object for each |
| venv-candidate; venv-pin030; venv-pin031 | `python -m venv --system-site-packages`, three new environments |
| install-candidate; install-pin030; install-pin031 | `python -m pip install --no-index --disable-pip-version-check --no-deps --no-build-isolation CHECKOUT` |
| prepare-marketing; prepare-astrid | `python P/manager.py prepare --consumer NAME --source CLONE --sha SHA --target NEW` |
| prototype-fixtures | `python -m unittest discover -v -s P -p test_*_cases.py`: 40 synthetic tests |
| static-payload | `python P/static_check.py`: syntax, complete script-map coverage, measured line counts |
| existing-heading-locator | `python P/heading_locator_probe.py OTTO ASTRID_BASELINE`: unchanged source helpers, seven headings |
| otto-dev-check-source | Candidate `otto check` in exact-head Otto `dev/` |
| otto-dev-check-pin031 | v0.3.1 `otto check` in the same exact-head Otto `dev/` |
| marketing-old-tests | v0.3.0 `python -m unittest discover -v -s tests -p test_made_with_astrid_posts.py`: six existing tests |
| marketing-baseline-check-initial; marketing-candidate-check-initial; marketing-rollback-check-initial | `otto check` before generation on each prepared copy |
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
| astrid-source-check | Candidate `otto check` in prepared astrid candidate, using existing consumer registrations |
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

The Dev slice uses the baseline adapter's canonical identities and source
locations as the registry. The candidate independently reads the authored
headers, task tables and ledgers; it never copies old derived edges as output.
It compares 127 plan headers' binding availability, 165 project-gap edges,
131 frozen memberships/issue identities and selected rows in plans 66, 67, 70,
107 and 123. HP-1 must resolve its four row addresses. This is not readiness:
the current CC-7d is ticked and CS-13 remains an open carry.

`astrid-source-check` still uses the existing Dev adapter; its result proves
default package compatibility, not that this prototype replaced the adapter.
The independent slice is the declaration proof. Retained tests preserve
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
