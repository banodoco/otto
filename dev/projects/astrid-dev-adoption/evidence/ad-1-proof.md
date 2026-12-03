# AD-1 — Reproducible focused proof

[Inventory contract](ad-1-contract.md) · [Baseline](ad-1-baseline.md) · [Task card](../tasks.md)

**Author supporting-proof ID:** `ad1-static-20261203-01`. This is a local read-only evidence check, not an actor run or hosted CI run ID. The manager's exact-candidate and merged-project-tree proof remain separate and pending. No `Proof:` trailer or successful hosted run is inferred.

## Exact inputs and inventory command

- Source repository: `banodoco/astrid-dev`.
- Source commit: `ca595a399688a834c97cbd755d135dcea7ced882`.
- Source tree: `1a216b0106bf6d6605a7a621e77d5749cedfbcf1`.
- Otto author base: `67502ac087263b859605f64278458abacc9cab20`.
- Candidate branch: `task/astrid-dev-adoption/AD-1`.
- Allowed diff: this project's `inputs.md` and `evidence/` only. No task row, implementation file or other project record is changed.
- Runtime used: Python 3.12.16 and Git. The verifier uses Python's standard library and read-only Git object/diff operations; it imports neither repository and executes no Astrid command.

Set these two paths to the manager's local checkouts. The source checkout needs the pinned commit and historical baseline objects; its current branch need not be checked out at the pin, because the verifier reads Git objects by exact identity.

```sh
export AD1_OTTO=/absolute/path/to/otto
export AD1_ASTRID=/absolute/path/to/astrid-dev
```

The exact reproducible inventory command is:

```sh
git -C "$AD1_ASTRID" ls-tree -r --full-tree ca595a399688a834c97cbd755d135dcea7ced882
```

It returns **5,892 blob paths** with mode and object ID. The SHA-256 of those exact output bytes is `11302dbcdce0f3a27bb0dd98d0c609bd967d9946dcebc034d365bb9d1249aa4b`. The manager's shorter `git ls-tree -r --name-only ca595a399688a834c97cbd755d135dcea7ced882` returns the same path set. No source directory or historical evidence family is excluded from the disposition register.

For a shallow source checkout, fetch missing commits before verification (read-only remote operation):

```sh
for AD1_REF in \
  ca595a399688a834c97cbd755d135dcea7ced882 \
  592bdaeb274ac36bcd445eede868598c11d75efc \
  5ec67345ce95178fc1caca6f426456d3ddc15521 \
  1162206ccbe8d9adff69452f45adaeabcae35f00 \
  bc5acaafa8ab93d389ff0f5cd2cc0d1f01c9fbab \
  4b5113d57426893e82de9632b0be97134525008c
do
  git -C "$AD1_ASTRID" fetch origin "$AD1_REF" || break
done
```

The verifier refuses absent or ambiguous historical objects; an unresolved source is not quietly treated as current evidence.

## Run the focused verifier

Run this exact command after setting the two checkout paths above. The code extracted below is entirely included in this evidence file, so no uncommitted author helper is required.

```sh
python3 - "$AD1_OTTO" "$AD1_ASTRID" <<'PY'
from pathlib import Path
import sys
proof = Path(sys.argv[1]) / "dev/projects/astrid-dev-adoption/evidence/ad-1-proof.md"
code = proof.read_text().split("<!-- AD1-VERIFY-BEGIN -->\n```python\n", 1)[1].split("\n```\n<!-- AD1-VERIFY-END -->", 1)[0]
exec(compile(code, "ad-1-proof.md:AD1-VERIFY", "exec"))
PY
```

It proves path-set/object identity, complete and nonblank dispositions/reasons, exact rule selection without a catch-all, byte-for-byte reconstruction of the TSV and lexical locator, case-set coverage, full historical sources, old/current covered-input/case/runner/pin currency, actor/judge artifact existence and raw verdict agreement. It does **not** mechanically prove the judgment behind each proposed disposition, completeness of semantic link migration, producer acceptance, or future behavioral success. Those judgments are reviewable in the contract and receive the existing manager/RS1 treatment.

