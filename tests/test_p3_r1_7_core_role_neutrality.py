"""P3-R1.7: role neutrality over every graph-classified Core module.

``tests/test_p3_5_core_de_bleed.py`` scans three modules. The Strata classification
(``tests/test_strata_dag.py``) names more: every ``otto/core/*.py`` module and the
flat ``core`` placements. Here the same literal scan runs over *all* of them, under
two vocabularies — the shipped ladder and a declared alternative one — and the only
literals it may find are four explicit, individually justified non-roles:

* ``RUN_CONTEXT``'s ``"manager"`` — a stable wire key (CLI flag, record field), not
  a role obligation: validation binds the *value* the caller supplies, so a renamed
  holder resolves. Only that tuple element is exempt, and nothing else in the module.
* ``"banodoco-otto"`` — the distribution's own name, read from ``pyproject.toml``.
* ``"steward"`` — ``known_red.steward``, a manifest table key whose *value* is any
  canonical role or actor ref (it collides only with the alternative vocabulary).
* ``"3h"`` — a check-in duration that happens to equal the shipped leader cadence.

``otto/permissions.py`` (classified ``workspace``, trusted, un-overridable) is not
touched: its precedence, gates and shipped ladder are pinned unchanged below.
"""
from __future__ import annotations

import ast
import tempfile
import textwrap
import tomllib
import unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

from otto import transitions
from otto.core import delivery as core_delivery
from otto.core.workspace import DEFAULT_CHECK_IN
from otto.permissions import (DEFAULT_ROLES, GATES, PRECEDENCE, SHIPPED_VOCABULARY,
                              RoleVocabulary, ASK_CHAIRMAN, ASK_LEAD)
from otto.runtime import context as context_mod
from tests.test_p3_5_core_de_bleed import bleed_hits, declared_tokens
from tests.test_strata_dag import CORE, classify, discover_modules

REPO = Path(__file__).resolve().parents[1]

#: The wire-key tuple whose elements are field keys, not role obligations.
FIELD_KEY_TUPLE = ("otto/core/delivery.py", "RUN_CONTEXT")
FIELD_KEYS = frozenset({"manager"})
#: Literals that coincide with a token but are not an organisation identity.
NON_ROLE_LITERALS = {
    ("otto/core/resources.py", "banodoco-otto"): "distribution name",
    ("otto/core/workspace.py", "3h"): "check-in duration default",
    # ``known_red.steward`` is a manifest table key; its value is any role/actor ref.
    ("otto/core/dispatch_manifest.py", "steward"): "manifest field key",
}


def core_modules() -> dict[str, Path]:
    """Every module the Strata classification places in ``core``."""
    modules = {name: path for name, path in discover_modules(REPO).items()
               if (place := classify(name)) is not None and place.stratum == CORE}
    return modules


def _field_key_lines(source: str, name: str) -> set[int]:
    for node in ast.parse(source).body:
        if (isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets)):
            return {item.lineno for item in node.value.elts
                    if isinstance(item, ast.Constant) and item.value in FIELD_KEYS}
    return set()


def unexplained_hits(relative: str, source: str, tokens: frozenset[str]):
    """Literal hits that are neither a declared field key nor a justified non-role."""
    field_lines = (_field_key_lines(source, FIELD_KEY_TUPLE[1])
                   if relative == FIELD_KEY_TUPLE[0] else set())
    return [(line, value) for line, value in bleed_hits(source, tokens)
            if not (line in field_lines and value in FIELD_KEYS)
            and (relative, value) not in NON_ROLE_LITERALS]


