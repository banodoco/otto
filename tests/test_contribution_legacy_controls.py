"""CA-2 ports of Dev's pure refusal controls at ca595a399688a834c97cbd755d135dcea7ced882.

The original method names and asserted outcomes are retained at the precheck
boundary, not relabeled as combined-policy eligibility. The old CLI and
subprocess workspace-probe harnesses are replaced by explicit offline inputs;
the mutation workflow ReconcileFailureTests stays at its original owner.
"""
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from otto.packs.delivery.contribution import file_inventory, planning_precheck, with_verified_author


class _FixtureSettings:
    def relative_path(self, kind):
        return Path({"projects": "plans", "releases": "releases",
                     "vision": "vision", "gaps": "vision/gaps"}[kind])

    def id_pattern(self, kind):
        return {"release": r"\d+", "project": r"\d{2,}"}[kind]


def get_workspace():
    # Test-only explicit donor shape; the Otto implementation never resolves a workspace.
    return _FixtureSettings()


def eligibility_reason(draft, author_association, labels, body, changed_paths, file_entries=None):
    settings = get_workspace()
    roots = [settings.relative_path(k).as_posix()
             for k in ("projects", "releases", "vision", "gaps")] + ["docs"]
    release_root = settings.relative_path("releases").as_posix()
    def is_release(path):
        prefix = release_root + "/"
        return (path.startswith(prefix) and path.endswith(".md")
                and re.fullmatch(settings.id_pattern("release"), path[len(prefix):-3]) is not None)
    return planning_precheck(draft, author_association, labels, body, changed_paths,
                             file_entries, planning_roots=roots, is_release=is_release,
                             project_pattern=settings.id_pattern("project"))


