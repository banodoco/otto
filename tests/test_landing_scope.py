"""MR-3: repo-qualified landing scope.

A card declares, per repository, the paths its pull request may touch. The
proof is exercised in both directions: a change whose paths match its
declaration in every repository passes, and a path outside the declaration in
any one repository is refused at its line, naming the repository. Every
fail-closed case is proved too, since an unprovable path must never pass.
"""
import unittest

from otto.landing_scope import (ScopeError, matches_scope, prove_scope,
                                resolve_changes, resolve_scope)


class MatchesScopeTests(unittest.TestCase):
    def test_a_declared_pattern_matches_its_path_and_nothing_else(self):
        self.assertEqual(matches_scope("otto/chunks.py", ("otto/**",)), "otto/**")
        self.assertEqual(matches_scope("TASKS.md", ("TASKS.md",)), "TASKS.md")
        self.assertIsNone(matches_scope("otto/chunks.py", ("src/**",)))
        self.assertIsNone(matches_scope("src/app.py", ()))

    def test_matching_is_root_anchored_and_component_wise(self):
        self.assertIsNone(matches_scope("nested/src/app.py", ("src/*.py",)))
        self.assertEqual(matches_scope("src/deep/app.py", ("src/**",)), "src/**")
        self.assertEqual(matches_scope("src/app.py", ("src/*.py",)), "src/*.py")

    def test_a_blank_path_matches_nothing(self):
        for value in ("", "   ", None, 7):
            with self.subTest(value=value):
                self.assertIsNone(matches_scope(value, ("**",)))


class ResolveTests(unittest.TestCase):
    def test_a_scope_normalises_to_a_repo_keyed_mapping(self):
        self.assertEqual(resolve_scope({"banodoco/otto": [" otto/** ", "tests/**"]}),
                         {"banodoco/otto": ("otto/**", "tests/**")})
        self.assertEqual(resolve_changes({"banodoco/otto": ["otto/chunks.py"]}),
                         {"banodoco/otto": ("otto/chunks.py",)})

    def test_an_empty_declaration_or_diff_resolves_to_an_empty_mapping(self):
        self.assertEqual(resolve_scope({}), {})
        self.assertEqual(resolve_changes({}), {})

    def test_malformed_input_raises(self):
        for label, value in (("not a mapping", ["otto/**"]),
                             ("none", None),
                             ("blank repository", {"": ["a"]}),
                             ("non-string repository", {7: ["a"]}),
                             ("paths not a list", {"banodoco/otto": "a"}),
                             ("blank path", {"banodoco/otto": [""]}),
                             ("non-string path", {"banodoco/otto": [7]}),
                             ("repeated path", {"banodoco/otto": ["a", "a"]})):
            with self.subTest(case=label):
                for resolve in (resolve_scope, resolve_changes):
                    with self.assertRaises(ScopeError):
                        resolve(value)


class ProveScopeTests(unittest.TestCase):
    DECLARED = {"banodoco/otto": ("otto/**", "tests/test_chunks.py"),
                "banodoco/astrid-dev": ("scripts/**",)}

    def test_a_change_inside_its_declaration_in_every_repository_passes(self):
        result = prove_scope(self.DECLARED,
                             {"banodoco/otto": ("otto/chunks.py", "tests/test_chunks.py"),
                              "banodoco/astrid-dev": ("scripts/dev.py",)})
        self.assertTrue(result["in_scope"])
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["refusals"], [])
        self.assertEqual(result["changed_repos"], ["banodoco/astrid-dev", "banodoco/otto"])

    def test_a_path_outside_the_declaration_in_one_repository_is_refused_at_its_line(self):
        result = prove_scope(self.DECLARED,
                             {"banodoco/otto": ("otto/chunks.py", "docs/contract.md"),
                              "banodoco/astrid-dev": ("scripts/dev.py",)})
        self.assertFalse(result["in_scope"])
        self.assertEqual([refusal["repo"] for refusal in result["refusals"]], ["banodoco/otto"])
        refusal, = result["refusals"]
        self.assertEqual(refusal["path"], "docs/contract.md")
        self.assertEqual(refusal["line"], 2)
        self.assertIn("banodoco/otto", result["reasons"][0])
        self.assertIn("docs/contract.md", result["reasons"][0])

    def test_a_path_permitted_in_one_repository_does_not_pass_in_another(self):
        inside = prove_scope(self.DECLARED, {"banodoco/astrid-dev": ("scripts/dev.py",)})
        self.assertTrue(inside["in_scope"])
        flattened = prove_scope(self.DECLARED, {"banodoco/otto": ("scripts/dev.py",)})
        self.assertFalse(flattened["in_scope"])
        self.assertIn("banodoco/otto", flattened["reasons"][0])
        self.assertIn("scripts/dev.py", flattened["reasons"][0])

    def test_a_change_in_an_undeclared_repository_is_refused(self):
        result = prove_scope(self.DECLARED, {"banodoco/other": ("src/app.py",)})
        self.assertFalse(result["in_scope"])
        self.assertIn("does not declare", result["reasons"][0])
        self.assertIn("banodoco/other", result["reasons"][0])

    def test_a_declared_repository_with_no_change_is_not_a_refusal(self):
        result = prove_scope(self.DECLARED, {"banodoco/otto": ("otto/chunks.py",)})
        self.assertTrue(result["in_scope"])
        self.assertEqual(result["declared_repos"], ["banodoco/astrid-dev", "banodoco/otto"])

    def test_several_out_of_scope_paths_are_each_refused_in_repository_order(self):
        result = prove_scope(self.DECLARED,
                             {"banodoco/otto": ("docs/a.md", "docs/b.md"),
                              "banodoco/astrid-dev": ("README.md",)})
        self.assertEqual([(refusal["repo"], refusal["path"], refusal["line"])
                          for refusal in result["refusals"]],
                         [("banodoco/astrid-dev", "README.md", 1),
                          ("banodoco/otto", "docs/a.md", 1),
                          ("banodoco/otto", "docs/b.md", 2)])

    def test_an_empty_or_unreadable_diff_cannot_be_proved(self):
        for label, changed in (("empty mapping", {}),
                               ("every repository empty", {"banodoco/otto": ()}),
                               ("diff not a mapping", "otto/chunks.py")):
            with self.subTest(case=label):
                result = prove_scope(self.DECLARED, changed)
                self.assertFalse(result["in_scope"], result)
                self.assertTrue(result["reasons"])

    def test_an_unreadable_declaration_proves_nothing(self):
        for label, declared in (("declaration not a mapping", ["otto/**"]),
                                ("blank repository", {"": ("otto/**",)}),
                                ("declaration is none", None)):
            with self.subTest(case=label):
                result = prove_scope(declared, {"banodoco/otto": ("otto/chunks.py",)})
                self.assertFalse(result["in_scope"], result)
                self.assertEqual(result["refusals"], [])
                self.assertTrue(result["reasons"])

    def test_the_result_carries_its_normalised_provenance(self):
        result = prove_scope(self.DECLARED, {"banodoco/otto": ("otto/chunks.py",)})
        self.assertEqual(result["declared"], self.DECLARED)
        self.assertEqual(result["changed"], {"banodoco/otto": ("otto/chunks.py",)})


if __name__ == "__main__":
    unittest.main()
