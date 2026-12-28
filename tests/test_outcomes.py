"""P1-0b: the one outcome and refusal channel.

Proves the acceptance criteria of `P1-0b` (the Pass 0 break-test's items 6-9,
quoted in `dev/projects/p1-read-model-and-document-spine/inputs.md`):

* one ``Refused(ValueError)`` channel with the named built-in carrier
  ``builtins.Refusal`` still catchable as itself;
* ``where`` renders ``path:line: body`` and ``LocatedError`` keeps its exact
  ``str()``;
* the ``CODES`` registry owns the six required codes (a composition missing any
  raises), preserves open external codes opaquely, and refuses an owned code
  that embeds a ``prefix:``;
* health exits nonzero for ``empty + unevaluable`` and ``resolution['ok']`` is
  the graph resolver's own verdict, independent of that exit;
* the caller/catch-matrix audit: every ``except`` site catches the specific
  built-in refusal before a broad ``ValueError``.
"""
import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto.packs.boards import health
from otto.builtins import Refusal
from otto.packs.boards.health import HealthError
from otto.ids import LocatedError, SourceLocation
from otto.outcomes import CODES, CodeRegistry, Outcome, REQUIRED_CODES, Refused
from otto.transitions import Gate

PKG = Path(__file__).resolve().parent.parent / "otto"


