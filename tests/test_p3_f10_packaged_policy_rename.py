"""P3-F10: the **same** packaged policy resolves under a trusted one-to-one rename.

RS3 finding #10: ``packaged_permissions(vocabulary=CRAFT)`` used to hand the
packaged text's literal ``worker``/``orchestrator``/... actors to ``_rule``,
which rejected them as outside ``CRAFT`` - so only a separately authored ledger
was ever exercised under a rename. ``verify_fences`` compared against the default
vocabulary with a literal ``worker``, and ``apply_mutation_text`` reparsed with
defaults. And ``RoleVocabulary`` checked only membership, so an arbitrary
(reordered or collapsed) escalation mapping was accepted as if it were a rename.

This module proves the fix end to end, exercising **the packaged policy itself**
under a trusted one-to-one rename (``apprentice < journeyer < foreman < steward <
principal``): every role/action decision, the precedence order, the four gates and
the self-widening refusals are identical, ``verify_fences`` and
``apply_mutation_text`` read the supplied vocabulary, and any non-rename mapping
is refused. The shipped defaults stay byte-for-byte.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from otto.permissions import (ACTIONS, ANY, ASK_CHAIRMAN, ASK_LEAD, DECISIONS, DEFAULT_ROLES,
                              DENY, GATES, GATE_GLOBS, GO, LiveFence, MutationRequest,
                              OWNER_ONLY, PACKAGED_PERMISSIONS_TOML, PRECEDENCE, RoleVocabulary,
                              SHIPPED_VOCABULARY, SILENT, PermissionError, _matches,
                              apply_mutation_text, mutate, owner_only_gates, packaged_permissions,
                              parse_source, render_ledger, rule_content_hash, verify_fences)

REPO = Path(__file__).resolve().parents[1]
ALL_ACTIONS = frozenset(ACTIONS)

#: The trusted one-to-one rename of the shipped ladder: same shape, same ranks.
CRAFT = RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                       ask_level={ASK_LEAD: "foreman", ASK_CHAIRMAN: "steward"})

#: The shipped policy's canonical content hashes: the byte-for-byte pin.
SHIPPED_HASHES = (
    "3d7019caa5c549db9213d79f9670f5c5d5f59b17578af8e99e03b0b6970b0bab",
    "489883e2309522633c19081e84d053c0e73e872f4f7d79a3b4efbd521e84b3fb",
    "8a2d3d96766b40f297002f4ea93c6f0dd63f95df831f0746075d49f11bc6a230",
    "5d32b98d23b671d7c5c73c94c1b1e7964696f7b8f4d22205bfc0dd1df6ce3b43",
    "953578e96ffbdd8efee8045f40053052e6877d95bf03c5b571362f783e43b3cb",
    "292f48ea87d91235dc078e42942013bbdab1864bfa08ced85e623a12d968dc04",
    "07e69fa68d3ea5d4443e1a8f447ae9fc56057f06d0954a58540de965ceacb0de",
    "00d8a74b55494c1d9aa0dc3d185301ee1f7afe8ba2c08da21c60ceb0241abb69",
    "b75b6d3bf0dcac18ed2800e1cd840f3b82dd4ec3df39a59c1fbf6c01e11c36c7",
    "273a7f23ab0680ec02a0af87c39cc32c000db56958aee2655620e5adb6540928",
    "357b1b8f428270cb80b8264437f62accb35973da1d8e1171578173846090f520",
    "d3544b2ad023bdf64ccbf51b0ff6fe842bab4316a46800386357e8b9c05b27d8",
    "029b4da8283472e34a84a803600f6fe0aca9e878b2612ff264b8c258752481e4",
    "56157771d097357f77067174ac9001ae999b2d811af310324ee71e20da09e303",
    "dd881366285576e76e3241626ddd7f268651b7c789d30c398f4100daac2f41d6",
    "d87911d17648ecdc5ada38a29d25f039dfee8dbd888136696f172b2daf2186d8",
)


def _decision_fields(decision):
    return (decision.decision, decision.notify, decision.outcome, decision.rule, decision.line,
            decision.reason)


class TheSamePackagedPolicyResolvesUnderTheRename(unittest.TestCase):
    """The shipped policy - not a second authored ledger - is read under CRAFT."""

    def setUp(self) -> None:
        self.shipped = packaged_permissions()
        self.renamed = packaged_permissions(vocabulary=CRAFT)

    def test_it_is_the_packaged_policy_re_read_not_a_second_ledger(self) -> None:
        self.assertEqual(self.renamed.default, self.shipped.default)
        self.assertIs(self.renamed.vocabulary, CRAFT)
        # Same rule ids, actions, decisions, notifies and line numbers; only the
        # actor moves, and only by the one-to-one rank rename.
        self.assertEqual([rule.id for rule in self.renamed.rules],
                         [rule.id for rule in self.shipped.rules])
        self.assertEqual([rule.line for rule in self.renamed.rules],
                         [rule.line for rule in self.shipped.rules])
        self.assertEqual(
            [(rule.action, rule.decision, rule.notify) for rule in self.renamed.rules],
            [(rule.action, rule.decision, rule.notify) for rule in self.shipped.rules])
        rename = dict(zip(DEFAULT_ROLES, CRAFT.roles))
        self.assertEqual([rule.actor for rule in self.renamed.rules],
                         [rule.actor if rule.actor == ANY else rename[rule.actor]
                          for rule in self.shipped.rules])

    def test_every_role_action_decision_matches_rank_for_rank(self) -> None:
        for shipped_role, renamed_role in zip(DEFAULT_ROLES, CRAFT.roles):
            for action in ACTIONS:
                self.assertEqual(
                    _decision_fields(self.renamed.resolve(renamed_role, action)),
                    _decision_fields(self.shipped.resolve(shipped_role, action)),
                    f"{renamed_role}/{action} disagrees with {shipped_role}/{action}")

    def test_precedence_is_a_module_constant_the_rename_never_touches(self) -> None:
        self.assertEqual(PRECEDENCE, {DENY: 4, OWNER_ONLY: 3, ASK_CHAIRMAN: 2, ASK_LEAD: 1,
                                      GO: 0})
        self.assertEqual(DECISIONS, (GO, ASK_LEAD, ASK_CHAIRMAN, OWNER_ONLY, DENY))

    def test_the_four_gates_are_identical_under_both_ladders(self) -> None:
        self.assertEqual(owner_only_gates(self.renamed), owner_only_gates(self.shipped))
        self.assertEqual(set(owner_only_gates(self.renamed)), set(GATE_GLOBS))
        self.assertEqual(len(GATES), 4)
        for _label, globs in GATES:
            for glob in globs:
                for action in ACTIONS:
                    if not _matches(action, glob):
                        continue
                    for role in CRAFT.roles[:-1]:
                        self.assertEqual(self.renamed.resolve(role, action).decision, OWNER_ONLY)
                    self.assertEqual(self.renamed.resolve(CRAFT.owner, action).decision, GO)
                    self.assertEqual(self.renamed.resolve(CRAFT.owner, action).notify, SILENT)

    def test_the_shipped_defaults_are_preserved_byte_for_byte(self) -> None:
        self.assertEqual(tuple(rule_content_hash(rule) for rule in self.shipped.rules),
                         SHIPPED_HASHES)
        self.assertEqual(self.shipped.rules, parse_source(PACKAGED_PERMISSIONS_TOML).rules)
        self.assertIs(packaged_permissions(vocabulary=SHIPPED_VOCABULARY).vocabulary,
                      SHIPPED_VOCABULARY)
        self.assertEqual(render_ledger(packaged_permissions()),
                         render_ledger(parse_source(PACKAGED_PERMISSIONS_TOML)))


class SelfWideningIsRefusedUnderTheRename(unittest.TestCase):
    """The write guards rank through the renamed ladder, never a literal name."""

    def setUp(self) -> None:
        self.ledger = packaged_permissions(vocabulary=CRAFT)

    def test_a_lower_role_may_not_write_a_rule_for_a_higher_one(self) -> None:
        request = MutationRequest(kind="grant", rule_id="p1", actor="steward",
                                  action="board.post", decision=GO, notify=SILENT)
        with self.assertRaises(PermissionError) as caught:
            mutate(self.ledger, request, by="apprentice")
        self.assertIn("higher role 'steward'", str(caught.exception))

    def test_a_write_may_not_loosen_an_owner_only_gate(self) -> None:
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="p2", actor="apprentice",
                                   action="security.*", decision=GO, notify=SILENT),
                   by="apprentice")

    def test_a_write_may_not_widen_the_writers_own_answer(self) -> None:
        # ``worker-merge`` holds the apprentice-analogue to ``ask_lead`` on merge;
        # revoking it would drop it to the ``go`` fallback, widening its own answer.
        with self.assertRaises(PermissionError) as caught:
            mutate(self.ledger, MutationRequest(kind="revoke", rule_id="worker-merge"),
                   by="apprentice")
        self.assertIn("may only ever narrow", str(caught.exception))

    def test_only_the_custody_role_may_move_a_trusted_ref_or_raise_a_ceiling(self) -> None:
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="p3", actor="apprentice",
                                   action="*", decision=GO, notify=SILENT,
                                   trusted_ref="origin/main"),
                   by="steward")
        with self.assertRaises(PermissionError):
            mutate(self.ledger,
                   MutationRequest(kind="grant", rule_id="p4", actor="apprentice",
                                   action="*", decision=GO, notify=SILENT, ceiling=99),
                   by="apprentice")

    def test_a_narrowing_grant_by_a_middle_role_applies(self) -> None:
        new, status = mutate(self.ledger,
                             MutationRequest(kind="grant", rule_id="craft-read",
                                             actor="apprentice", action="board.read",
                                             decision=ASK_LEAD, notify=SILENT),
                             by="foreman")
        self.assertEqual(status, "applied")
        self.assertEqual(new.resolve("apprentice", "board.read").decision, ASK_LEAD)

    def test_custody_is_named_by_position_never_by_the_word_owner(self) -> None:
        self.assertEqual(CRAFT.owner, "principal")
        self.assertEqual(CRAFT.rank_of("principal"), len(CRAFT.roles) - 1)
        self.assertEqual(CRAFT.rank_of("outsider"), -1)  # never above the lowest


class FencesCompareUnderTheRename(unittest.TestCase):
    """``verify_fences`` reads the ledger's own vocabulary, never the default."""

    def setUp(self) -> None:
        self.renamed = packaged_permissions(vocabulary=CRAFT)
        self.platform = LiveFence("platform", covered=ALL_ACTIONS, actions=ALL_ACTIONS)
        self.broker = LiveFence("broker", covered=frozenset({"repo.pr.merge"}),
                                actions=frozenset({"repo.pr.merge"}))

    def test_a_clean_renamed_ledger_reports_no_finding(self) -> None:
        self.assertEqual(
            verify_fences(self.renamed, platform=self.platform, broker=self.broker), ())
        self.assertEqual(
            verify_fences(packaged_permissions(), platform=self.platform, broker=self.broker), ())

    def test_an_over_claim_is_refused_under_the_rename(self) -> None:
        blocked = LiveFence("platform", covered=ALL_ACTIONS,
                            actions=ALL_ACTIONS - {"board.read"})
        findings = verify_fences(self.renamed, platform=blocked, broker=self.broker)
        self.assertIn("over_claim", {finding.kind for finding in findings})

    def test_a_renamed_workspace_that_tightens_below_the_default_passes(self) -> None:
        tight = parse_source("""
        schema = 1
        default = "ask_lead"

        [[rules]]
        id = "apprentice-tight"
        actor = "apprentice"
        action = "board.read"
        decision = "ask_lead"
        notify = "silent"
        """, vocabulary=CRAFT)
        findings = verify_fences(tight, platform=self.platform, broker=self.broker)
        self.assertEqual({finding.kind for finding in findings}, {"under_claim"})


