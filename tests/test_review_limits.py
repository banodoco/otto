"""Regression cases for the declared review stops of every project pack."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("check_review_limits", ROOT / "scripts/check_review_limits.py")
limits = module_from_spec(SPEC)
SPEC.loader.exec_module(limits)
load_manifest, compare, parse, spec_for = (
    limits.load_manifest, limits.compare, limits.parse, limits.spec_for)
MANIFEST = load_manifest((ROOT / "scripts/review-stops.toml").read_text(encoding="utf-8"))
LEGACY = {"stops": ("RS1", "R"), "routes": ("S", "S"), "counters": True}
FINAL = {"stops": ("R",), "routes": ("N",), "counters": False}
FOUR = {"stops": ("RS1", "R1", "RS2", "R2"), "routes": ("S", "S", "S", "S"), "counters": False}
PENDING = "[ ] rounds used: 0 of 1"
ACCEPTED = "[x] [ACCEPT](https://github.com/banodoco/otto/issues/132#issuecomment-201) rounds used: 1 of 1"
ENTRY = "[x] [HOLD](https://github.com/banodoco/otto/issues/91#issuecomment-777)"
GIT_ID = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]


def pack(project):
    root = ROOT / "dev/projects" / project
    return tuple((root / name).read_text(encoding="utf-8") for name in ("inputs.md", "tasks.md"))


def _exempt_slugs():
    """The manifest's explicit exemptions: ``stops = []`` means "not governed"."""
    return {slug for slug, spec in MANIFEST.items() if not spec["stops"]}


def _records_present(slug):
    """A pack's records may land in the companion records PR, not the amendment."""
    root = ROOT / "dev/projects" / slug
    return all((root / name).is_file() for name in ("inputs.md", "tasks.md"))


def final_pack(progress, dependencies="GH-2, GH-3"):
    inputs = "**Review rounds:** One independent final R round focused on scope isolation."
    tasks = ("| GH-2 Share reads | X | GH-1 | code | proof | [x] MERGED |\n"
             f"| R Check the joined read path | N | {dependencies} | read only | verdict | {progress} |")
    return inputs, tasks


