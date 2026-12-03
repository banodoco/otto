"""TP-10: opt-in policy on the same generic registry, without an adapter."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import FrozenInstanceError
import io
from pathlib import Path
import subprocess
import tempfile
import unittest

from skills.empty_package import empty_package

from otto import checks
from otto.cli import main
from otto.config import load_workspace


BASE = 'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
SKILL = "---\ndescription: An example instruction.\nskill: true\n---\n# Example\n\nFollow the instructions.\n"


class CheckPolicyTests(unittest.TestCase):
    def setUp(self):
        empty_package(self)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.declare("")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def declare(self, policy):
        self.write("otto.toml", BASE + "\n" + policy)

    def invoke(self, *args):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            status = main(["--root", str(self.root), *args])
        return status, output.getvalue(), error.getvalue()

    def pr(self, base):
        body = self.write("pr.txt", "Example PR")
        return self.invoke("check", "--base", base, "--body-file", str(body))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def test_pr_trigger_source_globs_exclusions_and_message_are_live(self):
        declaration = """
[check_policies.markdown-links]
trigger = "pr"
description = "Check live Markdown on pull requests"
files = ["README.md", "docs/**/*.md"]
exclude = ["docs/ledger/**"]
message = "{path}:{line}: broken reference {target}"
"""
        self.write("README.md", "[bad](absent.md)\n")
        self.write("docs/live.md", "[bad](absent.md)\n[history](ledger/old.md)\n")
        self.write("docs/nested/deep.md", "[bad](absent.md)\n")
        self.write("docs/ledger/old.md", "[frozen](retired.md)\n")
        self.write("docs/ledger/deep/old.md", "[frozen](retired.md)\n")
        self.write("docs/ledger-not/active.md", "[bad](absent.md)\n")
        self.write("other/outside.md", "[bad](absent.md)\n")
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.write(".git/hidden.md", "[bad](absent.md)\n")
        self.write(".generated/ignored.md", "[bad](absent.md)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        default_workspace = load_workspace(self.root)
        default_list = self.invoke("list")
        self.assertEqual(default_list[0], 0)
        self.assertEqual(dict(default_workspace.config.check_policies), {})
        self.assertIn("ERROR markdown-links: docs/ledger/old.md:1: missing link target retired.md\n",
                      self.invoke("check")[1])
        self.declare(declaration)
        workspace = load_workspace(self.root)
        policy = workspace.config.check_policies["markdown-links"]
        self.assertEqual((policy.trigger, policy.files, policy.exclude, policy.message),
                         ("pr", ("README.md", "docs/**/*.md"), ("docs/ledger/**",),
                          "{path}:{line}: broken reference {target}"))
        with self.assertRaises(TypeError):
            workspace.config.check_policies["new"] = policy
        with self.assertRaises(FrozenInstanceError):
            policy.trigger = "always"
        self.assertEqual(self.invoke("list"),
                         (0, default_list[1].replace(
                             "markdown-links always Check relative Markdown links",
                             "markdown-links pr Check live Markdown on pull requests"), ""))
        self.assertEqual(self.invoke("check"), (0, "", ""))
        expected = "".join(f"ERROR markdown-links: {path}:1: broken reference absent.md\n"
                           for path in ("README.md", "docs/ledger-not/active.md",
                                        "docs/live.md", "docs/nested/deep.md"))
        self.assertEqual(self.pr(base), (1, expected, ""))
        registry = checks.workspace_registry(workspace)
        entry = next(entry for entry in registry if entry.id == "markdown-links")
        self.assertEqual(entry.trigger, "pr")
        self.assertEqual(entry.run(checks.Context(self.root, base=base)),
                         [line.removeprefix("ERROR markdown-links: ")
                          for line in expected.splitlines()])
        # Negative controls: changing only policy exposes the excluded and
        # out-of-scope findings, and changing trigger runs them locally.
        self.declare(declaration.replace('exclude = ["docs/ledger/**"]', 'exclude = []'))
        self.assertIn("ERROR markdown-links: docs/ledger/deep/old.md:1: broken reference retired.md\n",
                      self.pr(base)[1])
        self.declare(declaration.replace('files = ["README.md", "docs/**/*.md"]',
                                         'files = ["**/*.md"]'))
        self.assertIn("ERROR markdown-links: other/outside.md:1: broken reference absent.md\n",
                      self.pr(base)[1])
        self.declare(declaration.replace('trigger = "pr"', 'trigger = "always"'))
        self.assertEqual(self.invoke("check"), (1, expected, ""))

    def test_required_sources_are_union_and_keep_legacy_location(self):
        self.declare("""
[check_policies.markdown-links]
files = ["docs/*.md"]
required_files = ["README.md", "missing.md"]
located = false
""")
        self.write("README.md", "[bad](absent.md)\n")
        self.write("docs/live.md", "[bad](absent.md)\n")
        self.write("outside.md", "[bad](absent.md)\n")
        self.assertEqual(self.invoke("check"), (
            1, "ERROR markdown-links: README.md: missing link target absent.md\n"
            "ERROR markdown-links: docs/live.md: missing link target absent.md\n"
            "ERROR markdown-links: missing.md: missing Markdown source\n", ""))
        self.write("missing.md", "# Now present\n")
        self.assertNotIn("missing Markdown source", self.invoke("check")[1])
        self.declare("""