def alternative_tokens(directory: str) -> frozenset[str]:
    """Tokens of a declared vocabulary that renames the ladder (none are shipped)."""
    pack = Path(directory) / "craft"
    pack.mkdir()
    (pack / "pack.toml").write_text(textwrap.dedent("""\
        version = 1
        id = "craft"
        name = "Craft"
        applies_to = "*"

        [[contributes.role_ladder]]
        id = "steward"
        canonical = "warden"
        cadence = "7h"
        route = "Q"
        scope = "the whole programme"
        lane = true
        coordinates = true
        prose = "# Role: warden\\n"

        [[contributes.role_ladder]]
        id = "foreman"
        cadence = "5h"
        scope = "one line"
        """), encoding="utf-8")
    ladder = context_mod.declared_role_ladder(pack)
    tokens: set[str] = set()
    for role in ("steward", "foreman"):
        entry = ladder[role]
        tokens |= {entry.id, entry.canonical, entry.cadence, entry.route}
    tokens -= {None, ""}
    return frozenset(tokens)


class CoreSurfaceIsClassified(unittest.TestCase):
    def test_the_scan_covers_the_whole_core_stratum(self) -> None:
        modules = core_modules()
        self.assertIn("otto.core.delivery", modules)
        self.assertIn("otto.core.workspace", modules)
        self.assertGreaterEqual(len(modules), 20)  # not just the three de-bleed files
        for name, path in modules.items():
            self.assertEqual(classify(name).stratum, CORE, name)
            self.assertTrue(path.is_file(), name)


class CoreIsNeutralUnderBothVocabularies(unittest.TestCase):
    def _scan(self, tokens: frozenset[str]):
        found = {}
        for name, path in core_modules().items():
            relative = path.relative_to(REPO).as_posix()
            hits = unexplained_hits(relative, path.read_text(encoding="utf-8"), tokens)
            if hits:
                found[relative] = hits
        return found

    def test_shipped_vocabulary(self) -> None:
        self.assertEqual(self._scan(declared_tokens()), {})

    def test_declared_alternative_vocabulary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tokens = alternative_tokens(tmp)
        self.assertTrue({"steward", "foreman", "warden", "7h", "Q"} <= tokens)
        self.assertEqual(tokens & declared_tokens(), set())
        self.assertEqual(self._scan(tokens), {})

    def test_the_scan_is_not_vacuous_over_core(self) -> None:
        """A role literal anywhere else in a Core module — either vocabulary — refuses."""
        relative = "otto/core/delivery.py"
        source = (REPO / relative).read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            alt = alternative_tokens(tmp)
        for token in ("manager", "orchestrator", "chairman", "steward", "warden"):
            with self.subTest(token=token):
                tokens = declared_tokens() | alt
                mutated = source + f'\nHOLDER = "{token}"\n'
                self.assertEqual([v for _l, v in unexplained_hits(relative, mutated, tokens)],
                                 [token])
        # the field-key exemption is the RUN_CONTEXT element only, not the name itself
        mutated = source + '\nRUN_ROLES = ("manager",)\n'
        self.assertEqual([v for _l, v in unexplained_hits(relative, mutated, declared_tokens())],
                         ["manager"])

    def test_the_exempt_literals_are_what_they_claim(self) -> None:
        project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["name"], "banodoco-otto")
        self.assertEqual(DEFAULT_CHECK_IN, "3h")
        # under another vocabulary the duration is not a cadence at all
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotIn(DEFAULT_CHECK_IN, alternative_tokens(tmp))


