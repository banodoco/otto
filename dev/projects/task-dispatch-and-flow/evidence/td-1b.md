# TD-1b — mechanism contract, final cards and proof record

**Author:** transitions-dispatch-TD-1b, for transitions-dispatch-manager. **Run:** `otto-organisations-2026-12`. **Branch:** `task/task-dispatch-and-flow/TD-1b`, cut from `66c24796f87bf6aac7ce0e798e975ac4ed599faf`. **Route:** S, ChatGPT Pro; the dispatcher independently recorded the mode and delivered start in [ACK 7573744694](https://github.com/banodoco/otto/issues/177#issuecomment-7573744694). The final pushed SHA and exact connector diff verification are named in STATUS/READY-PROOF on board #177, avoiding a self-referential commit identity in this file.

## Delivered documents and changed paths

1. `dev/projects/task-dispatch-and-flow/contract.md` — event/status/actor/scope, admission, decision, known-red, command, view and queue contracts; concrete owners and DT/HB boundaries.
2. `dev/projects/task-dispatch-and-flow/cards.md` — all eleven later cards, exact paths/symbols, dependencies/holds, named tests/commands and estimates.
3. `dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json` — 60 concrete synthetic input/output cases, including cross-reader J01–J04 assigned to R.
4. `dev/projects/task-dispatch-and-flow/evidence/td-1b-tests.md` — every exact source test ID/line (231), 129 dispatch behavior targets, 102 local/upstream dispositions, 60 new fixture targets and ten config boundary methods.
5. `dev/projects/task-dispatch-and-flow/plan.md` — Approach, Challenge, fixed estimates, contract/Completion references and the correction that task queue is new work.
6. `dev/projects/task-dispatch-and-flow/inputs.md` — in-scope design decisions, exact source identities, proof limits and ownership.
7. `dev/projects/task-dispatch-and-flow/evidence/td-1b.md` — this evidence and reproducible static audit.

No code, tests, other project's records, package pins or existing task rows changed. TD-1a evidence is unchanged. No new row is needed: the final specifications fill the existing rows' explicit “set at TD-1b” references. Status/Owner, Run start and Owner decisions remain byte-identical to the task base; current main already carries separate activation/progress records. This avoids overwriting the dispatcher's records or requiring an out-of-scope generated README edit. The dispatcher will preserve its current main records when joining the project. No PR, merge, rebase, amend, force-push, task tick or later task was performed by this author.

## Criterion read

| TD-1b criterion | Evidence delivered | Owner of subsequent execution |
| --- | --- | --- |
| Approach and Challenge | Plan sections; contract §§2–3 separate task state, custody and delivery, one snapshot, exact source/coverage, and shared-capacity race. | TD-7 onward, under manager dispatch |
| Completion and review budget | All original Completion bullets retained. E/H/A/D/C/K/V/Q isolate interfaces; J01–J04 join them at R. RS1 and R each remain at most one round; none consumed here. | Independent RS1/R chats, opened only by dispatcher on GO |
| Every later card has exact scope and proof | Final cards name paths and shared symbols, required inputs, precise module commands, fixture IDs, exclusions, estimates and the TD-5b owner hold. | Named row holder; manager reserves seams |
| Event/status worked fixtures and owner | E01–E12, trusted actor binding, exact attempt/causes, late delivery, holder start, board-before-tick close, removed row and orphan scopes. | TD-7 |
| Admission worked fixtures and owner | H01–H05 and A01–A08: next mover/charge, shared/lane/start limits, resume priority, late/duplicate slots, coordinator serialization and unknown outcomes. | TD-2a/TD-2b; HB owns schedules |
| Decision worked fixtures and owner | D01–D06, C01–C07: exact task/gate/repo/head/run binding, no-new-failures, holder chain, per-repo forward proofs, authority and partial effects. | TD-3 on DT-2 |
| Known-red worked fixtures and owner | K01–K06: exact register matching, named repair owner, expiry and steward fallback. | TD-6a; TD-3 consumes, TD-6b routes |
| View worked fixtures and owner | V01–V05 provide independently hand-counted event/count/duration/state outputs; Q01–Q07 assign every signal and expiry to one base queue owner. | TD-4/TD-6b; R proves actual agreement |
| Sequencing | RS1 after TD-1b gates TD-7; DT-2 and HB-2a/HB-2b must land main first; HB-3 before TD-2a, HB-4 before TD-4. R gates TD-5a; TD-5b owner hold retained. | Dispatcher/Lead as the lane brief assigns |
| Source pins and inherited evidence | Contract source table repins B/M/A/D/H/W/P. TD-1a's two drift findings resolved; Plan 38/125 history remains local; stronger typed/CHECK/closure semantics have explicit migration divergence records. | Later GO rechecks exact main-landed interfaces |

This is the author's inspection against the document criterion, not the independent RS1 verdict. It proves the presence and consistency of specifications, not their execution.

## Connector operations and observations

- `github.get_repo` for `banodoco/otto` and `banodoco/astrid-dev`: success; Otto reported `push=true`, both reported `pull=true` before any work.
- `github.fetch` for Otto main, project and task refs: main pinned at `1929c585245598720f87d140cc37ccb0dfde43a7`; project matched the authorized base. Initial TD-1b task ref returned 404 (absent), then `github.create_branch` created exactly the requested branch at the base. This was an absence check, not a permission failure or custody conflict.
- `github.fetch_issue`/`github.fetch_issue_comments` for #177: GO/RESERVE/TD-1a MERGED read; early STATUS [7573719163](https://github.com/banodoco/otto/issues/177#issuecomment-7573719163) posted after branch creation. Subsequent read found the dispatcher's start ACK 7573744694, with no changed scope. Board is reread before READY-PROOF; the final post records that cursor.
- `github.fetch_file` at W: worker/chatgpt-task, worker, manager quality principles, run contract and pipeline. At M: binding page, lane brief, current task/plan/input records, operating contract and DT/HB source interface inventory. At B: repository AGENTS, dev front door/README/vision/config, project plan/inputs/tasks/TD-1a and package seams. All succeeded; no astrid-dev skills were installed.
- Exact A reads: `scripts/otto_dev.py`, `scripts/task_flow.py`, `scripts/astrid_dev.py` and `scripts/test_dev_transitions.py`; test blob identity independently audited. Two bounded read-only helpers extracted source methods and existing interfaces. They made no repository edits, posts, engineering decisions or independent review verdicts; this author made the design and final changes.
- Recursive Git trees at B/M were complete (`truncated=false`), confirming current paths. DT/HB contracts were absent from the observed main tree; explicit project ref reads resolved D and H, and their exact documents were then read. Those project proposals never substitute for the specified main-landed dependencies.
- Final push uses GitHub Git tree/commit/ref tools: one new commit whose parent is B, then non-forced ref update with expected head B. Final STATUS and READY-PROOF report the actual returned SHA, compare result and exact changed files. No claim about that future connector result is inferred merely from the local draft.

## Actual local commands and limits

| Command | Exit / observation | What it establishes |
| --- | --- | --- |
| `command -v otto` | 1; no output | No installed Otto executable in this sandbox. |
| `python3 --version` | 0; Python 3.12.16 | Standard-library document audit venue. |
| `python3 research/build_td1b_fixtures.py` | 0 | Serializes 60 authored fixture inputs/expected constants; does not execute a reducer. |
| `python3 research/build_td1b_inventory.py` | 0 | Produces the source/target inventory from the pinned text extraction. |
| `python3 research/update_td1b_records.py` | 0 | Applies the bounded plan/inputs edits while retaining lifecycle, owner decisions and progress ownership. |
| `python3 research/validate_td1b.py` | 0; all source/document assertions passed | Source/document audit below; no product import or execution. |

Scratch generation scripts are authoring aids, not repository deliverables or proof of product behavior. The full audit is included below for reproduction. `rg`/text/AST reads were used only to inspect sources. No Otto tests, local install, broad suite, astrid-dev command, live host test, browser action, CI dispatch, package publication or consumer migration ran.

**Claims left for this document handoff:** the dispatcher must run installed v0.4.0/P and source `otto check` in `dev/` on the exact pushed task head and again on the merged project head, and record its criterion judgement. A fresh checkout may need `otto skills build` first, as the existing README and TD-1a MERGED receipt say. This author cannot run those checks with a connector-only source venue and no Otto executable. It is not a request to weaken a check. The future runtime, live-adoption and independent-review claims belong to the named later cards, not to TD-1b's pass claim.

## Reproduce the static audit

Save the block below as a scratch Python file. Fetch `scripts/test_dev_transitions.py` through the connector at A into a separate scratch file, preserving bytes. Invoke `python3 <audit-file> <candidate-checkout-root> <pinned-source-file>` with a complete candidate checkout root (for example at `242e1c89681bf5d5c2d83af1fef377efa9631200`). The audit reads only the seven named candidate documents below, explicitly by path, and the pinned test source; other files in a complete checkout — including the unchanged `tasks.md` and `evidence/td-1a.md` — are ignored here and must not be deleted to satisfy the audit. Separately prove changed-path exclusivity with the exact base-to-head diff, `git diff --name-only 66c24796f87bf6aac7ce0e798e975ac4ed599faf 242e1c89681bf5d5c2d83af1fef377efa9631200`, whose output must be exactly these seven paths and no others: `dev/projects/task-dispatch-and-flow/cards.md`, `dev/projects/task-dispatch-and-flow/contract.md`, `dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json`, `dev/projects/task-dispatch-and-flow/evidence/td-1b-tests.md`, `dev/projects/task-dispatch-and-flow/evidence/td-1b.md`, `dev/projects/task-dispatch-and-flow/inputs.md` and `dev/projects/task-dispatch-and-flow/plan.md`. In the author's scratch layout the audit also compares retained fields against exact base copies if they are present; the diff above, not their absence from the audit's reads, proves unchanged task rows. Syntax parsing of the sample manifest is not a runtime schema test.

```python
"""Document/source audit only. Never imports or runs Otto/astrid-dev code."""
import ast
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib

work = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]) if len(sys.argv) > 1 else work / 'draft'
source = Path(sys.argv[2]) if len(sys.argv) > 2 else work / 'td1b-source-test_dev_transitions.py'
project = root / 'dev/projects/task-dispatch-and-flow'
expected_paths = (
    'plan.md', 'inputs.md', 'contract.md', 'cards.md',
    'evidence/td-1b.md', 'evidence/td-1b-fixtures.json', 'evidence/td-1b-tests.md')
# Read the seven named documents explicitly. Other files in a complete
# candidate checkout (including unchanged tasks.md and evidence/td-1a.md)
# are ignored here; changed-path exclusivity is proved separately by the
# exact base-to-head diff in the reproduction instruction above.
texts = {name: (project / name).read_text() for name in expected_paths if name.endswith('.md')}
fixtures = json.loads((project / 'evidence/td-1b-fixtures.json').read_text())
cases = fixtures['cases']
assert fixtures['case_count'] == len(cases) == len({c['id'] for c in cases}) == 60
assert Counter(c['owner'] for c in cases) == {
    'TD-7': 12, 'TD-2a': 5, 'TD-2b': 8, 'TD-3': 13,
    'TD-6a': 6, 'TD-4': 5, 'TD-6b': 7, 'R': 4}
assert all(c['input'] and c['expected'] and c['title'] for c in cases)
assert all(re.fullmatch('[0-9a-f]{40}', s) for s in fixtures['source_pins'].values())

raw = source.read_bytes()
git_blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
assert git_blob == 'c94ef074884349bed8d9fc5e225067ce445bc0b4', git_blob
methods = []
for cls in ast.parse(raw.decode()).body:
    if isinstance(cls, ast.ClassDef):
        for fn in cls.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith('test_'):
                methods.append((f'scripts/test_dev_transitions.py::{cls.name}::{fn.name}', fn.lineno))
inventory = texts['evidence/td-1b-tests.md']
listed = re.findall(r'`(scripts/test_dev_transitions\.py::[A-Za-z0-9_]+::test_[A-Za-z0-9_]+)`', inventory)
assert len(methods) == len(listed) == len(set(listed)) == 231
assert set(listed) == {m[0] for m in methods}
for node_id, line in methods:
    row = next(s for s in inventory.splitlines() if '`' + node_id + '`' in s)
    assert f'#L{line})' in row, node_id
targets = re.findall(r'`tests/test_dispatch_[a-z_]+\.py::ImportedBehaviorTests::test_[A-Za-z0-9_]+`', inventory)
assert len(targets) == len(set(targets)) == 129
for c in cases:
    assert f'::ContractFixtures::test_{c["id"]}`' in inventory, c['id']
assert len(re.findall(r'::ContractFixtures::test_[A-Z][0-9]{2}`', inventory)) == 60
cfg = inventory.split('## Configuration boundary tests', 1)[1].split('## Existing regression surfaces', 1)[0]
assert len(re.findall(r'\| `test_[a-z_]+` \|', cfg)) == 10

cards = texts['cards.md']
for card in ['RS1', 'TD-7', 'TD-2a', 'TD-2b', 'TD-6a', 'TD-3', 'TD-4', 'TD-6b', 'R', 'TD-5a', 'TD-5b']:
    section = re.search(r'^## ' + re.escape(card) + r' — .+?(?=^## |\Z)', cards, re.M | re.S)
    assert section, card
    body = section.group()
    assert '**Route:**' in body and '**Depends:**' in body, card
    assert 'Scope:' in body or 'May touch:' in body or 'planned paths:' in body, card
    assert 'proof' in body.lower(), card
assert sum([5, 3, 3, 2, 6, 4, 4, 3, 5]) == 35
assert 'DT-2 and HB-2a/HB-2b' in texts['contract.md']
assert 'HB-3 landed on main' in texts['contract.md'] and 'HB-4 landed on main' in texts['contract.md']
assert 'No further split' in cards and 'adds no task row' in cards
assert '## Owner decisions' in texts['inputs.md']

# Validate syntax only, not the unimplemented manifest or registries.
toml_blocks = re.findall(r'```toml\n(.*?)\n```', texts['contract.md'], re.S)
assert len(toml_blocks) == 1
example = tomllib.loads(toml_blocks[0])
assert example['version'] == 1
status_ids = {s['id'] for s in example['statuses']}
assert all(m['to'] in status_ids and set(m['from']) <= status_ids for m in example['moves'])

# Independent arithmetic over the authored hand-count fixture; no production reducer.
v = next(c for c in cases if c['id'] == 'V01')
timeline = v['input']['timeline']
counts = Counter(kind for card, kind, at in timeline if '09:00' <= at < '12:00')
names = {'starts': 'started', 'proofs': 'proof', 'accepts': 'merged',
         'blocks': 'blocked', 'answers': 'answered', 'releases': 'released'}
assert {k: counts[v] for k, v in names.items()} == v['expected']['counts']
times = {kind: datetime.fromisoformat('2026-12-10T' + at) for card, kind, at in timeline if card == 'A'}
assert (times['proof'] - times['reserved']).total_seconds() / 60 == 20
assert (times['merged'] - times['proof']).total_seconds() / 60 == 20
b_proof = next(at for card, kind, at in timeline if card == 'B' and kind == 'proof')
assert (datetime.fromisoformat('2026-12-10T12:00') - datetime.fromisoformat('2026-12-10T' + b_proof)).total_seconds() / 60 == 70
q = next(c for c in cases if c['id'] == 'Q01')
assert Counter(s['owner'] for s in q['input']['signals']) == q['expected']['base_queue_counts']
a = next(c for c in cases if c['id'] == 'A01')
assert sum(v['charge'] for v in a['input']['allocations']) == a['expected']['before_charge'] == 2
assert a['expected']['projected_charge'] == a['input']['pool_cap'] == 3

for name, text in texts.items():
    assert not re.search(r'https://github\.com/[^/]+/[^/]+/(blob|tree)/(main|master|HEAD)/', text), name
    for ref in re.findall(r'https://github\.com/[^/]+/[^/]+/(?:blob|tree)/([^/\s)]+)', text):
        assert re.fullmatch('[0-9a-f]{40}', ref), (name, ref)

# Optional local comparison to the exact fetched base; never changes base records.
base_plan = work / 'research/plan.txt'
base_inputs = work / 'research/inputs.txt'
if base_plan.exists() and base_inputs.exists():
    old_plan, old_inputs = base_plan.read_text(), base_inputs.read_text()
    for field in ['Status', 'Owner']:
        pattern = r'^\*\*' + field + r':\*\*.*$'
        assert re.search(pattern, old_plan, re.M).group() == re.search(pattern, texts['plan.md'], re.M).group()
    old_completion = old_plan.split('## Completion', 1)[1]
    assert all(line in texts['plan.md'] for line in old_completion.splitlines() if line.startswith('- '))
    def owner_decisions(s):
        return s.split('## Owner decisions', 1)[1].split('## Source identities', 1)[0]
    assert owner_decisions(old_inputs) == owner_decisions(texts['inputs.md'])
    pattern = r'^\*\*Run start:\*\*.*$'
    assert re.search(pattern, old_inputs, re.M).group() == re.search(pattern, texts['inputs.md'], re.M).group()

print('PASS: 7 scoped documents; source blob and all 231 exact method/line identities; 129 source targets; 60 worked fixtures; 10 config cases; all 11 later cards; TOML syntax; fixed arithmetic; immutable Git source links; preserved base lifecycle/owner decisions/completion bullets.')
print('NOT RUN: Otto runtime, installed/source otto check, product tests, live hosts or adoption, RS1/R, migration.')
```
