"""Fleet inventory reads five- and six-column packs through the task event ref."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import fleet_tasks
from otto.task_events import TaskEventStore, new_event

STARTUP = "managed-worker-startup"


def five_columns(text):
    """Drop the committed Progress column, as a newly generated pack has none."""
    return "\n".join(line.rstrip("|").rsplit("|", 1)[0] + "|" if line.startswith("|") else line
                     for line in text.splitlines()) + "\n"


class FleetTasks(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        brief = self.repo / fleet_tasks.BRIEF
        brief.parent.mkdir(parents=True)
        shutil.copy(ROOT / fleet_tasks.BRIEF, brief)
        for project in fleet_tasks._projects(brief.read_text(encoding="utf-8")):
            path = self.repo / "dev/projects" / project / "tasks.md"
            path.parent.mkdir(parents=True)
            shutil.copy(ROOT / "dev/projects" / project / "tasks.md", path)

    def cards(self):
        return {(c["project"], c["task"]): c for c in fleet_tasks.inventory(self.repo)}

    def convert(self, project):
        path = self.repo / "dev/projects" / project / "tasks.md"
        path.write_text(five_columns(path.read_text(encoding="utf-8")), encoding="utf-8")

    def emit(self, task, kind, status, **meta):
        TaskEventStore(self.repo, STARTUP).append_with_retry(
            [new_event(STARTUP, task, kind, "reviewer", meta={"status": status, **meta})])

    def test_five_column_pack_keeps_every_row_and_takes_completion_from_events(self):
        before = self.cards()
        self.convert(STARTUP)
        after = self.cards()
        self.assertEqual(after.keys(), before.keys())
        self.assertFalse(after[STARTUP, "WS-1"]["done"])
        self.assertFalse(after[STARTUP, "R"]["done"])
        self.emit("WS-1", "evidence", "[ ] PR open")
        self.assertFalse(self.cards()[STARTUP, "WS-1"]["done"])
        self.emit("WS-1", "tick", "[x] [MERGED](receipt)")
        self.assertTrue(self.cards()[STARTUP, "WS-1"]["done"])

    def test_a_consumed_review_stays_closed_in_either_shape(self):
        for convert in (False, True):
            with self.subTest(five_columns=convert):
                if convert:
                    self.convert(STARTUP)
                    self.emit("R", "evidence", "[ ] reserved 1/1 reviewer a..b")
                    self.assertFalse(self.cards()[STARTUP, "R"]["done"])
                    self.emit("R", "evidence", "[ ] [HOLD 1/1](report.md)", verdict="HOLD")
                    self.emit("R", "untick", "[ ]")
                    self.assertTrue(self.cards()[STARTUP, "R"]["done"])
                else:
                    # The historical committed HOLD on RS1 counts without events.
                    self.assertTrue(self.cards()[STARTUP, "RS1"]["done"])


if __name__ == "__main__":
    unittest.main()
