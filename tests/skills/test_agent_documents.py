"""Focused contract tests for Markdown-first role and workstream documents."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skills.empty_package import empty_package

from otto.skills import SkillConfig
from otto.skills.documents import discover_documents, parse_document, validate_documents

CONFIG = SkillConfig("astrid-dev-", Path("agent"), Path(".generated/skills"))


ROLE = """---
description: Lead bounded work and own the outcome.
skill: true
---

# Leader

## Responsibility

Own an accepted outcome.

## Authority

Follow the active run permission boundary.

## Responsibilities

Review evidence and make decisions.

## Handoff

Report accepted results and blockers.
"""

STREAM = """---
description: Plan an independently useful outcome.
skill: true
---

# Plan

## When to use

When an approved planning assignment arrives.

## Outcome

An independently verifiable plan.

## Inputs

Prior art and approved scope.

## Procedure

Investigate, choose and document the narrow route.

## Completion

A plan with evidence and task cards.
"""

REF = """---
description: Shared terms used by agents.
---

# Glossary

Terms stay defined in one place.
"""


class AgentDocumentTests(unittest.TestCase):
    def setUp(self):
        empty_package(self)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "agent").mkdir()

    def write(self, path, body):
        file = self.root / "agent" / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(body, encoding="utf-8")
        return file

    def test_inventory_snapshot_is_local_to_one_read_only_comparison(self):
        from otto.skills.documents import document_snapshot
        self.write("shared/glossary.md", REF)
        with document_snapshot():
            first = discover_documents(self.root, CONFIG)
            self.assertIs(first, discover_documents(self.root, CONFIG))
            self.assertIsNot(first, discover_documents(self.root, CONFIG, include_replaced=True))
            with document_snapshot():
                self.assertIsNot(first, discover_documents(self.root, CONFIG))
            self.assertIs(first, discover_documents(self.root, CONFIG))
        self.write("shared/glossary.md", REF.replace("# Glossary", "# Revision"))
        with document_snapshot():
            self.assertEqual(discover_documents(self.root, CONFIG)[0].title, "Revision")
        self.assertEqual(first[0].title, "Glossary")

    def test_roles_workstreams_and_references_share_one_document_format(self):
        self.write("roles/leader.md", ROLE)
        self.write("roles/leader/run.md", STREAM.replace("skill: true\n", ""))
        self.write("shared/workstreams/plan.md", STREAM)
        self.write("shared/glossary.md", REF)
        docs = discover_documents(self.root, CONFIG)
        self.assertEqual(len(docs), 4)
        self.assertEqual({doc.skill_name for doc in docs if doc.skill},
                         {"astrid-dev-leader", "astrid-dev-plan"})
        self.assertEqual({doc.kind for doc in docs}, {"role", "workstream", "reference"})
        self.assertEqual(validate_documents(self.root, CONFIG), [])

    def test_owned_and_shared_references_are_not_workstreams_or_implicit_skills(self):
        self.write("shared/workstreams/plan.md", STREAM.replace("skill: true\n", ""))
        for path in ("shared/workstreams/plan/rubric.md",
                     "shared/references/format.md", "shared/environments/host.md"):
            with self.subTest(path=path):
                document = parse_document(self.root, self.write(path, REF), CONFIG)
                self.assertEqual(document.kind, "reference")
                self.assertIsNone(document.skill_name)
        docs = discover_documents(self.root, CONFIG)
        self.assertEqual(len([doc for doc in docs if doc.kind == "workstream"]), 1)
        self.assertEqual(len([doc for doc in docs if doc.kind == "reference"]), 3)
        self.assertEqual(validate_documents(self.root, CONFIG), [])

    def test_location_does_not_determine_skill_status(self):
        path = self.write("shared/workstreams/iterate.md", STREAM.replace("skill: true\n", ""))
        self.assertIsNone(parse_document(self.root, path, CONFIG).skill_name)
        path.write_text(STREAM, encoding="utf-8")
        self.assertEqual(parse_document(self.root, path, CONFIG).skill_name, "astrid-dev-iterate")

    def test_skill_name_length_limit_accepts_53_character_stem(self):
        stem = "check-generated-workstream-and-shared-policy-discover"
        self.assertEqual(len(stem), 53)
        path = self.write(f"shared/workstreams/{stem}.md", STREAM)
        name = parse_document(self.root, path, CONFIG).skill_name
        self.assertEqual(name, f"astrid-dev-{stem}")
        self.assertEqual(len(name), 64)
        self.assertEqual(validate_documents(self.root, CONFIG), [])

    def test_skill_name_length_limit_refuses_54_character_stem(self):
        stem = "check-generated-workstream-and-shared-policy-discovery"
        self.assertEqual(len(stem), 54)
        path = self.write(f"shared/workstreams/{stem}.md", STREAM)
        message = (f"agent/shared/workstreams/{stem}.md: generated skill name "
                   f"'astrid-dev-{stem}' is 65 characters; limit is 64")
        with self.assertRaises(ValueError) as raised:
            parse_document(self.root, path, CONFIG)
        self.assertEqual(str(raised.exception), message)
        self.assertEqual(validate_documents(self.root, CONFIG), [f"agent documents: {message}"])

    def test_long_non_skill_filenames_are_accepted(self):
        stem = "check-generated-workstream-and-shared-policy-discovery"
        for flag in ("skill: false\n", ""):
            with self.subTest(flag=flag):
                path = self.write(f"shared/workstreams/{stem}.md",
                                  STREAM.replace("skill: true\n", flag))
                self.assertIsNone(parse_document(self.root, path, CONFIG).skill_name)
                self.assertEqual(validate_documents(self.root, CONFIG), [])

    def test_duplicate_skill_stems_fail_without_name_override(self):
        self.write("roles/plan.md", ROLE)
        self.write("shared/workstreams/plan.md", STREAM)
        self.assertIn("duplicate skill name astrid-dev-plan",
                      str(validate_documents(self.root, CONFIG)))

    def test_invalid_skill_value_and_manual_name_refused(self):
        file = self.write("shared/workstreams/plan.md", STREAM)
        for replacement in ("skill: yes", "skill: 1", "skill: True", "skill: astrid-dev-plan"):
            with self.subTest(replacement=replacement):
                file.write_text(STREAM.replace("skill: true", replacement), encoding="utf-8")
                self.assertIn("literal boolean", str(validate_documents(self.root, CONFIG)))
        file.write_text(STREAM.replace("skill: true", "name: astrid-dev-plan"), encoding="utf-8")
        self.assertIn("only description", str(validate_documents(self.root, CONFIG)))

    def test_missing_description_and_invalid_filename_fail(self):
        file = self.write("shared/workstreams/plan.md", STREAM)
        file.write_text(STREAM.replace("description: Plan an independently useful outcome.\n", ""), encoding="utf-8")
        self.assertIn("description", str(validate_documents(self.root, CONFIG)))
        file.unlink()
        self.write("shared/workstreams/NotPlan.md", STREAM)
        self.assertIn("lowercase kebab-case", str(validate_documents(self.root, CONFIG)))

    def test_missing_or_empty_procedure_is_refused(self):
        file = self.write("shared/workstreams/plan.md", STREAM)
        file.write_text(STREAM.replace("## Procedure", "## Method"), encoding="utf-8")
        self.assertIn("## Procedure", str(validate_documents(self.root, CONFIG)))
        file.write_text(STREAM.replace("Investigate, choose and document the narrow route.", ""), encoding="utf-8")
        self.assertIn("must contain actual instructions", str(validate_documents(self.root, CONFIG)))

    def test_orphan_role_workstream_is_refused(self):
        self.write("roles/leader/run.md", STREAM)
        self.assertIn("has no definition", str(validate_documents(self.root, CONFIG)))

    def test_parse_document_accepts_symlinked_checkout_root(self):
        # macOS commonly spells its temporary root /var while resolve() uses /private/var.
        # A deliberate local alias reproduces the differing spellings on Linux CI too.
        document = self.write("roles/leader.md", ROLE)
        checkout_alias = self.root / "checkout-alias"
        checkout_alias.symlink_to(self.root, target_is_directory=True)
        parsed = parse_document(checkout_alias, checkout_alias / "agent/roles/leader.md", CONFIG)
        self.assertEqual(parsed.relative, Path("roles/leader.md"))
        self.assertEqual(parsed.path, document.resolve())

    def test_dangling_agent_directory_symlink_is_not_an_empty_document_tree(self):
        # Lexical existence is false for dangling symlinks, but this is a refusal,
        # not permission to retire previously generated packages.
        (self.root / "agent").rmdir()
        (self.root / "agent").symlink_to(self.root / "missing-agent", target_is_directory=True)
        problems = validate_documents(self.root, CONFIG)
        self.assertTrue(any("real directory" in issue for issue in problems), problems)

    def test_fixture_workstream_extension_adds_one_skill_without_removing_any(self):
        self.write("roles/leader.md", ROLE)
        self.write("shared/workstreams/plan.md", STREAM)
        self.write("shared/glossary.md", REF)
        before = discover_documents(self.root, CONFIG)
        before_skills = {doc.skill_name for doc in before if doc.skill}
        self.assertEqual(validate_documents(self.root, CONFIG), [])
        self.write("shared/workstreams/extension-probe.md",
                   STREAM.replace("# Plan\n", "# Extension probe\n"))
        after = discover_documents(self.root, CONFIG)
        after_skills = {doc.skill_name for doc in after if doc.skill}
        self.assertEqual(len(after), len(before) + 1)
        self.assertEqual(after_skills, before_skills | {"astrid-dev-extension-probe"})
        self.assertEqual(validate_documents(self.root, CONFIG), [])

    def test_reject_source_symlink(self):
        original = self.write("shared/workstreams/plan.md", STREAM)
        link = self.root / "agent/shared/workstreams/other.md"
        link.symlink_to(original)
        self.assertIn("not a symlink", str(validate_documents(self.root, CONFIG)))


    def test_canonical_agent_source_root_and_skill_prefix_are_stable(self):
        self.assertEqual(CONFIG.source_root.as_posix(), "agent")
        self.assertEqual(CONFIG.namespace, "astrid-dev-")
        path = self.write("roles/leader.md", ROLE)
        document = parse_document(self.root, path, CONFIG)
        self.assertEqual(document.relative, Path("roles/leader.md"))
        self.assertEqual(document.skill_name, "astrid-dev-leader")

    def test_invalid_descriptions_and_missing_title_are_refused(self):
        original = "description: Plan an independently useful outcome."
        file = self.write("shared/workstreams/plan.md", STREAM)
        for description in ("", "No terminal punctuation", "x" * 240 + ".",
                            "\tLeading tab.", "Trailing space. ", "A [linked] sentence.",
                            "A | table.", "A\ttab.", "First line.\n  Second line."):
            with self.subTest(description=description):
                file.write_text(STREAM.replace(original, "description: " + description), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "description|frontmatter"):
                    parse_document(self.root, file, CONFIG)
        for description, reason in (("A <b> sentence.", "contains forbidden character '<'"),
                                    ("A >b< sentence.", "contains forbidden character '>'"),
                                    ("x" * 240 + ".", "exceeds 240 characters")):
            with self.subTest(description=description, reason=reason):
                file.write_text(STREAM.replace(original, "description: " + description), encoding="utf-8")
                with self.assertRaises(ValueError) as raised:
                    parse_document(self.root, file, CONFIG)
                self.assertEqual(
                    str(raised.exception),
                    "agent/shared/workstreams/plan.md: description must be one plain-text "
                    f"sentence of at most 240 characters ({reason})",
                )
        file.write_text(STREAM.replace("# Plan\n", "Plan\n", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "nonempty # title"):
            parse_document(self.root, file, CONFIG)

    def test_required_role_and_workstream_sections_are_unique_even_after_paragraphs(self):
        for path, original, heading in (("roles/leader.md", ROLE, "Authority"),
                                        ("shared/workstreams/plan.md", STREAM, "Outcome")):
            with self.subTest(path=path):
                file = self.write(path, original + f"\nExtra paragraph.\n\n## {heading}\n\nAnother instruction.\n")
                with self.assertRaisesRegex(ValueError, "exactly one"):
                    parse_document(self.root, file, CONFIG)
                for fence in ("```", "~~~"):
                    file.write_text(original + f"\n{fence}\n## {heading}\nExample only.\n{fence}\n", encoding="utf-8")
                    self.assertEqual(parse_document(self.root, file, CONFIG).title,
                                     "Leader" if path.startswith("roles/") else "Plan")

    def test_required_sections_cannot_be_missing_out_of_order_or_empty(self):
        from otto.markdown import section
        cases = (("roles/leader.md", ROLE, ("Responsibility", "Authority", "Responsibilities", "Handoff")),
                 ("shared/workstreams/plan.md", STREAM, ("When to use", "Outcome", "Inputs", "Procedure", "Completion")))
        for path, original, headings in cases:
            file = self.write(path, original)
            for heading in headings:
                for bad in (original.replace(f"## {heading}\n", f"## Missing {heading}\n", 1),
                            original.replace(section(original, heading), "", 1)):
                    with self.subTest(path=path, heading=heading, bad=bad):
                        file.write_text(bad, encoding="utf-8")
                        with self.assertRaisesRegex(ValueError, "missing or out-of-order|actual instructions"):
                            parse_document(self.root, file, CONFIG)
            first, second = headings[:2]
            swapped = original.replace(f"## {first}\n", "## Temporary\n", 1)
            swapped = swapped.replace(f"## {second}\n", f"## {first}\n", 1).replace("## Temporary\n", f"## {second}\n", 1)
            file.write_text(swapped, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "out-of-order"):
                parse_document(self.root, file, CONFIG)

    def test_required_workstream_sections_keep_the_legacy_substance_minimum(self):
        from otto.markdown import section
        file = self.write("shared/workstreams/plan.md", STREAM)
        for heading in ("When to use", "Outcome", "Inputs", "Procedure", "Completion"):
            for value in ("short", "TBD", "TODO", "12345678901"):
                with self.subTest(heading=heading, value=value):
                    file.write_text(STREAM.replace(section(STREAM, heading), value, 1), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "substantive instructions"):
                        parse_document(self.root, file, CONFIG)
            file.write_text(STREAM.replace(section(STREAM, heading), "123456789012", 1), encoding="utf-8")
            self.assertEqual(parse_document(self.root, file, CONFIG).kind, "workstream")

    def test_duplicate_titles_under_one_role_are_refused_without_a_skill_flag(self):
        self.write("roles/leader.md", ROLE)
        first = STREAM.replace("skill: true\n", "").replace("# Plan\n", "# same title\n")
        self.write("roles/leader/first.md", first)
        second = self.write("roles/leader/second.md", first.replace("# same title\n", "# Same title\n"))
        self.assertIn("duplicate workstream title", str(validate_documents(self.root, CONFIG)))
        second.unlink()
        self.write("roles/manager.md", ROLE.replace("skill: true\n", ""))
        self.write("roles/manager/second.md", first)
        self.write("roles/leader/setup/README.md", REF.replace("# Glossary", "# Same title"))
        self.assertEqual(validate_documents(self.root, CONFIG), [])
        self.assertEqual(len([doc for doc in discover_documents(self.root, CONFIG) if doc.kind == "workstream"]), 2)

    def test_routing_table_detection_ignores_fences_role_routes_and_mode_tables(self):
        from otto.skills.documents import routing_table_headers
        table = "| Route | Work | Claude | Codex |\n| --- | --- | --- | --- |\n| N | Work | First | Second |\n"
        self.assertEqual(len(routing_table_headers(table)), 1)
        for fence in ("```", "~~~", "````"):
            with self.subTest(fence=fence):
                self.assertEqual(routing_table_headers(fence + "markdown\n" + table + fence + "\n"), ())
        self.assertEqual(routing_table_headers(
            "| Route | The manager's own work |\n| --- | --- |\n| X | Decisions |\n\n"
            "| Route | ChatGPT mode |\n| --- | --- |\n| X | Extra High |\n"), ())
        self.assertEqual(len(routing_table_headers(
            "Route | Model family\n:--- | ---:\nS | A chosen family\n")), 1)
        self.assertEqual(len(routing_table_headers(
            "| **Route** | `Claude` | Codex |\n| - | :-: | -: |\n| S | First | Second |\n")), 1)




    def test_guidance_roles_workstreams_and_references(self):
        config = SkillConfig("otto-", Path("guidance"), Path(".generated/skills"))
        sources = {
            "roles/leader.md": ROLE,
            "workstreams/plan.md": STREAM,
            "workstreams/review.md": STREAM.replace("skill: true\n", ""),
            "glossary.md": REF,
            "other/notes.md": REF,
        }
        for relative, content in sources.items():
            file = self.root / config.source_root / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
        docs = {doc.relative.as_posix(): doc for doc in discover_documents(self.root, config)}
        self.assertEqual({path: doc.kind for path, doc in docs.items()}, {
            "roles/leader.md": "role",
            "workstreams/plan.md": "workstream",
            "workstreams/review.md": "workstream",
            "glossary.md": "reference",
            "other/notes.md": "reference",
        })
        self.assertEqual({doc.skill_name for doc in docs.values() if doc.skill},
                         {"otto-leader", "otto-plan"})
        self.assertEqual(validate_documents(self.root, config), [])

    def test_guidance_malformed_workstreams_use_existing_checks_even_without_skill(self):
        config = SkillConfig("otto-", Path("guidance"), Path(".generated/skills"))
        path = self.root / config.source_root / "workstreams" / "plan.md"
        path.parent.mkdir(parents=True)
        for flag in ("skill: true\n", ""):
            original = STREAM.replace("skill: true\n", flag)
            for malformed, expected in (
                (original.replace("## Procedure", "## Method"), "missing or out-of-order"),
                (original.replace("## Inputs", "## Temporary", 1)
                         .replace("## Outcome", "## Inputs", 1)
                         .replace("## Temporary", "## Outcome", 1), "out-of-order"),
                (original.replace("Investigate, choose and document the narrow route.", ""),
                 "must contain actual instructions"),
                (original.replace("Investigate, choose and document the narrow route.", "TODO"),
                 "substantive instructions"),
            ):
                with self.subTest(flag=flag, expected=expected):
                    path.write_text(malformed, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, expected):
                        parse_document(self.root, path, config)
                    self.assertIn(expected, str(validate_documents(self.root, config)))

    def test_guidance_layout_does_not_reclassify_other_source_roots(self):
        path = self.write("workstreams/notes.md", REF)
        self.assertEqual(parse_document(self.root, path, CONFIG).kind, "reference")
        config = SkillConfig("otto-", Path("guidance"), Path(".generated/skills"))
        nested = self.root / config.source_root / "workstreams" / "archive" / "notes.md"
        nested.parent.mkdir(parents=True)
        nested.write_text(REF, encoding="utf-8")
        self.assertEqual(parse_document(self.root, nested, config).kind, "reference")


if __name__ == "__main__":
    unittest.main()
