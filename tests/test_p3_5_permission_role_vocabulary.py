"""P3-5: the trusted role vocabulary handoff — an alternative ladder resolves.

``otto/permissions.py``'s role hierarchy moved under the SP custody handoff: the
ledger now reads its actors against a :class:`RoleVocabulary` instead of a single
hardcoded tuple, so an organisation that names its roles differently resolves
correctly. The handoff is deliberately **not** a pack contribution:

* ``tests/test_strata_dag.py`` classifies ``otto/permissions.py`` ``workspace``, so
  the *authorization* vocabulary is not Core — but it is not selectable either.
  A selectable pack must never redefine who is authorized, and
  :meth:`HandoffIsNotAPackContribution` proves by construction that a pack cannot:
  the module reads no pack loader, and ``RoleVocabulary`` has no field for the
  precedence order, the gates or the fallback.
* The shipped vocabulary and the four ``owner_only`` gates stay **trusted and
  unchanged**: :data:`DEFAULT_ROLES`, :data:`SHIPPED_VOCABULARY`, ``PRECEDENCE``,
  ``GATES`` and the packaged ledger are module facts.
* Renaming the ladder renames the actors and nothing else: an alternative
  vocabulary resolves with the same decision order, the same self-resolution and
  the same guards, and no actor — whatever its rank — can widen its own authority
  through a write.
"""
from __future__ import annotations

import ast
import textwrap
import unittest
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path

from otto.permissions import (ANY, ASK_CHAIRMAN, ASK_LEAD, DECISIONS, DEFAULT_ASK_LEVEL,
                              DEFAULT_DECISIONS, DEFAULT_ROLES, DENY, GATES, GATE_GLOBS, GO,
                              INTERRUPT, OWNER_ONLY, PRECEDENCE, ROLES, SHIPPED_VOCABULARY,
                              SILENT, MutationRequest, PermissionError, RoleVocabulary,
                              mutate, owner_only_gates, packaged_permissions,
                              parse_permissions, who_decides_what)

REPO = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)

#: An organisation that names its ladder differently: apprentice < journeyer <
#: foreman < steward < principal. Same shape, different names.
CRAFT = RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                       ask_level={ASK_LEAD: "foreman", ASK_CHAIRMAN: "steward"})


