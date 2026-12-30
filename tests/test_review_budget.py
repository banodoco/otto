"""One coordinator, independent callers, actual dispatch and templates packs."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import review_budget as budget
from otto.task_events import TaskEventStore, new_event

REQUEST = dict(project="agent-hosts-and-boards", row="R", round=1,
               reviewer="reviewer-1", base="a" * 40, head="b" * 40)
REPORT = "https://github.com/banodoco/otto/issues/132#issuecomment-123"


MANIFEST = budget.load_manifest((ROOT / "scripts" / "review-stops.toml").read_text(encoding="utf-8"))
COUNTED = tuple(slug for slug, spec in MANIFEST.items() if spec["counters"])


class ReviewBudgetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.head = REQUEST["head"]
        self.source = "c" * 40
        self.load_pack(REQUEST["project"])
        self.enterContext(patch.object(budget, "git", side_effect=self.git))

    def load_pack(self, project):
        path = ROOT / "dev" / "projects" / project
        self.inputs = (path / "inputs.md").read_text(encoding="utf-8")
        tasks = (path / "tasks.md").read_text(encoding="utf-8")
        # Model the point just before R whether or not a pack has run RS1
        # yet. Leave all post-release tasks at their original open state.
        self.inputs = re.sub(r"\bR is consumed,? 1 of 1", "R is unused, 0 of 1", self.inputs)
        self.inputs = re.sub(r"\bRS1 is unused,? 0 of 1", "RS1 is consumed 1 of 1", self.inputs)
        before, final, after = tasks.partition("\n| R ")
        if "[ ] rounds used: 0 of 1" in before:
            board = {"organisation-templates": 134, "software-development-template": 135}[project]
            before = before.replace("[ ] rounds used: 0 of 1",
                                    f"[x] [ACCEPT](https://github.com/banodoco/otto/issues/"
                                    f"{board}#issuecomment-99) rounds used: 1 of 1")
        definition, _, later = after.partition("\n")
        self.tasks = (before.replace("| [ ]", "| [x]") + final
                      + definition.rstrip("|").rsplit("|", 1)[0] + "| [ ] rounds used: 0 of 1 |\n"
                      + later)
        self.project = project

    def git(self, command, *args):
        if command == "rev-parse":
            refs = {"--git-common-dir": str(self.directory),
                    "refs/remotes/origin/main^{commit}": self.source,
                    f"refs/remotes/origin/project/{self.project}^{{commit}}": self.head}
            return refs[args[-1]]
        if command == "show":
            directory = f"{self.source}:dev/projects/{self.project}"
            return {directory + "/inputs.md": self.inputs, directory + "/tasks.md": self.tasks,
                    f"{self.source}:scripts/review-stops.toml":
                        (ROOT / "scripts" / "review-stops.toml").read_text(encoding="utf-8")}[args[0]]
        self.assertEqual(command, "merge-base")
        if args != ("--is-ancestor", REQUEST["base"], self.head):
            raise ValueError("unrelated range")
        return ""

    def start(self, **changes):
        return budget.run("start", dict(REQUEST, **changes), {})

    def test_reserved_reopens_one_committed_round_without_new_authority(self):
        from otto.packs.delivery.dispatch_review import ReviewRequest, start_review
        request = ReviewRequest(**REQUEST)
        launches = []
        ports = dict(record=budget.run, authorize=lambda _: {"author"}, launch=launches.append)
        receipt = start_review(request, **ports)
        self.assertEqual(start_review(request, **ports), receipt)
        self.assertEqual(launches, [request])
        with self.assertRaisesRegex(ValueError, "receipt"):
            budget.run("reserved", REQUEST, {"receipt": "another"})
        budget.run("verdict", REQUEST, dict(receipt=receipt, result="HOLD", report=REPORT))
        with self.assertRaisesRegex(ValueError, "closed"):
            budget.run("reserved", REQUEST, {"receipt": receipt})
        self.assertEqual(start_review(request, **ports), receipt)
        self.assertEqual(launches, [request])

    def test_real_packs_preserve_final_round_after_stop(self):
        for project in COUNTED:
            with self.subTest(project=project):
                self.load_pack(project)
                with self.assertRaises(ValueError):
                    self.start(project=project, row="RS1")
                self.assertTrue(self.start(project=project, reviewer=project)["launch"])

    def test_other_tables_in_a_pack_do_not_hide_the_task_table(self):
        tasks = "\n".join([
            "| Task | Route | Depends on | Scope | Proof |", "| --- | --- | --- | --- | --- |",
            "| WOP-1 Freeze | S | — | a | b |", "| WOP-RS1 Review | review | WOP-1 | c | d |",
            "", "| Holder | Boundary |", "| --- | --- |", "| WOP-1 | files |"])
        spec = {"stops": ("WOP-RS1",), "routes": ("review",), "counters": False}
        with self.assertRaisesRegex(ValueError, "WOP-1"):
            budget.require_ready(tasks, "WOP-RS1", spec)
        done = tasks.replace("| WOP-1 Freeze | S | — | a | b |", "| WOP-1 Freeze | S | — | a | b | [x] |") \
            .replace("| WOP-RS1 Review | review | WOP-1 | c | d |",
                     "| WOP-RS1 Review | review | WOP-1 | c | d | [ ] |") \
            .replace("| Proof |\n| --- | --- | --- | --- | --- |", "| Proof | Progress |\n| --- | --- | --- | --- | --- | --- |")
        budget.require_ready(done, "WOP-RS1", spec)

    def test_templates_dependencies_and_independent_one_round_stops(self):
        for project, first, dependency, excluded in (
                ("organisation-templates", "TM-1", "TM-7", ("TM-6", "TM-8")),
                ("software-development-template", "SW-1", "SW-8", ("SW-9", "SW-10", "SW-11"))):
            with self.subTest(project=project):
                self.load_pack(project)
                self.inputs = "**Review rounds:** RS1 and R, one round each (owner, recorded)."
                self.tasks = "\n".join(
                    line.rstrip("|").rsplit("|", 1)[0] + "| [ ] rounds used: 0 of 1 |"
                    if line.startswith("| RS1 ") else line for line in self.tasks.splitlines())
                pending = self.tasks.replace("[x]", "[ ]")
                with self.assertRaisesRegex(ValueError, first):
                    budget.require_ready(pending, "RS1", MANIFEST[project])
                reviewer = project + "-first"
                self.assertTrue(self.start(project=project, row="RS1", reviewer=reviewer)["launch"])
                self.assertFalse(self.start(project=project, row="RS1", reviewer=reviewer)["launch"])
                with self.assertRaisesRegex(ValueError, "RS1"):
                    self.start(project=project, reviewer=project)
                self.load_pack(project)
                blocked = "\n".join(
                    line.replace("[x]", "[ ]") if line.startswith(f"| {dependency} ") else line
                    for line in self.tasks.splitlines())
                with self.assertRaisesRegex(ValueError, dependency):
                    budget.require_ready(blocked, "R", MANIFEST[project])
                # Deferred and post-release tasks do not block R.
                excluded_rows = tuple(f"| {task} " for task in excluded)
                self.tasks = "\n".join(
                    line.replace("[x]", "[ ]") if line.startswith(excluded_rows) else line
                    for line in self.tasks.splitlines())
                with self.assertRaisesRegex(ValueError, "fresh reviewer"):
                    self.start(project=project, reviewer=reviewer)
                self.assertTrue(self.start(project=project, reviewer=project)["launch"])
                with self.assertRaises(ValueError):
                    self.start(project=project, reviewer=project + "-extra", round=2)

    def test_reject_ordinary_cards_aliases_and_forged_limits(self):
        for row in ("HB-3", "RS1.1", "proof", "R2", "r"):
            with self.assertRaises(ValueError):
                self.start(row=row)
        for changes in (dict(project="../agent-hosts-and-boards"), dict(round=0),
                        dict(round=2), dict(head="deadbee"), dict(head="d" * 40),
                        dict(base=self.head), dict(base="e" * 40)):
            with self.assertRaises(ValueError):
                self.start(**changes)
        self.tasks = self.tasks.replace("rounds used: 0 of 1", "rounds used: 0 of 2")
        with self.assertRaises(ValueError):
            self.start()
        self.load_pack(REQUEST["project"])
        self.inputs = ""
        with self.assertRaises(ValueError):
            self.start()

    def test_declared_dependencies_block_launch(self):
        self.tasks = "\n".join(line.replace("[x]", "[ ]") if line.startswith("| HB-8 ")
                               else line for line in self.tasks.splitlines())
        with self.assertRaisesRegex(ValueError, "HB-8"):
            self.start()

    def test_a_real_stop_then_a_distinct_final_reviewer(self):
        # Exercise the initial state before RS1.
        self.inputs = "**Review rounds:** RS1 and R, one round each (owner, recorded)."
        self.tasks = "\n".join(
            line.rstrip("|").rsplit("|", 1)[0] + "| [ ] rounds used: 0 of 1 |"
            if line.startswith("| RS1 ") else line for line in self.tasks.splitlines())
        with self.assertRaisesRegex(ValueError, "RS1"):
            self.start()
        self.assertTrue(self.start(row="RS1")["launch"])
        self.load_pack(REQUEST["project"])
        with self.assertRaisesRegex(ValueError, "fresh reviewer"):
            self.start()
        self.assertTrue(self.start(reviewer="another")["launch"])

    def test_concurrent_retries_authorize_one_launch_and_cannot_reset(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(lambda _: self.start(), range(10)))
        self.assertEqual(sum(r["launch"] for r in results), 1)
        self.assertEqual(len({r["receipt"] for r in results}), 1)
        with self.assertRaises(ValueError):
            self.start(reviewer="another")
        self.head = "f" * 40
        with self.assertRaises(ValueError):
            self.start(head=self.head)

    def test_five_column_pack_spends_one_round_recorded_on_the_event_ref(self):
        subprocess.run(["git", "init", "-q"], cwd=self.directory, check=True)

        def emit(task, kind, status, **meta):
            TaskEventStore(self.directory, self.project).append_with_retry(
                [new_event(self.project, task, kind, "reviewer",
                           meta={"status": status, **meta})])

        self.project = "organisation-templates"
        self.inputs = "**Review rounds:** RS1 and R, one round each (owner, recorded)."
        self.tasks = ("| Task / outcome | Route | Depends on | Scope | Focused proof |\n"
                      "| --- | --- | --- | --- | --- |\n"
                      "| TM-1 Build | X | — | code | tests |\n"
                      "| RS1 Review, one round | S | TM-1 | read only | verdict |\n"
                      "| RS1.1 Repair | X | RS1 | code | tests |\n"
                      "| R Final review, one round | S | TM-1 | read only | verdict |\n")
        stop = dict(project=self.project, row="RS1")
        with self.assertRaisesRegex(ValueError, "TM-1"):
            self.start(**stop)
        emit("TM-1", "tick", "[x] [MERGED](receipt)")
        self.assertTrue(self.start(**stop)["launch"])
        # Another checkout has no ledger row; the event ref still refuses it.
        journal = self.directory / "otto-review-budget.sqlite3"
        journal.unlink()
        emit("RS1", "evidence", f"[ ] reserved 1/1 reviewer-1 {'a' * 40}..{'b' * 40}")
        with self.assertRaisesRegex(ValueError, "already reserved"):
            self.start(**stop, reviewer="reviewer-2")
        emit("RS1", "evidence", "[ ] [HOLD 1/1](report.md)", verdict="HOLD")
        with self.assertRaisesRegex(ValueError, "used 1 of 1"):
            self.start(**stop, reviewer="reviewer-2")
        # A HOLD releases its fix rows, and the next stop once they are done.
        with self.assertRaisesRegex(ValueError, "RS1"):
            self.start(project=self.project, reviewer="final")
        emit("RS1.1", "tick", "[x] [MERGED](receipt)")
        self.assertTrue(self.start(project=self.project, reviewer="final")["launch"])

    def test_receipt_identity_replays_and_conflicts(self):
        start = self.start()
        proof = dict(receipt=start["receipt"], report=REPORT, result="HOLD")
        with self.assertRaises(ValueError):
            budget.run("verify", REQUEST, proof)
        for changes in (dict(row="RS1"), dict(round=2), dict(reviewer="other"),
                        dict(base="e" * 40), dict(head="e" * 40)):
            with self.assertRaises(ValueError):
                budget.run("verdict", dict(REQUEST, **changes), proof)
        for changes in (dict(receipt="bogus"), dict(report="not-a-report")):
            with self.assertRaises(ValueError):
                budget.run("verdict", REQUEST, dict(proof, **changes))
        self.head = "d" * 40
        with self.assertRaises(ValueError):
            budget.run("verdict", REQUEST, proof)
        self.head = REQUEST["head"]
        verdict = budget.run("verdict", REQUEST, proof)
        self.assertEqual(verdict["result"], "HOLD")
        self.assertFalse(verdict["launch"])
        self.assertFalse(self.start()["launch"])
        state = self.directory / "otto-review-budget.sqlite3"
        before = state.read_bytes()
        for action in ("verdict", "verify"):
            self.assertEqual(budget.run(action, REQUEST, proof), verdict)
            for changes in (dict(result="ACCEPT"), dict(report=REPORT + "9")):
                with self.assertRaises(ValueError):
                    budget.run(action, REQUEST, dict(proof, **changes))
        self.assertEqual(before, state.read_bytes())

    def test_cli_round_trip(self):
        args = [v for k, value in REQUEST.items() for v in ("--" + k, str(value))]

        def invoke(action, *extra):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(budget.main([action, *args, *extra]), 0)
            return json.loads(output.getvalue())

        start = invoke("start")
        self.assertTrue(start["launch"])
        self.assertFalse(invoke("start")["launch"])
        evidence = ["--receipt", start["receipt"], "--result", "ACCEPT", "--report", REPORT]
        self.assertEqual(invoke("verdict", *evidence), invoke("verify", *evidence))