class ReviewLimits(unittest.TestCase):
    def setUp(self):
        self.inputs = "**Review rounds:** RS1 and R, one round each (owner, recorded)."
        self.tasks = (
            f"| RS1 Review contract, one round | S | HB-1 | read only | verdict | {ACCEPTED.replace('201', '200')} |\n"
            "| HB-8 **Fixture** | X | RS1 | test | test | [x] MERGED |\n"
            f"| R Final review, one round | S | HB-8 | read only | verdict | {PENDING} |"
        )
        self.before = self.inputs, self.tasks

    def test_every_project_pack_is_declared_in_the_manifest(self):
        discovered = limits.discovered(None)
        self.assertTrue(discovered)
        self.assertEqual(discovered - set(MANIFEST), set())
        for slug in discovered:
            with self.subTest(slug=slug):
                self.assertIn(slug, MANIFEST)

    def test_declared_packs_pass_without_changes(self):
        # The manifest is the trusted single home: it declares every pack,
        # either with its stops or as an explicit exemption, and may also
        # pre-declare a pack whose records land in a later PR. The count is
        # therefore not frozen; what is asserted is the guarding property --
        # each declared pack's own records pass against its declaration, and
        # every discovered pack is covered (checked by
        # ``test_every_project_pack_is_declared_in_the_manifest``).
        declared = {slug: spec for slug, spec in MANIFEST.items() if spec["stops"]}
        self.assertTrue(declared)
        covered = set(declared) | _exempt_slugs()
        self.assertEqual(covered, set(MANIFEST))
        self.assertEqual(limits.discovered(None) - covered, set())
        for slug, spec in sorted(declared.items()):
            if not _records_present(slug):
                continue
            with self.subTest(project=slug):
                result = compare(pack(slug), pack(slug), spec)
                self.assertEqual(set(result), set(spec["stops"]))

    def test_a_pack_outside_the_old_six_is_now_checked(self):
        self.assertEqual(MANIFEST["shared-github-reads"]["stops"], ("R",))
        self.assertNotIn("shared-github-reads", limits.DECLARATIONS)
        self.assertEqual(compare(pack("shared-github-reads"), pack("shared-github-reads"), FINAL),
                         {"R": (1, 1)})

    def test_main_fails_on_a_tampered_existing_pack_and_passes_a_first_install(self):
        # ``main`` must compare the candidate against the trusted base. The bug
        # this guards against called the same ``record_at`` for ``before`` and
        # ``after``, so the candidate's own copy fed both sides and every
        # tamper of an already-installed pack compared equal to itself. The
        # repositories live in a scratch directory, so the checkout under test
        # is never touched.
        with tempfile.TemporaryDirectory() as scratch:
            repo = Path(scratch)
            self._init_repo(repo)
            base = self._commit(repo, "base")
            self.assertEqual(self._guard(repo, base, base), 0)
            # Tamper: widen an existing pack's review limits in the candidate.
            self._write_record(repo, "shared-github-reads", "inputs.md",
                               "**Review rounds:** Two independent final R rounds, one round each")
            tampered = self._commit(repo, "tamper: widen review limits")
            self.assertNotEqual(self._guard(repo, base, tampered), 0)
            # First installation: the pack is declared in review-stops.toml at
            # the base (the trusted policy amendment lands first) but its
            # records arrive only in the candidate, so ``before`` must fall back
            # to the candidate for the missing records instead of refusing.
            slug = "first-install-fixture"
            manifest = repo / "scripts/review-stops.toml"
            manifest.write_text(
                manifest.read_text(encoding="utf-8")
                + f'"{slug}" = {{ stops = ["R"], routes = ["N"], counters = false }}\n',
                encoding="utf-8")
            declared = self._commit(repo, "policy: declare the first-install fixture")
            self.assertNotEqual(subprocess.run(
                ["git", "cat-file", "-e", f"{declared}:dev/projects/{slug}/tasks.md"],
                capture_output=True, cwd=repo).returncode, 0)
            self._write_record(repo, slug, "plan.md", "# Plan")
            self._write_record(repo, slug, "inputs.md",
                               "**Review rounds:** One independent final R round.")
            self._write_record(repo, slug, "tasks.md",
                               "| R Check the joined read path | N | GH-1 | read only | verdict | [ ] |")
            installed = self._commit(repo, "records: install the first-install fixture")
            self.assertEqual(self._guard(repo, declared, installed), 0)

    def _init_repo(self, repo):
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", *GIT_ID, "commit", "-q", "--allow-empty", "-m", "init"],
                       cwd=repo, check=True)
        (repo / "scripts").mkdir()
        # The guard under test is the checkout's own copy; only the manifest and
        # the records it reads need to exist here.
        (repo / "scripts/check_review_limits.py").write_bytes(
            (ROOT / "scripts/check_review_limits.py").read_bytes())
        (repo / "scripts/review-stops.toml").write_text(
            '[projects]\n'
            '"shared-github-reads" = { stops = ["R"], routes = ["N"], counters = false }\n',
            encoding="utf-8")
        # A pre-existing pack keeps ``dev/projects`` present at every ref, so
        # the guard's discovery walk finds a tree to list at the base.
        self._write_record(repo, "shared-github-reads", "plan.md", "# Plan")
        self._write_record(repo, "shared-github-reads", "inputs.md",
                           "**Review rounds:** One independent final R round.")
        self._write_record(repo, "shared-github-reads", "tasks.md",
                           "| R Check the joined read path | N | GH-1 | read only | verdict | [ ] |")

    def _write_record(self, repo, slug, name, text):
        path = repo / "dev/projects" / slug / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _commit(self, repo, message):
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", message], cwd=repo, check=True)
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              cwd=repo, check=True).stdout.strip()

    def _guard(self, repo, base, candidate):
        return subprocess.run([sys.executable, "scripts/check_review_limits.py",
                               "--base", base, "--candidate", candidate],
                              capture_output=True, text=True, cwd=repo).returncode

    def test_undeclared_pack_is_refused_rather_than_skipped(self):
        with self.assertRaises(ValueError):
            spec_for(MANIFEST, "no-such-pack")

    def test_single_stop_pack_validates_without_rs1(self):
        self.assertEqual(parse(*final_pack("[ ]"), FINAL), {"R": (0, 1)})
        self.assertEqual(parse(*final_pack(ENTRY), FINAL), {"R": (1, 1)})

    def test_consumed_stop_without_a_canonical_entry_is_refused(self):
        for progress in ("[x]", "[x] MERGED", "[x] [ACCEPT] rounds used: 1 of 1",
                         "[x] [HOLD](https://example.com/report)"):
            with self.subTest(progress=progress), self.assertRaises(ValueError):
                parse(*final_pack(progress), FINAL)

    def test_single_stop_form_refuses_a_counter_and_reverse_order(self):
        with self.assertRaises(ValueError):
            parse(*final_pack(PENDING), FINAL)
        with self.assertRaises(ValueError):
            compare(final_pack(ENTRY), final_pack("[ ]"), FINAL)

    def test_variable_stop_list_is_ordered_and_length_matched(self):
        inputs = "**Review rounds:** RS1, R1, RS2 and R2, one round each."
        rows = "\n".join(
            f"| {stop} Review stop {index} | S | CA-1 | read only | verdict | "
            f"{ENTRY.replace('777', str(770 + index))} |"
            for index, stop in enumerate(FOUR["stops"]))
        self.assertEqual(parse(inputs, rows, FOUR), {stop: (1, 1) for stop in FOUR["stops"]})
        with self.assertRaises(ValueError):
            parse(inputs, "\n".join(rows.splitlines()[1:]), FOUR)
        with self.assertRaises(ValueError):
            parse(inputs, rows + "\n| QA Review CA-1 | S | CA-1 | code | read only | [ ] |", FOUR)

    def test_manifest_shape_is_validated(self):
        for text in ('[projects]\n"x" = { stops = ["RS1"], routes = [] }',
                     '[projects]\n"x" = { stops = ["RS1", "RS1"], routes = ["S", "S"] }',
                     '[projects]\n"x" = { stops = [], counters = true }',
                     '[projects]\n"x" = { stops = ["RS1"], routes = [""] }'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                load_manifest(text)

    def test_final_progress_accept_or_hold_preserves_prior_review(self):
        for verdict in ("ACCEPT", "HOLD"):
            progress = ACCEPTED.replace("ACCEPT", verdict)
            new = self.tasks.replace(PENDING, progress)
            new += "\n| R1.1 Repair finding | N | R | code | focused proof | [ ] |"
            result = compare(self.before, (self.inputs, new), LEGACY)
            self.assertEqual(result["R"], (1, 1))

    def test_normal_task_and_inputs_edits(self):
        new = self.tasks.replace("HB-8 **", "HB-8 **Updated ")
        new += "\n| HB-8a Controller probe | X | HB-8 | code | focused tests | [x] MERGED |"
        compare(self.before, (self.inputs + "\nUser approval of a trial send remains pending.", new),
                LEGACY)

    def test_refuse_reusing_the_contract_report_or_a_different_board(self):
        for invalid in (ACCEPTED.replace("201", "200"), ACCEPTED.replace("132", "175")):
            with self.assertRaises(ValueError):
                compare(self.before, (self.inputs, self.tasks.replace(PENDING, invalid)), LEGACY)

    def test_stop_reset_fails_even_when_both_records_change(self):
        old = self.inputs + " RS1 is consumed 1 of 1."
        new = self.tasks.replace(ACCEPTED.replace("201", "200"), PENDING)
        with self.assertRaises(ValueError):
            compare((old, self.tasks), (self.inputs, new), LEGACY)

    def test_refuse_new_or_renamed_stops_and_duplicate_counters(self):
        row = next(line for line in self.tasks.splitlines() if line.startswith("| R "))
        for new in (self.tasks.replace(row, ""), self.tasks.replace(row, row.replace("| R ", "| R2 ")),
                    self.tasks + "\n" + row, self.tasks + "\n" + row.replace("| R ", "| QA "),
                    self.tasks + "\n| RS2 Second pass | S | HB-3 | code | read only | [ ] |",
                    self.tasks + "\n| QA Review HB-3 | S | HB-3 | code | read only | [ ] |"):
            with self.subTest(new=new[-50:]), self.assertRaises(ValueError):
                compare(self.before, (self.inputs, new), LEGACY)

    def test_refuse_reset_and_rewritten_verdict(self):
        consumed = self.tasks.replace(PENDING, ACCEPTED)
        for replacement in (PENDING, ACCEPTED.replace("ACCEPT", "HOLD"),
                            ACCEPTED.replace("201", "202")):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                compare((self.inputs, consumed), (self.inputs, consumed.replace(ACCEPTED, replacement)),
                        LEGACY)

    def test_refuse_budget_change_in_either_place(self):
        for new in (self.inputs.replace("one round", "two rounds"),
                    self.inputs.replace("**Review rounds:**", ""),
                    self.inputs + "\n**Review rounds:** unlimited",
                    self.inputs + "\nR is consumed 1 of 1."):
            with self.assertRaises(ValueError):
                compare(self.before, (new, self.tasks), LEGACY)
        for change in ("[ ] rounds used: 0 of 2", "[x] rounds used: 2 of 1",
                       "[x] rounds used: 0 of 1", "[ ]", "[x] ACCEPT rounds used: 1 of 1"):
            with self.assertRaises(ValueError):
                parse(self.inputs, self.tasks.replace(PENDING, change), LEGACY)

    def test_refuse_undeclared_approval_and_relabelled_review(self):
        for phrase in ("Fresh independent review", "REVIEW APPROVE", "verdict: ACCEPT",
                       "another review", "per-card sign-off", "independent reviewer"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                compare(self.before, (self.inputs, self.tasks +
                        f"\n| HB-8a Additional proof | X | HB-8 | tests | {phrase} | [ ] |"), LEGACY)