class TextualMutationReparsesUnderTheRename(unittest.TestCase):
    """``apply_mutation_text`` reads the supplied vocabulary, not the default."""

    def setUp(self) -> None:
        self.text = render_ledger(packaged_permissions(vocabulary=CRAFT))
        self.request = MutationRequest(kind="grant", rule_id="craft-read", actor="apprentice",
                                       action="board.read", decision=ASK_LEAD, notify=SILENT)

    def test_a_grant_lands_and_reparses_under_the_rename(self) -> None:
        new_text, status = apply_mutation_text(self.text, self.request, by="foreman",
                                               vocabulary=CRAFT)
        self.assertEqual(status, "applied")
        reparsed = parse_source(new_text, vocabulary=CRAFT)
        self.assertIn("craft-read", reparsed._by_id())
        self.assertEqual(reparsed.resolve("apprentice", "board.read").decision, ASK_LEAD)

    def test_without_the_vocabulary_the_renamed_text_is_refused(self) -> None:
        # Read with the shipped default, the renamed actor is refused (naming the
        # ladder the text was read against) - the rename must be threaded in.
        with self.assertRaises(PermissionError) as caught:
            apply_mutation_text(self.text, self.request, by="foreman")
        self.assertIn("apprentice", str(caught.exception))
        self.assertIn("worker, orchestrator, lead, chairman, owner", str(caught.exception))


