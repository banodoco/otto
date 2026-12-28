"""Tests for the Otto command-line contract."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from skills.empty_package import empty_package

from otto import __version__
from otto.packs.boards import boards
from otto.packs.boards.boards import BoardMessage
from otto.cli import main
from otto.packs.boards.comms_inbox import RESOLVED, UNREAD, read_row
from otto.hosts.base import BindingStore


class CliTests(unittest.TestCase):
    def setUp(self):
        empty_package(self)

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def workspace(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n',
            encoding="utf-8")
        return root

    def in_workspace(self, root, *args):
        return self.invoke("--root", str(root), *args)

    def test_check(self):
        self.assertEqual(self.in_workspace(self.workspace(), "check"), (0, "", ""))

    def test_views_generate(self):
        self.assertEqual(self.in_workspace(self.workspace(), "views", "generate"), (0, "", ""))

    def test_skills_build(self):
        root = self.workspace()
        self.assertEqual(self.in_workspace(root, "skills", "build"), (0, "", ""))
        self.assertTrue((root / ".generated/skills").is_dir())

    def test_skills_check(self):
        self.assertEqual(self.in_workspace(self.workspace(), "skills", "check"), (0, "", ""))

    def test_skills_install(self):
        root = self.workspace()
        destination = root / "destination"
        destination.mkdir()
        (root / ".generated/skills").mkdir(parents=True)
        self.assertEqual(self.in_workspace(root, "skills", "install", "--destination",
                                           str(destination)), (0, "", ""))
        self.assertEqual(list(destination.iterdir()), [])

    def test_pipeline_list(self):
        self.assertEqual(self.in_workspace(self.workspace(), "pipeline", "list"), (0, "", ""))

    def test_pipeline_show(self):
        root = self.workspace()
        self.assertEqual(self.in_workspace(root, "pipeline", "show", "missing", "record"),
                         (1, "", "unknown pipeline 'missing'\n"))
        status, stdout, stderr = self.in_workspace(root, "pipeline", "show", "missing")
        self.assertEqual((status, stdout), (2, ""))
        self.assertIn("record", stderr)

    def test_version(self):
        self.assertEqual(self.invoke("--version"), (0, f"otto {__version__}\n", ""))

    def test_list_without_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path.cwd()
            try:
                os.chdir(directory)
                self.assertEqual(self.invoke("list"), (0, "", "no otto.toml found\n"))
            finally:
                os.chdir(original)

    def test_list_with_workspace(self):
        root = self.workspace()
        self.assertEqual(self.in_workspace(root, "list"), (
            0,
            "markdown-links always Check relative Markdown links\n"
            "link-anchors always Check relative Markdown headings\n"
            "pack-shape always Check pack shape and templates\n"
            "relationship-validity always Check declared relationships\n"
            "pipeline-conformance always Check declared pipeline constraints\n"
            "skill-packages-current always Check generated skill packages\n"
            "generated-views always Check generated views\n"
            "shrinkage pr Check the diff deletes no test, adds no skip and weakens no criterion\n"
            "model-routing always Check the workspace routing table\n"
            "allocation-valid always Check the workspace allocation sidecar\n"
            "permissions-ledger always Check the workspace standing-permission ledger (SP-1)\n"
            "packs-current always Check every [[packs]] entry's bytes match what it records (PK-4a)\n"
            "packs-ratchet always Check selected packs' declared checks and the objective_score ratchet (PK-8)\n"
            "packs-isolation pr Check an adaptation PR edits only its declared targets and owned spans (PK-12)\n"
            "adapt-facts pr Check a Semantic PR's Facts block bytes match its recorded digest (PK-12)\n"
            "executable-prose always Check prose commands resolve against the live parser\n"
            "agent-test-coverage-floor always Check agent-test coverage has not regressed below its floor\n",
            ""))

    def test_malformed_toml_fails_closed(self):
        root = self.workspace()
        (root / "otto.toml").write_text("version = [\n", encoding="utf-8")
        status, stdout, stderr = self.in_workspace(root, "list")
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("otto.toml:", stderr)

    def test_link_anchor_target_scope_cli_and_list(self):
        root = self.workspace()
        config = root / "otto.toml"
        base = config.read_text(encoding="utf-8")
        files = {
            "README.md": "# Real\n[bad](./docs/../docs/guide.md#missing)\n"
                         "[good](docs/guide.md#real)\n[self](#missing)\n"
                         "[text](data.txt#missing)\n[upper](upper.MD#missing)\n"
                         "[external](https://example.invalid/doc.md#missing)\n"
                         "[absolute](/docs/guide.md#missing)\n",
            "docs/guide.md": "# Real\n[reverse](../README.md#missing)\n"
                             "[self](#missing)\n[nested](nested/deep.md#missing)\n"
                             "[prefix](../prefix/docs/guide.md#missing)\n"
                             "[suffix](guide.md.bak.md#missing)\n",
            "docs/nested/deep.md": "# Real\n",
            "prefix/docs/guide.md": "# Real\n",
            "docs/guide.md.bak.md": "# Real\n",
            "data.txt": "# Real\n",
            "upper.MD": "# Real\n",
        }
        for name, contents in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

        def finding(source, line, target):
            return (f"ERROR link-anchors: {source}:{line}: link to {target}#missing "
                    "matches no heading in that file; point the link at a heading that exists\n")

        strict = [
            finding("README.md", 2, "docs/guide.md"),
            finding("README.md", 4, "README.md"),
            finding("docs/guide.md", 2, "README.md"),
            finding("docs/guide.md", 3, "docs/guide.md"),
            finding("docs/guide.md", 4, "docs/nested/deep.md"),
            finding("docs/guide.md", 5, "prefix/docs/guide.md"),
            finding("docs/guide.md", 6, "docs/guide.md.bak.md"),
        ]
        expected_list = (
            0,
            "markdown-links always Check relative Markdown links\n"
            "link-anchors always Check relative Markdown headings\n"
            "pack-shape always Check pack shape and templates\n"
            "relationship-validity always Check declared relationships\n"
            "pipeline-conformance always Check declared pipeline constraints\n"
            "skill-packages-current always Check generated skill packages\n"
            "generated-views always Check generated views\n"
            "shrinkage pr Check the diff deletes no test, adds no skip and weakens no criterion\n"
            "model-routing always Check the workspace routing table\n"
            "allocation-valid always Check the workspace allocation sidecar\n"
            "permissions-ledger always Check the workspace standing-permission ledger (SP-1)\n"
            "packs-current always Check every [[packs]] entry's bytes match what it records (PK-4a)\n"
            "packs-ratchet always Check selected packs' declared checks and the objective_score ratchet (PK-8)\n"
            "packs-isolation pr Check an adaptation PR edits only its declared targets and owned spans (PK-12)\n"
            "adapt-facts pr Check a Semantic PR's Facts block bytes match its recorded digest (PK-12)\n"
            "executable-prose always Check prose commands resolve against the live parser\n"
            "agent-test-coverage-floor always Check agent-test coverage has not regressed below its floor\n",
            "",
        )
        cases = (
            ("", strict),
            ("\n[link_anchors]\n", strict),
            ("\n[link_anchors]\ntarget_pattern = '.*'\n", strict),
            ("\n[link_anchors]\ntarget_pattern = 'docs/guide\\.md'\n",
             [strict[0], strict[3]]),
            ("\n[link_anchors]\ntarget_pattern = 'nowhere\\.md'\n", []),
        )
        for declaration, expected in cases:
            with self.subTest(declaration=declaration):
                config.write_text(base + declaration, encoding="utf-8")
                self.assertEqual(self.in_workspace(root, "list"), expected_list)
                self.assertEqual(self.in_workspace(root, "check"),
                                 (int(bool(expected)), "".join(expected), ""))

    def test_link_anchor_invalid_config_cli(self):
        root = self.workspace()
        config = root / "otto.toml"
        base = config.read_text(encoding="utf-8")
        for value, reason in (("false", "must be a string"),
                              ("''", "must be a nonempty string"),
                              ("'['", "must be a valid regex:")):
            config.write_text(base + "\n[link_anchors]\ntarget_pattern = " + value + "\n",
                              encoding="utf-8")
            for command in ("list", "check"):
                with self.subTest(value=value, command=command):
                    status, stdout, stderr = self.in_workspace(root, command)
                    self.assertEqual((status, stdout), (1, ""))
                    self.assertTrue(stderr.startswith(
                        "otto.toml:7: link_anchors.target_pattern " + reason), stderr)

    def test_link_anchor_dev_pattern_synthetic_targets(self):
        from otto import checks
        from otto.config import load_workspace

        root = self.workspace().resolve()
        config = root / "otto.toml"
        base = config.read_text(encoding="utf-8")
        files = {
            "README.md": "# Real\n"
                         "[agent](agent/nested/one.md#missing)\n"
                         "[template](templates/nested/two.md#missing)\n"
                         "[doc](./docs/../docs/guide.md#missing)\n"
                         "[valid](docs/guide.md#real)\n"
                         "[nested](docs/nested/deep.md#missing)\n"
                         "[plan](plans/sample.md#missing)\n[self](#missing)\n",
            "agent/nested/one.md": "# Real\n[self](#missing)\n"
                                    "[reverse](../../README.md#missing)\n",
            "templates/nested/two.md": "# Real\n[self](#missing)\n",
            "docs/guide.md": "# Real\n[self](#missing)\n",
            "docs/nested/deep.md": "# Real\n[self](#missing)\n",
            "plans/sample.md": "# Real\n[self](#missing)\n",
        }
        for name, contents in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")

        def finding(source, line, target):
            return (f"{source}:{line}: link to {target}#missing matches no heading "
                    "in that file; point the link at a heading that exists")

        expected = [
            finding("README.md", 2, "agent/nested/one.md"),
            finding("README.md", 3, "templates/nested/two.md"),
            finding("README.md", 4, "docs/guide.md"),
            finding("agent/nested/one.md", 2, "agent/nested/one.md"),
            finding("docs/guide.md", 2, "docs/guide.md"),
            finding("templates/nested/two.md", 2, "templates/nested/two.md"),
        ]
        regex = r"(?:agent|templates)/.+\.md|docs/[^/]+\.md"
        context = checks.Context(root)
        strict = checks._link_anchors(context, located=True)
        self.assertEqual(len(strict), 12)
        config.write_text(base + "\n[link_anchors]\ntarget_pattern = '" + regex + "'\n",
                          encoding="utf-8")
        entries = checks.workspace_registry(load_workspace(root))
        anchor = next(entry for entry in entries if entry.id == "link-anchors")
        self.assertEqual(anchor.run(context), expected)
        self.assertEqual(checks._link_anchors(context, regex, located=True), expected)

    def test_link_anchor_scope_preserves_exclusions_and_direct_helper(self):
        import re
        from otto import checks
        from otto.config import load_workspace

        root = self.workspace().resolve()
        config = root / "otto.toml"
        base = config.read_text(encoding="utf-8") + '\n[paths]\nskills_output = "output"\n'
        files = {
            "README.md": "# Real\n[doc](docs/guide.md#missing)\n"
                         "[text](notes.txt#missing)\n"
                         "[generated target](output/target.md#missing)\n"
                         "[missing path](absent.md#missing)\n",
            "docs/guide.md": "# Real\n",
            "notes.txt": "# Real\n",
            ".git/ignored.md": "[bad](../docs/guide.md#missing)\n",
            ".generated/ignored.md": "[bad](../docs/guide.md#missing)\n",
            "output/ignored.md": "[bad](../docs/guide.md#missing)\n",
            "output/target.md": "# Real\n",
        }
        for name, contents in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")
        context = checks.Context(root)

        def finding(location, target):
            return (f"{location}: link to {target}#missing matches no heading "
                    "in that file; point the link at a heading that exists")

        strict = [finding("README.md:2", "docs/guide.md"),
                  finding("README.md:4", "output/target.md")]
        for declaration, expected in (
                ("", strict),
                ("\n[link_anchors]\ntarget_pattern = '.*'\n", strict),
                ("\n[link_anchors]\ntarget_pattern = 'docs/.*'\n", strict[:1])):
            config.write_text(base + declaration, encoding="utf-8")
            workspace = load_workspace(root)
            registry = {entry.id: entry for entry in checks.workspace_registry(workspace)}
            self.assertEqual(registry["link-anchors"].run(context), expected)
            self.assertEqual(registry["markdown-links"].run(context),
                             ["README.md:5: missing link target absent.md"])
        excluded = root / "output"
        self.assertEqual(checks._link_anchors(context, located=True, excluded=excluded),
                         strict)
        for regex in (r"notes\.txt", re.compile(r"notes\.txt")):
            with self.subTest(regex=regex):
                self.assertEqual(checks._link_anchors(context, regex, excluded=excluded),
                                 [finding("README.md", "notes.txt")])
                self.assertEqual(checks._link_anchors(context, regex, located=True,
                                                       excluded=excluded),
                                 [finding("README.md:3", "notes.txt")])
                self.assertEqual(checks._link_anchors(context, regex, located=True,
                                                       excluded=excluded, markdown_only=True), [])

    def test_help_names_every_command(self):
        status, stdout, stderr = self.invoke("--help")
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        words = " ".join(stdout.split())
        for command in (
            "list", "check", "views generate", "skills build", "skills check",
            "skills install", "pipeline list", "pipeline show",
        ):
            with self.subTest(command=command):
                self.assertIn(command, words)

    def test_help_describes_list_as_registered_checks(self):
        status, stdout, stderr = self.invoke("--help")
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        words = " ".join(stdout.split())
        self.assertIn("list registered checks", words)
        self.assertNotIn("list workspace contents", words)

    def test_nested_help(self):
        for group, children in (
            ("views", ("generate",)),
            ("skills", ("build", "check", "install")),
            ("pipeline", ("list", "show")),
        ):
            with self.subTest(group=group):
                status, stdout, stderr = self.invoke(group, "--help")
                self.assertEqual(status, 0)
                self.assertEqual(stderr, "")
                for child in children:
                    self.assertIn(child, stdout)


class CommsResolveLinkTests(unittest.TestCase):
    """CL-3a: an answer must be linked to the exact ask it answers.

    ``comms resolve`` closes a ``REQUEST`` only against the posted comment that
    links *that* ask: a ``--reply-to`` that does not exist, names a
    non-resolution, or answers an unrelated ask is refused, and the refusal
    writes no local row. ``hosts.json`` stays a cache -- deleting it mid-run
    reopens nothing the board answers and conceals nothing it leaves open.
    """

    CONFIG = '''version = 1

[workspace]
name = "comms"
skill_namespace = "comms-"

[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"

[bindings.orch]
role = "orchestrator"
board = "banodoco/otto#176"
session = "s-orch"
generation = 1
'''

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")
        self.state = self.root / "state"

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def board(self, *messages):
        """Serve ``messages`` as the whole board for one invocation."""
        records = tuple((message, "2026-01-01T00:00:00Z") for message in messages)
        for patcher in (patch.object(boards, "read_messages", return_value=records),
                        patch.object(boards, "default_board_reader",
                                     return_value=object())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _msg(self, mid, *, mtype="REQUEST", reply_to=None, to_role="orchestrator"):
        return BoardMessage(run="r-1", message_id=mid, from_role="lead",
                            to_role=to_role, message_type=mtype, reply_to=reply_to,
                            body="x")

    def resolve(self, ask_id, *extra):
        return self.invoke("comms", "resolve", ask_id, "--repo", "banodoco/otto",
                           "--issue", "176", "--run", "r-1", "--session", "s-orch",
                           "--state-dir", str(self.state), "--note", "done", *extra)

    def row_state(self, ask_id):
        return read_row(BindingStore(self.state), ask_id, 1).state

    def test_the_posted_answer_that_links_the_ask_closes_it(self):
        self.board(self._msg("ask-1"),
                   self._msg("answer-1", mtype="ANSWER", reply_to="ask-1"))
        status, stdout, stderr = self.resolve("ask-1", "--reply-to", "answer-1")
        self.assertEqual((status, stderr), (0, ""))
        self.assertIn(RESOLVED, stdout)
        self.assertEqual(self.row_state("ask-1"), RESOLVED)

    def test_a_reply_id_that_does_not_exist_is_refused(self):
        self.board(self._msg("ask-1"))
        status, stdout, stderr = self.resolve("ask-1", "--reply-to", "answer-1")
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("local-only close", stderr)
        self.assertEqual(self.row_state("ask-1"), UNREAD)

    def test_a_reply_that_answers_an_unrelated_ask_is_refused(self):
        self.board(self._msg("ask-1"), self._msg("ask-2"),
                   self._msg("answer-2", mtype="DECISION", reply_to="ask-2"))
        status, stdout, stderr = self.resolve("ask-1", "--reply-to", "answer-2")
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("local-only close", stderr)
        self.assertEqual(self.row_state("ask-1"), UNREAD)

    def test_a_non_resolution_reply_is_refused(self):
        self.board(self._msg("ask-1"),
                   self._msg("note-1", mtype="NOTE", reply_to="ask-1"))
        status, stdout, stderr = self.resolve("ask-1", "--reply-to", "note-1")
        self.assertEqual((status, stdout), (1, ""))
        self.assertIn("local-only close", stderr)
        self.assertEqual(self.row_state("ask-1"), UNREAD)

    def test_a_resolve_of_an_unanswered_request_without_a_linked_answer_is_refused(self):
        # Once with no answer on the board at all, once with one the caller does
        # not name: the link is required, never merely present.
        for messages in ((self._msg("ask-1"),),
                         (self._msg("ask-1"),
                          self._msg("answer-1", mtype="ANSWER", reply_to="ask-1"))):
            with self.subTest(messages=len(messages)):
                self.board(*messages)
                status, stdout, stderr = self.resolve("ask-1")
                self.assertEqual((status, stdout), (1, ""))
                self.assertIn("local-only close", stderr)
                self.assertEqual(self.row_state("ask-1"), UNREAD)

    def test_deleting_the_store_mid_run_rebuilds_the_lifecycle_from_the_board(self):
        self.board(self._msg("ask-1"),
                   self._msg("answer-1", mtype="ANSWER", reply_to="ask-1"),
                   self._msg("ask-2"))
        status, _stdout, stderr = self.resolve("ask-1", "--reply-to", "answer-1")
        self.assertEqual((status, stderr), (0, ""))
        (self.state / "hosts.json").unlink()
        status, stdout, stderr = self.invoke(
            "comms", "inbox", "--repo", "banodoco/otto", "--issue", "176",
            "--run", "r-1", "--role", "orchestrator", "--session", "s-orch",
            "--state-dir", str(self.state))
        self.assertEqual((status, stderr), (0, ""))
        self.assertIn("ask-2", stdout)      # an open ask is never concealed
        self.assertNotIn("ask-1", stdout)   # nor is an answered one reopened


class AuthoredGateFactsTests(unittest.TestCase):
    """BC-4a: the previously recorded gate is evaluated at the authored seam.

    The evaluation is wired into ``_check_authored_body``, beside ``otto.packs.boards.comms``'s
    check-in planning; it is never a refusal and never a second authority over the
    write. A cleared gate makes the next action due -- reported even on a silent
    pulse, so no post (and no refusal) is required for the obligation to exist.
    """

    CONFIG = '''version = 1

[workspace]
name = "comms"
skill_namespace = "comms-"

[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "report"
tier = "standard"
when = "status reports"

[bindings.orch]
role = "orchestrator"
board = "banodoco/otto#176"
session = "s-orch"
generation = 1
'''

    def setUp(self):
        from types import SimpleNamespace

        self.workspace = SimpleNamespace(
            config=SimpleNamespace(deep_dive_log="banodoco/otto#839"))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")

    def _message(self, body):
        return BoardMessage(run="run-1", message_id="m-1", from_role="lead",
                            to_role="lead", message_type="STATUS", reply_to=None, body=body)

    def _prior(self):
        from otto.packs.boards.comms import render_checkin

        return (render_checkin(state="blocked", slot="s0", blocked=1,
                               next_at="2026-12-23T00:00Z") + "\ngate: banodoco/otto#935\n")

    def test_a_cleared_gate_is_reported_through_the_seam(self):
        from otto.cli import _check_authored_body

        calls = []

        def observe(reference):
            calls.append(reference.reference)
            return {"state": "closed", "pull_request": {"merged_at": "2026-12-22T17:03:11Z"}}

        report = _check_authored_body(
            self.workspace, self._message(self._prior()), "banodoco/otto#174",
            gate_facts=("banodoco/otto#935",), observe=observe)
        self.assertEqual(calls, ["banodoco/otto#935"])
        self.assertEqual(report, (
            "gate banodoco/otto#935: cleared — merged (2026-12-22T17:03:11Z); "
            "evidence banodoco/otto#935; the next action is due",))

    def test_the_seam_adds_no_gate_report_without_recorded_facts(self):
        from otto.cli import _check_authored_body

        self.assertEqual(
            _check_authored_body(self.workspace, self._message(self._prior()),
                                 "banodoco/otto#174"),
            ())

    def test_the_live_reader_reads_the_prerequisite_page_and_normalizes_it(self):
        from otto.cli import _gate_observer
        from otto.packs.boards.comms import parse_gate_reference

        seen = {}

        def fake_read(endpoint, **kwargs):
            seen["endpoint"] = endpoint
            return {"state": "closed", "pull_request": {"merged_at": "2026-12-22T17:03:11Z"}}

        with patch("otto.gh.read", side_effect=fake_read):
            observed = _gate_observer()(parse_gate_reference("banodoco/otto#935"))
        self.assertEqual(seen["endpoint"], "/repos/banodoco/otto/issues/935")
        self.assertTrue(observed.merged)
        self.assertEqual(observed.merged_at, "2026-12-22T17:03:11Z")

    def test_the_live_reader_renders_unknown_on_a_failed_read(self):
        from otto.cli import _gate_observer
        from otto.packs.boards.comms import evaluate_gate, parse_gate_reference

        failures = {"api error": RuntimeError("gh api GET ... failed (exit 1)"),
                    "missing page": ValueError("gh api GET ... failed (exit 1)"),
                    "insufficient permission": PermissionError("Resource not accessible")}
        for name, failure in failures.items():
            with self.subTest(case=name):
                with patch("otto.gh.read", side_effect=failure):
                    observed = _gate_observer()(parse_gate_reference("banodoco/otto#935"))
                verdict = evaluate_gate("banodoco/otto#935", observed)
                self.assertEqual(verdict.verdict, "unknown")
                self.assertFalse(verdict.cleared)

    def test_a_silent_pulse_still_reports_a_cleared_gate(self):
        """The obligation exists from the recorded gate: no post, no refusal."""
        from otto.packs.boards.comms import render_checkin

        prior = self._prior()
        records = ((BoardMessage(run="r-1", message_id="checkin:comms:orchestrator:s0",
                                 from_role="orchestrator", to_role="orchestrator",
                                 message_type="STATUS", reply_to=None, body=prior),
                    "2026-12-22T18:00:00Z"),)
        body = self.root / "body.txt"
        body.write_text("gate: banodoco/otto#935\n", encoding="utf-8")
        with patch.object(boards, "read_messages", return_value=records), \
                patch.object(boards, "default_board_reader", return_value=object()), \
                patch("otto.gh.read", return_value={
                    "state": "closed",
                    "pull_request": {"merged_at": "2026-12-22T17:03:11Z"}}) as read:
            status, stdout, stderr = self.invoke(
                "comms", "check-in", "--slot", "s@2026-12-22T21:00Z", "--state", "blocked",
                "--did", "0", "--blocked", "1", "--ack", "none",
                "--next", "2026-12-23T00:00Z", "--role", "orchestrator",
                "--to", "orchestrator", "--repo", "banodoco/otto", "--issue", "176",
                "--run", "r-1", "--actor", "orchestrator", "--actor-session", "s-orch",
                "--body-file", str(body))
        self.assertEqual(status, 0)
        self.assertIn("slot=s@2026-12-22T21:00Z", stdout)
        self.assertIn("gate banodoco/otto#935: cleared — merged (2026-12-22T17:03:11Z)", stdout)
        self.assertIn("the next action is due", stdout)
        self.assertNotIn("POSTED", stdout)
        self.assertIn("declares nothing new and was not posted", stderr)
        read.assert_called_once_with("/repos/banodoco/otto/issues/935")

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()


if __name__ == "__main__":
    unittest.main()
