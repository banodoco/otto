"""P3-FT1: an undeclared role falls back to the declared default, the brief's
escalation recipient and board-read rule derive from declared data."""
from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

from otto.runtime import brief as brief_mod
from otto.runtime import context as context_mod

from tests.test_runtime_extract import DEV_ROUTING, TASKS_HEADER

STALE = "to: chairman"


def _render(role: str = "worker", **extra) -> dict:
    return brief_mod.render_brief(
        role=role, project="p-alpha", task="C1",
        tasks_text=TASKS_HEADER + "| C1 | N | — | do it | proof | [ ] |\n",
        routing_path=DEV_ROUTING, **extra)


class UndeclaredRoleFallback(unittest.TestCase):
    def test_an_undeclared_role_takes_the_declared_default_prose(self) -> None:
        default = context_mod.ROLE_LADDER[context_mod.DEFAULT_BRIEF_ROLE]
        self.assertTrue(default.prose)
        for role in ("qualifier", "facilitator"):
            prose = context_mod.fallback_role_prose(role)
            self.assertEqual(prose, default.prose, role)
            self.assertNotEqual(prose, context_mod.ROLE_LADDER["lead"].prose, role)

    def test_a_declared_role_keeps_its_own_prose(self) -> None:
        self.assertEqual(context_mod.fallback_role_prose("reviewer"),
                         context_mod.ROLE_LADDER["reviewer"].prose)


class EscalationFollowsDeclaredData(unittest.TestCase):
    def _other_vocabulary(self, tmp: str):
        pack = Path(tmp) / "acme"
        pack.mkdir()
        (pack / "pack.toml").write_text(textwrap.dedent("""\
            version = 1
            id = "acme"
            name = "Acme"
            applies_to = "*"

            [[contributes.role_ladder]]
            id = "chairman"
            prose = "# Role: chairman\\n"

            [[contributes.role_ladder]]
            id = "steward"
            escalation = true
            prose = "# Role: steward\\n"
            """), encoding="utf-8")
        return context_mod.declared_role_ladder(pack)

    def test_the_default_vocabulary_escalates_to_the_declared_role(self) -> None:
        self.assertEqual(context_mod.escalation_role(), "chairman")
        contract = _render()["layers"]["contract"]
        self.assertIn("escalation upward (`to: chairman`) naming", contract)

    def test_another_vocabulary_renders_its_own_target_and_no_stale_address(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ladder = self._other_vocabulary(tmp)
        with patch.dict(context_mod.__dict__, {"ROLE_LADDER": ladder}):
            rendered = _render()
        self.assertTrue(rendered["ok"], rendered.get("reasons"))
        self.assertIn("escalation upward (`to: steward`) naming", rendered["brief"])
        self.assertNotIn(STALE, rendered["brief"])

    def test_a_vocabulary_marking_no_recipient_names_none(self) -> None:
        ladder = {role: entry for role, entry in context_mod.ROLE_LADDER.items()
                  if not entry.escalation}
        with patch.dict(context_mod.__dict__, {"ROLE_LADDER": ladder}):
            rendered = _render()
        self.assertIn("`TOOL-FAULT` escalation upward naming", rendered["brief"])
        self.assertNotIn(STALE, rendered["brief"])


class BoardReadHasOneAnswer(unittest.TestCase):
    OVERRIDE = "acme-board show {ref} --last 9"

    def test_the_default_rule_keeps_its_shipped_bytes(self) -> None:
        contract = _render()["layers"]["contract"]
        self.assertIn(
            "**Board reading:** `otto board read --repo <owner/repo> --issue <N> --run <run> "
            "--to <role> --tail <K>` (or `relay-cli board read <owner/repo#N> --tail <K>`) — "
            "never a raw `gh api …?per_page=10` read.", contract)

    def test_an_override_is_the_only_board_read_in_the_brief(self) -> None:
        rendered = _render(board="o/r#7", commands={"board_read": self.OVERRIDE})
        brief = rendered["brief"]
        self.assertIn("`acme-board show o/r#7 --last 9`", rendered["layers"]["contract"])
        self.assertIn("`acme-board show o/r#7 --last 9`", rendered["layers"]["envelope"])
        self.assertNotIn("otto board read", brief)
        self.assertNotIn("relay-cli board read", brief)

    def test_tool_rules_are_importable_under_the_new_name(self) -> None:
        import otto.runtime as runtime
        self.assertIs(runtime.TOOL_RULES, brief_mod.TOOL_RULES)
        self.assertFalse(hasattr(runtime, "CANONICAL_TOOLS"))
        self.assertFalse(hasattr(brief_mod, "CANONICAL_TOOLS"))
        self.assertEqual(len(brief_mod.TOOL_RULES), 5)


if __name__ == "__main__":
    unittest.main()