class EligibilityTests(unittest.TestCase):
    def reason(self, **changes):
        inputs = dict(draft=False, author_association="MEMBER", labels=[], body=None,
                      changed_paths=["plans/01-example/plan.md"], file_entries=[])
        inputs.update(changes)
        return eligibility_reason(**inputs)

    def test_allowed_associations_and_paths(self):
        for association in ("OWNER", "MEMBER", "COLLABORATOR"):
            with self.subTest(association=association):
                self.assertIsNone(self.reason(author_association=association, changed_paths=[
                    "plans/a.md", "releases/13.md", "vision/gaps/a.md", "docs/guide.md",
                    "strategy.md", "README.md", "docs/nested/README.md"], file_entries=[
                        {"filename": "releases/13.md", "patch": "@@ -1 +1 @@\n-Approach: old\n+Approach: new"}]))

    def test_anchored_captured_ids_do_not_bypass_release_owner_guard(self):
        for variant in ("capture", "anchor"):
            with self.subTest(variant=variant):
                settings = get_workspace()
                original = settings.id_pattern
                def wrapped(kind):
                    pattern = original(kind)
                    return "(" + pattern + ")" if variant == "capture" else "^" + pattern + "$"
                settings.id_pattern = wrapped
                with patch(__name__ + ".get_workspace", return_value=settings):
                    path = "releases/0.md"
                    def reason(patch=None):
                        files = [] if patch is None else [{"filename": path, "patch": patch}]
                        return eligibility_reason(False, "MEMBER", [], "", [path], file_entries=files)
                    assert reason() == "release brief patch unavailable"
                    assert reason("+**State:** Final") == "release brief changes **State:**"
                    assert reason("+- [Plan 40](../plans/40-alpha/plan.md)") == "release brief changes ## Included plans"
                    assert reason("+- [Plan 1](../plans/1-alpha/plan.md)") == "release brief changes ## Included plans"
                    assert reason("+Approach: New wording") is None


    def test_planning_roots_and_release_id_come_from_workspace(self):
        roots = {kind: Path("renamed") / kind
                 for kind in ("projects", "releases", "vision", "gaps")}
        path = "renamed/releases/R13.md"
        with patch(__name__ + ".get_workspace") as settings:
            settings.return_value.relative_path.side_effect = roots.__getitem__
            settings.return_value.id_pattern.side_effect = {
                "release": r"R\d+", "project": r"P\d+",
            }.__getitem__
            self.assertIsNone(self.reason(changed_paths=["renamed/projects/25-cloud/plan.md",
                                                        "renamed/gaps/a.md"]))
            self.assertEqual(self.reason(changed_paths=["plans/a.md"]),
                             "changed path outside planning content")
            self.assertEqual(self.reason(changed_paths=["renamed/projects-other/a.md"]),
                             "changed path outside planning content")
            self.assertEqual(self.reason(changed_paths=[path]), "release brief patch unavailable")
            for patch_text in ("+**Kind:** Major", "+- [Plan P7](../projects/P7-new/plan.md)",
                               "+- [Plan 1](../projects/1-new/plan.md)"):
                with self.subTest(patch=patch_text):
                    self.assertIsNotNone(self.reason(changed_paths=[path], file_entries=[
                        {"filename": path, "patch": patch_text}]))
            self.assertIsNone(self.reason(changed_paths=[path], file_entries=[
                {"filename": path, "patch": "+Approach: New wording"}]))

    def test_release_zero_has_the_same_owner_guard_as_other_declared_releases(self):
        path = "releases/0.md"
        self.assertEqual(self.reason(changed_paths=[path]), "release brief patch unavailable")
        self.assertEqual(self.reason(changed_paths=[path], file_entries=[
            {"filename": path, "patch": "+**State:** Final"}]),
            "release brief changes **State:**")

    def test_draft(self):
        self.assertEqual(self.reason(draft=True), "draft pull request")

    def test_untrusted_associations(self):
        for association in ("CONTRIBUTOR", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR",
                            "NONE", "MANNEQUIN", "member", "", None):
            with self.subTest(association=association):
                self.assertIsNotNone(self.reason(author_association=association))

    def test_hold_label_is_exact(self):
        self.assertEqual(self.reason(labels=["needs-review", "hold"]), "hold label")
        self.assertIsNone(self.reason(labels=["Hold", "hold-off", "needs-review"]))

    def test_body_phrase_is_exact_and_anywhere(self):
        for body in ("Owner decision needed", "Before\nOwner decision needed: scope\nAfter"):
            self.assertEqual(self.reason(body=body), "Owner decision needed in body")
        for body in (None, "", "owner decision needed", "Owner Decision Needed"):
            self.assertIsNone(self.reason(body=body))

    def test_empty_file_list(self):
        self.assertEqual(self.reason(changed_paths=[]), "empty file list")

    def test_disallowed_paths_and_case_differences(self):
        for path in ("scripts/x.py", ".github/workflows/docs.yml", "skills/x.md",
                     "templates/x.md", "env/x", "src/x", "other.md", "plans-other/x",
                     "plans", "Plans/x", "DOCS/x", "readme.md", "Strategy.md",
                     "README.md/extra", "strategy.md.bak"):
            with self.subTest(path=path):
                self.assertIsNotNone(self.reason(changed_paths=["docs/ok.md", path]))

    def test_noncanonical_paths(self):
        for path in ("plans/../scripts/x", "plans/../docs/x", "../plans/x", "./docs/x",
                     "/docs/x", "docs//x", "docs/./x", "docs/", "", "docs\\x",
                     "docs/a/../../scripts/x", None):
            with self.subTest(path=path):
                self.assertEqual(self.reason(changed_paths=[path]), "non-canonical changed path")

    def test_rename_sources_must_also_be_planning(self):
        self.assertIsNotNone(self.reason(changed_paths=["plans/new.md", "scripts/old.py"]))
        self.assertIsNone(self.reason(changed_paths=["plans/new.md", "docs/old.md"]))

    def test_release_kind_and_state_changes_are_not_eligible(self):
        for field in ("Kind", "State"):
            for change, diff in (
                ("addition", f"+**{field}:** Final"),
                ("removal", f"-**{field}:** Draft"),
                ("change", f"-**{field}:** Draft\n+**{field}:** Final"),
            ):
                with self.subTest(field=field, change=change):
                    reason = self.reason(changed_paths=["releases/13.md"], file_entries=[{
                        "filename": "releases/13.md", "patch": f"@@ -1 +1 @@\n{diff}",
                    }])
                    self.assertEqual(reason, f"release brief changes **{field}:**")

    def test_release_included_plans_change_is_not_eligible(self):
        plan = "- [Plan 40](../plans/40-x/plan.md) — Included."
        for change, diff in (("addition", f"+{plan}"), ("removal", f"-{plan}"),
                             ("heading", "-## Included plans\n+## Plans")):
            with self.subTest(change=change):
                self.assertEqual(self.reason(changed_paths=["releases/13.md"], file_entries=[{
                    "filename": "releases/13.md", "patch": f"@@ -1 +1 @@\n{diff}",
                }]), "release brief changes ## Included plans")

    def test_release_branches_and_issues_changes_are_eligible(self):
        diff = ("+| astrid-agent | `release/14/x` | fix #5 | not yet cut | open |\n"
                "+| [#5](https://github.com/banodoco/astrid-dev/issues/5) | bug | open | release:14 |")
        self.assertIsNone(self.reason(changed_paths=["releases/14.md"], file_entries=[{
            "filename": "releases/14.md", "patch": f"@@ -1 +1 @@\n{diff}"}]))

    def test_release_approach_change_is_eligible(self):
        self.assertIsNone(self.reason(changed_paths=["releases/13.md"], file_entries=[{
            "filename": "releases/13.md",
            "patch": "@@ -1 +1 @@\n-Approach: old\n+Approach: new",
        }]))

    def test_release_brief_without_patch_is_not_eligible(self):
        for file_entries in ([], [{"filename": "releases/13.md"}],
                             [{"filename": "releases/13.md", "patch": None}]):
            with self.subTest(file_entries=file_entries):
                self.assertEqual(self.reason(changed_paths=["releases/13.md"], file_entries=file_entries),
                                 "release brief patch unavailable")

    def test_release_rename_source_patch_is_guarded(self):
        self.assertEqual(self.reason(changed_paths=["docs/new.md", "releases/13.md"], file_entries=[{
            "filename": "docs/new.md", "previous_filename": "releases/13.md",
            "patch": "@@ -1 +1 @@\n-**State:** Draft\n+**State:** Final",
        }]), "release brief changes **State:**")

    def test_hidden_line_breaks_in_release_patch_are_refused(self):
        for character in ("\r", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            for field, value in (("Kind", "major"), ("State", "Final")):
                for line in (f"+x{character}**{field}:** {value}", f"+**{field}:** {value}{character}"):
                    with self.subTest(character=repr(character), line=line):
                        self.assertEqual(self.reason(changed_paths=["releases/13.md"], file_entries=[{
                            "filename": "releases/13.md", "patch": f"@@ -1 +1 @@\n{line}",
                        }]), "release brief patch has an unusual line break")

    def test_carriage_return_in_release_patch_is_refused(self):
        self.assertEqual(self.reason(changed_paths=["releases/13.md"], file_entries=[{
            "filename": "releases/13.md",
            "patch": "@@ -1 +1 @@\n-Approach: old\r\n+Approach: new\r",
        }]), "release brief patch has an unusual line break")

    def test_empty_release_patch_is_not_eligible(self):
        self.assertEqual(self.reason(changed_paths=["releases/13.md"], file_entries=[{
            "filename": "releases/13.md", "patch": "",
        }]), "release brief patch unavailable")

    def test_rename_out_of_releases_needs_a_patch(self):
        for entry in ({"patch": ""}, {}):
            with self.subTest(entry=entry):
                self.assertEqual(self.reason(changed_paths=["plans/13.md", "releases/13.md"], file_entries=[{
                    "filename": "plans/13.md", "previous_filename": "releases/13.md",
                    "status": "renamed", **entry,
                }]), "release brief patch unavailable")

    def test_renamed_release_brief_is_not_eligible(self):
        patch = "@@ -14,1 +14,1 @@\n-An old approach line.\n+A new approach line.\n"
        for old, new in (("releases/next.md", "releases/18.md"), ("releases/17.md", "releases/18.md"),
                         ("releases/13.md", "plans/13.md")):
            with self.subTest(old=old, new=new):
                self.assertEqual(self.reason(changed_paths=[new, old], file_entries=[{
                    "filename": new, "previous_filename": old, "status": "renamed", "patch": patch,
                }]), "release brief renamed")

    def test_realistic_approach_paragraph_patch_is_eligible(self):
        patch = ("@@ -8,7 +8,7 @@ # Release 13 — Example\n"
                 " **Kind:** minor\n"
                 " **State:** Draft\n"
                 " \n"
                 " ## Approach\n"
                 "-The old paragraph describes the change.\n"
                 "+The new paragraph describes the change in more detail.\n"
                 " \n"
                 " ## Included plans\n")
        self.assertIsNone(self.reason(changed_paths=["releases/13.md"], file_entries=[{
            "filename": "releases/13.md", "patch": patch,
        }]))

    def test_markdown_horizontal_rule_lines_are_eligible(self):
        for patch in ("@@ -3,0 +4,1 @@\n+---",
                      "@@ -4,1 +3,0 @@\n----",
                      "@@ -4,3 +4,3 @@\n Intro text\n----\n+---\n Outro text"):
            with self.subTest(patch=patch):
                self.assertIsNone(self.reason(changed_paths=["releases/13.md"], file_entries=[{
                    "filename": "releases/13.md", "patch": patch,
                }]))

    def test_state_in_non_brief_release_files_is_eligible(self):
        for path in ("releases/17/briefs/green.md", "releases/12/decisions.md"):
            with self.subTest(path=path):
                self.assertIsNone(self.reason(changed_paths=[path], file_entries=[{
                    "filename": path, "patch": "@@ -1 +1 @@\n-**State:** Draft\n+**State:** Final",
                }]))


class JsonInputTests(unittest.TestCase):
    def decide(self, pages, **changes):
        pr = dict(draft=False, author_association="OWNER", labels=[], body=None,
                  changed_files=sum(len(page) for page in pages))
        pr.update(changes)
        try:
            files, paths = file_inventory(pages, pr["changed_files"])
        except ValueError as exc:
            return str(exc)
        reason = eligibility_reason(pr["draft"], pr["author_association"],
                                    [label["name"] for label in pr["labels"]],
                                    pr["body"], paths, file_entries=files)
        return reason or "eligible"

    def test_all_pages_are_inspected(self):
        first = [{"filename": f"docs/{i}.md"} for i in range(100)]
        self.assertEqual(self.decide([first, [{"filename": "plans/x.md"}]]), "eligible")
        self.assertEqual(self.decide([first, [{"filename": "scripts/x.py"}]]),
                         "changed path outside planning content")

    def test_rename_source_from_later_page_is_inspected(self):
        pages = [[{"filename": "docs/ok.md"}], [{"filename": "plans/new.md",
                  "status": "renamed", "previous_filename": "scripts/old.py"}]]
        self.assertEqual(self.decide(pages), "changed path outside planning content")
        pages[1][0]["previous_filename"] = "docs/old.md"
        self.assertEqual(self.decide(pages), "eligible")
        del pages[1][0]["previous_filename"]
        self.assertEqual(self.decide(pages), "missing rename source")

    def test_incomplete_or_duplicate_file_lists(self):
        self.assertEqual(self.decide([[{"filename": "docs/x.md"}]], changed_files=3001),
                         "incomplete file list")
        self.assertEqual(self.decide([[{"filename": "docs/x.md"}] for _ in range(2)]),
                         "incomplete file list")

    def test_empty_pages(self):
        for pages in ([], [[]]):
            self.assertEqual(self.decide(pages), "empty file list")

    def test_metadata_is_passed_to_policy(self):
        pages = [[{"filename": "README.md"}]]
        self.assertEqual(self.decide(pages, draft=True), "draft pull request")
        self.assertEqual(self.decide(pages, labels=[{"name": "hold"}]), "hold label")
        self.assertEqual(self.decide(pages, body="Owner decision needed"), "Owner decision needed in body")
        self.assertNotEqual(self.decide(pages, author_association="NONE"), "eligible")

    def test_release_patch_guard_normalizes_field_whitespace(self):
        for field, value in (("Kind", "minor"), ("State", "Final")):
            for key in (f"{field} ", f" {field}", f" \t{field} \t"):
                with self.subTest(field=field, key=key):
                    diff = (f"+**{key}:** {value}" if field == "Kind" else
                            f"-**{key}:** Draft\n+**{key}:** {value}")
                    pages = [[{"filename": "releases/14.md", "patch": f"@@ -1 +1 @@\n{diff}"}]]
                    self.assertEqual(self.decide(pages), f"release brief changes **{field}:**")

    def test_release_patch_guard_uses_files_json(self):
        changed = [[{"filename": "releases/13.md",
                     "patch": "@@ -1 +1 @@\n-**Kind:** patch\n+**Kind:** minor"}]]
        self.assertEqual(self.decide(changed), "release brief changes **Kind:**")
        approach = [[{"filename": "releases/13.md",
                      "patch": "@@ -1 +1 @@\n-Approach: old\n+Approach: new"}]]
        self.assertEqual(self.decide(approach), "eligible")
        missing_patch = [[{"filename": "releases/13.md"}]]
        self.assertEqual(self.decide(missing_patch), "release brief patch unavailable")


class AuthorTests(unittest.TestCase):
    def setUp(self):
        self.pr = {"user": {"id": 123, "login": "trusted"}, "author_association": "CONTRIBUTOR"}
        self.permission = {"user": {"id": 123, "login": "trusted"}, "permission": "admin"}

    def test_write_and_admin_allow_private_membership(self):
        for role in ("admin", "write"):
            with self.subTest(role=role):
                result = with_verified_author(self.pr, {**self.permission, "permission": role})
                self.assertIsNone(eligibility_reason(False, result["author_association"], [], "", ["docs/x.md"]))

    def test_public_read_and_none_never_grant_trust(self):
        for role in ("read", "none"):
            with self.subTest(role=role):
                pr = {**self.pr, "author_association": "OWNER"}
                result = with_verified_author(pr, {**self.permission, "permission": role})
                self.assertIsNotNone(eligibility_reason(False, result["author_association"], [], "", ["docs/x.md"]))

    def test_missing_or_mismatched_identity_and_unknown_role_fail_closed(self):
        for permission in ({}, {**self.permission, "permission": "triage"},
                           {**self.permission, "user": {"id": 999, "login": "trusted"}},
                           {**self.permission, "user": {"id": 123, "login": "other"}}):
            with self.subTest(permission=permission), self.assertRaises(ValueError):
                with_verified_author(self.pr, permission)
        with self.assertRaises(ValueError):
            with_verified_author({"user": {}}, self.permission)

    def test_other_holds_remain_enforced(self):
        result = with_verified_author(self.pr, self.permission)
        a = result["author_association"]
        self.assertEqual(eligibility_reason(True, a, [], "", ["docs/x.md"]), "draft pull request")
        self.assertEqual(eligibility_reason(False, a, ["hold"], "", ["docs/x.md"]), "hold label")
        self.assertEqual(eligibility_reason(False, a, [], "Owner decision needed", ["docs/x.md"]), "Owner decision needed in body")
        self.assertEqual(eligibility_reason(False, a, [], "", ["scripts/x.py"]), "changed path outside planning content")


if __name__ == "__main__":
    unittest.main()