<!-- AD1-VERIFY-BEGIN -->
```python
"""AD-1 static evidence verifier: stdlib and read-only Git; no repository imports."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import io
import json
import re
import subprocess
import sys

otto = Path(sys.argv[1]).resolve()
astrid = Path(sys.argv[2]).resolve()
evidence = otto / "dev/projects/astrid-dev-adoption/evidence"
source = "ca595a399688a834c97cbd755d135dcea7ced882"
base = "67502ac087263b859605f64278458abacc9cab20"

def git(*args):
    return subprocess.check_output(["git", "-C", str(astrid), *args])

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def tsv(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return stream.getvalue().encode()

manifest = json.loads((evidence / "ad-1-classification.json").read_text())
assert manifest["schema"] == 1
assert manifest["commit"] == source and manifest["otto_authority_commit"] == base
assert git("rev-parse", source + "^{tree}").decode().strip() == manifest["tree"]
raw_tree = git("ls-tree", "-r", "--full-tree", source)
assert sha256(raw_tree) == manifest["ls_tree_sha256"]
entries = []
for line in raw_tree.decode().splitlines():
    identity, path = line.split("\t", 1)
    mode, kind, oid = identity.split()
    assert kind == "blob" and not path.startswith('"'), (kind, path)
    entries.append((path, mode, kind, oid))
objects = {row[0]: row[3] for row in entries}
assert len(objects) == len(entries) == manifest["tracked_paths"] == 5892

rules = manifest["rules"]
assert len({rule["id"] for rule in rules}) == len(rules)
exact = {}
for rule in rules:
    assert rule["disposition"] in {"delete", "replace", "keep-as-local"}
    assert all(str(rule[key]).strip() for key in ("id", "owner", "adoption", "reason"))
    assert bool(rule.get("paths")) != bool(rule.get("prefix")), rule["id"]
    for path in rule.get("paths", []):
        assert path in objects and path not in exact, path
        exact[path] = rule
rows = []
for path, mode, kind, oid in entries:
    matches = ([exact[path]] if path in exact else
               [rule for rule in rules if rule.get("prefix") and path.startswith(rule["prefix"])])
    assert len(matches) == 1, (path, [rule["id"] for rule in matches])
    rule = matches[0]
    rows.append([path, mode, kind, oid, rule["disposition"], rule["id"],
                 rule["owner"], rule["adoption"], rule["reason"]])
payload = tsv(manifest["inventory_columns"], rows)
assert payload == (evidence / "ad-1-inventory.tsv").read_bytes()
assert sha256(payload) == manifest["inventory_sha256"]
assert dict(Counter(row[4] for row in rows)) == manifest["counts"]
assert dict(Counter(row[0].split("/")[0] for row in rows)) == manifest["root_counts"]
assert manifest["counts"] == {"delete": 24, "replace": 186, "keep-as-local": 5682}

# Read immutable Git objects, not a mutable working tree. One batch process avoids
# 5,892 subprocess launches and executes no code from the source repository.
batch = subprocess.Popen(["git", "-C", str(astrid), "cat-file", "--batch"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
def blob(ref):
    batch.stdin.write((ref + "\n").encode())
    batch.stdin.flush()
    header = batch.stdout.readline().decode().strip().split()
    assert len(header) == 3 and header[1] == "blob", (ref, header)
    data = batch.stdout.read(int(header[2]))
    assert batch.stdout.read(1) == b"\n"
    return data

def text_at(commit, path):
    return blob(commit + ":" + path).decode()

pattern = re.compile(manifest["reference_pattern"])
reference_rows = []
for path, mode, kind, oid in entries:
    data = blob(oid)
    if b"\0" in data:
        continue
    try:
        text = data.decode()
    except UnicodeDecodeError:
        continue
    numbers = [str(n) for n, line in enumerate(text.splitlines(), 1) if pattern.search(line)]
    if not numbers:
        continue
    if ("/evidence/" in path or path.startswith(("docs/ledger/", "docs/handoffs/"))
            or (path.startswith("agent-tests/runs/") and path != "agent-tests/runs/TEMPLATE.md")):
        scope = "historical-evidence-preserve-verdicts"
    elif path.startswith(("plans/", "releases/")):
        scope = "authored-state-owner-reviewed-link-repair"
    else:
        scope = "live-source-or-regression-fixture"
    reference_rows.append([path, oid, scope, str(len(numbers)), ",".join(numbers)])
reference = tsv(["path", "object_sha", "scope", "matching_lines", "line_numbers"], reference_rows)
assert reference == (evidence / "ad-1-reference-audit.tsv").read_bytes()
assert sha256(reference) == manifest["reference_sha256"]
assert len(reference_rows) == manifest["reference_files"] == 1349
assert sum(int(row[3]) for row in reference_rows) == manifest["reference_lines"] == 4404

def frontmatter(text):
    result, key = {}, None
    for line in text.split("---", 2)[1].splitlines():
        if line.startswith("  - ") and key:
            result.setdefault(key, []).append(line[4:].strip())
        elif ":" in line:
            key, value = line.split(":", 1)
            key, value = key.strip(), value.strip()
            result[key] = value if value else []
    return result

def read_sheet(path):
    text = text_at(source, path)
    default = re.search(r"^\*\*Commit:\*\*\s*`?([0-9a-f]{8,40})", text, re.M).group(1)
    result, section = {}, ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        if section not in {"Round 1", "Round 2"} or not line.startswith("| "):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 4 or cells[1] not in {"pass", "fail", "not run"}:
            continue
        recorded = re.search(r"\bat ([0-9a-f]{8,40})", cells[3])
        ref = recorded.group(1) if recorded else default
        result[cells[0]] = dict(verdict=cells[1], misses=cells[2], cause=cells[3],
                               source=git("rev-parse", ref + "^{commit}").decode().strip(),
                               section=section)
    return result

