"""CI-3: real Git trees and real registry declarations; no actor or hosted work."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from otto.cli import main


class ComposedProcessPlansImpactTests(unittest.TestCase):
    def test_a_process_that_only_enters_the_composition_root_can_plan_impact(self):
        """A consumer script imports ``otto.bootstrap`` and calls ``impact.plan`` without
        ever touching the agent-test pack; the covered-guidance seam is still filled."""
        code = ("import otto.bootstrap\n"
                "from otto import impact\n"
                "assert callable(impact._case_overlay_resolver())\n")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class ImpactSelectionTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       stderr=subprocess.PIPE, text=True).strip()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def policy(self):
        self.write("impact.json", json.dumps(self.declaration, indent=2) + "\n")

    def fixture(self, *, nested=False, with_views=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.root = self.repo / "team/studio" if nested else self.repo
        self.root.mkdir(parents=True, exist_ok=True)
        self.docs = "chapters" if nested else "ledger"
        self.output = "projections" if nested else "rendered"
        self.primary = "chapters-tests" if nested else "ledger-tests"
        name = "studio" if nested else "orchard"
        self.write("otto.toml", f"""version = 1
[workspace]
name = "{name}"
skill_namespace = "{name}-"
[paths]
agent = "handbook"
skills_output = "packages"
[adapters]
module = "adapter.py"
[checks]
register = "register_checks"
""" + ('[views]\nregister = "register_views"\n' if with_views else ""))
        self.write("adapter.py", f"""from otto.checks import Check
from otto.views import View

def register_checks(workspace):
    return (Check("local-sentinel", "always", "Local sentinel",
                  lambda context: ["deliberate ordinary-check failure"]),
            Check("local-pr", "pr", "Local PR check", lambda context: []))

def register_views(workspace):
    def render(root):
        raise AssertionError("shadow must not invoke a view renderer")
    return ((View("summary", ("{self.docs}/*.md",), "{self.output}/index.md", render),
             View("publication", ("{self.output}/index.md",), "published/out.md", render)), [])
""")
        self.write(f"{self.docs}/a.md", "# Cover\n\n## Step\n\nBefore.\n")
        self.write(f"{self.output}/index.md", "# Summary\n")
        self.write("published/out.md", "# Published\n")
        self.write("common/shared.md", "# Shared\n")
        self.write("notes/a.md", "# Notes\n")
        self.write("archive/old.md", "# Archive\n")
        self.write("case-fixtures/brief.md", "# Brief\n")
        self.write("case-fixtures/independent.md", "# Independent\n")
        self.write("proof/runner.txt", "runner identity\n")
        self.write("proof/guidance.txt", "installed source identity\n")
        self.write("proof/artifact.txt", "artifact identity\n")
        self.write("routing.txt", "trusted routing\n")
        self.case("first", f"{self.docs}/a.md#step")
        self.case("second", "case-fixtures/brief.md", after="first")
        self.case("third", "case-fixtures/independent.md")
        self.declaration = {
            "version": 1, "complete": True,
            "policy_inputs": ["routing.txt"],
            "case_inputs": {"runner": ["proof/runner.txt"],
                            "guidance": ["proof/guidance.txt"],
                            "artifacts": ["proof/artifact.txt"]},
            "groups": {
                self.primary: {"inputs": [f"{self.docs}/**"], "depends_on": ["shared"]},
                "shared": {"inputs": ["common/**"]},
                "render": {"inputs": [f"{self.output}/**"]},
                "consumer": {"inputs": ["published/**"], "depends_on": ["render"]},
                "notes": {"inputs": ["notes/**"]},
                "archive": {"inputs": ["archive/**"]},
                "cases": {"inputs": ["agent-tests/cases/**", "case-fixtures/**", "proof/**"]},
                "whole": {"inputs": [], "always": True},
            },
        }
        self.policy()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit()

    def case(self, name, cover, *, after=None):
        covers = f"covers: {cover}\n" if isinstance(cover, str) else (
            "covers:\n" + "".join(f"  - {ref}\n" for ref in cover))
        self.write(f"agent-tests/cases/{name}.md", f"""---
id: {name}
role: manager
{covers}brief: case-fixtures/brief.md
host: chatgpt-web
""" + (f"after: {after}\n" if after else "") + """---
# Fixture

## Given
A case.

## Expect
- One expectation.

## Must not
- One refusal.
""")

    def inherited_handover(self):
        self.fixture(nested=True)
        self.case("first", (f"{self.docs}/a.md#step", "otto:workstreams/hand-over#procedure"))
        declaration = self.root / "otto.toml"
        self.write("otto.toml", declaration.read_text(encoding="utf-8") + f"""
[otto]
commit = "{'a' * 40}"

