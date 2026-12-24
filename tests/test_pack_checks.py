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

from otto import checks
from otto.checks import (BAD_RESULT, BELOW_FLOOR, CandidateRounds, MISSING_BACKEND,
                         TIMEOUT, evaluate_document, evaluate_for_each, import_scores,
                         select_results)
from otto.cli import main
from otto.config import load_workspace
from otto.pack_manifest import (CheckDecl, FORBIDDEN_OPERATION,
                                OWNER_APPROVAL_REQUIRED, PackRefused,
                                declared_checks, load_pack, lower_ratchet,
                                parse_ratchet_approval, refused_review_operation)


PROVIDER = CheckDecl(id="freshness", kind="provider_call", operation="compare-windows",
                     floor=80.0, direction="raise", pack="cost-accounting")

#: A bound owner approval naming one demo-pack lowering (contract D-1).
APPROVAL = ("owner=peteromallet; ref=inputs.md#2026-12-20-floor-change; "
            "pack=demo-pack; check=freshness; from_floor=90; to_floor=70; revision=1")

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
    """A ``direction="raise"`` ratchet refuses a lower score without owner approval."""

    APPROVAL = ("owner=peteromallet; ref=inputs.md#2026-12-20-floor-change; "
                "pack=cost-accounting; check=freshness; from_floor=90; to_floor=85; "
                "revision=1")

    def test_lower_than_baseline_needs_owner_approval(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": 85}), baseline=90.0)
        self.assertEqual(len(findings), 1)
        self.assertIn("lowers the ratchet from 90", findings[0])
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_an_arbitrary_string_does_not_admit_a_lowering(self):
        findings = evaluate_document(PROVIDER, json.dumps({"score": 85}),
                                     baseline=90.0, approval="x")
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def test_a_bound_owner_approval_admits_exactly_this_lowering(self):
        approval = parse_ratchet_approval(self.APPROVAL)
        self.assertEqual(evaluate_document(
            PROVIDER, json.dumps({"score": 85}), baseline=90.0, approval=approval), [])
        # An approval for a different check, or a different floor pair, is refused.
        other = parse_ratchet_approval(self.APPROVAL.replace("check=freshness",
                                                             "check=other"))
        self.assertTrue(evaluate_document(PROVIDER, json.dumps({"score": 85}),
                                          baseline=90.0, approval=other))
        wrong_floor = parse_ratchet_approval(self.APPROVAL.replace("to_floor=85",
                                                                   "to_floor=80"))
        self.assertTrue(evaluate_document(PROVIDER, json.dumps({"score": 85}),
                                          baseline=90.0, approval=wrong_floor))

    def test_a_higher_score_raises_freely(self):
        self.assertEqual(evaluate_document(
            PROVIDER, json.dumps({"score": 95}), baseline=90.0), [])

    def test_lower_ratchet_refuses_an_incomplete_or_absent_approval(self):
        for approval in (None, "x", "owner=o; ref=r"):
            with self.subTest(approval=approval):
                parsed = (parse_ratchet_approval(approval)
                          if approval and "from_floor" in approval else approval)
                with self.assertRaises(PackRefused) as caught:
                    lower_ratchet(90.0, 85.0, pack="cost-accounting", check="freshness",
                                  approval=parsed)
                self.assertEqual(caught.exception.code, OWNER_APPROVAL_REQUIRED)

    def test_lower_ratchet_refuses_an_expired_or_replayed_approval(self):
        approval = parse_ratchet_approval(
            self.APPROVAL.replace("revision=1", "revision=1; expires=2026-01-01"))
        with self.assertRaises(PackRefused) as expired:
            lower_ratchet(90.0, 85.0, pack="cost-accounting", check="freshness",
                          approval=approval, today="2026-12-24")
        self.assertIn("expired", str(expired.exception))
        with self.assertRaises(PackRefused) as replayed:
            lower_ratchet(90.0, 85.0, pack="cost-accounting", check="freshness",
                          approval=approval, seen={approval.ref})
        self.assertIn("already been used", str(replayed.exception))

    def test_lower_ratchet_accepts_a_raising_and_a_bound_lowering(self):
        self.assertEqual(lower_ratchet(90.0, 95.0), 95.0)
        self.assertEqual(lower_ratchet(90.0, 85.0, pack="cost-accounting",
                                       check="freshness",
                                       approval=parse_ratchet_approval(self.APPROVAL)), 85.0)
        self.assertEqual(lower_ratchet(None, 10.0), 10.0)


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
        self.root = Path(temporary.name).resolve()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "demo-pack"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")
        self.results = self.root / ".otto" / "checks" / "demo-pack"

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
        import subprocess

        state = self.root / ".otto" / "ratchet.toml"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(floors, encoding="utf-8")

        def git(*args):
            subprocess.run(["git", *args], cwd=self.root, check=True,
                           capture_output=True)

        git("init", "-q")
        git("config", "user.email", "t@example.com")
        git("config", "user.name", "t")
        git("add", "-A")
        git("commit", "-qm", "base")
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout.strip()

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
        # The reviewer's repro: the pull request writes its own ``[approvals]``
        # line into the very ``.otto/ratchet.toml`` it is editing. That is
        # unauthenticated free text, so it must not admit the score lowering.
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 90.0\n[approvals]\n'
            '"demo-pack.freshness" = '
            + json.dumps("owner=spoof; ref=x; pack=demo-pack; check=freshness; "
                         "from_floor=90; to_floor=85; revision=1") + "\n",
            encoding="utf-8")
        findings = self.findings(base)
        self.assertTrue(findings)
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])

    def verified_record(self, *, scope, revision, filename="approval.json",
                        owner="peteromallet", token="tok-1",
                        expires="2999-01-01T00:00:00+00:00"):
        """Write one broker-attested approval record and return its path."""
        path = self.root / filename
        path.write_text(json.dumps({
            "owner": owner, "token": token, "action": "pack.ratchet",
            "scope": scope, "revision": revision, "expires": expires,
            "custody": owner}), encoding="utf-8")
        return path

    def head(self):
        import subprocess

        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root,
                              check=True, capture_output=True, text=True).stdout.strip()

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
                checks.RATCHET_APPROVAL_ENV: str(record)}):
            self.assertEqual(self.findings(base), [])

    def test_a_verified_approval_bound_to_another_change_is_refused(self):
        self.record(json.dumps({"score": 85}))
        base = self.commit_base('[demo-pack]\nfreshness = 90.0\n')
        (self.root / ".otto" / "ratchet.toml").write_text(
            '[demo-pack]\nfreshness = 85.0\n', encoding="utf-8")
        record = self.verified_record(scope="demo-pack.freshness:90->80",
                                      revision=self.head())
        with mock.patch.dict(os.environ, {
                checks.RATCHET_APPROVAL_ENV: str(record)}):
            findings = self.findings(base)
        self.assertTrue(findings)
        self.assertIn(f"[{OWNER_APPROVAL_REQUIRED}]", findings[0])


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
        self.root = Path(temporary.name).resolve()
        (self.root / "otto.toml").write_text(WORKSPACE + SELECTION, encoding="utf-8")
        self.pack = self.root / ".otto" / "packs" / "demo-pack"
        self.pack.mkdir(parents=True)
        (self.pack / "pack.toml").write_text(PACK, encoding="utf-8")

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["--root", str(self.root), *args])
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()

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

    def test_ratchet_raises_and_reports(self):
        status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "80")
        self.assertEqual(status, 0)
        self.assertIn("floor 80", out)
        status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness")
        self.assertEqual(status, 0)
        self.assertIn("floor 80", out)

    def test_ratchet_lowering_is_refused_without_owner_approval(self):
        self.invoke("packs", "ratchet", "demo-pack", "freshness", "--floor", "90")
        status, _, err = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "70")
        self.assertEqual(status, 1)
        self.assertIn("owner approval", err)
        # An unbound free-text approval no longer admits a lowering.
        status, _, err = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "70", "--owner-approval",
                                     "inputs.md 2026-12-20")
        self.assertEqual(status, 1)
        self.assertIn("owner approval", err)

    def test_ratchet_lowering_is_admitted_with_a_bound_owner_approval(self):
        self.invoke("packs", "ratchet", "demo-pack", "freshness", "--floor", "90")
        status, out, _ = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "70", "--owner-approval", APPROVAL)
        self.assertEqual(status, 0)
        self.assertIn("floor 70", out)
        state = (self.root / ".otto" / "ratchet.toml").read_text()
        self.assertIn("70", state)
        self.assertIn("2026-12-20-floor-change", state)
        # The same approval cannot be replayed against another lowering.
        self.invoke("packs", "ratchet", "demo-pack", "freshness", "--floor", "90")
        status, _, err = self.invoke("packs", "ratchet", "demo-pack", "freshness",
                                     "--floor", "70", "--owner-approval", APPROVAL)
        self.assertEqual(status, 1)
        self.assertIn("already been used", err)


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


if __name__ == "__main__":
    unittest.main()