p117 = "agent-tests/runs/2026-12-02-plan-117-r1-10.md"
r8 = "agent-tests/runs/2026-11-30-z-otto-frozen-head-round8.md"
prep = "agent-tests/runs/2026-12-02-prepare-a-release.md"
sheets = {path: read_sheet(path) for path in (p117, r8, prep)}
cases = {Path(path).stem: path for path in objects if re.fullmatch(r"agent-tests/cases/[^/]+\.md", path)}
assert len(cases) == 51 and len(sheets[p117]) == 38 and len(sheets[r8]) == 33 and len(sheets[prep]) == 5
baseline = list(csv.DictReader(io.StringIO((evidence / "ad-1-agent-baseline.tsv").read_text()), delimiter="\t"))
expected_order = [(case, "core-51") for case in sorted(cases)]
expected_order += [(case, "additional-conflicting-sheet") for case in sorted(sheets[prep])]
assert [(row["case"], row["selection"]) for row in baseline] == expected_order

def changed(old, paths):
    return git("diff", "--name-only", old, source, "--", *sorted(paths)).decode().splitlines()

reports_seen = judgments_seen = errors_seen = 0
for row in baseline:
    case = row["case"]
    path = cases[case]
    expected_sheet = prep if row["selection"] != "core-51" else (p117 if case in sheets[p117] else r8)
    assert row["sheet"] == expected_sheet
    recorded = sheets[expected_sheet][case]
    assert (row["reported_verdict"], row["misses"], row["cause"], row["source_commit"]) == (
        recorded["verdict"], recorded["misses"], recorded["cause"], recorded["source"])
    old = row["source_commit"]
    assert row["current_case_blob"] == objects[path]
    assert row["recorded_case_blob"] == git("rev-parse", old + ":" + path).decode().strip()
    current_meta, old_meta = frontmatter(text_at(source, path)), frontmatter(text_at(old, path))
    covered = set()
    for metadata in (current_meta, old_meta):
        covers = metadata.get("covers", [])
        covered.update(covers if isinstance(covers, list) else [covers])
        if metadata.get("brief"):
            covered.add(metadata["brief"])
    changed_inputs = changed(old, covered)
    assert row["changed_covered_inputs"] == ";".join(changed_inputs)
    assert row["covered_input_currency"] == ("changed" if changed_inputs else "unchanged")
    for field, selected in (("case_currency", [path]), ("runner_currency", ["scripts/agent_tests.py"]),
                            ("pin_currency", ["otto.toml"])):
        assert row[field] == ("changed" if changed(old, selected) else "unchanged")
    assert row["next_run_authority"] == "actor-run authority pending"
    assert row["actor_provenance"] and row["judge_provenance"]
    actor_paths = list(filter(None, row["actor_reports"].split(";")))
    judge_paths = list(filter(None, row["judge_records"].split(";")))
    error_paths = list(filter(None, row["actor_errors"].split(";")))
    if row["reported_verdict"] == "not run":
        # Provenance cells preserve intended/source-declared bindings; artifacts establish execution.
        assert not actor_paths and not judge_paths and error_paths
    if expected_sheet == p117:
        run = "3" if old.startswith("5ec67345") else "2"
        folder = "plans/117-workflow-cli/evidence/r1-10/round-" + run
        assert row["round"] == run
        expected_actors = [folder + "/" + case + ".report.txt"]
        expected_judges = [folder + "/" + case + ".judgment.txt"]
        expected_errors = []
        if row["reported_verdict"] == "not run":
            expected_actors, expected_judges = [], []
            expected_errors = [folder + "/" + case + ".error.txt"]
        assert actor_paths == expected_actors and judge_paths == expected_judges and error_paths == expected_errors
        assert row["actor_provenance"] == {"N": "gpt-6-luna", "X": "gpt-6.1-terra", "S": "gpt-6.2-sol"}[old_meta.get("actor", "N")]
        assert row["judge_provenance"] == "gpt-6.2-astra high; separate read-only session, as recorded"
    elif expected_sheet == r8:
        folder = "plans/95-composable-agentic-workspaces/evidence/agent-tests-final-integration/rounds/r8-frozen-head-1162206c/A"
        assert actor_paths == [folder + "/" + case + f".s{n}.report.txt" for n in (1, 2, 3)]
        assert judge_paths == [folder + "/" + case + f".s{n}.verdict.txt" for n in (1, 2, 3)]
        assert not error_paths and row["round"] == "8 candidate A; 3 samples"
        assert row["actor_provenance"] == "Haiku; blinded isolated actor arm A, as recorded"
        assert row["judge_provenance"] == "Opus; separate judges, as recorded"
    else:
        assert not actor_paths and not judge_paths and not error_paths
        assert row["round"] == recorded["section"]
        assert row["actor_provenance"] == "N actor reported by Release17 Lead; actual model ID not recorded"
        assert row["judge_provenance"] == "No separate judge identity or raw judgment linked in this sheet"
    for artifact in actor_paths + judge_paths + error_paths:
        assert artifact in objects, artifact
    actual_verdicts = []
    for artifact in judge_paths:
        found = re.findall(r"VERDICT:\s*\**\s*(pass|fail|not run)\b", text_at(source, artifact), re.I)
        assert found, artifact
        actual_verdicts.append(found[-1].lower())
    assert row["raw_judge_verdicts"] == ";".join(actual_verdicts)
    assert row["actor_output_state"] == ";".join("nonempty" if blob(objects[p]) else "empty" for p in actor_paths)
    if actual_verdicts:
        aggregate = actual_verdicts[0] if len(actual_verdicts) == 1 else ("pass" if actual_verdicts.count("pass") >= 2 else "fail")
        assert aggregate == row["reported_verdict"]
    reports_seen += len(actor_paths)
    judgments_seen += len(judge_paths)
    errors_seen += len(error_paths)

