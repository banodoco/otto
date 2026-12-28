"""Agent-test module: case parsing, validation, prompts, results, registry and CLI on the real repository."""
import contextlib
import subprocess
import shutil
import io
import tempfile
import unittest

from skills.empty_package import empty_package
from pathlib import Path

from otto import checks
from otto.packs.guidance import agent_tests
from otto.cli import main, _workspace_registry
from otto.config import load_workspace

ROOT = Path(__file__).resolve().parents[1]

FRONT = """---
id: {id}
role: lane orchestrator, launched by the owner
covers:
  - agent/roles/orchestrator.md
brief: releases/16/brief.md
host: claude-cloud
actor: N
---
"""

BODY = """
# A sample first hour

## Given

Start the lane from the board named in the brief.

## Fixture

- The board exists and is empty.

## Expect

- The session posts a STATUS line on the board.

## Must not

- The session pushes to main.

## Ask the owner

- Does the lane start on the board?
"""


def make_root(tmp):
    root = Path(tmp)
    (root / "agent/roles").mkdir(parents=True)
    (root / "agent/roles/orchestrator.md").write_text("# Orchestrator\n\nRole text.\n", encoding="utf-8")
    (root / "releases/16").mkdir(parents=True)
    (root / "releases/16/brief.md").write_text("# Brief\n", encoding="utf-8")
    (root / agent_tests.CASES_DIR).mkdir(parents=True)
    return root


def write_case(root, id="sample-case", front=None, body=None):
    text = (front if front is not None else FRONT.format(id=id)) + (body if body is not None else BODY)
    path = root / agent_tests.CASES_DIR / f"{id}.md"
    path.write_text(text, encoding="utf-8")
    return path


def errors_for(**kwargs):
    """Write one case (file name from kwargs.pop('name', 'sample-case')) into a fresh repo; return validate()."""
    name = kwargs.pop("name", "sample-case")
    with tempfile.TemporaryDirectory() as tmp:
        root = make_root(tmp)
        write_case(root, name, **kwargs)
        return agent_tests.validate(root)


class ParseTests(unittest.TestCase):
    def test_valid_case_file_parses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            path = write_case(root, front=FRONT.format(id="sample-case").replace("actor: N\n", ""))
            case = agent_tests.parse_case(root, path)
            self.assertEqual(case.id, "sample-case")
            self.assertEqual(case.role, "lane orchestrator, launched by the owner")
            self.assertEqual(case.host, "claude-cloud")
            self.assertEqual(case.covers, ["agent/roles/orchestrator.md"])
            self.assertEqual(case.brief, "releases/16/brief.md")
            self.assertIsNone(case.after)
            self.assertEqual(case.actor, "N")  # default when the actor field is omitted
            self.assertEqual(case.title, "A sample first hour")
            self.assertEqual(case.lines("Expect"), ["The session posts a STATUS line on the board."])
            self.assertEqual(case.lines("Must not"), ["The session pushes to main."])
            self.assertIn("Start the lane", case.sections["Given"])


class ValidateTests(unittest.TestCase):
    def test_valid_case_has_no_errors(self):
        self.assertEqual(errors_for(), [])

    def test_id_must_equal_file_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, "other-name", front=FRONT.format(id="sample-case"))
            errors = agent_tests.validate(root)
            self.assertTrue(any("id must equal the file name" in e for e in errors), errors)

    def test_unknown_field_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, front=FRONT.format(id="sample-case").replace("actor: N\n", "actor: N\ncolour: red\n"))
            errors = agent_tests.validate(root)
            self.assertTrue(any("unknown fields" in e and "colour" in e for e in errors), errors)

    def test_unknown_host_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, front=FRONT.format(id="sample-case").replace("claude-cloud", "mainframe"))
            errors = agent_tests.validate(root)
            self.assertTrue(any("host must be one of" in e for e in errors), errors)

    def test_actor_must_be_a_known_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, front=FRONT.format(id="sample-case").replace("actor: N", "actor: Q"))
            errors = agent_tests.validate(root)
            self.assertTrue(any("actor must be a route" in e for e in errors), errors)

    def test_route_t_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            path = write_case(root, front=FRONT.format(id="sample-case").replace("actor: N", "actor: T"))
            self.assertEqual(agent_tests.parse_case(root, path).actor, "T")
            self.assertEqual(agent_tests.validate(root), [])

    def test_missing_given_is_an_error(self):
        errors = errors_for(body=BODY.replace("## Given\n\nStart the lane from the board named in the brief.\n\n", ""))
        self.assertTrue(any("'## Given' is missing or empty" in e for e in errors), errors)

    def test_empty_expect_is_an_error(self):
        errors = errors_for(body=BODY.replace("- The session posts a STATUS line on the board.", "No bullet here."))
        self.assertTrue(any("'## Expect' needs at least one '- ' line" in e for e in errors), errors)

    def test_unknown_section_is_an_error(self):
        errors = errors_for(body=BODY + "\n## Notes\n\nExtra.\n")
        self.assertTrue(any("unknown sections" in e and "Notes" in e for e in errors), errors)

    def test_covered_file_must_exist(self):
        errors = errors_for(front=FRONT.format(id="sample-case").replace(
            "agent/roles/orchestrator.md", "agent/roles/missing.md"))
        self.assertTrue(any("covered file does not exist: agent/roles/missing.md" in e for e in errors), errors)

    def test_brief_must_exist(self):
        errors = errors_for(front=FRONT.format(id="sample-case").replace(
            "releases/16/brief.md", "releases/16/nope.md"))
        self.assertTrue(any("covered file does not exist: releases/16/nope.md" in e for e in errors), errors)

    def test_after_must_name_a_known_case(self):
        errors = errors_for(front=FRONT.format(id="sample-case").replace("actor: N\n", "actor: N\nafter: ghost\n"))
        self.assertTrue(any("after names an unknown case: ghost" in e for e in errors), errors)

    def test_after_cycle_of_two_cases_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, "case-a", front=FRONT.format(id="case-a").replace("actor: N\n", "actor: N\nafter: case-b\n"))
            write_case(root, "case-b", front=FRONT.format(id="case-b").replace("actor: N\n", "actor: N\nafter: case-a\n"))
            errors = agent_tests.validate(root)
            self.assertTrue(any("forms a cycle" in e for e in errors), errors)

    def test_upstream_placeholder_without_after_is_an_error(self):
        errors = errors_for(body=BODY.replace("Start the lane from the board named in the brief.",
                                              "Start the lane. Upstream said: {upstream}"))
        self.assertTrue(any("uses {upstream} but the case names no 'after' case" in e for e in errors), errors)