class RunRecordFieldContractIsVocabularyIndependent(unittest.TestCase):
    """Run start validation binds a caller-supplied holder, never a role name."""

    START = "https://github.com/example/repo/issues/1#issuecomment-1"
    BOARD = "https://github.com/example/repo/issues/1"

    def _check(self, run_start_text: str, **changes):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "projects/p").mkdir(parents=True)
            (root / "projects/p/tasks.md").write_text("# p\n", encoding="utf-8")
            (root / "projects/p/inputs.md").write_text(
                f"# Inputs\n\n**Run start:** {run_start_text}\n", encoding="utf-8")
            workspace = SimpleNamespace(root=root)
            project = SimpleNamespace(source=SimpleNamespace(path="projects/p/tasks.md"))
            values = dict(run_start=self.START, board=self.BOARD, manager="holder-1",
                          session="session-1")
            values.update(changes)
            return transitions._run_start(workspace, project, Namespace(**values))

    def _text(self, holder: str) -> str:
        return (f"Launched {holder} session-1; [Run start]({self.START}); "
                f"board [1]({self.BOARD}).")

    def test_the_wire_keys_are_stable_and_the_field_key_is_only_a_key(self) -> None:
        self.assertEqual(core_delivery.RUN_CONTEXT, (
            "project", "task", "run_start", "authority", "manager", "session", "board",
            "reservation", "custody", "hold_clearance", "review_allowance", "host",
            "proof_owner", "proof_venue", "proof_command"))
        # Core carries no role vocabulary: no ladder name is a field key but the one wire key
        with tempfile.TemporaryDirectory() as tmp:
            roles = declared_tokens() | alternative_tokens(tmp)
        self.assertEqual({k for k in core_delivery.RUN_CONTEXT if k in roles}, FIELD_KEYS)

    def test_a_holder_named_in_either_vocabulary_resolves(self) -> None:
        for holder in ("manager-one", "steward-one", "warden", "foreman", "orchestrator"):
            with self.subTest(holder=holder):
                self.assertEqual(self._check(self._text(holder), manager=holder), [])

    def test_a_different_holder_is_still_refused(self) -> None:
        for bound, supplied in (("steward-one", "manager-one"), ("manager-one", "steward-one"),
                                ("steward-one", "steward")):
            with self.subTest(bound=bound, supplied=supplied):
                errors = self._check(self._text(bound), manager=supplied)
                self.assertEqual([e.split(": ", 1)[1] for e in errors],
                                 ["Run start does not bind manager"])


class ManifestOwnerRefsAreVocabularyIndependent(unittest.TestCase):
    def test_owner_refs_accept_either_vocabulary_and_refuse_non_refs(self) -> None:
        from otto.core.dispatch_vocabulary import valid_owner_ref
        for ref in ("manager", "orchestrator", "steward", "warden", "foreman"):
            with self.subTest(ref=ref):
                self.assertTrue(valid_owner_ref(f"role:{ref}"))
        for ref in ("", " steward", "steward", "role: x", None):
            with self.subTest(ref=ref):
                self.assertFalse(valid_owner_ref(ref))


class AuthorizationCustodyIsUntouched(unittest.TestCase):
    def test_permissions_is_workspace_not_core_and_stays_trusted(self) -> None:
        self.assertEqual(classify("otto.permissions").stratum, "workspace")
        self.assertNotIn("otto.permissions", core_modules())
        self.assertEqual(DEFAULT_ROLES, ("worker", "orchestrator", "lead", "chairman", "owner"))
        self.assertEqual(SHIPPED_VOCABULARY.roles, DEFAULT_ROLES)
        self.assertEqual(PRECEDENCE, {"deny": 4, "owner_only": 3, "ask_chairman": 2,
                                      "ask_lead": 1, "go": 0})
        self.assertEqual([name for name, _ in GATES], [
            "spend/billing", "security/iam/secrets/rulesets/codeowners",
            "publication/irreversible-deletion", "passive-flag/veto-or-tune"])

    def test_a_renamed_ladder_keeps_rank_and_escalation_targets(self) -> None:
        craft = RoleVocabulary(
            roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
            ask_level={ASK_LEAD: "foreman", ASK_CHAIRMAN: "steward"})
        for shipped, renamed in zip(DEFAULT_ROLES, craft.roles):
            self.assertEqual(SHIPPED_VOCABULARY.rank_of(shipped), craft.rank_of(renamed))
        self.assertEqual(craft.owner, "principal")
        self.assertEqual(craft.rank_of("undeclared"), -1)
        with self.assertRaises(ValueError):  # a rename may not re-rank the escalation
            RoleVocabulary(roles=("apprentice", "journeyer", "foreman", "steward", "principal"),
                           ask_level={ASK_LEAD: "steward", ASK_CHAIRMAN: "foreman"})


if __name__ == "__main__":
    unittest.main()
