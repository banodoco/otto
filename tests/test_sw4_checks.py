"""SW-4 source proof. All workspace bindings and offline receipts live here."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto import checks
from otto.config import load_workspace
from otto.declarations import DecisionEvidence, MissingDecision, StateRead
from otto.ids import RecordRef
from otto.templates import PACKAGE_ROOT


IDS = ("completion-assessment", "gap-boundary", "planning-evidence",
       "review-budget", "current-approval")

# The bindings interpret the body, authenticate references and make the
# judgement. Neither these example headings nor the ledger syntax are defaults.
ADAPTER = '''
from otto.checks import software_decision_checks
from otto.packs.delivery.dispatch_review import ReviewRequest, ReviewReport
from otto.packs.delivery.dispatch_types import TaskState
from otto.markdown import key_value_lines, section
from otto.records import Record
from otto.templates import read_task_rows

def register_checks(workspace):
    return software_decision_checks(workspace, assess="local:" + reader,
        reviews="local:review_rows", approvals="local:current_decisions")

def otto_assessment(check, record, before, after, body):
    return assess(check, record, after, section(body, "Assessment"), "bold", "dev/")

def astrid_assessment(check, record, before, after, body):
    return assess(check, record, after, section(body, "Decision"), "plain", "plans/")

def assess(check, record, after, block, style, origin):
    fields = {k: v for k, sep, v in key_value_lines(block, style=style) if sep}
    if "Coverage" in fields:
        fields["gap:coverage"] = fields.pop("Coverage")
    if fields.get("subject") != str(record.ref):
        raise ValueError("name the affected work")
    if check == "completion-assessment":
        # The local lifecycle reader already resolved TD's accepted task.
        task = TaskState("task:" + record.ref.id + "/T-1", lifecycle="done",
                         terminal_evidence="https://example.org/merged/17")
        progress = read_task_rows(after["tasks.md"])[0].progress
        if task.terminal_evidence not in progress or fields.get("landing") != task.terminal_evidence:
            raise ValueError("reconcile the integrated receipt with task custody")
    if check == "gap-boundary" and fields.get("boundary") == "same project":
        raise ValueError("explain independent closure")
    if check == "planning-evidence":
        if fields.get("decision-source") != origin + "owner/17":
            raise ValueError("cite the recorded scope decision")
        if "unresolved dependency" in after["inputs.md"]:
            fields["pending"] = "dependency"
        if fields.get("challenge") == "reviewed":
            raise ValueError("cite the actual critique")
    return Record(record.ref, record.source, fields=fields)

def review_rows(ref, docs):
    stops = {}
    for row in read_task_rows(docs["tasks.md"]):
        if not row.outcome.startswith("Independent"):
            continue
        if row.task_id in stops:
            raise ValueError("duplicate stop")
        limit = int(row.scope)
        history = ()
        if row.progress.startswith("[x]"):
            verdict = row.progress.split("[")[2].split("]")[0]
            request = ReviewRequest(ref.id, row.task_id, 1, "reviewer", "a"*40, "b"*40)
            history = (("reservation-1", ReviewReport(request, verdict, row.progress)),)
        stops[row.task_id] = (limit, history)
    return stops

observations = [{}]
def current_decisions(context):
    return observations.pop(0) if len(observations) > 1 else observations[0]
'''

CONFIG = """version = 1
[workspace]
name = "{name}"
skill_namespace = "{name}-"
[paths]
packs = "{folder}"
gaps = "gaps"
[ids.project]
policy = "{policy}"
source = "parent"
[ids.gap]
policy = "slug"
source = "stem"
[[record_kinds]]
reader = "headers"
name = "project"
root = "packs"
files = ["*/plan.md"]
pack = true
[[record_kinds]]
reader = "headers"
name = "gap"
root = "gaps"
files = ["*.md"]
[[relation_kinds]]
name = "bridges-gap"
sources = ["project"]
targets = ["gap"]
roles = ["primary"]
per_source = "any"
per_target = "any"
[adapters]
module = "binding.py"
[checks]
register = "register_checks"
"""

DONE = "| T-1 Build | N | — | lib | test build | [x] [MERGED](https://example.org/merged/17) |"
HOLD = "| Q Independent review | S | T-1 | 1 | read only | [x] [HOLD](https://example.org/report/1) |"
#: A consumed HOLD is not an acceptance; only its ticked fix rows clear it.
FIX = "| Q.1 Fix the finding | S | Q | lib | test fix | [x] [MERGED](https://example.org/merged/16) |"
LINK = "| bridges-gap | gap:coverage | primary |"
PLANNING = {"prior-art": "existing CI run #9", "approach": "reuse the suite",
            "challenge": "independent critique #16", "completion": "reject the broken sample"}
COMPLETION = {"landing": "https://example.org/merged/17", "focused-proof": "suite passed at #17",
              "remaining-claims": "installed proof outstanding", "review-disposition": "fix #17",
              "gap:coverage": "keep open for installed proof"}
BOUNDARY = {"problem": "case #3 fails", "intended-result": "missing proof blocks",
            "closure": "exercise the missing claim", "boundary": "shared across two projects"}


class Witness:
    def __init__(self, test, name):
        temporary = tempfile.TemporaryDirectory()
        test.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve()
        self.otto = name == "otto"
        self.root = self.repo / "dev" if self.otto else self.repo
        folder = "projects" if self.otto else "plans"
        self.pack = self.root / folder / ("alpha" if self.otto else "17-alpha")
        self.ref = RecordRef("project", "alpha" if self.otto else "17")
        self.pack.mkdir(parents=True)
        self.gap = self.root / "gaps/coverage.md"
        self.gap.parent.mkdir()
        self.gap.write_text("# Coverage\n\nOnly source proof.\n")
        (self.root / "otto.toml").write_text(CONFIG.format(
            name=name, folder=folder, policy="slug" if self.otto else "NN-slug"))
        (self.root / "binding.py").write_text(ADAPTER + f'reader = "{name}_assessment"\n')
        self.plan, self.inputs, self.tasks = (self.pack / file for file in
                                             ("plan.md", "inputs.md", "tasks.md"))
        for path in (self.plan, self.tasks):
            path.write_bytes((PACKAGE_ROOT / "templates/project" / path.name).read_bytes())
        self.plan.write_text(self.plan.read_text().replace("queued", "active") +
                             "\n## Relationships\n\n| Relation | Target | Role |\n"
                             "| --- | --- | --- |\n" + LINK + "\n")
        self.inputs.write_text("# Inputs\n\n## Planning evidence\n\nReuse CI run #9.\n\n"
                               "## Owner decisions\n\nOwner approved the scope in #17.\n\n"
                               "## Source identities\n\nRun #9 at the project base.\n\n## References\n")
        self.tasks.write_text(self.tasks.read_text().replace(
            "| Focused proof |\n| --- | --- | --- | --- | --- |\n| | | | | |",
            "| Focused proof | Progress |\n| --- | --- | --- | --- | --- | --- |\n"
            + DONE + "\n" + HOLD))
        origin = "dev/" if self.otto else "plans/"
        self.planning = {**PLANNING, "decision-source": origin + "owner/17"}
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.base = self.snapshot()

    def clear_hold(self):
        self.tasks.write_text(self.tasks.read_text().replace(HOLD, HOLD + "\n" + FIX))

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def snapshot(self):
        # Synthetic Git history only inside this test's temporary directory.
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def context(self, fields, subject=None):
        data = {"subject": str(subject or self.ref), **fields}
        if self.otto:
            body = "## Assessment\n" + "".join(f"**{k}:** {v}\n" for k, v in data.items())
            path = self.repo / "body.txt"
            path.write_text(body)
            return checks.Context(self.root, self.base, body_file=path)
        labels = {"gap:coverage": "Coverage"}
        body = "## Decision\n" + "".join(f"{labels.get(k, k)}: {v}\n" for k, v in data.items())
        path = self.repo / "event.json"
        path.write_text(json.dumps({"pull_request": {"body": body}}))
        return checks.Context(self.root, self.base, event=path)

    def registry(self, observations=()):
        workspace = load_workspace(self.root)
        if observations:
            workspace._module.observations = list(observations)
        return {entry.id: entry for entry in checks.workspace_registry(workspace) if entry.id in IDS}

    def check(self, name, fields, subject=None, observations=()):
        return self.registry(observations)[name].run(self.context(fields, subject))

    def approval(self, head, purpose="completion", **changes):
        values = dict(subject=self.ref, purpose=purpose, decision=DecisionEvidence("owner/17"),
                      actor="owner:alice", allowed=["owner:alice"], head=head)
        return {(purpose, self.ref): StateRead({**values, **changes})}


class SoftwareDecisionTests(unittest.TestCase):
    def witnesses(self):
        for name in ("otto", "astrid"):
            yield Witness(self, name)

    def test_selection_and_missing_reader_fail_closed(self):
        w = Witness(self, "otto")
        binding = w.root / "binding.py"
        original = binding.read_text()
        binding.write_text("def register_checks(workspace):\n    return ()\n")
        self.assertEqual(w.registry(), {})
        binding.write_text(original.replace("local:review_rows", "local:missing"))
        with self.assertRaisesRegex(ValueError, "missing"):
            w.registry()
        binding.write_text(original)
        entry = w.registry()["planning-evidence"]
        context = w.context(w.planning)
        unavailable = checks.Context(w.root, "no-such-base", body_file=context.body_file)
        self.assertIn("base revision", str(entry.run(unavailable)))
        self.assertTrue(entry.run(checks.Context(w.root, w.base)))

    def test_registered_pr_only_and_no_unrelated_claim(self):
        for w in self.witnesses():
            w.clear_hold()
            w.base = w.snapshot()
            entries = w.registry()
            self.assertEqual(tuple(entries), IDS)
            self.assertEqual({e.trigger for e in entries.values()}, {"pr"})
            self.assertEqual(checks.run_registry(checks.Context(w.root), entries.values()), 0)
            self.assertEqual(checks.run_registry(w.context({}), entries.values()), 0)
            w.plan.write_text(w.plan.read_text().replace("active", "done"))
            with redirect_stdout(StringIO()) as output:
                self.assertEqual(checks.run_registry(w.context({}), entries.values()), 1)
            self.assertIn("ERROR completion-assessment:", output.getvalue())
            self.assertIn("plan.md:1", output.getvalue())
            self.assertEqual(checks.run_registry(w.context(COMPLETION), entries.values()), 0)
            w.base = w.snapshot()
            w.inputs.write_text(w.inputs.read_text() + "\nNew planning decision\n")
            self.assertEqual(w.check("completion-assessment", {}), [])
            self.assertTrue(w.check("planning-evidence", {}))

    def test_completion_custody_and_gap_links_including_removed_edges(self):
        for w in self.witnesses():
            w.plan.write_text(w.plan.read_text().replace("active", "done").replace(LINK, ""))
            check = "completion-assessment"
            self.assertIn("incomplete task", str(w.check(check, COMPLETION)))
            w.clear_hold()
            self.assertEqual(w.check(check, COMPLETION), [])
            for field in COMPLETION:
                with self.subTest(witness=w.ref, field=field):
                    self.assertTrue(w.check(check, {**COMPLETION, field: "TBD"}))
            self.assertTrue(w.check(check, COMPLETION, "project:elsewhere"))
            w.tasks.write_text(w.tasks.read_text().replace("merged/17", "merged/99"))
            self.assertIn("custody", str(w.check(check, COMPLETION)))
            w.tasks.write_text(w.tasks.read_text().replace("merged/99", "merged/17")
                               .replace(FIX, FIX.replace("[x]", "[ ]")))
            self.assertIn("incomplete task", str(w.check(check, COMPLETION)))

    def test_new_and_changed_gap_need_independent_closure(self):
        for w in self.witnesses():
            for path in (w.gap, w.gap.with_name("second.md")):
                path.write_text("# Changed boundary\n\nRequire installed proof.\n")
                subject = "gap:" + path.stem
                for field in BOUNDARY:
                    self.assertTrue(w.check("gap-boundary", {**BOUNDARY, field: ""}, subject))
                self.assertIn("independent closure", str(w.check(
                    "gap-boundary", {**BOUNDARY, "boundary": "same project"}, subject)))
                self.assertEqual(w.check("gap-boundary", BOUNDARY, subject), [])
                if path == w.gap:
                    path.write_text("# Coverage\n\nOnly source proof.\n")
            w.gap.with_name("second.md").unlink()
            w.gap.unlink()
            self.assertTrue(w.check("gap-boundary", {}, "gap:coverage"))
            self.assertEqual(w.check("gap-boundary", BOUNDARY, "gap:coverage"), [])

    def test_planning_checks_actual_source_challenge_and_pending_decision(self):
        for w in self.witnesses():
            check = "planning-evidence"
            w.inputs.write_text(w.inputs.read_text() + "\nunresolved dependency\n")
            self.assertIn("next-decision", str(w.check(check, w.planning)))
            fields = {**w.planning, "next-decision": "owner to select a runner"}
            self.assertEqual(w.check(check, fields), [])
            for field in fields:
                self.assertTrue(w.check(check, {**fields, field: "TODO"}))
            self.assertIn("critique", str(w.check(check, {**fields, "challenge": "reviewed"})))
            self.assertTrue(w.check(check, {**fields, "decision-source": "Accepted"}))

    def test_budget_and_history_cannot_be_restored_by_correcting_a_hold(self):
        for w in self.witnesses():
            original = w.tasks.read_text()
            for change in (HOLD.replace("HOLD", "ACCEPT"), HOLD.replace("report/1", "report/2"),
                           HOLD.replace("[x]", "[ ]"), HOLD.replace("Independent", "Correction"),
                           HOLD.replace("| 1 |", "| 0 |"), ""):
                w.tasks.write_text(original.replace(HOLD, change))
                self.assertTrue(w.check("review-budget", {"amendment": "owner/17"}))
            w.tasks.write_text(original.replace(HOLD, HOLD.replace("| 1 |", "| 2 |")))
            fields = {"amendment": "owner/17"}
            self.assertTrue(w.check("review-budget", fields))
            allowed = w.approval(w.snapshot(), "review-budget")
            self.assertEqual(w.check("review-budget", fields, observations=[allowed]), [])
            self.assertTrue(w.check("review-budget", {}, observations=[allowed]))
            self.assertTrue(w.check("review-budget", fields, observations=[allowed, {}]))
            w.plan.unlink()
            self.assertIn("restore the project", str(w.check("review-budget", {})))

    def test_progress_alone_is_not_replanning_and_an_extra_stop_needs_authority(self):
        for w in self.witnesses():
            w.tasks.write_text(w.tasks.read_text().replace("merged/17", "merged/18"))
            self.assertEqual(w.check("planning-evidence", {}), [])
            extra = "| Q2 Independent approval | S | Q | 1 | read only | [ ] |"
            w.tasks.write_text(w.tasks.read_text().replace(HOLD, HOLD + "\n" + extra))
            self.assertTrue(w.check("planning-evidence", {}))
            self.assertIn("amendment", str(w.check("review-budget", {"amendment": "owner/17"})))

    def test_exact_approval_is_rechecked_after_reading_the_approved_bytes(self):
        for w in self.witnesses():
            current = w.approval(w.base)
            check = "current-approval"
            self.assertEqual(w.check(check, {}, observations=[current]), [])
            for invalid in (w.approval(w.base, actor="author:bob"),
                            w.approval(w.base, subject=RecordRef("project", "other")),
                            w.approval(w.base, decision=DecisionEvidence("owner/17", found=False))):
                self.assertIn("authorised", str(w.check(check, {}, observations=[invalid])))
            for changed in ({}, w.approval(w.base, decision=MissingDecision("withdrawn")),
                            w.approval(w.base, decision=DecisionEvidence("superseding/19"))):
                self.assertTrue(w.check(check, {}, observations=[current, changed]))
            w.inputs.write_bytes(w.inputs.read_bytes().replace(b"\n", b"\r\n"))
            w.snapshot()
            self.assertIn("inputs.md", str(w.check(check, {}, observations=[current])))
            w.tasks.unlink()
            self.assertIn("tasks.md", str(w.check(check, {}, observations=[current])))
