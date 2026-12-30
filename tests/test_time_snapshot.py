"""The same owned rows drive a day view and a portable snapshot."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from otto.ids import RecordRef, SourceLocation
from otto.core.records import Record
from otto.records import RecordBatch
from otto.packs.delivery.time_snapshot import HEADER, build_snapshot, read_timed_outcomes
from tests.dev_candidate import candidate_dev

REPO_ROOT = Path(__file__).resolve().parents[1]


def row(key, **overrides):
    cells = dict(Milestone=key, Outcome="Read the cut", Type="target", State="planned",
                 Due="TBD", Holder="team", Action="Compare takes", **{"Next actor": "editor"})
    cells.update(overrides)
    return "| " + " | ".join(cells.get(k, "") for k in HEADER) + " |"


class TimeSnapshot(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = SimpleNamespace(root=Path(tmp.name))
        self.records = []

    def put(self, kind, key, *lines):
        ref = RecordRef(kind, key)
        path = f"{kind}/{key}.md"
        document = self.workspace.root / path
        document.parent.mkdir(exist_ok=True)
        text = f"# {key}\n"
        if lines:
            text += "\n## Timed outcomes\n\n| " + " | ".join(HEADER) + " |\n"
            text += "| --- " * len(HEADER) + "|\n" + "\n".join(lines) + "\n"
        document.write_text(text, encoding="utf-8")
        self.records.append(Record(ref, SourceLocation(path, 1)))
        return document

    def snapshot(self, as_of="2026-03-16", kinds=("project", "campaign"), **kwargs):
        batch = RecordBatch(tuple(self.records))
        rows = read_timed_outcomes(self.workspace, batch, kinds)
        return build_snapshot("studio", "working-tree", as_of, rows,
                              records=[r.ref for r in self.records], kinds=kinds, **kwargs)

    def test_one_owner_multiple_points_and_cross_kind_gates(self):
        path = self.put("project", "cut",
                        row("edit", Type="deadline", Due="2026-03-15"),
                        row("watch", Type="review", Due="2026-03-16", Prerequisites="edit"))
        self.put("campaign", "launch", row("edit", Type="window", Start="2026-03-16",
                 Due="2026-03-20", Prerequisites="project:cut:watch"))
        self.put("project", "quiet")
        before = path.read_bytes()
        feed = self.snapshot()
        self.assertEqual(feed, json.loads(json.dumps(self.snapshot())))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(feed["undated_records"], ["project:quiet"])
        edit, watch, launch = feed["items"]
        self.assertEqual(edit["source"], "project/cut.md#L7")
        self.assertEqual(edit["alerts"], ["overdue"])
        self.assertEqual(watch["status"], "waiting")
        self.assertIn("review due", watch["alerts"])
        self.assertIn("prerequisite at risk", watch["alerts"])
        self.assertEqual(launch["prerequisites"], [watch["id"]])
        self.assertIn("prerequisite at risk", launch["alerts"])
        path.write_text(path.read_text().replace("planned", "done", 1))
        self.assertEqual(self.snapshot()["items"][1]["status"], "ready")

    def test_unknowns_proposals_and_terminal_evidence(self):
        self.put("project", "x", row("idea", State="proposed", Period="2026-03"),
                 row("later", State="proposed", Period="2027"),
                 row("test", Type="practice", State="active"),
                 row("old", State="done", Due="2026-03-08", Completed="2026-03-10", Evidence="proof"),
                 row("gone", State="cancelled"), row("draft", Due="2026-03-08"))
        old, draft, idea, later, test, gone = self.snapshot()["items"]
        self.assertEqual(old["completed"], "2026-03-10")
        self.assertEqual((old["alerts"], gone["alerts"]), ([], []))
        self.assertEqual(draft["alerts"], ["past target"])
        self.assertIsNone(idea["due"])
        self.assertEqual(idea["alerts"], ["needs date"])
        self.assertEqual(later["alerts"], [])
        self.assertEqual(test["alerts"], [])

    def test_attention_uses_progress_and_recheck_not_a_file_timestamp(self):
        self.put("project", "x", row("missing", Holder="", Action=""),
                 row("quiet", State="active", Progress="2026-03-13"),
                 row("unknown", State="active"), row("waiting", State="waiting", Review="2026-03-17"),
                 row("blocked", State="blocked", Review="2026-03-16"))
        missing, quiet, unknown, wait, blocked = self.snapshot()["items"]
        self.assertEqual(missing["coverage"], "uncovered")
        self.assertIn("no next action", missing["alerts"])
        self.assertIn("stalled", quiet["alerts"])
        self.assertNotIn("stalled", self.snapshot(stale_days=4)["items"][1]["alerts"])
        self.assertIn("progress unknown", unknown["alerts"])
        self.assertEqual((wait["coverage"], wait["alerts"]), ("waiting", []))
        self.assertEqual(blocked["alerts"], ["review due", "blocked"])

    def test_a_shared_document_cannot_silently_duplicate_ownership(self):
        self.put("project", "x", row("x"))
        self.records.append(Record(RecordRef("segment", "a"), SourceLocation("project/x.md", 3)))
        with self.assertRaisesRegex(ValueError, "single owner"):
            self.snapshot()

    def test_placeholders_never_cover_work_or_satisfy_evidence(self):
        self.put("project", "x", row("x", Holder="TBD", Action="—", Due="2026-03-19"))
        self.assertEqual(self.snapshot()["items"][0]["coverage"], "uncovered")

    def test_refuse_bad_evidence_ranges_and_missing_dependencies_at_source(self):
        for cells in (dict(Progress="2026-03-17"), dict(Review="2026-02-29"),
                      dict(Period="2026-13"), dict(Completed="2026-03-10"),
                      dict(Completed="2026-03-10", State="done"),
                      dict(Completed="2026-03-10", State="done", Evidence="TBD"),
                      dict(Type="window", Start="2026-03-01"),
                      dict(Start="2026-03-11", Due="2026-03-10"),
                      dict(Prerequisites="lost"), dict(Prerequisites="x")):
            with self.subTest(cells=cells):
                self.records.clear()
                self.put("project", "x", row("x", **cells))
                with self.assertRaisesRegex(ValueError, "project/x.md:7"):
                    self.snapshot()

    def test_document_records_the_read_parameters(self):
        self.put("project", "x", row("quiet", State="active", Progress="2026-03-13"))
        three = self.snapshot(stale_days=3, kinds=("project",))
        four = self.snapshot(stale_days=4, kinds=("project",))
        self.assertEqual(three["read_parameters"], {"stale_days": 3, "kinds": ["project"]})
        self.assertEqual(four["read_parameters"], {"stale_days": 4, "kinds": ["project"]})
        self.assertIn("stalled", three["items"][0]["alerts"])
        self.assertNotIn("stalled", four["items"][0]["alerts"])
        self.assertNotEqual(three, four)
        both = self.snapshot(kinds=("project", "campaign"))
        self.assertEqual(both["read_parameters"]["kinds"], ["campaign", "project"])
        self.assertNotEqual(both["read_parameters"], three["read_parameters"])


class ColdStart(unittest.TestCase):
    """The module door reaches the workspace reader with no prior composition.

    ``otto/__init__`` is not a wiring root: ``load_workspace`` reads engine seams
    that only ``otto.bootstrap`` fills. A caller that runs the module directly (a
    consumer's pin, an isolated probe) must still cold-start.
    """

    def installed_interpreter(self, checkout):
        # Stand in for an installed wheel without building one: ``-I`` drops the
        # working directory and ``PYTHONPATH``, so the module door imports an
        # ``otto`` reachable from the interpreter's own site-packages. A ``.pth``
        # beside it points at this checkout, as an editable install would.
        env = Path(self.enterContext(TemporaryDirectory()))
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(env)],
                       check=True, capture_output=True, text=True)
        site = next((env / "lib").glob("python*/site-packages"))
        (site / "_otto_checkout.pth").write_text(f"{checkout}\n", encoding="utf-8")
        return env / "bin" / "python"

    def test_the_entrypoint_cold_starts_in_a_fresh_interpreter(self):
        # banodoco/astrid-dev#6663: running the door in a fresh interpreter hit
        # ``RuntimeError: engine seam 'compose_selections' is not registered``.
        # The door at ``otto.bootstrap.time_snapshot`` enters ``otto.bootstrap``
        # first; this runs the door itself, so dropping the composition root
        # fails here rather than in a consumer.
        workspace = candidate_dev(self)
        python = self.installed_interpreter(REPO_ROOT)
        result = subprocess.run(
            [str(python), "-I", "-m", "otto.bootstrap.time_snapshot",
             "--root", str(workspace), "--workspace", "otto-dev",
             "--revision", "HEAD", "--as-of", "2026-12-30"],
            capture_output=True, text=True, cwd=REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["schema"], "otto.time.v1")
