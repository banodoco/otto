"""Regression cases for the dispatch release's four live project records."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest



ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("check_review_limits", ROOT / "scripts/check_review_limits.py")
limits = module_from_spec(SPEC)
SPEC.loader.exec_module(limits)
PROJECTS, compare, parse = limits.PROJECTS, limits.compare, limits.parse
PENDING = "[ ] rounds used: 0 of 1"
ACCEPTED = "[x] [ACCEPT](https://github.com/banodoco/otto/issues/132#issuecomment-201) rounds used: 1 of 1"


def pack(project):
    root = ROOT / "dev/projects" / project
    return tuple((root / name).read_text(encoding="utf-8") for name in ("inputs.md", "tasks.md"))


class ReviewLimits(unittest.TestCase):
    def setUp(self):
        self.inputs = "**Review rounds:** RS1 and R, one round each (owner, recorded)."
        self.tasks = (
            f"| RS1 Review contract, one round | S | HB-1 | read only | verdict | {ACCEPTED.replace('201', '200')} |\n"
            "| HB-8 **Fixture** | X | RS1 | test | test | [x] MERGED |\n"
            f"| R Final review, one round | S | HB-8 | read only | verdict | {PENDING} |"
        )
        self.before = self.inputs, self.tasks

    def test_existing_projects_pass_without_changes(self):
        for project in PROJECTS:
            with self.subTest(project=project):
                result = compare(pack(project), pack(project))
                self.assertEqual(set(result), {"RS1", "R"})

    def test_final_progress_accept_or_hold_preserves_prior_review(self):
        for verdict in ("ACCEPT", "HOLD"):
            progress = ACCEPTED.replace("ACCEPT", verdict)
            new = self.tasks.replace(PENDING, progress)
            new += "\n| R1.1 Repair finding | N | R | code | focused proof | [ ] |"
            result = compare(self.before, (self.inputs, new))
            self.assertEqual(result["R"], (1, 1))

    def test_normal_task_and_inputs_edits(self):
        new = self.tasks.replace("HB-8 **", "HB-8 **Updated ")
        new += "\n| HB-8a Controller probe | X | HB-8 | code | focused tests | [x] MERGED |"
        compare(self.before, (self.inputs + "\nUser approval of a trial send remains pending.", new))

    def test_refuse_reusing_the_contract_report_or_a_different_board(self):
        for invalid in (ACCEPTED.replace("201", "200"), ACCEPTED.replace("132", "175")):
            with self.assertRaises(ValueError):
                compare(self.before, (self.inputs, self.tasks.replace(PENDING, invalid)))

    def test_stop_reset_fails_even_when_both_records_change(self):
        old = self.inputs + " RS1 is consumed 1 of 1."
        new = self.tasks.replace(ACCEPTED.replace("201", "200"), PENDING)
        with self.assertRaises(ValueError):
            compare((old, self.tasks), (self.inputs, new))

    def test_refuse_new_or_renamed_stops_and_duplicate_counters(self):
        row = next(line for line in self.tasks.splitlines() if line.startswith("| R "))
        for new in (self.tasks.replace(row, ""), self.tasks.replace(row, row.replace("| R ", "| R2 ")),
                    self.tasks + "\n" + row, self.tasks + "\n" + row.replace("| R ", "| QA "),
                    self.tasks + "\n| RS2 Second pass | S | HB-3 | code | read only | [ ] |",
                    self.tasks + "\n| QA Review HB-3 | S | HB-3 | code | read only | [ ] |"):
            with self.subTest(new=new[-50:]), self.assertRaises(ValueError):
                compare(self.before, (self.inputs, new))

    def test_refuse_reset_and_rewritten_verdict(self):
        consumed = self.tasks.replace(PENDING, ACCEPTED)
        for replacement in (PENDING, ACCEPTED.replace("ACCEPT", "HOLD"),
                            ACCEPTED.replace("201", "202")):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                compare((self.inputs, consumed), (self.inputs, consumed.replace(ACCEPTED, replacement)))

    def test_refuse_budget_change_in_either_place(self):
        for new in (self.inputs.replace("one round", "two rounds"),
                    self.inputs.replace("**Review rounds:**", ""),
                    self.inputs + "\n**Review rounds:** unlimited",
                    self.inputs + "\nR is consumed 1 of 1."):
            with self.assertRaises(ValueError):
                compare(self.before, (new, self.tasks))
        for change in ("[ ] rounds used: 0 of 2", "[x] rounds used: 2 of 1",
                       "[x] rounds used: 0 of 1", "[ ]", "[x] ACCEPT rounds used: 1 of 1"):
            with self.assertRaises(ValueError):
                parse(self.inputs, self.tasks.replace(PENDING, change))

    def test_refuse_undeclared_approval_and_relabelled_review(self):
        for phrase in ("Fresh independent review", "REVIEW APPROVE", "verdict: ACCEPT",
                       "another review", "per-card sign-off", "independent reviewer"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                compare(self.before, (self.inputs, self.tasks +
                        f"\n| HB-8a Additional proof | X | HB-8 | tests | {phrase} | [ ] |"))