def ladder_text(vocabulary: RoleVocabulary) -> str:
    """The same ledger shape, spelled in one vocabulary's own role names.

    The lowest role gets a broad ``go`` and must ask its foreman-analogue to
    merge; a middle role is asked to merge as well (so its own level resolves
    it), carries a stricter ``ask_chairman`` rule on publication (so removing it
    would widen) and a wildcard ``owner_only`` gate on security.
    """
    head = vocabulary.roles[0]
    asker = vocabulary.roles[len(vocabulary.roles) // 2]
    return textwrap.dedent(f"""\
        schema = 1
        default = "ask_lead"

        [[rules]]
        id = "head-core"
        actor = "{head}"
        action = "*"
        decision = "go"
        notify = "silent"

        [[rules]]
        id = "head-merge"
        actor = "{head}"
        action = "repo.pr.merge"
        decision = "ask_lead"
        notify = "silent"

        [[rules]]
        id = "asker-merge"
        actor = "{asker}"
        action = "repo.pr.merge"
        decision = "ask_lead"
        notify = "silent"

        [[rules]]
        id = "asker-publication"
        actor = "{asker}"
        action = "publication.*"
        decision = "ask_chairman"
        notify = "silent"

        [[rules]]
        id = "gate-security"
        actor = "*"
        action = "security.*"
        decision = "owner_only"
        notify = "interrupt"
        """)


def gates_text() -> str:
    """The four gates, on wildcard actors, so any vocabulary can read them."""
    rows = ["schema = 1", 'default = "ask_lead"', ""]
    for index, (_label, globs) in enumerate(GATES):
        for glob in globs:
            rows += ["[[rules]]", f'id = "gate-{index}-{glob.split(".")[0]}"',
                     f'actor = "{ANY}"', f'action = "{glob}"',
                     f'decision = "{OWNER_ONLY}"', f'notify = "{INTERRUPT}"', ""]
    return "\n".join(rows)


class AlternativeVocabularyResolves(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = parse_permissions(_as_table(ladder_text(CRAFT)), vocabulary=CRAFT)

    def test_the_declared_actors_are_the_vocabularys_own_names(self) -> None:
        self.assertEqual({rule.actor for rule in self.ledger.rules if rule.actor != ANY},
                         {"apprentice", "foreman"})
        self.assertIs(self.ledger.vocabulary, CRAFT)

    def test_the_shipped_actor_names_are_refused_by_an_alternative_ladder(self) -> None:
        with self.assertRaises(PermissionError) as caught:
            parse_permissions({"schema": 1, "default": ASK_LEAD,
                               "rules": [{"id": "w", "actor": "worker", "action": "*",
                                          "decision": GO, "notify": SILENT}]},
                              vocabulary=CRAFT)
        self.assertIn("apprentice, journeyer, foreman, steward, principal", str(caught.exception))

    def test_resolution_follows_the_ladder_strictest_first(self) -> None:
        self.assertEqual(self.ledger.resolve("apprentice", "board.post").decision, GO)
        self.assertEqual(self.ledger.resolve("apprentice", "repo.pr.merge").decision, ASK_LEAD)
        # A gate is ``owner_only`` for everyone but the role holding custody.
        self.assertEqual(self.ledger.resolve("apprentice", "security.iam").decision, OWNER_ONLY)
        self.assertEqual(self.ledger.resolve("principal", "security.iam").decision, GO)
        self.assertEqual(self.ledger.resolve("principal", "security.iam").notify, SILENT)

    def test_an_ask_addressed_to_the_actors_own_level_is_not_an_escalation(self) -> None:
        # ``repo.pr.merge`` asks the foreman; the foreman resolves it itself.
        self.assertEqual(self.ledger.resolve("foreman", "repo.pr.merge").decision, GO)
        self.assertEqual(self.ledger.resolve("foreman", "repo.pr.merge").outcome, "ACT+FLAG")

    def test_an_undeclared_actor_is_refused(self) -> None:
        with self.assertRaises(PermissionError):
            self.ledger.resolve("owner", "board.post")  # the shipped top role, not this one

    def test_who_decides_what_lists_the_declared_ladder(self) -> None:
        rendered = who_decides_what(self.ledger)
        for role in CRAFT.roles:
            self.assertIn(f"| `{role}` |", rendered)


class PrecedenceAndGatesAreUnchanged(unittest.TestCase):
    def test_the_decision_order_is_a_module_constant(self) -> None:
        self.assertEqual(PRECEDENCE, {DENY: 4, OWNER_ONLY: 3, ASK_CHAIRMAN: 2, ASK_LEAD: 1,
                                      GO: 0})
        self.assertEqual(DECISIONS, (GO, ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY))
        self.assertEqual(DEFAULT_DECISIONS, (ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY))
        self.assertNotIn(GO, DEFAULT_DECISIONS)

    def test_the_shipped_vocabulary_is_trusted_and_unmoved(self) -> None:
        self.assertEqual(DEFAULT_ROLES, ROLES)
        self.assertEqual(SHIPPED_VOCABULARY.roles, ("worker", "orchestrator", "lead",
                                                    "chairman", "owner"))
        self.assertEqual(SHIPPED_VOCABULARY.ask_level, DEFAULT_ASK_LEVEL)
        self.assertEqual(SHIPPED_VOCABULARY.owner, "owner")
        ledger = packaged_permissions()
        self.assertIs(ledger.vocabulary, SHIPPED_VOCABULARY)
        # An unenrolled workspace's resolution is byte-identical to before.
        self.assertEqual(ledger.resolve("worker", "board.post").decision, GO)
        self.assertEqual(ledger.resolve("worker", "repo.pr.merge").decision, ASK_LEAD)

    def test_the_four_owner_only_gates_are_identical_in_both_vocabularies(self) -> None:
        shipped = owner_only_gates(parse_permissions(_as_table(gates_text())))
        alternative = owner_only_gates(parse_permissions(_as_table(gates_text()),
                                                         vocabulary=CRAFT))
        self.assertEqual(shipped, alternative)
        self.assertEqual(set(shipped), set(GATE_GLOBS))
        self.assertEqual(len(GATES), 4)

    def test_the_shipped_defaults_parse_unchanged_without_a_vocabulary(self) -> None:
        self.assertEqual(parse_permissions(_as_table(ladder_text(SHIPPED_VOCABULARY))).vocabulary,
                         SHIPPED_VOCABULARY)


class AnActorCannotWidenItsOwnAuthority(unittest.TestCase):
    """The guards rank through the ledger's own vocabulary, never a name."""

    def setUp(self) -> None:
        self.ledger = parse_permissions(_as_table(ladder_text(CRAFT)), vocabulary=CRAFT)

    def test_a_lower_role_may_not_write_a_rule_for_a_higher_one(self) -> None:
        request = MutationRequest(kind="grant", rule_id="p1", actor="steward",
                                  action="board.post", decision=GO, notify=SILENT)
        with self.assertRaises(PermissionError) as caught:
            mutate(self.ledger, request, by="apprentice", at=NOW)
        self.assertIn("higher role 'steward'", str(caught.exception))

    def test_a_write_may_not_loosen_an_owner_only_gate(self) -> None:
        request = MutationRequest(kind="grant", rule_id="p2", actor="apprentice",
                                  action="security.*", decision=GO, notify=SILENT)
        with self.assertRaises(PermissionError):
            mutate(self.ledger, request, by="apprentice", at=NOW)

    def test_a_write_may_not_widen_the_writers_own_answer(self) -> None:
        # Removing the foreman-analogue's ``ask_chairman`` rule would drop it to
        # the declared fallback, i.e. widen its own answer.
        request = MutationRequest(kind="revoke", rule_id="asker-publication")
        with self.assertRaises(PermissionError) as caught:
            mutate(self.ledger, request, by="foreman", at=NOW)
        self.assertIn("may only ever narrow", str(caught.exception))

    def test_only_the_custody_role_may_move_a_trusted_ref_or_raise_a_ceiling(self) -> None:
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="p3", actor="apprentice",
                                   action="*", decision=GO, notify=SILENT,
                                   trusted_ref="origin/main"),
                   by="steward", at=NOW)
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="p4", actor="apprentice",
                                   action="*", decision=GO, notify=SILENT, ceiling=99),
                   by="apprentice", at=NOW)

    def test_a_custody_role_is_named_by_position_never_by_the_word_owner(self) -> None:
        self.assertEqual(CRAFT.owner, "principal")
        self.assertEqual(CRAFT.rank_of("principal"), len(CRAFT.roles) - 1)
        self.assertEqual(CRAFT.rank_of("outsider"), -1)  # never above the lowest