class NonRenameMappingsAreRefused(unittest.TestCase):
    """An arbitrary mapping is not a rename: re-rank or collapse and it is refused."""

    def test_a_reordered_escalation_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                           ask_level={ASK_LEAD: "steward", ASK_CHAIRMAN: "foreman"})

    def test_a_collapsed_custody_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                           ask_level={ASK_LEAD: "foreman", ASK_CHAIRMAN: "principal"})
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                           ask_level={ASK_LEAD: "steward", ASK_CHAIRMAN: "steward"})

    def test_a_reshaped_ladder_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("a", "b", "c", "d"),
                           ask_level={ASK_LEAD: "c", ASK_CHAIRMAN: "d"})

    def test_a_ladder_that_re_ranks_the_escalation_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                           ask_level={ASK_LEAD: "apprentice", ASK_CHAIRMAN: "journeyer"})


class SelectableGuidanceCannotAlterAuthority(unittest.TestCase):
    """The guidance ladder is org data a pack selects; authority is a Core constant."""

    def test_permissions_cannot_read_the_selectable_pack_ladder(self) -> None:
        tree = ast.parse((REPO / "otto/permissions.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(("." * node.level) + (node.module or ""))
        self.assertEqual([name for name in imported
                          if "context" in name or "pack" in name or "inventory" in name], [])

    def test_the_trusted_ladder_is_the_module_constant_not_the_selected_pack(self) -> None:
        from otto.runtime import context
        declared = tuple(context.ROLE_LADDER)      # the selectable org ladder
        self.assertNotEqual(declared, DEFAULT_ROLES)
        self.assertEqual(SHIPPED_VOCABULARY.roles, DEFAULT_ROLES)
        # Even handed straight in, a selected ladder is not accepted as authority:
        # it is a different shape, so it is refused rather than re-ranking custody.
        with self.assertRaises(ValueError):
            RoleVocabulary(roles=declared,
                           ask_level={ASK_LEAD: declared[2], ASK_CHAIRMAN: declared[-1]})


if __name__ == "__main__":
    unittest.main()
