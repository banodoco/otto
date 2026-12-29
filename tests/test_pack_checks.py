"""PK-8: pack checks — ``assert_backend``, ``provider_call``, ``for_each`` and
the ``direction="raise"`` ratchet, plus the governed review refusals.

The engine is pure: every test here feeds a *recorded result document* (or a
CLI invocation) and asserts on the finding. Nothing executes a provider, spawns
a process or reaches the network. The four closed surfaces the card fixes are
each proved directly: a below-floor result fails with a message, bad JSON and a
recorded timeout fail closed, lowering the ratchet needs an owner approval, and
``review --run-batches`` / ``--external-start`` / external submission are
refused while a scoring import neither spends nor clears a candidate round.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest import mock
import io
import json
import os
import tempfile
import unittest

from otto import adaptations as A
from otto import checks, permissions
from otto.checks import (BAD_RESULT, BELOW_FLOOR, CandidateRounds, FOREIGN_SPAN,
                         FORGED_FACTS, MISSING_BACKEND, OUT_OF_TARGET, SHARD_TRANSITION,
                         TIMEOUT, evaluate_document, evaluate_for_each, import_scores,
                         select_results)
from otto.cli import main
from otto.config import load_workspace
from otto.pack_manifest import (CheckDecl, FORBIDDEN_OPERATION,
                                OWNER_APPROVAL_REQUIRED, PackRefused,
                                declared_checks, load_pack, refused_review_operation)


def _git(root, *args):
    """Run one ``git`` command in ``root`` and return its stdout."""
    import subprocess

    return subprocess.run(["git", *args], cwd=root, check=True, text=True,
                          capture_output=True).stdout


PROVIDER = CheckDecl(id="freshness", kind="provider_call", operation="compare-windows",
                     floor=80.0, direction="raise", pack="cost-accounting")


BACKEND = CheckDecl(id="engine", kind="assert_backend", operation="desloppify",
                    pack="desloppify")


class DeclaredChecksTests(unittest.TestCase):
    """The closed ``[[contributes.checks]]`` schema (contract §2, §15)."""

    def declared(self, entry):
        return declared_checks({"checks": [entry]}, pack="demo")

    def test_a_valid_declaration_parses(self):
        (decl,) = self.declared({"id": "freshness", "kind": "provider_call",
                                 "operation": "compare-windows", "floor": 88,
                                 "direction": "raise"})
        self.assertEqual(decl, CheckDecl("freshness", "provider_call", "compare-windows",
                                         88.0, "raise", (), False, "demo"))
        self.assertTrue(decl.ratchet)

    def test_for_each_and_only_changed_parse(self):
        (decl,) = self.declared({"id": "files", "kind": "provider_call",
                                 "operation": "scan", "for_each": ["src/**/*.py"],
                                 "only_changed": True})
        self.assertEqual(decl.for_each, ("src/**/*.py",))
        self.assertTrue(decl.only_changed)

    def test_no_checks_contributes_nothing(self):
        self.assertEqual(declared_checks({}, pack="demo"), ())
        self.assertEqual(declared_checks(None, pack="demo"), ())

    def test_unknown_key_is_refused_by_name(self):
        with self.assertRaises(PackRefused) as caught:
            self.declared({"id": "x", "kind": "provider_call", "operation": "op",
                           "invented": True})
        self.assertEqual(caught.exception.code, "unknown-key")

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(PackRefused) as caught:
            self.declared({"id": "x", "kind": "run-batches", "operation": "op"})
        self.assertEqual(caught.exception.code, "check-declaration")

    def test_missing_operation_is_refused(self):
        with self.assertRaises(PackRefused) as caught:
            self.declared({"id": "x", "kind": "provider_call"})
        self.assertEqual(caught.exception.code, "check-declaration")

    def test_bad_direction_is_refused(self):
        with self.assertRaises(PackRefused):
            self.declared({"id": "x", "kind": "provider_call", "operation": "op",
                           "direction": "sideways"})

    def test_non_numeric_floor_is_refused(self):
        with self.assertRaises(PackRefused):
            self.declared({"id": "x", "kind": "provider_call", "operation": "op",
                           "floor": "high"})

    def test_duplicate_id_is_refused(self):
        with self.assertRaises(PackRefused):
            declared_checks({"checks": [
                {"id": "x", "kind": "provider_call", "operation": "a"},
                {"id": "x", "kind": "provider_call", "operation": "b"}]}, pack="demo")

    def test_a_forbidden_review_operation_is_refused_by_name(self):
        with self.assertRaises(PackRefused) as caught:
            self.declared({"id": "blind", "kind": "provider_call",
                           "operation": "run-batches"})
        self.assertEqual(caught.exception.code, FORBIDDEN_OPERATION)


class CiBootstrapTests(unittest.TestCase):
    """``assert_backend`` requires the CI ``setup-uv`` bootstrap, not ``uvx``."""

    GOOD = "steps:\n  - uses: astral-sh/setup-uv@v5\n  - run: uv run otto packs check\n"

    def test_a_setup_uv_bootstrap_passes(self):
        self.assertEqual(checks.check_ci_bootstrap(self.GOOD), [])

    def test_a_missing_setup_uv_bootstrap_is_refused(self):
        findings = checks.check_ci_bootstrap("steps:\n  - run: python -m otto check\n")
        self.assertIn("astral-sh/setup-uv", findings[0])
        self.assertIn(f"[{checks.BAD_BOOTSTRAP}]", findings[0])

    def test_a_uvx_isolated_fetch_is_refused(self):
        text = self.GOOD + "  - run: uvx --isolated desloppify\n"
        findings = checks.check_ci_bootstrap(text)
        self.assertIn("uvx --isolated", findings[0])

    def test_an_assert_backend_check_carries_the_bootstrap(self):
        self.assertEqual(evaluate_document(BACKEND, json.dumps(
            {"backend": "desloppify", "bootstrap": self.GOOD})), [])
        findings = evaluate_document(BACKEND, json.dumps(
            {"backend": "desloppify", "bootstrap": "run: uvx --isolated x"}))
        self.assertIn(f"[{checks.BAD_BOOTSTRAP}]", findings[0])


class BelowFloorTests(unittest.TestCase):
    """A below-floor result fails with a message naming the floor and the code."""

    def test_below_floor_fails_with_a_message(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": 70}))
        self.assertEqual(len(findings), 1)
        self.assertIn("objective_score 70 is below the floor 80", findings[0])
        self.assertIn(f"[{BELOW_FLOOR}]", findings[0])

    def test_at_or_above_floor_passes(self):
        self.assertEqual(evaluate_document(PROVIDER, json.dumps({"score": 80})), [])
        self.assertEqual(evaluate_document(PROVIDER, json.dumps({"score": 91})), [])

    def test_a_non_numeric_score_is_refused(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": "high"}))
        self.assertIn(f"[{BAD_RESULT}]", findings[0])


class BadJsonAndTimeoutTests(unittest.TestCase):
    """Bad JSON and a recorded timeout both fail closed."""

    def test_bad_json_fails_closed(self):
        findings = evaluate_document(PROVIDER, "{not json")
        self.assertEqual(len(findings), 1)
        self.assertIn(f"[{BAD_RESULT}]", findings[0])

    def test_non_object_json_fails_closed(self):
        self.assertIn(f"[{BAD_RESULT}]", evaluate_document(PROVIDER, "[1, 2, 3]")[0])

    def test_a_recorded_timeout_fails_closed(self):
        findings = evaluate_document(PROVIDER, json.dumps({"timed_out": True}))
        self.assertEqual(findings, [f"cost-accounting.freshness: provider call "
                                    f"timed out [{TIMEOUT}]"])

    def test_a_clean_result_without_a_score_passes(self):
        self.assertEqual(evaluate_document(PROVIDER, json.dumps({"exit": 0})), [])


class AssertBackendTests(unittest.TestCase):
    """``assert_backend`` refuses a result that names no backend, or the wrong one."""

    def test_matching_backend_passes(self):
        self.assertEqual(evaluate_document(BACKEND, json.dumps(
            {"backend": "desloppify", "score": 90})), [])

    def test_missing_backend_is_refused(self):
        findings = evaluate_document(BACKEND, json.dumps({"score": 90}))
        self.assertIn(f"[{MISSING_BACKEND}]", findings[0])

    def test_wrong_backend_is_refused(self):
        findings = evaluate_document(BACKEND, json.dumps({"backend": "other"}))
        self.assertIn("not the declared 'desloppify'", findings[0])
        self.assertIn(f"[{MISSING_BACKEND}]", findings[0])


class RatchetTests(unittest.TestCase):
    """A ``direction="raise"`` ratchet refuses a lower score without approval."""

    class _Covers:
        """A stand-in approval gate that covers exactly one ``from->to`` pair."""

        def __init__(self, current, proposed):
            self._pair = (current, proposed)

        def covers(self, current, proposed):
            return (current, proposed) == self._pair

    def test_lower_than_baseline_needs_owner_approval(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": 85}), baseline=90.0)
        self.assertEqual(len(findings), 1)
        self.assertIn("lowers the ratchet from 90", findings[0])
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_an_arbitrary_approval_object_does_not_admit_a_lowering(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": 85}),
                                     baseline=90.0, approval=object())
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_a_bound_approval_admits_exactly_this_lowering(self):
        # The gate is asked for the exact ``baseline->score`` pair; a gate for
        # another pair is refused.
        self.assertEqual(evaluate_document(
            PROVIDER, json.dumps({"score": 85}), baseline=90.0,
            approval=self._Covers(90.0, 85.0)), [])
        self.assertTrue(evaluate_document(PROVIDER, json.dumps({"score": 85}),
                                          baseline=90.0,
                                          approval=self._Covers(90.0, 80.0)))

    def test_a_higher_score_raises_freely(self):
        self.assertEqual(evaluate_document(
            PROVIDER, json.dumps({"score": 95}), baseline=90.0), [])


class ForEachTests(unittest.TestCase):
    """``for_each`` fans over matched files; ``only_changed`` keeps changed ones."""

    DECL = CheckDecl(id="per-file", kind="provider_call", operation="scan", floor=10.0,
                     for_each=("src/**/*.py",), only_changed=True, pack="demo")

    DOCS = {"src/a.py": json.dumps({"score": 5}), "src/b.py": json.dumps({"score": 20}),
            "docs/c.py": json.dumps({"score": 1})}

    def test_select_results_matches_the_glob(self):
        self.assertEqual(select_results(self.DECL, self.DOCS),
                         ("src/a.py", "src/b.py"))

    def test_only_changed_filters_to_the_changed_set(self):
        self.assertEqual(select_results(
            self.DECL, self.DOCS, changed={"src/b.py"}), ("src/b.py",))

    def test_evaluate_for_each_applies_the_check_baseline_to_every_file(self):
        findings = evaluate_for_each(self.DECL, self.DOCS)
        self.assertEqual(findings, [
            "src/a.py: demo.per-file: objective_score 5 is below the floor 10 "
            f"[{BELOW_FLOOR}]"])

    def test_evaluate_for_each_ratchets_each_file_from_the_check_baseline(self):
        decl = replace(self.DECL, floor=None, direction="raise")
        findings = evaluate_for_each(decl, self.DOCS, baseline=10.0)
        self.assertEqual(findings, [
            f"src/a.py: demo.per-file: objective_score 5 lowers the ratchet from 10; "
            f"a bound owner approval naming demo.per-file 10->5 is required "
            f"[{OWNER_APPROVAL_REQUIRED}]"])

    def test_an_ordinary_operation_is_allowed(self):
        self.assertIsNone(refused_review_operation("compare-windows"))

    def test_a_check_naming_a_forbidden_operation_is_refused(self):
        decl = CheckDecl(id="blind", kind="provider_call", operation="run-batches",
                         pack="demo")
        findings = evaluate_document(decl, json.dumps({"score": 100}))
        self.assertIn(f"[{FORBIDDEN_OPERATION}]", findings[0])


class ScoringImportTests(unittest.TestCase):
    """A scoring import is pure: it never spends or clears a candidate round."""

    def test_import_leaves_the_candidate_round_untouched(self):
        rounds = CandidateRounds(total=4, spent=1)
        result, after = import_scores(json.dumps([{"id": "T4-1"}]), rounds=rounds)
        self.assertIs(after, rounds)
        self.assertEqual(after.remaining, 3)
        self.assertEqual(result.data, ({"id": "T4-1"},))
        self.assertEqual(result.findings, ())

    def test_spend_and_clear_are_only_reachable_explicitly(self):
        rounds = CandidateRounds(total=4)
        self.assertEqual(rounds.spend().remaining, 3)
        self.assertEqual(rounds.clear().total, 0)

    def test_bad_json_fails_closed(self):
        result, after = import_scores("not json", rounds=CandidateRounds(total=4))
        self.assertEqual(after.total, 4)
        self.assertIn(f"[{BAD_RESULT}]", result.findings[0])


WORKSPACE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SELECTION = ('[[packs]]\nid = "demo-pack"\norigin = "local"\n'
             'path = ".otto/packs/demo-pack"\n')
PACK = ('version = 1\nid = "demo-pack"\nname = "Demo"\napplies_to = "*"\n'
        '[[contributes.checks]]\nid = "freshness"\nkind = "provider_call"\n'
        'operation = "compare-windows"\nfloor = 80\n')


class PacksRatchetCheckTests(unittest.TestCase):
    """The built-in ``packs-ratchet`` check reads recorded results offline."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root = base / "workspace"
        self.root.mkdir()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "demo-pack"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")
        self.results = self.root / ".otto" / "checks" / "demo-pack"
        # A host-attested record must live **outside** the workspace; one inside
        # is the pull request's own bytes and is refused (B1).
        self.outside = base / "host-attested"
        self.outside.mkdir()

    def record(self, document):
        self.results.mkdir(parents=True, exist_ok=True)
        (self.results / "freshness.json").write_text(document, encoding="utf-8")

    def findings(self, base=None):
        workspace = load_workspace(self.root, validate_registrations=False)
        return checks._packs_ratchet_findings(workspace, base)

    def test_no_recorded_result_passes(self):
        self.assertEqual(self.findings(), [])

    def test_a_below_floor_recorded_result_is_reported(self):
        self.record(json.dumps({"score": 70}))
        self.assertEqual(self.findings(), [
            "demo-pack.freshness: objective_score 70 is below the floor 80 "
            f"[{BELOW_FLOOR}]"])

    def test_the_registry_lists_packs_ratchet(self):
        workspace = load_workspace(self.root, validate_registrations=False)
        registry = {entry.id: entry for entry in checks.workspace_registry(workspace)}
        self.assertIn("packs-ratchet", registry)

    def test_a_bad_pack_declaration_fails_the_check(self):
        (self.pack / "pack.toml").write_text(
            PACK + '  bogus = 1\n', encoding="utf-8")
        # The malformed declaration is refused by the manifest reader; the
        # built-in check surfaces it rather than silently passing.
        self.record(json.dumps({"score": 90}))
        workspace = load_workspace(self.root, validate_registrations=False)
        with self.assertRaises(PackRefused):
            checks._packs_ratchet_findings(workspace)

    def test_a_for_each_only_pack_is_still_evaluated(self):
        # A pack whose only check is ``for_each`` records no ``<check>.json``;
        # the fan-out must not be skipped just because it has no flat document.
        (self.pack / "pack.toml").write_text(
            'version = 1\nid = "demo-pack"\nname = "Demo"\napplies_to = "*"\n'
            '[[contributes.checks]]\nid = "per-file"\nkind = "provider_call"\n'
            'operation = "compare-windows"\nfor_each = ["src/**/*.py"]\nfloor = 10\n',
            encoding="utf-8")
        directory = self.results / "per-file" / "src"
        directory.mkdir(parents=True)
        (directory / "a.py.json").write_text(json.dumps({"score": 5}), encoding="utf-8")
        self.assertEqual(self.findings(), [
            f"src/a.py: demo-pack.per-file: objective_score 5 is below the floor 10 "
            f"[{BELOW_FLOOR}]"])

    def test_an_unselected_check_is_not_evaluated(self):
        # Selection narrows activation: a check the workspace did not select is
        # not scored, even when a stale result document remains on disk.
        (self.root / "otto.toml").write_text(
            WORKSPACE + SELECTION + 'select = ["other"]\n', encoding="utf-8")
        self.record(json.dumps({"score": 70}))
        self.assertEqual(self.findings(), [])

    def commit_base(self, floors: str) -> str:
        """Commit a base revision carrying ``floors`` and return its SHA."""
        state = self.root / ".otto" / "ratchet.toml"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(floors, encoding="utf-8")
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")
        return _git(self.root, "rev-parse", "HEAD").strip()

    def test_a_score_below_the_committed_base_floor_is_a_ratchet_failure(self):
        # The floor is read from the committed ref (PK-7's trust-read pattern),
        # so a lowering recorded by hand beside the result is still judged
        # against the base, not against itself.
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        self.assertEqual(self.findings(base), [
            "demo-pack.freshness: objective_score 85 lowers the ratchet from 90; "
            f"a bound owner approval naming demo-pack.freshness 90->85 is required "
            f"[{OWNER_APPROVAL_REQUIRED}]"])

    def test_a_hand_edit_below_the_base_floor_is_reported_as_a_lowering(self):
        self.record(json.dumps({"score": 95}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 70.0\n', encoding="utf-8")
        findings = self.findings(base)
        self.assertEqual(len(findings), 1)
        self.assertIn("lowers the ratchet from 90 to 70 in this change", findings[0])
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_a_self_written_in_tree_approval_never_lowers_the_ratchet(self):
        # The reviewer's repro: the pull request edits its own ``.otto/ratchet.toml``.
        # Nothing written there is an authority - a lowered floor still needs the
        # host-attested record, and a free-text ``[approvals]`` line is not even a
        # floor, so it is refused rather than read as an approval.
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n', encoding="utf-8")
        findings = self.findings(base)
        self.assertTrue(findings)
        self.assertTrue(any(OWNER_APPROVAL_REQUIRED in finding for finding in findings))
        # A free-text ``[approvals]`` table is refused outright, never honoured.
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n[approvals]\n'
            '"demo-pack.freshness" = '
            + json.dumps("owner=spoof; ref=x; pack=demo-pack; check=freshness; "
                         "from_floor=90; to_floor=85; revision=1") + "\n",
            encoding="utf-8")
        self.assertTrue(self.findings(base))

    def verified_record(self, *, scope, revision, filename="approval.json",
                        owner="peteromallet", token="tok-1",
                        expires="2999-01-01T00:00:00+00:00"):
        """Write one host-attested record **outside** the workspace; return its path."""
        path = self.outside / filename
        path.write_text(json.dumps({
            "owner": owner, "token": token, "action": "pack.ratchet",
            "scope": scope, "revision": revision, "expires": expires,
            "custody": owner}), encoding="utf-8")
        return path

    def head(self):
        return _git(self.root, "rev-parse", "HEAD").strip()

    def test_a_broker_verified_approval_admits_the_lowering(self):
        # D-1: the same-pull-request lowering is admitted only through a distinct
        # trusted approval verifier - a record read out-of-band and bound to the
        # exact change (pack.check:from->to) and the exact head SHA.
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n', encoding="utf-8")
        record = self.verified_record(scope="demo-pack.freshness:90->85",
                                      revision=self.head())
        with mock.patch.dict(os.environ, {
                permissions.RATCHET_APPROVAL_ENV: str(record)}):
            self.assertEqual(self.findings(base), [])

    def test_a_verified_approval_bound_to_another_change_is_refused(self):
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n', encoding="utf-8")
        record = self.verified_record(scope="demo-pack.freshness:90->80",
                                      revision=self.head())
        with mock.patch.dict(os.environ, {
                permissions.RATCHET_APPROVAL_ENV: str(record)}):
            findings = self.findings(base)
        self.assertTrue(findings)
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_a_deleted_base_floor_is_a_floor_change_requiring_approval(self):
        # D-2: a floor recorded at the base may be lowered (with approval) but
        # never silently deleted - a deletion would erase the ratchet and hand
        # the next change a free floor. The reviewer's three-step case: base
        # floor 90 / score 95, then the entry is deleted.
        self.record(json.dumps({"score": 95}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            "# the floor is gone\n", encoding="utf-8")
        findings = self.findings(base)
        self.assertTrue(findings)
        self.assertIn("removes the committed floor 90", findings[0])
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_a_record_committed_inside_the_workspace_is_refused(self):
        # B1: a record the pull request commits inside its own tree is not a host
        # attestation, whatever path the variable points at.
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n', encoding="utf-8")
        forged = self.root / ".otto" / "forged.json"
        forged.write_text(json.dumps({
            "owner": "peteromallet", "token": "tok-forged", "action": "pack.ratchet",
            "scope": "demo-pack.freshness:90->85", "revision": self.head(),
            "expires": "2999-01-01T00:00:00+00:00",
            "custody": "peteromallet"}), encoding="utf-8")
        with mock.patch.dict(os.environ, {
                permissions.RATCHET_APPROVAL_ENV: str(forged)}):
            findings = self.findings(base)
        self.assertTrue(findings)
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_the_gate_covers_only_the_pack_check_it_was_built_for(self):
        # R3 item 4: a gate built for one ``pack.check`` never covers another; the
        # verifier is asked for the exact scope the gate holds.
        with mock.patch("otto.permissions.verified_ratchet_approval") as verify:
            verify.return_value = object()
            gate = checks._RatchetApprovalGate(self.root, "demo-pack", "freshness")
            self.assertTrue(gate.covers(90.0, 85.0))
            verify.assert_called_once_with(
                self.root, action="pack.ratchet",
                scope="demo-pack.freshness:90->85")
            verify.reset_mock()
            self.assertTrue(gate.covers_removal(90.0))
            verify.assert_called_once_with(
                self.root, action="pack.ratchet",
                scope="demo-pack.freshness:90->removed")
            verify.reset_mock()
            other = checks._RatchetApprovalGate(self.root, "other-pack", "freshness")
            other.covers(90.0, 85.0)
            verify.assert_called_once_with(
                self.root, action="pack.ratchet",
                scope="other-pack.freshness:90->85")


class PurityTests(unittest.TestCase):
    """The engine spawns nothing and opens no socket: execution is the PK-7 path."""

    def test_evaluation_makes_no_spawn_or_socket_call(self):
        with mock.patch("subprocess.Popen") as popen, \
                mock.patch("socket.socket") as sock:
            evaluate_document(PROVIDER, json.dumps({"score": 70}))
            evaluate_for_each(ForEachTests.DECL, ForEachTests.DOCS)
            import_scores(json.dumps([{"id": "T4-1"}]))
            refused_review_operation("run-batches")
        popen.assert_not_called()
        sock.assert_not_called()


class RatchetCliTests(unittest.TestCase):
    """``otto packs check`` refusals and the ``otto packs ratchet`` verb."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root = base / "workspace"
        self.root.mkdir()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "demo-pack"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")
        self.outside = base / "host-attested"
        self.outside.mkdir()
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

    def head(self):
        return _git(self.root, "rev-parse", "HEAD").strip()

    def verified_record(self, *, scope, revision, filename="approval.json",
                        owner="peteromallet", token="tok-1",
                        expires="2999-01-01T00:00:00+00:00"):
        """Write one host-attested record **outside** the workspace; return its path."""
        path = self.outside / filename
        path.write_text(json.dumps({
            "owner": owner, "token": token, "action": "pack.ratchet",
            "scope": scope, "revision": revision, "expires": expires,
            "custody": owner}), encoding="utf-8")
        return path

    def test_packs_check_refuses_run_batches(self):
        status, _, err = self.invoke("packs", "check", ".otto/packs/demo-pack",
                                     "--run-batches")
        self.assertEqual(status, 1)
        self.assertIn(f"[{FORBIDDEN_OPERATION}]", err)

    def test_packs_check_refuses_external_start_and_submission(self):
        for flag in ("--external-start", "--external-submission"):
            with self.subTest(flag=flag):
                status, _, err = self.invoke("packs", "check", ".otto/packs/demo-pack",
                                             flag)
                self.assertEqual(status, 1)
                self.assertIn(f"[{FORBIDDEN_OPERATION}]", err)

    def test_packs_check_still_validates_a_pack(self):
        status, out, _ = self.invoke("packs", "check", ".otto/packs/demo-pack")
        self.assertEqual(status, 0)
        self.assertIn("demo-pack v1: ok", out)

    def test_ratchet_raises_for_free_and_reports(self):
        status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "80")
        self.assertEqual(status, 0)
        self.assertIn("floor 80", out)
        status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness")
        self.assertEqual(status, 0)
        self.assertIn("floor 80", out)
        # Raising writes only floors - never a free-text ``[approvals]`` table
        # nothing consults.
        self.assertNotIn("[approvals]",
                         (self.root / ".otto" / "ratchet.toml").read_text())

    def test_ratchet_lowering_is_refused_without_a_verified_record(self):
        self.invoke("packs", "ratchet", "demo-pack", "freshness", "--floor", "90")
        with mock.patch.dict(os.environ, {permissions.RATCHET_APPROVAL_ENV: ""}):
            status, _, err = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                         "--floor", "70")
        self.assertEqual(status, 1)
        self.assertIn("verified owner approval", err)
        self.assertIn(permissions.RATCHET_APPROVAL_ENV, err)
        # Nothing was written: the floor never moved.
        self.assertIn("90", (self.root / ".otto" / "ratchet.toml").read_text())

    def test_the_verb_writes_only_the_floor_the_check_then_honours(self):
        # The reviewer's repro, end to end: the sanctioned verb writes the floor
        # and the shipped ``packs-ratchet`` check runs over the same tree. The two
        # must agree - with the host-attested record the verb exits 0 AND the
        # check passes; with no record the verb refuses rather than writing dead
        # state the check would reject.
        (self.pack / "pack.toml").write_text(
            'version = 1\nid = "demo-pack"\nname = "Demo"\napplies_to = "*"\n'
            '[[contributes.checks]]\nid = "freshness"\nkind = "provider_call"\n'
            'operation = "compare-windows"\nfloor = 70\n', encoding="utf-8")
        results = self.root / ".otto" / "checks" / "demo-pack"
        results.mkdir(parents=True)
        (results / "freshness.json").write_text(json.dumps({"score": 70}),
                                                encoding="utf-8")
        self.invoke("packs", "ratchet", "demo-pack", "freshness", "--floor", "90")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "tracked floor 90")
        base = self.head()
        event = self.root / "event.json"
        event.write_text(json.dumps({"pull_request": {"body": ""}}), encoding="utf-8")

        # No record: the verb refuses and writes nothing.
        with mock.patch.dict(os.environ, {permissions.RATCHET_APPROVAL_ENV: ""}):
            status, _, err = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                         "--floor", "70")
        self.assertEqual(status, 1)
        self.assertIn(permissions.RATCHET_APPROVAL_ENV, err)

        # With the host-attested record bound to this head, the verb writes the
        # floor and the same record makes the check pass over this tree.
        record = self.verified_record(scope="demo-pack.freshness:90->70",
                                      revision=self.head())
        with mock.patch.dict(os.environ, {
                permissions.RATCHET_APPROVAL_ENV: str(record)}):
            status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                         "--floor", "70")
            self.assertEqual(status, 0)
            self.assertIn("floor 70", out)
            _, check_out, check_err = self.invoke(
                "check", "--base", base, "--event", str(event))
        self.assertEqual(
            [line for line in (check_out + check_err).splitlines()
             if "packs-ratchet" in line], [])
        self.assertNotIn("[approvals]",
                         (self.root / ".otto" / "ratchet.toml").read_text())


class ManifestReaderTests(unittest.TestCase):
    """``declared_checks`` reads the pack's own manifest through ``load_pack``."""

    def test_a_declared_check_is_read_from_the_loaded_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "demo-pack"
            root.mkdir()
            (root / "pack.toml").write_text(PACK, encoding="utf-8")
            manifest = load_pack(root)
            (decl,) = declared_checks(manifest.contributes, pack=manifest.id)
            self.assertEqual(decl.floor, 80.0)
            self.assertEqual(decl.operation, "compare-windows")



# --------------------------------------------------------------------------- #
# PK-12: ``packs-isolation`` and ``adapt-facts`` — the Semantic-PR checks
# --------------------------------------------------------------------------- #
#
# Both are `pr` checks judged against a base revision from the tracked
# provenance shards a pass records. Every fixture below is a throwaway Git
# repository: a base commit, then the candidate commit that carries the shard,
# the Semantic PR document and the adapted target. Nothing spawns a provider or
# reaches the network.

PACK_ID = "demo-pack"
PASS_ID = "guide-tone"
DOCUMENT = f"semantic-prs/{PACK_ID}/{PASS_ID}.md"


class _PackPrFixture(unittest.TestCase):
    """One throwaway workspace with a base commit and a candidate commit."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "workspace"
        (self.root / "docs").mkdir(parents=True)
        (self.root / "otto.toml").write_text(WORKSPACE, encoding="utf-8")
        self.target = self.root / "docs" / "guide.md"
        self.target.write_text(self.BEFORE, encoding="utf-8")
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        self.base = self.commit("base")

    BEFORE = "# Guide\nkept\n"
    AFTER = "# Guide\nowned\n"

    def commit(self, message: str) -> str:
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "--no-gpg-sign", "-qm", message)
        return _git(self.root, "rev-parse", "HEAD").strip()

    def span(self, start: int, end: int, target: str = "docs/guide.md"):
        return A.OwnedSpan(
            A.OwnershipKey(PACK_ID, PASS_ID, "main", "1", "1"), target,
            start, end, self.BEFORE, self.AFTER, "markdown")

    def write_shard(self, spans=(), triggers=("select",)) -> A.Shard:
        shard = A.Shard(pack=PACK_ID, semantic=PASS_ID, state="applied",
                        prior_revision="origin@v1", prior_digest="d" * 64,
                        target_revision="origin@v2", approval="review:1",
                        spans=tuple(spans), triggers=tuple(triggers))
        A.write_shard(self.root, shard)
        return shard

    def document(self) -> str:
        return (self.root / DOCUMENT).read_text(encoding="utf-8")

    def isolation(self, base=None) -> list:
        workspace = load_workspace(self.root, validate_registrations=False)
        chosen = self.base if base is None else base
        return checks._packs_isolation_findings(workspace, chosen)

    def facts(self, base=None) -> list:
        workspace = load_workspace(self.root, validate_registrations=False)
        chosen = self.base if base is None else base
        return checks._adapt_facts_findings(workspace, chosen)

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, out.getvalue(), err.getvalue()

    def event(self) -> Path:
        """A minimal ``pull_request`` event, so a `pr` check is dispatched."""
        path = self.root / "event.json"
        path.write_text(json.dumps({"pull_request": {"body": ""}}), encoding="utf-8")
        return path

    def cli(self) -> str:
        """Run the whole registry as CI does, and return its output."""
        status, out, err = self.invoke("check", "--base", self.base,
                                       "--event", str(self.event()))
        self.assertEqual(status, 1)
        return out + err


class PackIsolationCheckTests(_PackPrFixture):
    """``packs-isolation``: foreign-span, out-of-target and shard-transition."""

    def test_an_edit_inside_the_owned_span_passes(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        self.assertEqual(self.isolation(), [])

    def test_a_foreign_span_edit_fails(self):
        self.target.write_text(self.AFTER + "unowned\n", encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        findings = self.isolation()
        self.assertTrue(findings, "the stray edit must be refused")
        self.assertTrue(all(FOREIGN_SPAN in finding for finding in findings), findings)

    def test_an_out_of_target_edit_fails(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        (self.root / "docs" / "other.md").write_text("stray\n", encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        findings = self.isolation()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(OUT_OF_TARGET, findings[0])
        self.assertIn("docs/other.md", findings[0])

    def test_a_shard_transition_without_a_trigger_is_refused(self):
        self.write_shard((), triggers=())
        self.commit("flip")
        findings = self.isolation()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(SHARD_TRANSITION, findings[0])

    def test_the_semantic_pr_document_and_its_shard_are_allowed(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        shard = self.write_shard((self.span(0, len(self.AFTER)),))
        A.record(self.root, shard, upstream="origin@v1 -> origin@v2")
        self.commit("adapt")
        self.assertEqual(self.isolation(), [])

    def test_a_pin_pr_may_not_carry_an_unrelated_file(self):
        vendor = self.root / ".otto" / "packs" / PACK_ID
        vendor.mkdir(parents=True)
        (vendor / "pack.toml").write_text(PACK, encoding="utf-8")
        (self.root / "guidance").mkdir()
        (self.root / "guidance" / "note.md").write_text("stray\n", encoding="utf-8")
        self.commit("pin")
        findings = self.isolation()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(OUT_OF_TARGET, findings[0])
        self.assertIn("guidance/note.md", findings[0])

    def test_an_unrelated_pr_is_not_this_checks_concern(self):
        (self.root / "guidance").mkdir()
        (self.root / "guidance" / "note.md").write_text("note\n", encoding="utf-8")
        self.commit("docs")
        self.assertEqual(self.isolation(), [])

    def test_without_a_base_the_check_is_silent(self):
        self.target.write_text(self.AFTER + "unowned\n", encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        self.assertEqual(self.isolation(base=""), [])

    def test_the_registry_dispatches_both_pk12_checks_on_a_base(self):
        workspace = load_workspace(self.root, validate_registrations=False)
        triggers = {entry.id: entry.trigger for entry in checks.workspace_registry(workspace)}
        self.assertEqual(triggers.get("packs-isolation"), "pr")
        self.assertEqual(triggers.get("adapt-facts"), "pr")

    def test_the_cli_dispatches_the_check_against_a_base(self):
        self.target.write_text(self.AFTER + "unowned\n", encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        self.assertIn("ERROR packs-isolation:", self.cli())


class AdaptFactsCheckTests(_PackPrFixture):
    """``adapt-facts``: an edited Facts block and a false fact branch."""

    def recorded(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        shard = self.write_shard((self.span(0, len(self.AFTER)),))
        return shard, A.record(self.root, shard, upstream="origin@v1 -> origin@v2")

    def test_a_byte_faithful_block_passes(self):
        self.recorded()
        self.commit("adapt")
        self.assertEqual(self.facts(), [])
        self.assertIn(A.FACTS_START, self.document())

    def test_an_edited_facts_block_fails(self):
        self.recorded()
        (self.root / DOCUMENT).write_text(
            self.document().replace("facts = 1", "facts = 2"), encoding="utf-8")
        self.commit("edit")
        findings = self.facts()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(FORGED_FACTS, findings[0])

    def test_a_false_fact_branch_fails_even_when_rehashed(self):
        shard, packet = self.recorded()
        forged = replace(packet, facts=replace(packet.facts, chunk="0" * 64))
        document = A.render_packet(forged)
        (self.root / DOCUMENT).write_text(document, encoding="utf-8")
        # Rehash the shard so the block's *bytes* are the ones it records: the
        # false branch is then the only thing left for the check to contradict.
        A.write_shard(self.root, replace(
            A.load_shard(self.root, PACK_ID, PASS_ID),
            facts=(A.Input(A.FACTS_FACT, A.facts_digest(A.facts_block(document))),
                   A.Input(A.CHUNK_FACT, forged.facts.chunk)), digest=""))
        self.commit("forge")
        self.assertEqual(shard.triggers, ("select",))
        findings = self.facts()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(FORGED_FACTS, findings[0])
        self.assertIn("chunk", findings[0])

    def test_a_record_that_makes_no_facts_claim_is_left_alone(self):
        self.write_shard((self.span(0, len(self.AFTER)),), triggers=("reopen",))
        self.commit("reopen")
        self.assertEqual(self.facts(), [])

    def test_without_a_base_the_check_is_silent(self):
        self.recorded()
        (self.root / DOCUMENT).write_text(
            self.document().replace("facts = 1", "facts = 2"), encoding="utf-8")
        self.commit("edit")
        self.assertEqual(self.facts(base=""), [])

    def test_the_cli_dispatches_adapt_facts_against_a_base(self):
        self.recorded()
        (self.root / DOCUMENT).write_text(
            self.document().replace("facts = 1", "facts = 2"), encoding="utf-8")
        self.commit("edit")
        self.assertIn("ERROR adapt-facts:", self.cli())


# --------------------------------------------------------------------------- #
# Nested workspace: the same checks with the workspace at ``<repo>/dev``
# --------------------------------------------------------------------------- #
#
# This project's workspace is ``dev/`` inside the repository, so Git reports a
# diff path repository-relative (``dev/otto.toml``) while every name the two
# PK-12 checks compare against is workspace-relative. Each refusal below is a
# regression control: it fires only once the diff paths and the base blob names
# are normalised to the workspace root, and passes vacuously when they are not.


class _NestedPackPrFixture(_PackPrFixture):
    """A throwaway Git repository whose workspace root is nested under ``dev/``."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve() / "repo"
        self.root = self.repo / "dev"
        (self.root / "docs").mkdir(parents=True)
        (self.root / "otto.toml").write_text(WORKSPACE, encoding="utf-8")
        self.target = self.root / "docs" / "guide.md"
        self.target.write_text(self.BEFORE, encoding="utf-8")
        _git(self.repo, "init", "-q")
        _git(self.repo, "config", "user.email", "t@example.com")
        _git(self.repo, "config", "user.name", "t")
        self.base = self.commit("base")


class NestedPackIsolationTests(_NestedPackPrFixture):
    """``packs-isolation`` refuses on a workspace nested inside the repository."""

    def test_a_pin_pr_carrying_an_unrelated_file_is_refused(self):
        vendor = self.root / ".otto" / "packs" / PACK_ID
        vendor.mkdir(parents=True)
        (vendor / "pack.toml").write_text(PACK, encoding="utf-8")
        (self.root / "guidance").mkdir()
        (self.root / "guidance" / "note.md").write_text("stray\n", encoding="utf-8")
        self.commit("pin")
        findings = self.isolation()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(OUT_OF_TARGET, findings[0])
        self.assertIn("guidance/note.md", findings[0])

    def test_a_foreign_span_edit_is_refused(self):
        self.target.write_text(self.AFTER + "unowned\n", encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        findings = self.isolation()
        self.assertTrue(findings, "the stray edit must be refused")
        self.assertTrue(all(FOREIGN_SPAN in finding for finding in findings), findings)

    def test_an_edit_inside_the_owned_span_passes(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        self.write_shard((self.span(0, len(self.AFTER)),))
        self.commit("adapt")
        self.assertEqual(self.isolation(), [])


class NestedAdaptFactsTests(_NestedPackPrFixture):
    """``adapt-facts`` refuses on a workspace nested inside the repository."""

    def recorded(self):
        self.target.write_text(self.AFTER, encoding="utf-8")
        shard = self.write_shard((self.span(0, len(self.AFTER)),))
        return shard, A.record(self.root, shard, upstream="origin@v1 -> origin@v2")

    def test_an_edited_facts_block_is_refused(self):
        self.recorded()
        (self.root / DOCUMENT).write_text(
            self.document().replace("facts = 1", "facts = 2"), encoding="utf-8")
        self.commit("edit")
        findings = self.facts()
        self.assertEqual(len(findings), 1, findings)
        self.assertIn(FORGED_FACTS, findings[0])

    def test_a_byte_faithful_block_passes(self):
        self.recorded()
        self.commit("adapt")
        self.assertEqual(self.facts(), [])


if __name__ == "__main__":
    unittest.main()