class HandoffIsNotAPackContribution(unittest.TestCase):
    """A selectable pack cannot redefine authorization."""

    def test_permissions_reads_no_pack_loader(self) -> None:
        tree = ast.parse((REPO / "otto/permissions.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(("." * node.level) + (node.module or ""))
        offenders = sorted(name for name in imported
                           if "pack_manifest" in name or "inventory" in name
                           or "packs" in name)
        self.assertEqual(offenders, [])

    def test_a_vocabulary_cannot_restate_the_policy(self) -> None:
        """Only the ladder is a field: precedence, gates and the fallback are not."""
        self.assertEqual({item.name for item in fields(RoleVocabulary)},
                         {"roles", "ask_level"})
        with self.assertRaises(TypeError):
            RoleVocabulary(roles=("a", "b"), ask_level={ASK_LEAD: "b"}, default=DENY)

    def test_a_vocabulary_must_name_every_escalation_target(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("a", "b"), ask_level={ASK_LEAD: "b"})
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("a", "b"), ask_level={ASK_LEAD: "b", ASK_CHAIRMAN: "c"})
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("a", "a"), ask_level={ASK_LEAD: "a", ASK_CHAIRMAN: "a"})

    def test_a_vocabulary_may_not_be_empty_or_use_the_wildcard(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=(), ask_level={})
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=(ANY, "b"), ask_level={ASK_LEAD: "b", ASK_CHAIRMAN: "b"})


def _as_table(text: str) -> dict:
    import tomllib

    return tomllib.loads(text)


if __name__ == "__main__":
    unittest.main()