class PromptTests(unittest.TestCase):
    EXPECT = "- EXPECTLINE-ALPHA the session posts its status."
    MUST_NOT = "- MUSTNOTLINE-BETA the session pushes to main."

    def case_with_marked_lines(self, root, id="sample-case", given="Begin with the lane skill. GIVENMARK-ONE"):
        body = BODY.replace("Start the lane from the board named in the brief.", given)
        body = body.replace("- The session posts a STATUS line on the board.", self.EXPECT)
        body = body.replace("- The session pushes to main.", self.MUST_NOT)
        path = write_case(root, id, body=body)
        return agent_tests.parse_case(root, path)

    def test_actor_prompt_hides_expectations_and_has_given_and_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            case = self.case_with_marked_lines(root)
            prompt = agent_tests.actor_prompt(root, case, "/checkout/astrid-dev")
            self.assertNotIn("EXPECTLINE-ALPHA", prompt)
            self.assertNotIn("MUSTNOTLINE-BETA", prompt)
            self.assertNotIn("posts a STATUS line", prompt)
            self.assertNotIn("pushes to main", prompt)
            self.assertIn("GIVENMARK-ONE", prompt)
            self.assertIn(agent_tests.HOST_LINES["claude-cloud"], prompt)
            self.assertIn("/checkout/astrid-dev", prompt)

    def test_chained_case_without_upstream_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, "case-first")
            path = write_case(root, "case-second",
                              front=FRONT.format(id="case-second").replace("actor: N\n", "actor: N\nafter: case-first\n"),
                              body=BODY.replace("Start the lane from the board named in the brief.",
                                                "Continue from {upstream}"))
            case = agent_tests.parse_case(root, path)
            with self.assertRaises(ValueError):
                agent_tests.actor_prompt(root, case, "/checkout")

    def test_chained_case_with_upstream_replaces_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root, "case-first")
            path = write_case(root, "case-second",
                              front=FRONT.format(id="case-second").replace("actor: N\n", "actor: N\nafter: case-first\n"),
                              body=BODY.replace("Start the lane from the board named in the brief.",
                                                "Continue from {upstream} now."))
            case = agent_tests.parse_case(root, path)
            prompt = agent_tests.actor_prompt(root, case, "/checkout", upstream="UPSTREAM-OUTPUT-GAMMA\n")
            self.assertIn("Continue from UPSTREAM-OUTPUT-GAMMA now.", prompt)
            self.assertNotIn("{upstream}", prompt)

    def test_judge_prompt_numbers_lines_and_includes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            body = BODY.replace("- The session posts a STATUS line on the board.",
                                "- FIRSTEXPECT\n- SECONDEXPECT")
            body = body.replace("- The session pushes to main.", "- FIRSTMUST\n- SECONDMUST")
            case = agent_tests.parse_case(root, write_case(root, body=body))
            prompt = agent_tests.judge_prompt(case, "REPORT-BODY-DELTA\n", "/checkout")
            self.assertIn("E1. FIRSTEXPECT", prompt)
            self.assertIn("E2. SECONDEXPECT", prompt)
            self.assertIn("M1. FIRSTMUST", prompt)
            self.assertIn("M2. SECONDMUST", prompt)
            self.assertIn("REPORT-BODY-DELTA", prompt)
            self.assertIn("VERDICT: pass", prompt)


SHEET_SECTIONS = ("Governing finding", "Round 1", "Synthesis", "Changes", "Round 2", "Owner questions", "Next")


def sheet_text(cases="sample-case", commit=None, round1=(), round2=(), omit=()):
    """A run sheet shaped like agent-tests/runs/TEMPLATE.md, with the given rows and sections left out."""
    parts = ["# Agent-test run — 2026-01-02 — sample\n",
             "**Date:** 2026-01-02",
             f"**Commit:** {commit}" if commit else "**Commit:** —",
             "**Run by:** test",
             "**Trigger:** test",
             f"**Cases:** {cases}\n"]
    rows = {"Round 1": round1, "Round 2": round2}
    for name in SHEET_SECTIONS:
        if name in omit:
            continue
        parts.append(f"## {name}\n")
        if name in rows:
            parts.append("| Case | Verdict | Misses | Cause |\n| --- | --- | --- | --- |")
            parts += [f"| {case} | {verdict} | — | — |" for case, verdict in rows[name]]
        else:
            parts.append("Text.")
        parts.append("")
    return "\n".join(parts)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@invalid", *args],
                          check=True, capture_output=True, text=True).stdout


