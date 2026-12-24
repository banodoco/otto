"""Tests for the Otto command-line contract."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import tempfile
import unittest

from skills.empty_package import empty_package

from otto import __version__
from otto.cli import main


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


if __name__ == "__main__":
    unittest.main()