class RefusedChannelTests(unittest.TestCase):
    def test_refusal_is_a_value_error_and_carries_its_code(self):
        exc = Refused("unresolved-binding", "actor has no binding")
        self.assertIsInstance(exc, ValueError)
        self.assertEqual(exc.code, "unresolved-binding")
        self.assertEqual(exc.detail, "actor has no binding")
        self.assertEqual(str(exc), "actor has no binding")
        self.assertEqual(exc.to_dict(),
                         {"code": "unresolved-binding",
                          "detail": "actor has no binding"})

    def test_where_renders_path_line_body(self):
        where = SourceLocation("transitions/note-set.toml", 12, None)
        exc = Refused("list-empty", "no rows", where=where)
        self.assertEqual(str(exc), "transitions/note-set.toml:12: no rows")
        self.assertEqual(exc.to_dict()["where"],
                         {"path": "transitions/note-set.toml", "line": 12})

    def test_code_must_be_one_token(self):
        for bad in ("", " two words", "two words"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    Refused(bad)

    def test_builtin_refusal_is_one_the_channel_and_keeps_its_gate(self):
        gate = Gate("append-target-missing", "target is gone",
                    "transitions/x.toml")
        exc = Refusal(gate)
        # Kept name and payload (the two declarations.py translations rely on
        # both), while now reaching every `except ValueError` on the channel.
        self.assertIsInstance(exc, Refusal)
        self.assertIsInstance(exc, Refused)
        self.assertIsInstance(exc, ValueError)
        self.assertIs(exc.gate, gate)
        self.assertEqual(str(exc), "target is gone")
        self.assertEqual(exc.code, "append-target-missing")

    def test_located_error_keeps_its_exact_rendering(self):
        loc = SourceLocation("docs/contract.md", 7, None)
        exc = LocatedError(loc, "unknown key 'foo'")
        self.assertEqual(str(exc), "docs/contract.md:7: unknown key 'foo'")
        self.assertIs(exc.source, loc)
        self.assertIsInstance(exc, Refused)
        self.assertIsInstance(exc, ValueError)

    def test_health_error_is_on_the_channel(self):
        exc = HealthError("board health needs --repo/--issue/--run")
        self.assertIsInstance(exc, Refused)
        self.assertIsInstance(exc, ValueError)
        self.assertEqual(str(exc), "board health needs --repo/--issue/--run")


class OutcomeTests(unittest.TestCase):
    def test_resolved_outcome_is_truthy_and_carries_values(self):
        out = Outcome.resolved(count=3)
        self.assertTrue(out)
        self.assertEqual(out.to_dict(), {"ok": True, "count": 3})

    def test_refused_outcome_names_a_code_and_can_raise(self):
        out = Outcome.refused("list-invalid-element", "item 2 is not a string")
        self.assertFalse(out)
        with self.assertRaises(Refused) as caught:
            out.raise_if_refused()
        self.assertEqual(caught.exception.code, "list-invalid-element")

    def test_ok_is_the_outcomes_own_verdict(self):
        # `ok` cannot be smuggled out of a refusal, and a resolved outcome
        # cannot carry a refusal code: the two are distinct facts.
        with self.assertRaises(ValueError):
            Outcome(ok=True, code="list-empty")
        with self.assertRaises(ValueError):
            Outcome(ok=False)

    def test_round_trips_a_refusal(self):
        exc = Refused("custody-identity", "two holders",
                      where=SourceLocation("a.md", 1))
        out = Outcome.from_refused(exc)
        self.assertEqual((out.code, out.detail, out.where.path),
                         ("custody-identity", "two holders", "a.md"))
        with self.assertRaises(Refused) as caught:
            out.raise_if_refused()
        self.assertEqual(str(caught.exception), "a.md:1: two holders")


class CodeRegistryTests(unittest.TestCase):
    def test_the_composition_owns_exactly_the_required_codes(self):
        self.assertEqual(CODES.owned, frozenset(REQUIRED_CODES))
        self.assertEqual(set(REQUIRED_CODES), {
            "list-empty", "list-invalid-element", "known-red-conflict",
            "known-red-unowned", "custody-identity", "unresolved-binding"})

    def test_a_composition_missing_a_required_code_fails_closed(self):
        for missing in REQUIRED_CODES:
            with self.subTest(missing=missing):
                partial = [c for c in REQUIRED_CODES if c != missing]
                with self.assertRaises(TypeError):
                    CodeRegistry(owned=partial)

    def test_open_external_codes_are_preserved_opaque(self):
        # A verified pack's vocabulary is pinned elsewhere; an unknown code is
        # carried, never renamed and never rejected.
        self.assertEqual(CODES.validate("gate:records-unreadable"),
                         "gate:records-unreadable")
        self.assertFalse(CODES.is_owned("gate:records-unreadable"))
        self.assertFalse(CODES.is_owned("missing-authority"))

    def test_an_owned_code_carries_no_embedded_prefix(self):
        with self.assertRaises(TypeError):
            CodeRegistry(owned=REQUIRED_CODES + ("missing-authority:effectful",))

    def test_compose_unions_signals_and_selected_packs(self):
        registry = CodeRegistry.compose(signals=("signal-drift",),
                                        packs=(("pack-code",),),
                                        external=("open-code",))
        self.assertIn("signal-drift", registry.owned)
        self.assertIn("pack-code", registry.owned)
        self.assertIn("open-code", registry.external)
        self.assertTrue(set(REQUIRED_CODES) <= registry.owned)


class CatchMatrixTests(unittest.TestCase):
    """The caller/catch-matrix audit (P1-0b focused proof).

    Making ``Refusal`` a ``ValueError`` is only safe if no site lets a broad
    ``except ValueError`` sit ahead of the specific refusal handler in the same
    ``try`` block: Python matches handlers in order, so the broad one would
    swallow a refusal a caller needed to rethrow unchanged.
    """

    #: Where the two temporary boundary translations lived until P3-4.
    TRANSLATION_SITE = "declarations.py"

    def _try_blocks(self, path):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                yield [self._caught_names(h.type) for h in node.handlers]

    @staticmethod
    def _caught_names(node):
        if node is None:            # bare `except:`
            return {"*"}
        if isinstance(node, ast.Tuple):
            names = set()
            for elt in node.elts:
                names |= CatchMatrixTests._caught_names(elt)
            return names
        return {getattr(node, "id", None) or getattr(node, "attr", None)
                or ast.dump(node)}

    SPECIFIC = {"Refused", "Refusal", "LocatedError", "HealthError", "_GateFailure"}
    BROAD = {"ValueError"}

    def test_no_try_catches_a_broad_value_error_before_a_specific_refusal(self):
        offenders = []
        for path in sorted(PKG.glob("*.py")):
            for handlers in self._try_blocks(path):
                broad_at = next((i for i, names in enumerate(handlers)
                                 if names & self.BROAD), None)
                if broad_at is None:
                    continue
                for after in handlers[broad_at + 1:]:
                    if (after & self.SPECIFIC) and not (after & self.BROAD):
                        offenders.append((path.name, handlers))
                        break
        self.assertEqual(offenders, [],
                         f"specific refusal handler after a broad ValueError: {offenders}")

    def test_the_two_declaration_boundary_translations_are_gone(self):
        # P3-4 removed both translations atomically: the effect path catches the
        # carrier itself and keeps its Gate, and the record path lets the refusal
        # cross the boundary unchanged (so `code` survives, which the old
        # `ValueError(gate.message)` translation dropped).
        text = (PKG / self.TRANSLATION_SITE).read_text(encoding="utf-8")
        self.assertNotIn("_GateFailure", text)
        self.assertNotIn("raise ValueError(exc.gate.message)", text)
        self.assertIn("except _builtins.Refusal as exc:\n"
                      "            prep_gates.append(exc.gate)", text)


class HealthExitTests(unittest.TestCase):
    def _run(self, root, fixture, *, run="run-1"):
        args = SimpleNamespace(
            run=run, root=root, settings=None, fixture=fixture, json=True,
            now=None, repo=None, issue=None, cache_dir=None,
            board=None, trusted_author=None)
        buf = io.StringIO()
        with patch.object(health, "canonical_dependencies", return_value=None):
            with redirect_stdout(buf):
                code = health.run_health_command(args)
        return code, json.loads(buf.getvalue())

    def test_unevaluable_load_exits_nonzero(self):
        from otto.packs.boards.boards import BoardMessage, format_message
        # An untimed observation cannot be placed in the load window, so load
        # is unevaluable -- never measured healthy -- and the command exits 1:
        # `int(load_state == 'unevaluable' or bool(findings))`.
        wire = format_message(BoardMessage(
            "run-1", "m-1", "worker", "lead", "STATUS", None, "tick\n",
            from_session="work-1", to_session="lead-1"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "board.json"
            fixture.write_text(json.dumps([{"message": wire, "comment_id": 1}]),
                               encoding="utf-8")
            code, report = self._run(root, fixture)
        self.assertEqual(report["signal_coverage"]["load"]["state"], "unevaluable")
        self.assertEqual(code, 1)

    def test_resolution_ok_is_independent_of_the_health_exit(self):
        from otto.packs.delivery import release_graph
        from otto.cli import main
        # `otto graph resolve` returns `0 if resolution["ok"] else 1`: its exit
        # is the resolver's own verdict, never a re-read of a health exit code.
        for ok, expected in ((True, 0), (False, 1)):
            with self.subTest(ok=ok):
                buf = io.StringIO()
                with patch.object(release_graph, "read_graph", return_value={}), \
                     patch.object(release_graph, "resolve_graph",
                                  return_value={"ok": ok}):
                    with redirect_stdout(buf):
                        self.assertEqual(
                            main(["graph", "resolve", "--graph", "ignored.json",
                                  "--json"]),
                            expected)


if __name__ == "__main__":
    unittest.main()