[check_policies.markdown-links]
required_files = ["README.md"]
exclude = ["README.md"]
""")
        self.assertIn("README.md: required Markdown source is excluded", self.invoke("check")[1])

    def test_anchor_source_scope_is_independent_of_existing_target_domain(self):
        self.declare("""
[link_anchors]
target_pattern = 'targets/.+\\.md'
[check_policies.link-anchors]
files = ["docs/**/*.md"]
exclude = ["docs/frozen/**"]
message = "{path}: heading {fragment} absent in {target}"
""")
        self.write("targets/one.md", "# Present\n")
        self.write("other.md", "# Present\n")
        self.write("README.md", "[outside](targets/one.md#missing)\n")
        self.write("docs/live.md", "[bad](../targets/one.md#missing)\n"
                   "[valid](../targets/one.md#present)\n[other](../other.md#missing)\n")
        self.write("docs/frozen/old.md", "[old](../../targets/one.md#retired)\n")
        self.assertEqual(self.invoke("check"), (
            1, "ERROR link-anchors: docs/live.md: heading missing absent in targets/one.md\n", ""))
        self.declare("""
[link_anchors]
target_pattern = 'targets/.+\\.md'
[check_policies.link-anchors]
files = ["docs/live.md"]
located = false
""")
        self.assertEqual(self.invoke("check"), (
            1, "ERROR link-anchors: docs/live.md: link to targets/one.md#missing matches no heading in that file; point the link at a heading that exists\n", ""))

    def test_view_target_scope_and_changed_only_use_real_git_base(self):
        self.declare("""
[adapters]
module = "adapter.py"
[views]
register = "register_views"
[check_policies.generated-views]
trigger = "pr"
changed_only = true
files = ["**/*.md"]
exclude = ["excluded.md"]
message = "Policy: {message}"
""")
        self.write("adapter.py", """from otto.views import View
def register_views(workspace):
    def render(root):
        return (root / "source.md").read_text()
    return ((View("live", ("source.md",), "live.md", render),
             View("excluded", ("source.md",), "excluded.md", render)), [])
""")
        self.write("source.md", "# Original\n")
        self.assertEqual(self.invoke("views", "generate")[0], 0)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        self.write("source.md", "# Changed source\n")
        self.assertEqual(self.pr(base), (0, "", ""))
        self.write("live.md", "# Wrong live view\n")
        self.write("excluded.md", "# Wrong excluded view\n")
        self.assertEqual(self.invoke("check"), (0, "", ""))
        status, output, error = self.pr(base)
        self.assertEqual((status, error), (1, ""))
        self.assertTrue(output.startswith("ERROR generated-views: Policy: view live: "), output)
        self.assertNotIn("view excluded:", output)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertEqual((self.root / "live.md").read_text(), "# Wrong live view\n")

    def test_clean_output_policy_validates_existing_output_and_keeps_skills_check_strict(self):
        self.write("agent/example.md", SKILL)
        self.assertIn("ERROR skill-packages-current: generated skill packages are missing\n",
                      self.invoke("check")[1])
        self.declare("""
[check_policies.skill-packages-current]
allow_missing_output = true
""")
        self.assertEqual(self.invoke("check"), (0, "", ""))
        self.assertEqual(self.invoke("skills", "check"),
                         (1, "generated skill packages are missing\n", ""))
        self.assertEqual(self.invoke("skills", "build")[0], 0)
        self.assertEqual(self.invoke("check"), (0, "", ""))
        self.write(".generated/skills/example-example/SKILL.md", "# Stale\n")
        self.assertIn("ERROR skill-packages-current: .generated/skills/example-example/SKILL.md: example-example: generated SKILL.md is stale\n",
                      self.invoke("check")[1])

    def test_invalid_declarations_refuse_with_source_locations(self):
        cases = (
            ("markdown-links", 'trigger = "sometimes"', "check trigger must be always or pr"),
            ("markdown-links", 'files = []', "files must contain at least one source pattern"),
            ("markdown-links", 'exclude = ["../outside/**"]', "parent components are not allowed"),
            ("markdown-links", 'files = ["/outside.md"]', "absolute paths are not allowed"),
            ("markdown-links", 'required_files = ["docs/*.md"]', "required files must be literal Markdown paths"),
            ("markdown-links", 'message = "{path.__class__}"', "unsupported message field"),
            ("markdown-links", 'message = "hidden"', "check message must retain the finding"),
            ("markdown-links", 'located = "false"', "must be a boolean"),
            ("markdown-links", 'typo = true', "unknown key 'typo'"),
            ("relationship-validity", 'files = ["**/*.md"]', "files is not supported by check"),
            ("generated-views", 'changed_only = true', "changed_only is not supported by check"),
            ("markdown-links", 'allow_missing_output = true', "allow_missing_output is not supported by check"),
            ("not-a-check", 'trigger = "pr"', "unknown generic check id"),
        )
        for id, declaration, wanted in cases:
            with self.subTest(id=id, declaration=declaration):
                self.declare(f"[check_policies.{id}]\n{declaration}\n")
                for command in ("list", "check"):
                    status, output, error = self.invoke(command)
                    self.assertEqual((status, output), (1, ""))
                    self.assertTrue(error.startswith("otto.toml:"), error)
                    self.assertIn(wanted, error)


if __name__ == "__main__":
    unittest.main()
