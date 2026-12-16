"""Private development authority filters use real task tables in disposable packs."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.otto_dev_eligibility import LANES, eligible


TD = "task-dispatch-and-flow"
DS = "declared-workspace-shapes"
TM = "organisation-templates"
SW = "software-development-template"
SW_OPT = "SW-7 permits isolated preparation before D1."
TM_OPT = "TM-2 permits isolated preparation before D1 after Shapes R closes."
OPEN = "[ ]"
DONE = "[x] [MERGED](proof.md)"
HOLD = "[x] [HOLD 1/1](review.md) rounds used: 1 of 1"
HEADER = """| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
"""


class EligibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def pack(self, project, *rows, note=""):
        directory = self.root / "dev" / "projects" / project
        directory.mkdir(parents=True, exist_ok=True)
        text = note + "\n" + HEADER + "".join(
            f"| {row} Task | {route} | {deps} | scope | checks | {progress} |\n"
            for row, route, deps, progress in rows)
        (directory / "tasks.md").write_text(text, encoding="utf-8")

    def check(self, project, row, route):
        role, = (r for r, (_, projects) in LANES.items() if project in projects)
        return eligible(self.root, role, project, row, route)

    def test_hold_spent_repairs_independent_adoption_waits(self):
        for project, incumbent, adoption in ((DS, "R1.3", "DS-12"), (TD, "R.4", "TD-5a")):
            def write(progress):
                self.pack(project, ("R", "S", "—", HOLD),
                          (incumbent, "X", "R", progress),
                          ("R1.5", "N", "R", OPEN if progress == OPEN else DONE),
                          (adoption, "N", "R", OPEN))
            write(OPEN)
            for row, route in (("R", "S"), (incumbent, "X"), (adoption, "N")):
                with self.assertRaises(ValueError):
                    self.check(project, row, route)
            self.assertIsNone(self.check(project, "R1.5", "N"))
            write(DONE)
            self.assertIsNone(self.check(project, adoption, "N"))

    def test_declared_edges_checked_again_each_call(self):
        for status in (OPEN, DONE):
            self.pack(TD, ("TD-3", "X: special handling", "—", status),
                      ("TD-4", "N", "TD-3", OPEN))
            ready, blocked = (("TD-3", "X"), ("TD-4", "N"))
            if status == DONE:
                ready, blocked = blocked, ready
            self.assertIsNone(self.check(TD, *ready))
            with self.assertRaises(ValueError):
                self.check(TD, *blocked)

    def test_unresolved_or_ambiguous_pack(self):
        task = ("TD-4", "N", "TD-3", OPEN)
        for rows in ((task,), (task, task), (("TD-3", "X", "—", "[x]"), task),
                     (("TD-4", "N", "external owner approval", OPEN),),
                     (("R", "S", "—", HOLD), ("TD-4", "N", "R", OPEN))):
            self.pack(TD, *rows)
            with self.assertRaises(ValueError):
                self.check(TD, "TD-4", "N")

    def test_templates_contract_only_without_opt_in(self):
        for project, contract, next_row, route in ((TM, "TM-1", "TM-2", "X"), (SW, "SW-1", "SW-7", "S")):
            self.pack(project, (contract, "S", "—", OPEN))
            self.assertIsNone(self.check(project, contract, "S"))
            self.pack(project, (contract, "S", "—", DONE), ("RS1", "S", contract, HOLD),
                      ("RS1.1", "N", "RS1", OPEN), (next_row, route, "RS1", OPEN))
            self.assertIsNone(self.check(project, "RS1.1", "N"))
            with self.assertRaisesRegex(ValueError, "D1"):
                self.check(project, next_row, route)

    def templates(self, sw=SW_OPT, tm=TM_OPT):
        self.pack(SW, ("SW-1", "S", "—", DONE), ("RS1", "S", "SW-1", HOLD.replace("HOLD", "ACCEPT")),
                  ("SW-7", "S", "RS1", OPEN), ("SW-2", "X", "RS1", OPEN), note=sw)
        self.pack(TM, ("TM-1", "S", "—", DONE), ("RS1", "S", "TM-1", HOLD),
                  ("RS1.1", "S", "RS1", DONE), ("RS1.2", "S", "RS1", DONE),
                  ("TM-2", "X", "RS1", OPEN), ("TM-3", "X", "RS1", OPEN), note=tm)

    def shapes(self, ds8=DONE, verdict=HOLD, missing=None, reopened=None):
        findings = [(key, "X", "R", OPEN if key == reopened else DONE)
                    for key in ("R1.1", "R1.2", "R1.3", "R1.4") if key != missing]
        self.pack(DS, ("DS-8", "N", "—", ds8), ("R", "S", "DS-8", verdict), *findings)

    def test_sw7_needs_no_shapes_and_tm2_waits_for_shapes(self):
        self.templates()
        self.assertIsNone(self.check(SW, "SW-7", "S"))
        with self.assertRaisesRegex(ValueError, "missing development task pack"):
            self.check(TM, "TM-2", "X")
        for change in (dict(ds8=OPEN), dict(verdict=DONE), dict(verdict=OPEN)):
            self.shapes(**change)
            with self.assertRaises(ValueError):
                self.check(TM, "TM-2", "X")
        for key in ("R1.1", "R1.2", "R1.3", "R1.4"):
            for change in (dict(missing=key), dict(reopened=key)):
                self.shapes(**change)
                with self.subTest(**change), self.assertRaisesRegex(ValueError, key):
                    self.check(TM, "TM-2", "X")
        self.shapes(verdict=HOLD.replace(" 1/1", ""))
        self.assertIsNone(self.check(TM, "TM-2", "X"))
        # Templates implementation no longer waits for D1 (Lead ruling
        # #133/7679140637); declared dependencies still decide.
        for project, task in ((SW, "SW-2"), (TM, "TM-3")):
            self.assertIsNone(self.check(project, task, "X"))
        self.pack(TM, ("TM-1", "S", "—", DONE), ("RS1", "S", "TM-1", HOLD),
                  ("RS1.1", "S", "RS1", DONE), ("RS1.2", "S", "RS1", DONE),
                  ("TM-2", "X", "RS1", OPEN), ("TM-3", "X", "TM-2", OPEN), note=TM_OPT)
        with self.assertRaisesRegex(ValueError, "unmet dependency TM-2"):
            self.check(TM, "TM-3", "X")

    def test_preparation_rechecks_contracts_verdicts_and_all_repairs(self):
        self.shapes()
        for project, dep in ((TM, "TM-1"), (TM, "RS1"), (TM, "RS1.1"), (TM, "RS1.2"),
                             (SW, "SW-1"), (SW, "RS1")):
            self.templates()
            path = self.root / "dev" / "projects" / project / "tasks.md"
            lines = path.read_text().splitlines(keepends=True)
            line = next(s for s in lines if s.startswith("| " + dep + " "))
            for change in (line.replace("[x]", OPEN), ""):
                path.write_text("".join(lines).replace(line, change))
                with self.subTest(project=project, dep=dep), self.assertRaises(ValueError):
                    self.check(SW, "SW-7", "S")
                if project == TM:
                    with self.assertRaises(ValueError):
                        self.check(TM, "TM-2", "X")
        self.templates()
        self.pack(SW, ("SW-1", "S", "—", DONE), ("RS1", "S", "SW-1", HOLD),
                  ("RS1.1", "S", "RS1", OPEN), ("SW-7", "S", "RS1", OPEN), note=SW_OPT)
        with self.assertRaisesRegex(ValueError, "RS1.1"):
            self.check(SW, "SW-7", "S")

    def test_opt_in_is_exact_live_unique_and_local_to_the_project(self):
        for note in ("", "Retired: {}", "<!--\n{}\n-->", "~~~\n{}\n~~~", "{0}\n{0}"):
            self.templates(note.format(SW_OPT), note.format(TM_OPT))
            for project, row, route in ((SW, "SW-7", "S"), (TM, "TM-2", "X")):
                with self.assertRaisesRegex(ValueError, "pre-D1"):
                    self.check(project, row, route)

    def test_preparation_does_not_follow_a_changed_route(self):
        self.templates()
        for project, row, route in ((SW, "SW-7", "S"), (TM, "TM-2", "X")):
            path = self.root / "dev" / "projects" / project / "tasks.md"
            path.write_text(path.read_text().replace(f"{row} Task | {route}", f"{row} Task | N"))
            with self.assertRaisesRegex(ValueError, "unexpected preparation route"):
                self.check(project, row, "N")

    def test_owner_rows_never_authorized_as_ordinary(self):
        for project, rows in ((DS, ("DS-9", "DS-10", "DS-11")), (TD, ("TD-5b",)),
                              ("agent-hosts-and-boards", ("HB-9",)),
                              ("declared-transitions", ("DT-5", "DT-7", "DT-M3", "DT-8"))):
            for row in rows:
                self.pack(project, (row, "X", "—", OPEN))
                with self.assertRaisesRegex(ValueError, "owner"):
                    self.check(project, row, "X")

    def test_fleet_lane_admits_its_projects_only(self):
        fleet = "fleet-qualification"
        self.pack(fleet, ("FQ-0", "X", "—", OPEN))
        self.assertIsNone(self.check(fleet, "FQ-0", "X"))
        with self.assertRaisesRegex(ValueError, "assigned lane"):
            eligible(self.root, "boards-hosts-manager", fleet, "FQ-0", "X")

    def test_owner_row_admitted_only_by_recorded_approval(self):
        self.pack(DS, ("DS-9", "N", "—", OPEN))
        key = "declared-workspace-shapes:DS-9"
        url = "https://github.com/banodoco/otto/issues/174#issuecomment-123"
        role = "boards-hosts-manager"

        def fetch(author, body):
            return lambda _cid: (author, body)

        # Admitted: recorded #174 comment naming the row, either approval identity.
        for author in ("peteromallet", "AstridPseudon"):
            self.assertIsNone(eligible(
                self.root, role, DS, "DS-9", "N",
                owner_approvals={key: url},
                comment_fetch=fetch(author, "DS-9 is approved")))
        # Absent key, wrong board, unnamed row and wrong author all fail closed.
        for approvals, comment_fetch in (
                (None, fetch("peteromallet", "DS-9 is approved")),
                ({}, fetch("peteromallet", "DS-9 is approved")),
                ({key: url.replace("/174#", "/175#")}, fetch("peteromallet", "DS-9 is approved")),
                ({key: url}, fetch("peteromallet", "approved")),
                ({key: url}, fetch("someone-else", "DS-9 is approved"))):
            with self.assertRaisesRegex(ValueError, "owner"):
                eligible(self.root, role, DS, "DS-9", "N",
                         owner_approvals=approvals, comment_fetch=comment_fetch)

    def test_dt5_trial_requires_verified_approval_and_normal_gates(self):
        role, project = "transitions-dispatch-manager", "declared-transitions"
        args = (self.root, role, project, "DT-5", "N")

        def write(prereq, trial):
            self.pack(project, ("DT-3c", "N", "—", prereq), ("DT-5", "N", "DT-3c", trial))

        write(OPEN, OPEN)
        with self.assertRaisesRegex(ValueError, "unmet dependency DT-3c"):
            eligible(*args, trial_approved=True)
        write(DONE, OPEN)
        for value in (False, None, "true", 1):
            with self.assertRaisesRegex(ValueError, "owner"):
                eligible(*args, trial_approved=value)
        self.assertIsNone(eligible(*args, trial_approved=True))
        with self.assertRaisesRegex(ValueError, "route"):
            eligible(*args[:-1], "X", trial_approved=True)
        write(DONE, DONE)
        with self.assertRaisesRegex(ValueError, "open task"):
            eligible(*args, trial_approved=True)

    def test_dt5_approval_cannot_travel_to_other_rows(self):
        role = "transitions-dispatch-manager"
        for project, row in (("declared-transitions", "DT-7"), (TD, "TD-5b"), (TD, "TD-5a")):
            self.pack(project, (row, "N", "—", OPEN))
            with self.assertRaisesRegex(ValueError, "only.*DT-5"):
                eligible(self.root, role, project, row, "N", trial_approved=True)

    def test_wrong_role_route_unknown_and_review(self):
        self.pack(TD, ("TD-1a", "N", "—", OPEN), ("RS1", "S", "—", OPEN),
                  ("R", "S", "—", OPEN))
        with self.assertRaises(ValueError):
            eligible(self.root, "boards-hosts-manager", TD, "TD-1a", "N")
        for row, route in (("TD-1a", "X"), ("TD-17", "N"), ("R", "S"), ("RS1", "S")):
            with self.assertRaises(ValueError):
                self.check(TD, row, route)


class ProjectBranchTasks(unittest.TestCase):
    """Templates task tables are read at the remote project tip when it exists."""
    setUp, pack, check = EligibilityTests.setUp, EligibilityTests.pack, EligibilityTests.check

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=self.root, check=True, capture_output=True)

    def test_project_branch_row_and_tick_are_read(self):
        main_rows = (("TM-1", "S", "—", DONE), ("RS1", "S", "TM-1", HOLD), ("RS1.1", "S", "RS1", DONE),
                     ("RS1.2", "S", "RS1", DONE), ("TM-2", "X", "RS1", OPEN))
        self.pack(TM, *main_rows, note=TM_OPT)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "main")
        # No project ref yet: main is read, so TM-2.1 does not exist.
        with self.assertRaisesRegex(ValueError, "expected an open task"):
            self.check(TM, "TM-2.1", "X")
        self.pack(TM, *main_rows[:4], ("TM-2", "X", "RS1", DONE), ("TM-2.1", "X", "TM-2", OPEN),
                  ("TM-3", "X", "TM-2.1", OPEN), note=TM_OPT)
        self.git("commit", "-qam", "project tick and repair row")
        self.git("update-ref", "refs/remotes/origin/project/organisation-templates", "HEAD")
        self.git("checkout", "-q", "HEAD~1", "--", ".")
        self.assertIsNone(self.check(TM, "TM-2.1", "X"))
        with self.assertRaisesRegex(ValueError, "unmet dependency TM-2.1"):
            self.check(TM, "TM-3", "X")

    def test_other_projects_still_read_main(self):
        self.pack(TD, ("TD-3", "X", "—", OPEN))
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-qm", "main")
        self.git("update-ref", f"refs/remotes/origin/project/{TD}", "HEAD")
        self.pack(TD, ("TD-3", "X", "—", DONE), ("TD-4", "N", "TD-3", OPEN))
        self.assertIsNone(self.check(TD, "TD-4", "N"))
