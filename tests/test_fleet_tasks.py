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
from otto.task_events import TaskEventStore, new_event, project_task_states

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

    def test_a_held_review_spends_its_round_without_releasing_dependents(self):
        # R2-4, five-column shape: a reservation is neither spent nor released;
        # an open HOLD is spent (no second review) but still releases nobody.
        self.convert(STARTUP)
        self.emit("R", "evidence", "[ ] reserved 1/1 reviewer a..b")
        reserved = self.cards()[STARTUP, "R"]
        self.assertFalse(reserved["review_consumed"])
        self.assertFalse(reserved["done"])
        self.emit("R", "evidence", "[ ] [HOLD 1/1](report.md)", verdict="HOLD")
        self.emit("R", "untick", "[ ]")
        held = self.cards()[STARTUP, "R"]
        self.assertTrue(held["review_consumed"])
        self.assertFalse(held["done"])

    def test_an_accepted_review_releases_its_dependents(self):
        self.convert(STARTUP)
        self.emit("R", "tick", "[x] [ACCEPT](report.md)", verdict="ACCEPT")
        card = self.cards()[STARTUP, "R"]
        self.assertTrue(card["review_consumed"])
        self.assertTrue(card["done"])

    def test_a_status_free_verdict_agrees_with_the_projected_state(self):
        # R2-4 x R2-5: the documented CLI write
        #   otto task-events emit --task R --kind evidence --actor reviewer \
        #       --meta '{"verdict": "HOLD"}'
        # carries no status. Both readers fold the one review-round rule, so the
        # projected TaskState spends the round while completing nothing, and the
        # fleet inventory must agree: the round is consumed, no dependent is
        # released.
        self.convert(STARTUP)
        store = TaskEventStore(self.repo, STARTUP)
        store.append_with_retry([new_event(STARTUP, "R", "evidence", "reviewer",
                                           meta={"verdict": "HOLD"})])
        state = project_task_states(store.read())["R"]
        card = self.cards()[STARTUP, "R"]
        self.assertEqual((state.review_consumed, state.done), (True, None))
        self.assertEqual((card["review_consumed"], card["done"]),
                         (state.review_consumed, state.done is True))

    def test_a_remediated_committed_hold_is_released_without_events(self):
        # The historical six-column RS1 commits ``[x] [HOLD]``: the pack records
        # the remediation, so the round is spent and RS1 releases its dependents.
        card = self.cards()[STARTUP, "RS1"]
        self.assertTrue(card["review_consumed"])
        self.assertTrue(card["done"])


if __name__ == "__main__":
    unittest.main()