core = [row for row in baseline if row["selection"] == "core-51"]
assert Counter(row["reported_verdict"] for row in core) == {"pass": 12, "fail": 36, "not run": 3}
assert Counter(row["covered_input_currency"] for row in core) == {"changed": 49, "unchanged": 2}
assert (reports_seen, judgments_seen, errors_seen) == (74, 74, 3)
batch.stdin.close()
assert batch.wait() == 0
print("PASS inventory: 5892 exact paths; 24 delete / 186 replace / 5682 keep-as-local; complete nonblank dispositions/reasons")
print("PASS reference locator: 1349 files / 4404 matching lines, byte-for-byte replay")
print("PASS baseline: 51 cases + 5 additional records; 74 actor reports / 74 judgments / 3 error records")
print("Historical core verdicts: 12 pass / 36 fail / 3 not run; actor-run authority pending")
```
<!-- AD1-VERIFY-END -->

## Recorded supporting results

The author ran the embedded verifier and the lane's source checks below from the scoped author checkout. These supporting results do not replace the manager's required proof on the exact candidate and merged project tree. The final board receipt records the pushed commit and tree, because a commit cannot include its own full identity without changing that identity.

| Command / read | Result |
| --- | --- |
| Exact `git ls-tree -r --full-tree` command above | Exit 0; 5,892 paths, matching the recorded SHA-256 |
| Embedded focused verifier above | Exit 0; exact output below |
| `python3 -m otto.cli --root dev skills build` | Exit 0; built the two ignored local skill outputs |
| `python3 -m otto.cli --root dev views generate` | Exit 0; no tracked generated changes |
| `python3 -m otto.cli --root dev check` | Exit 0 |
| `python3 -m otto.cli --root dev pipeline show delivery release:workspace-delivery` | Exit 0; release → lane → all five projects |
| `git diff --check` and `git diff --cached --check` | Exit 0 after the TSV column-order correction described below |
| Allowed-path/base/source-clean check | Exit 0; eight allowed files; author branch cut directly from the pinned base; Astrid checkout remained clean at the exact source |

Preparation failures are not counted as passing proof: one documentation-assembly command had a colliding heredoc terminator (exit 127), produced no proof file, and was replaced by a literal patch plus a corrected writer (exit 0). The first staged whitespace check returned exit 2 for empty final TSV cells encoded as trailing tabs. Moving the always-populated authority column last preserved every field and verdict; the subsequent staged check returned exit 0. No check was disabled and no source or adjacent tracked file was changed.

Recorded focused-verifier output:

```text
PASS inventory: 5892 exact paths; 24 delete / 186 replace / 5682 keep-as-local; complete nonblank dispositions/reasons
PASS reference locator: 1349 files / 4404 matching lines, byte-for-byte replay
PASS baseline: 51 cases + 5 additional records; 74 actor reports / 74 judgments / 3 error records
Historical core verdicts: 12 pass / 36 fail / 3 not run; actor-run authority pending
```

The GitHub connector read Otto's `push=true` permission, read the pinned Astrid worker, and created the previously absent author branch at the pinned base before this work. Required producer handoff receipts are linked in the contract. The manager's board clarification is acknowledged by the final READY-PROOF receipt; it requests literal repository/branch/full-SHA/base/commands-and-exits/claims-left fields plus candidate tree, source SHA and diff scope.

## Not run and claims reserved

- **Manager proof:** exact-candidate and merged-project-tree focused/lane proof in the manager's Otto checkout, as the task requires. Author supporting exits are not that receipt.
- **Actor/judge execution:** no rerun; **actor-run authority pending**. Historical failing/not-run/missing-judge evidence stays explicit.
- **Astrid execution:** no Astrid CLI, unit-test suite, skills build/check, views, importer, installation, live plan resume, scratch-PR/live bot action, product qualification or paid/costly run. AD-1 is a static inventory, and those execution venues are not authorized here.
- **Adoption and gates:** no producer implementation or PR, no accepted RS1/R, no owner-approved D1 window, no current installed/released-pin or copied-rule refusal proof. The contract identifies receivers and proposed missing controls; a posted requirement is not blanket acceptance.
- **Repository control:** no rebase, amend, force push, PR, merge, task tick, adjacent edit, foreign-project write or commissioned review. The branch is handed back for the manager's next authorized action, then the author stops.