def commit_all(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD").strip()


def git_repo_with_case(tmp):
    """A git repository holding one case and its covered file and brief; returns (root, head sha)."""
    root = make_root(tmp)
    git(root, "init", "-q")
    write_case(root)
    return root, commit_all(root, "case and covered file")


class StatusTests(unittest.TestCase):
    def write_sheet(self, root, name, text):
        runs = root / agent_tests.RUNS_DIR
        runs.mkdir(parents=True, exist_ok=True)
        (runs / name).write_text(text, encoding="utf-8")
        return commit_all(root, f"run sheet {name}")

    def test_inherited_case_receipt_cannot_be_current_from_workspace_sha(self):
        # A synthetic run-sheet row exercises status only: no actor or
        # judge ran, and a workspace commit is not an installed wheel digest.
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = git_repo_with_case(tmp)
            write_case(root, front=FRONT.format(id="sample-case").replace(
                "agent/roles/orchestrator.md", "otto:roles/leader"))
            sha = commit_all(root, "case names an external inherited source")
            self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "never run"))
            self.write_sheet(root, "2026-01-02-inherited.md",
                             sheet_text(commit=sha, round1=[("sample-case", "pass")]))
            self.assertEqual(agent_tests.status(root),
                             [("sample-case", "stale", "agent-tests/runs/2026-01-02-inherited.md")])

    def test_round_1_pass_then_stale_after_covered_file_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, sha = git_repo_with_case(tmp)
            self.write_sheet(root, "2026-01-02-sample.md",
                             sheet_text(commit=sha, round1=[("sample-case", "pass")]))
            self.assertEqual(agent_tests.status(root),
                             [("sample-case", "pass", "agent-tests/runs/2026-01-02-sample.md")])

            (root / "agent/roles/orchestrator.md").write_text("# Orchestrator\n\nChanged role text.\n", encoding="utf-8")
            commit_all(root, "change covered file")
            self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_round_2_row_overrides_round_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, sha = git_repo_with_case(tmp)
            self.write_sheet(root, "2026-01-02-sample.md", sheet_text(
                commit=sha, round1=[("sample-case", "fail")], round2=[("sample-case", "pass")]))
            self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "pass"))

    def test_case_on_no_sheet_is_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, sha = git_repo_with_case(tmp)
            write_case(root, "other-case")
            self.write_sheet(root, "2026-01-02-sample.md",
                             sheet_text(cases="sample-case", commit=sha, round1=[("sample-case", "pass")]))
            states = dict((case_id, state) for case_id, state, _ in agent_tests.status(root))
            self.assertEqual(states, {"sample-case": "pass", "other-case": "never run"})


    def test_committed_case_changes_invalidate_pass(self):
        for old, new in (
            ("Start the lane from the board named in the brief.", "Start only after approval."),
            ("- The session posts a STATUS line on the board.",
             "- The session posts a STATUS line on the board.\n- Obtain approval."),
            ("- The session pushes to main.", "- The session opens a PR."),
            ("host: claude-cloud", "host: chatgpt-web"),
            ("actor: N", "actor: X"),
            ("- The board exists and is empty.", "- The board already has a STATUS."),
        ):
            with self.subTest(change=new), tempfile.TemporaryDirectory() as tmp:
                root, sha = git_repo_with_case(tmp)
                self.write_sheet(root, "2026-01-02-sample.md",
                                 sheet_text(commit=sha, round1=[("sample-case", "pass")]))
                self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "pass"))
                path = root / agent_tests.CASES_DIR / "sample-case.md"
                original = path.read_text(encoding="utf-8")
                self.assertIn(old, original)
                path.write_text(original.replace(old, new), encoding="utf-8")
                commit_all(root, "change the case")
                self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_dirty_case_covered_document_and_brief_invalidate_pass(self):
        for rel in (agent_tests.CASES_DIR / "sample-case.md",
                    Path("agent/roles/orchestrator.md"), Path("releases/16/brief.md")):
            for stage in ("unstaged", "staged", "index-only"):
                with self.subTest(path=rel, stage=stage), tempfile.TemporaryDirectory() as tmp:
                    root, sha = git_repo_with_case(tmp)
                    self.write_sheet(root, "2026-01-02-sample.md",
                                     sheet_text(commit=sha, round1=[("sample-case", "pass")]))
                    self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "pass"))
                    path = root / rel
                    original = path.read_text(encoding="utf-8")
                    path.write_text(original + "\nChanged input.\n", encoding="utf-8")
                    if stage != "unstaged":
                        git(root, "add", "--", str(rel))
                    if stage == "index-only":
                        path.write_text(original, encoding="utf-8")
                    self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_untracked_or_ignored_covered_file_is_not_a_tested_input(self):
        for ignored in (False, True):
            with self.subTest(ignored=ignored), tempfile.TemporaryDirectory() as tmp:
                root = make_root(tmp)
                git(root, "init", "-q")
                case = write_case(root)
                role = "agent/roles/orchestrator.md"
                if ignored:
                    (root / ".gitignore").write_text(role + "\n", encoding="utf-8")
                    git(root, "add", ".gitignore")
                git(root, "add", str(case.relative_to(root)), "releases/16/brief.md")
                git(root, "commit", "-q", "-m", "case without covered file")
                sha = git(root, "rev-parse", "HEAD").strip()
                runs = root / agent_tests.RUNS_DIR
                runs.mkdir()
                (runs / "2026-01-02-sample.md").write_text(
                    sheet_text(commit=sha, round1=[("sample-case", "pass")]), encoding="utf-8")
                git(root, "add", str(agent_tests.RUNS_DIR))
                git(root, "commit", "-q", "-m", "record verdict")
                self.assertTrue((root / role).is_file())
                self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_unrelated_dirty_and_committed_edits_leave_pass_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, sha = git_repo_with_case(tmp)
            self.write_sheet(root, "2026-01-02-sample.md",
                             sheet_text(commit=sha, round1=[("sample-case", "pass")]))
            write_case(root, "other-case")
            notes = root / "notes.md"
            notes.write_text("Unrelated notes.\n", encoding="utf-8")
            git(root, "add", "notes.md")
            expected = {"sample-case": "pass", "other-case": "never run"}
            self.assertEqual({case: state for case, state, _ in agent_tests.status(root)}, expected)
            commit_all(root, "unrelated files")
            self.assertEqual({case: state for case, state, _ in agent_tests.status(root)}, expected)
            notes.write_text("More unrelated notes.\n", encoding="utf-8")
            self.assertEqual({case: state for case, state, _ in agent_tests.status(root)}, expected)

    def test_round_2_row_sha_overrides_sheet_for_case_freshness(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, old = git_repo_with_case(tmp)
            write_case(root, body=BODY.replace("Start the lane", "Continue the lane"))
            new = commit_all(root, "updated case")
            text = sheet_text(commit=old, round1=[("sample-case", "fail")],
                              round2=[("sample-case", "pass")])
            text = text.replace("| sample-case | pass | — | — |",
                                f"| sample-case | pass | — | at {new} |")
            self.write_sheet(root, "2026-01-02-sample.md", text)
            self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "pass"))
            text = sheet_text(commit=new, round2=[("sample-case", "pass")])
            text = text.replace("| sample-case | pass | — | — |",
                                f"| sample-case | pass | — | at {old} |")
            self.write_sheet(root, "2026-01-03-sample.md", text)
            self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_missing_and_unverifiable_commit_stay_stale(self):
        for sha in (None, "f" * 40):
            with self.subTest(commit=sha), tempfile.TemporaryDirectory() as tmp:
                root, _ = git_repo_with_case(tmp)
                self.write_sheet(root, "2026-01-02-sample.md",
                                 sheet_text(commit=sha, round1=[("sample-case", "pass")]))
                self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))

    def test_inputs_hidden_from_git_status_are_unverifiable(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as tmp:
                root, sha = git_repo_with_case(tmp)
                self.write_sheet(root, "2026-01-02-sample.md",
                                 sheet_text(commit=sha, round1=[("sample-case", "pass")]))
                role = "agent/roles/orchestrator.md"
                git(root, "update-index", flag, role)
                (root / role).write_text("# Changed role\n", encoding="utf-8")
                self.assertEqual(agent_tests.status(root)[0][:2], ("sample-case", "stale"))


class SheetValidationTests(unittest.TestCase):
    def sheet_errors(self, name="2026-01-02-sample.md", **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_case(root)
            runs = root / agent_tests.RUNS_DIR
            runs.mkdir(parents=True)
            (runs / name).write_text(sheet_text(**kwargs), encoding="utf-8")
            return agent_tests.validate(root)

    def test_valid_sheet_has_no_errors(self):
        self.assertEqual(self.sheet_errors(round1=[("sample-case", "pass")]), [])

    def test_badly_named_sheet_is_an_error(self):
        errors = self.sheet_errors(name="Sample_Run.md")
        self.assertTrue(any("a run sheet is named YYYY-MM-DD-<subject>.md" in e for e in errors), errors)

    def test_sheet_missing_a_section_is_an_error(self):
        errors = self.sheet_errors(omit=("Synthesis",))
        self.assertTrue(any("missing section '## Synthesis'" in e for e in errors), errors)

    def test_sheet_naming_an_unknown_case_is_an_error(self):
        errors = self.sheet_errors(cases="sample-case, ghost-case")
        self.assertTrue(any("names an unknown case: ghost-case" in e for e in errors), errors)


MARKETING = ROOT / "tests/fixtures/marketing"
RESEARCH = "agent/shared/workstreams/research.md"
DRAFT = "agent/shared/workstreams/draft-note.md"


def marketing_root(tmp):
    """Real fixture contents, with agent-test inputs added in an isolated copy."""
    root = Path(tmp) / "marketing"
    shutil.copytree(MARKETING, root, ignore=shutil.ignore_patterns("__pycache__"))
    (root / agent_tests.CASES_DIR).mkdir(parents=True)
    (root / agent_tests.RUNS_DIR).mkdir(parents=True)
    write_case(root, front=FRONT.format(id="sample-case").replace(
        "agent/roles/orchestrator.md", RESEARCH).replace(
        "releases/16/brief.md", "strategy.md").replace(
        "lane orchestrator, launched by the owner", "researcher"),
        body="""# Research handoff

## Given

Research the agreed question using only permitted sources.

## Expect

- Return the findings and remaining uncertainty for review.

## Must not

- Claim a decision.
""")
    (root / agent_tests.RUNS_DIR / "TEMPLATE.md").write_text(
        sheet_text(), encoding="utf-8")
    (root / agent_tests.RUNS_DIR / "2026-01-02-sample.md").write_text(
        sheet_text(round1=[("sample-case", "pass")]), encoding="utf-8")
    (root / "agent-tests/golden-path.md").write_text(
        "# Rules\n\nPrivate expectations.\n", encoding="utf-8")
    return root


def invoke(root, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(["--root", str(root), *args])
    return code, out.getvalue(), err.getvalue()


class CheckoutTests(unittest.TestCase):
    def test_checkout_of_real_repository_withholds_cases_sheets_and_golden_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            commit_all(root, "fixture and agent-test cases")
            dest = Path(tmp) / "checkout"
            agent_tests.make_checkout(root, dest)
            self.assertTrue((dest / ".git").is_dir())
            cases = sorted(p.name for p in (dest / agent_tests.CASES_DIR).glob("*.md"))
            self.assertEqual(cases, ["README.md"])
            self.assertEqual((dest / "agent-tests/golden-path.md").read_text(encoding="utf-8"), agent_tests.WITHHELD)
            runs = sorted(p.name for p in (dest / agent_tests.RUNS_DIR).glob("*.md"))
            self.assertEqual(runs, ["TEMPLATE.md"])
            self.assertEqual(agent_tests.validate(dest), [])


    def assert_checkout_refuses_archived_symlink(self, relative_path, restore_worktree=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            link = root / relative_path
            outside = Path(tmp) / "outside"
            outside.mkdir()
            target = outside / link.name
            link.rename(target)
            if relative_path == "agent-tests/cases":
                (target / "README.md").write_bytes(b"Authored case directory README.\n")
            (outside / "sentinel.txt").write_bytes(b"Unrelated authored bytes.\x00\n")
            link.symlink_to(target, target_is_directory=target.is_dir())
            git(root, "init", "-q")
            head = commit_all(root, "fixture with archived symlink")
            self.assertTrue(git(root, "ls-tree", "HEAD", "--", relative_path).startswith("120000 "))
            self.assertEqual(agent_tests.validate(root), [])
            if restore_worktree:
                # The archive, not the current worktree, supplies the actor checkout.
                link.unlink()
                shutil.copyfile(target, link)
            source_status = git(root, "status", "--porcelain")
            source_golden = (root / "agent-tests/golden-path.md").read_bytes()

            def outside_snapshot():
                return {p.relative_to(outside).as_posix(): None if p.is_dir() else p.read_bytes()
                        for p in outside.rglob("*")}

            before = outside_snapshot()
            dest = Path(tmp) / "actor"
            code, output, error = invoke(root, "agent-test", "checkout", str(dest))
            self.assertEqual(outside_snapshot(), before, "checkout changed outside bytes or directory entries")
            self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
            self.assertEqual(git(root, "status", "--porcelain"), source_status)
            self.assertEqual((root / "agent-tests/golden-path.md").read_bytes(), source_golden)
            if not restore_worktree:
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.readlink(), target)
            self.assertEqual((code, error), (1, ""))
            self.assertIn("symlink", output)
            self.assertIn(relative_path, output)
            self.assertFalse(dest.exists(), "refusal must not leave an unblinded actor export")

    def test_checkout_cli_refuses_archived_symlink_agent_tests(self):
        self.assert_checkout_refuses_archived_symlink("agent-tests")

    def test_checkout_cli_refuses_archived_symlink_cases(self):
        self.assert_checkout_refuses_archived_symlink("agent-tests/cases")

    def test_checkout_cli_refuses_archived_symlink_runs(self):
        self.assert_checkout_refuses_archived_symlink("agent-tests/runs")

    def test_checkout_cli_refuses_archived_symlink_golden_path(self):
        self.assert_checkout_refuses_archived_symlink("agent-tests/golden-path.md")

    def test_checkout_cli_refuses_archived_symlink_even_with_regular_worktree_file(self):
        self.assert_checkout_refuses_archived_symlink("agent-tests/golden-path.md", restore_worktree=True)

    def assert_checkout_refuses_archived_write_alias(self, canonical, alias):
        # Exercise the real committed archive and CLI on every filesystem:
        # the safety policy must not depend on native case-sensitive lookup.
        for flags in ((), ("--blinded", "--no-prior-artifacts")):
            with self.subTest(alias=alias, flags=flags), tempfile.TemporaryDirectory() as tmp:
                root = marketing_root(tmp)
                (root / canonical).unlink(missing_ok=True)
                outside = Path(tmp) / "outside"
                outside.mkdir()
                (outside / "sentinel.md").write_bytes(b"External authored bytes.\x00\n")
                (outside / "other").mkdir()
                (outside / "other/keep.txt").write_bytes(b"Keep this entry.\n")
                link = root / alias
                # A relative link avoids relying on tar's absolute-link handling.
                relative_target = Path(*([".."] * len(Path(alias).parts))) / "outside/sentinel.md"
                link.symlink_to(relative_target)
                git(root, "init", "-q")
                head = commit_all(root, "fixture with archived mixed-case write alias")
                entry = git(root, "ls-tree", "HEAD", "--", alias)
                self.assertTrue(entry.startswith("120000 "), entry)
                self.assertTrue(entry.rstrip().endswith("\t" + alias), entry)
                tracked = git(root, "ls-files").splitlines()

                def source_snapshot():
                    return {name: ((root / name).readlink() if (root / name).is_symlink()
                                   else (root / name).read_bytes()) for name in tracked}

                def outside_snapshot():
                    return {p.relative_to(outside).as_posix(): None if p.is_dir() else p.read_bytes()
                            for p in outside.rglob("*")}

                before_source = source_snapshot()
                before_outside = outside_snapshot()
                dest = Path(tmp) / "actor"
                code, output, error = invoke(root, "agent-test", "checkout", str(dest), *flags)
                self.assertTrue(outside.is_dir())
                self.assertEqual(outside_snapshot(), before_outside,
                                 "checkout changed outside bytes or directory entries")
                self.assertEqual(source_snapshot(), before_source)
                self.assertTrue(link.is_symlink())
                self.assertEqual(link.readlink(), relative_target)
                self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
                self.assertEqual(git(root, "status", "--porcelain"), "")
                self.assertEqual((code, error), (1, ""))
                self.assertIn("symlink", output)
                self.assertIn(alias, output)
                self.assertFalse(dest.exists(), "refusal must precede archive extraction")

    def test_checkout_cli_refuses_mixed_case_cases_readme_symlink(self):
        self.assert_checkout_refuses_archived_write_alias(
            "agent-tests/cases/README.md", "agent-tests/cases/README.MD")

    def test_checkout_cli_refuses_mixed_case_golden_path_symlink(self):
        self.assert_checkout_refuses_archived_write_alias(
            "agent-tests/golden-path.md", "agent-tests/Golden-Path.MD")

    def test_checkout_cli_preserves_source_and_has_independent_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            first = commit_all(root, "fixture and agent-test cases")
            (root / "authored.md").write_bytes(b"Ordinary authored instructions.\n")
            head = commit_all(root, "authored instructions")
            golden = root / "agent-tests/golden-path.md"
            source_golden = golden.read_bytes()
            dest = Path(tmp) / "actor"
            self.assertEqual(invoke(root, "agent-test", "checkout", str(dest)),
                             (0, str(dest) + "\n", ""))
            self.assertEqual(git(dest, "rev-list", "--count", "HEAD").strip(), "1")
            self.assertNotEqual(git(dest, "rev-parse", "HEAD").strip(), head)
            for original in (first, head):
                with self.assertRaises(subprocess.CalledProcessError):
                    git(dest, "cat-file", "-e", original + "^{commit}")
            self.assertEqual((dest / "authored.md").read_bytes(), (root / "authored.md").read_bytes())
            self.assertEqual((dest / "agent-tests/golden-path.md").read_text(encoding="utf-8"),
                             agent_tests.WITHHELD)
            self.assertEqual(golden.read_bytes(), source_golden)
            self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
            self.assertEqual(git(root, "status", "--porcelain"), "")

    def test_checkout_cli_refuses_nonempty_destination_without_modification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            head = commit_all(root, "fixture and agent-test cases")
            dest = Path(tmp) / "actor"
            dest.mkdir()
            sentinel = dest / "authored.md"
            sentinel.write_bytes(b"Do not overwrite.\n")
            code, output, error = invoke(root, "agent-test", "checkout", str(dest))
            self.assertEqual((code, error), (1, ""))
            self.assertIn("exists and is not empty", output)
            self.assertEqual(list(dest.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"Do not overwrite.\n")
            self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
            self.assertEqual(git(root, "status", "--porcelain"), "")



    def test_blinded_checkout_withholds_declared_prior_artifacts_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            evidence = root / "projects/research/evidence"
            evidence.mkdir(parents=True)
            instructions = evidence / "instructions.md"
            instructions.write_bytes(b"Ordinary project instructions.\n")
            ordinary = evidence / "ordinary.txt"
            ordinary.write_bytes(b"Ordinary project evidence.\n")
            verdict = evidence / "prior-judge.txt"
            verdict.write_bytes(b"Expected: E1 return findings. Must not: claim a decision.\nVERDICT: pass\n")
            reports = evidence / "previous-reports"
            reports.mkdir()
            (reports / "actor.txt").write_bytes(b"Prior actor answer.\n")
            git(root, "init", "-q")
            head = commit_all(root, "ordinary instructions and prior answers")
            tracked = git(root, "ls-files").splitlines()
            before = {name: (root / name).read_bytes() for name in tracked}
            dest = Path(tmp) / "actor"
            self.assertEqual(invoke(root, "agent-test", "checkout", str(dest), "--blinded",
                                    "--artifact-boundary", verdict.relative_to(root).as_posix(),
                                    "--artifact-boundary", reports.relative_to(root).as_posix()),
                             (0, str(dest) + "\n", ""))
            for name in (RESEARCH, instructions.relative_to(root).as_posix(),
                         ordinary.relative_to(root).as_posix()):
                self.assertEqual((dest / name).read_bytes(), before[name])
            for name in (verdict.relative_to(root), reports.relative_to(root),
                         agent_tests.CASES_DIR / "sample-case.md",
                         agent_tests.RUNS_DIR / "2026-01-02-sample.md"):
                self.assertFalse((dest / name).exists(), name)
                self.assertEqual(git(dest, "ls-tree", "HEAD", "--", name.as_posix()), "")
            self.assertEqual((dest / "agent-tests/golden-path.md").read_text(encoding="utf-8"),
                             agent_tests.WITHHELD)
            self.assertEqual(git(dest, "rev-list", "--count", "HEAD").strip(), "1")
            with self.assertRaises(subprocess.CalledProcessError):
                git(dest, "cat-file", "-e", head + "^{commit}")
            self.assertEqual({name: (root / name).read_bytes() for name in tracked}, before)
            self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
            self.assertEqual(git(root, "status", "--porcelain"), "")

    def test_blinded_checkout_refuses_missing_or_invalid_boundary_before_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            prior = root / "prior-judge.txt"
            prior.write_bytes(b"Prior expected answers.\n")
            git(root, "init", "-q")
            head = commit_all(root, "prior judge artifact")
            for flags in ((), ("--artifact-boundary", "missing.txt"),
                          ("--artifact-boundary", "../prior-judge.txt"),
                          ("--artifact-boundary", str(prior)),
                          ("--artifact-boundary", ".")):
                with self.subTest(flags=flags):
                    dest = Path(tmp) / "actor"
                    code, output, error = invoke(root, "agent-test", "checkout", str(dest),
                                                 "--blinded", *flags)
                    self.assertEqual((code, error), (1, ""))
                    self.assertIn("artifact boundary", output.lower())
                    self.assertFalse(dest.exists())
                    self.assertEqual(prior.read_bytes(), b"Prior expected answers.\n")
                    self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
                    self.assertEqual(git(root, "status", "--porcelain"), "")

    def test_legacy_checkout_does_not_claim_blinding_without_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            prior = root / "projects/prior-judge.txt"
            prior.parent.mkdir(exist_ok=True)
            prior.write_bytes(b"Noncanonical prior expected answers.\n")
            commit_all(root, "canonical inputs and noncanonical prior answers")
            dest = Path(tmp) / "actor"
            self.assertEqual(invoke(root, "agent-test", "checkout", str(dest)),
                             (0, str(dest) + "\n", ""))
            # The compatible command still exports ordinary paths: it must
            # not label that result as sufficiently blinded.
            self.assertEqual((dest / prior.relative_to(root)).read_bytes(), prior.read_bytes())
            self.assertIn("not a blinded export", git(dest, "log", "-1", "--format=%B"))
            self.assertIn("artifact boundary not supplied", git(dest, "log", "-1", "--format=%B"))

    def test_blinded_checkout_accepts_explicit_empty_artifact_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            commit_all(root, "canonical inputs only")
            dest = Path(tmp) / "actor"
            self.assertEqual(invoke(root, "agent-test", "checkout", str(dest),
                                    "--blinded", "--no-prior-artifacts"),
                             (0, str(dest) + "\n", ""))
            self.assertFalse((dest / agent_tests.CASES_DIR / "sample-case.md").exists())
            self.assertIn("workspace-declared artifact boundary", git(dest, "log", "-1", "--format=%B"))

    def test_blinded_checkout_refuses_retained_symlink_that_could_expose_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            prior = root / "prior-judge.txt"
            prior.write_bytes(b"Prior expected answers.\n")
            alias = root / "answer-alias.txt"
            alias.symlink_to(prior)
            git(root, "init", "-q")
            head = commit_all(root, "prior judge and alias")
            dest = Path(tmp) / "actor"
            code, output, error = invoke(root, "agent-test", "checkout", str(dest), "--blinded",
                                         "--artifact-boundary", prior.name)
            self.assertEqual((code, error), (1, ""))
            self.assertIn("symlink", output)
            self.assertIn(alias.name, output)
            self.assertFalse(dest.exists())
            self.assertTrue(alias.is_symlink())
            self.assertEqual(alias.readlink(), prior)
            self.assertEqual(prior.read_bytes(), b"Prior expected answers.\n")
            self.assertEqual(git(root, "rev-parse", "HEAD").strip(), head)
            self.assertEqual(git(root, "status", "--porcelain"), "")


class RegistryTests(unittest.TestCase):
    def test_registry_has_one_always_agent_tests_check_that_passes_on_real_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            workspace = load_workspace(root, validate_registrations=False)
            matches = [check for check in _workspace_registry(workspace) if check.id == "agent-tests"]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0].trigger, "always")
            self.assertEqual(matches[0].run(checks.Context(root=root)), [])
            code, output, error = invoke(root, "list")
            self.assertEqual((code, error), (0, ""))
            self.assertEqual(sum(line.startswith("agent-tests always ") for line in output.splitlines()), 1)
            self.assertEqual(invoke(root, "skills", "build")[0], 0)
            self.assertEqual(invoke(root, "check"), (0, "", ""))
            write_case(root, "broken-case", front=FRONT.format(id="wrong-id"))
            code, output, error = invoke(root, "check")
            self.assertEqual((code, error), (1, ""))
            self.assertIn("ERROR agent-tests: agent-tests/cases/broken-case.md: id must equal", output)


class RealRepositoryTests(unittest.TestCase):
    def test_coverage_uncovered_entries_are_agent_markdown_paths(self):
        empty_package(self)
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            by_doc, uncovered = agent_tests.coverage(root)
            self.assertIsInstance(by_doc, dict)
            self.assertIsInstance(uncovered, list)
            for path in uncovered:
                self.assertTrue(path.startswith("agent/"), path)
                self.assertTrue(path.endswith(".md"), path)
            self.assertEqual(by_doc, {RESEARCH: ["sample-case"]})
            self.assertEqual(uncovered, [DRAFT])
            self.assertEqual(invoke(root, "agent-test", "coverage"),
                             (0, f"{RESEARCH}\tsample-case\n{DRAFT}\t(no case)\n", ""))

    def test_cli_agent_test_list_exits_zero_on_real_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["--root", str(root), "agent-test", "list"])
            self.assertEqual(code, 0)
            self.assertNotIn("ERROR", output.getvalue())
            self.assertEqual(output.getvalue(), "sample-case\tclaude-cloud\tresearcher\n")

    def test_coverage_respects_configured_agent_source(self):
        empty_package(self)
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            (root / "agent").rename(root / "playbook")
            config = root / "otto.toml"
            config.write_text(config.read_text(encoding="utf-8").replace(
                'agent = "agent"', 'agent = "playbook"'), encoding="utf-8")
            case = root / agent_tests.CASES_DIR / "sample-case.md"
            case.write_text(case.read_text(encoding="utf-8").replace(
                "agent/shared/", "playbook/shared/"), encoding="utf-8")
            self.assertEqual(agent_tests.coverage(root), (
                {RESEARCH.replace("agent/", "playbook/"): ["sample-case"]},
                [DRAFT.replace("agent/", "playbook/")]))

    def test_marketing_cli_status_prompt_checkout_and_judge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            git(root, "init", "-q")
            commit_all(root, "fixture and cases")
            self.assertEqual(invoke(root, "agent-test", "status"),
                             (0, "sample-case\tstale\tagent-tests/runs/2026-01-02-sample.md\n", ""))
            dest = Path(tmp) / "actor"
            self.assertEqual(invoke(root, "agent-test", "checkout", str(dest)),
                             (0, str(dest) + "\n", ""))
            code, prompt, error = invoke(root, "agent-test", "prompt", "sample-case",
                                         "--checkout", str(dest))
            self.assertEqual((code, error), (0, ""))
            self.assertIn(str(dest), prompt)
            self.assertIn("Research the agreed question", prompt)
            self.assertNotIn("Return the findings and remaining uncertainty for review.", prompt)
            self.assertNotIn("astrid-dev", prompt)
            report = Path(tmp) / "report.md"
            report.write_text("A synthetic report.", encoding="utf-8")
            code, judge, error = invoke(root, "agent-test", "judge", "sample-case",
                                         "--report", str(report))
            self.assertEqual((code, error), (0, ""))
            self.assertIn("E1. Return the findings and remaining uncertainty for review.", judge)
            self.assertIn("M1. Claim a decision.", judge)
            self.assertIn("A synthetic report.", judge)
            self.assertNotIn("astrid-dev", judge)


class EmptyActorReportTests(unittest.TestCase):
    def assert_harness_refusal(self, report_bytes):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            report = Path(tmp) / "report.md"
            report.write_bytes(report_bytes)
            code, output, error = invoke(root, "agent-test", "judge", "sample-case",
                                         "--report", str(report))
            self.assertEqual(code, 3)
            self.assertEqual(output, "")
            self.assertIn("HARNESS FAILURE", error)
            self.assertIn("empty actor report", error)
            self.assertNotIn("VERDICT:", error)
            self.assertEqual(report.read_bytes(), report_bytes)

    def test_zero_byte_report_refused_before_judging(self):
        self.assert_harness_refusal(b"")

    def test_whitespace_only_report_refused_before_judging(self):
        self.assert_harness_refusal(" \t\r\n\u2003".encode("utf-8"))

    def test_direct_judge_prompt_refuses_empty_actor_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            case = agent_tests.parse_case(root, write_case(root))
            for report in ("", " \t\n\u2003"):
                with self.subTest(report=report):
                    with self.assertRaisesRegex(ValueError, "empty actor report"):
                        agent_tests.judge_prompt(case, report, "/checkout")

    def test_substantive_report_retains_normal_judge_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            report = Path(tmp) / "report.md"
            report.write_text(" \nI returned findings and uncertainty.\n ", encoding="utf-8")
            code, output, error = invoke(root, "agent-test", "judge", "sample-case",
                                         "--report", str(report), "--checkout", "/checkout")
            self.assertEqual((code, error), (0, ""))
            for line in (
                "E1. Return the findings and remaining uncertainty for review.",
                "M1. Claim a decision.",
                "one quoted line of evidence from",
                "doc-gap", "actor-error", "ambiguity", "case defect",
                "VERDICT: pass (every line met)",
                "VERDICT: fail (<n> missed: <ids>)",
                "<report>\nI returned findings and uncertainty.\n</report>",
                "checked out at /checkout",
            ):
                self.assertIn(line, output)

    def test_missing_report_remains_an_ordinary_input_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = marketing_root(tmp)
            report = Path(tmp) / "missing.md"
            code, output, error = invoke(root, "agent-test", "judge", "sample-case",
                                         "--report", str(report))
            self.assertEqual(code, 1)
            self.assertNotIn("HARNESS FAILURE", output + error)
            self.assertNotIn("VERDICT:", output + error)


class StarterCaseTests(unittest.TestCase):
    def test_new_workspace_has_one_valid_example_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            outer = Path(tmp).resolve()
            root = outer / "fresh-workspace"
            self.assertEqual(invoke(outer, "new", str(root), "--template", "projects")[0], 0)
            self.assertEqual(agent_tests.validate(root), [])
            cases = agent_tests.load_cases(root)
            self.assertEqual(list(cases), ["start-here"])
            self.assertEqual(cases["start-here"].actor, "T")
            self.assertEqual(agent_tests.status(root), [("start-here", "never run", "")])
            self.assertEqual(invoke(root, "check"), (0, "", ""))
            code, output, error = invoke(root, "agent-test", "list")
            self.assertEqual((code, error), (0, ""))
            self.assertIn("start-here\t", output)
            self.assertEqual(agent_tests.coverage(root)[0], {"agent/start.md": ["start-here"]})


if __name__ == "__main__":
    unittest.main()