[guidance.overlays.handover]
target = "otto:workstreams/hand-over"
source = "overlays/hand-over.md"
""")
        self.write("overlays/hand-over.md", "Astrid handover guidance.\n")
        self.declaration["groups"]["handover"] = {"inputs": ["overlays/hand-over.md"]}
        self.policy()
        self.base = self.commit()

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def impact(self, *, base=True, candidate=None, full=False, groups="impact.json"):
        args = ["impact", "--groups", groups]
        if base is not None:
            args += ["--base", self.base if base is True else base]
        if candidate is not None:
            args += ["--candidate", candidate]
        if full:
            args += ["--full"]
        code, out, err = self.invoke(*args)
        self.assertEqual((code, err), (0, ""), out)
        result = json.loads(out)
        self.assertIs(result["authoritative"], False)
        self.assertIs(result["full_check_required"], True)
        self.assertEqual(result["proof"], "not-run")
        for family in ("groups", "views", "cases", "checks"):
            self.assertTrue(all(item["reasons"] for item in result[family]), family)
        self.assertTrue(all(item["proof"] == "not-run" for item in result["cases"]))
        return result

    def ids(self, result, family):
        return {entry["id"] for entry in result[family]}

    def assert_full(self, result, reason):
        self.assertEqual(result["mode"], "full")
        self.assertFalse(result["inventory_complete"])
        self.assertTrue(any(reason in text for text in result["fallback_reasons"]),
                        result["fallback_reasons"])
        self.assertEqual(self.ids(result, "groups"), set(self.declaration["groups"]))
        self.assertEqual(self.ids(result, "cases"), {"first", "second", "third"})

    def test_known_local_input_keeps_all_check_ids_and_never_renders(self):
        self.fixture()
        before = self.invoke("list")
        self.assertEqual(before[0], 0, before)
        self.write("notes/a.md", "# Edited notes\n")
        head = self.commit()
        result = self.impact(candidate=head)
        self.assertEqual(result["mode"], "affected", result)
        self.assertTrue(result["inventory_complete"])
        self.assertEqual(self.ids(result, "groups"), {"notes", "whole"})
        self.assertEqual(self.ids(result, "checks"),
                         {line.split()[0] for line in before[1].splitlines()})
        self.assertEqual(self.ids(result, "views"), set())
        self.assertEqual(self.ids(result, "cases"), set())
        self.assertEqual(result["candidate_tree"], self.git("rev-parse", "HEAD^{tree}"))
        self.assertEqual(result["base_tree"], self.git("rev-parse", self.base + "^{tree}"))
        self.assertEqual(result["declaration"], "impact.json")
        self.assertEqual(result["policy_blobs"]["base"], result["policy_blobs"]["candidate"])
        self.assertEqual(self.invoke("list"), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_view_targets_case_covers_downstream_and_group_prerequisites(self):
        self.fixture()
        self.write(f"{self.docs}/a.md", "# Cover\n\n## Step\n\nAfter.\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "groups"),
                         {self.primary, "shared", "render", "consumer", "cases", "whole"})
        self.assertEqual(self.ids(result, "views"), {"summary", "publication"})
        self.assertEqual(self.ids(result, "cases"), {"first", "second"})
        reasons = {entry["id"]: entry["reasons"] for entry in result["cases"]}
        self.assertIn("downstream of first", reasons["second"])
        self.assertTrue(any("a.md" in reason for reason in reasons["first"]))
        self.assertIn("required by " + self.primary,
                      next(entry["reasons"] for entry in result["groups"] if entry["id"] == "shared"))

    def test_mixed_uses_union_and_second_workspace_has_different_roots(self):
        self.fixture(nested=True)
        self.write(f"{self.docs}/a.md", "# Cover\n\n## Step\n\nAfter.\n")
        self.write("notes/a.md", "# Edited notes\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(result["workspace_prefix"], "team/studio/")
        self.assertEqual(self.ids(result, "groups"),
                         {self.primary, "shared", "render", "consumer", "cases", "notes", "whole"})
        self.assertEqual({row["path"] for row in result["changes"]},
                         {"team/studio/chapters/a.md", "team/studio/notes/a.md"})
        self.assertEqual(self.ids(result, "views"), {"summary", "publication"})

    def test_rename_and_delete_keep_both_sides_and_reverse_dependency(self):
        self.fixture()
        (self.root / "notes/a.md").rename(self.root / "archive/moved.md")
        (self.root / "common/shared.md").unlink()
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual({(row["path"], row["status"]) for row in result["changes"]},
                         {("notes/a.md", "deleted"), ("archive/moved.md", "added"),
                          ("common/shared.md", "deleted")})
        self.assertEqual(self.ids(result, "groups"),
                         {"notes", "archive", "shared", self.primary, "whole"})
        self.assertIn("affected prerequisite shared",
                      next(entry["reasons"] for entry in result["groups"] if entry["id"] == self.primary))

    def test_removed_case_uses_base_inventory(self):
        self.fixture()
        (self.root / "agent-tests/cases/third.md").unlink()
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "cases"), {"third"})
        self.assertFalse(result["cases"][0]["present_in_candidate"])
        self.assertEqual(self.ids(result, "groups"), {"cases", "whole"})

    def test_removed_covered_heading_forces_full(self):
        self.fixture()
        self.write(f"{self.docs}/a.md", "# Cover\n\n## Replacement\n")
        self.commit()
        self.assert_full(self.impact(), "unresolved covered heading")

    def test_inherited_handover_keeps_unrelated_document_impact_narrow(self):
        self.inherited_handover()
        self.write("notes/a.md", "# Edited notes\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "groups"), {"notes", "whole"})
        self.assertEqual(self.ids(result, "cases"), set())

    def test_inherited_handover_selects_bound_overlay_and_downstream_case(self):
        self.inherited_handover()
        self.write("overlays/hand-over.md", "Updated Astrid handover guidance.\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "groups"), {"handover", "cases", "whole"})
        self.assertEqual(self.ids(result, "cases"), {"first", "second"})
        reasons = {entry["id"]: entry["reasons"] for entry in result["cases"]}
        self.assertIn("case, cover or brief overlays/hand-over.md", reasons["first"])
        self.assertIn("downstream of first", reasons["second"])

    def test_wrong_qualified_guidance_references_force_full(self):
        self.inherited_handover()
        for ref, reason in (
                ("otto:workstreams/missing", "missing guidance identity"),
                ("otto:workstreams/hand-over#unknown", "missing heading anchor 'unknown'"),
                ("otto:workstreams/hand-over#", "missing heading anchor ''"),
                ("otto:workstreams/../workstreams/hand-over", "unsafe or ambiguous input path")):
            with self.subTest(ref=ref):
                self.case("first", ref)
                self.commit()
                self.assert_full(self.impact(), reason)

    def test_candidate_overlay_cannot_satisfy_missing_base_overlay(self):
        self.inherited_handover()
        (self.root / "overlays/hand-over.md").unlink()
        before_overlay = self.commit()
        self.write("overlays/hand-over.md", "Restored overlay.\n")
        self.commit()
        result = self.impact(base=before_overlay)
        self.assert_full(result, "base case inventory:")
        self.assertFalse(any(reason.startswith("candidate case inventory:")
                             for reason in result["fallback_reasons"]), result)

    def test_inherited_guidance_pin_edit_forces_full(self):
        self.inherited_handover()
        declaration = self.root / "otto.toml"
        self.write("otto.toml", declaration.read_text(encoding="utf-8").replace("a" * 40, "b" * 40))
        self.commit()
        self.assert_full(self.impact(), "configuration, pin or workflow control changed")

    def test_inherited_guidance_with_invalid_overlay_encoding_forces_full(self):
        self.inherited_handover()
        (self.root / "overlays/hand-over.md").write_bytes(b"\xff")
        self.commit()
        self.assert_full(self.impact(), "unresolved covered inherited guidance")

    def test_inherited_inventory_does_not_import_snapshot_adapter(self):
        self.inherited_handover()
        self.write("adapter.py", 'raise RuntimeError("unexpected workspace import")\n')
        self.commit()
        result = self.impact()
        self.assert_full(result, "implementation, configuration, pin or workflow control changed")
        self.assertFalse(any("case inventory:" in reason
                             for reason in result["fallback_reasons"]), result)

    def test_shared_case_artifact_selects_all_without_verdict(self):
        self.fixture()
        self.write("proof/artifact.txt", "replacement identity\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "cases"), {"first", "second", "third"})
        self.assertEqual(self.ids(result, "groups"), {"cases", "whole"})
        self.assertNotEqual(result["case_input_blobs"]["base"]["artifacts"],
                            result["case_input_blobs"]["candidate"]["artifacts"])

    def test_unknown_path_and_explicit_full(self):
        self.fixture()
        self.write("notes/a.md", "# Edited\n")
        self.commit()
        self.assert_full(self.impact(full=True), "explicit full control")
        self.write("unmapped.txt", "unknown\n")
        self.commit()
        self.assert_full(self.impact(), "unknown or incomplete test-group mapping")

    def test_missing_base_and_wrong_candidate(self):
        self.fixture()
        self.write("notes/a.md", "# Edited\n")
        head = self.commit()
        self.assert_full(self.impact(base=None), "base missing")
        self.assert_full(self.impact(base="f" * 40), "base missing")
        wrong = self.impact(candidate=self.base)
        self.assert_full(wrong, "requested candidate does not match")
        self.assertEqual(wrong["candidate"], head)
        self.assertEqual(wrong["requested_candidate"], self.base)
        self.assertEqual(wrong["candidate_tree"], self.git("rev-parse", "HEAD^{tree}"))

    def test_dirty_and_no_file_change_fall_back(self):
        self.fixture()
        self.assert_full(self.impact(), "empty file diff")
        self.write("notes/a.md", "# Uncommitted\n")
        self.assert_full(self.impact(), "dirty")
        self.commit()
        self.write("untracked.txt", "uncommitted\n")
        self.assert_full(self.impact(), "dirty")

    def test_ignored_input_does_not_count_as_verified_tree(self):
        self.fixture()
        self.write(".gitignore", "hidden/\n")
        self.base = self.commit()
        self.write("notes/a.md", "# Edited\n")
        self.commit()
        self.write("hidden/unknown.txt", "unverified runtime input\n")
        self.assert_full(self.impact(), "ignored")

    def test_catchall_group_cannot_certify_unknown_input(self):
        self.fixture()
        self.declaration["groups"]["broad"] = {"inputs": ["**"]}
        self.policy()
        self.base = self.commit()
        self.write("unknown.txt", "unknown\n")
        self.commit()
        self.assert_full(self.impact(), "unknown or incomplete test-group mapping")

    def test_removed_shared_case_identity_forces_full(self):
        self.fixture()
        (self.root / "proof/artifact.txt").unlink()
        self.commit()
        self.assert_full(self.impact(), "case shared input unverified in one tree")

    def test_candidate_policy_cannot_remove_a_group_or_exempt_itself(self):
        self.fixture()
        old_groups = set(self.declaration["groups"])
        del self.declaration["groups"]["notes"]
        self.policy()
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "full")
        self.assertEqual(self.ids(result, "groups"), old_groups)
        self.assertIn("selector policy changed; candidate cannot exempt itself",
                      result["fallback_reasons"])

    def test_declared_policy_and_configuration_control(self):
        self.fixture()
        self.write("routing.txt", "different policy\n")
        self.commit()
        self.assert_full(self.impact(), "declared selector/registry policy input changed")
        self.write("otto.toml", (self.root / "otto.toml").read_text() + "\n# edit\n")
        self.commit()
        self.assert_full(self.impact(), "configuration, pin or workflow control changed")

    def test_selector_implementation_edit_is_full_even_with_explicit_group(self):
        self.fixture()
        self.write("tooling/selector.py", "# original\n")
        self.declaration["groups"]["tool"] = {"inputs": ["tooling/**"]}
        self.policy()
        self.base = self.commit()
        self.write("tooling/selector.py", "# candidate\n")
        self.commit()
        self.assert_full(self.impact(), "implementation, configuration, pin or workflow control changed")

    def test_unverified_dependency_and_unknown_dependency(self):
        self.fixture()
        self.declaration["groups"]["notes"]["inputs"].append("missing/**")
        self.policy()
        self.base = self.commit()
        self.write("notes/a.md", "# Edited\n")
        self.commit()
        self.assert_full(self.impact(), "unverified dependency pattern")
        self.declaration["groups"]["notes"]["depends_on"] = ["does-not-exist"]
        self.policy()
        self.base = self.commit()
        self.write("notes/a.md", "# Edited again\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "full")
        self.assertTrue(any("unknown or cyclic dependency" in text
                            for text in result["fallback_reasons"]))

    def test_duplicate_declaration_and_missing_declaration_refuse_narrowing(self):
        self.fixture()
        self.write("impact.json", '{"version": 1, "version": 1}\n')
        self.base = self.commit()
        self.write("notes/a.md", "# Edited\n")
        self.commit()
        duplicate = self.impact()
        self.assertEqual(duplicate["mode"], "full")
        self.assertTrue(any("duplicate declaration key" in text
                            for text in duplicate["fallback_reasons"]))
        missing = self.impact(groups="absent.json")
        self.assertEqual(missing["mode"], "full")
        self.assertFalse(missing["inventory_complete"])

    def test_nested_workspace_external_change_is_full(self):
        self.fixture(nested=True)
        (self.repo / "outside.txt").write_text("outside\n", encoding="utf-8")
        self.commit()
        self.assert_full(self.impact(), "change outside workspace")

    def test_full_check_still_reports_ordinary_failure(self):
        self.fixture(with_views=False)
        self.write("notes/a.md", "# Edited\n")
        self.commit()
        result = self.impact()
        self.assertEqual(result["mode"], "affected", result)
        self.assertEqual(self.ids(result, "groups"), {"notes", "whole"})
        code, out, err = self.invoke("check")
        self.assertEqual(code, 1, (out, err))
        self.assertIn("ERROR local-sentinel: deliberate ordinary-check failure\n", out)


if __name__ == "__main__":
    unittest.main()
