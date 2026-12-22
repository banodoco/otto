"""MR-4: producer-consumer contract check.

An artifact one repository exports is proved against every repository that
consumes it. The proof is exercised in both directions: a compatible
producer/consumer pair passes, and a changed exported shape its consumer
cannot read is refused *before publication*, naming the producer, the artifact
and the name that went missing. Every fail-closed case is proved too, since an
unprovable contract must never pass.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from otto.cli import main
from otto.consumer_contract import (ContractError, prove_contract, read_contract,
                                    render_verdict, resolve_consumers, resolve_producers)


def pair(**overrides):
    """A compatible producer/consumer pair, overridable field by field."""
    contract = {
        "producers": {"core": {"core-api": ["load", "save"]}},
        "consumers": {"web": [{"producer": "core", "artifact": "core-api",
                               "reads": ["load", "save"]}]},
    }
    contract.update(overrides)
    return contract


class ResolveTests(unittest.TestCase):
    def test_producers_normalise_to_repo_artifact_names(self):
        self.assertEqual(resolve_producers({"core": {"core-api": [" load ", "save"]}}),
                         {"core": {"core-api": ("load", "save")}})

    def test_consumers_normalise_to_repo_reads(self):
        self.assertEqual(
            resolve_consumers({"web": [{"producer": "core", "artifact": "core-api",
                                        "reads": ["load"]}]}),
            {"web": ({"producer": "core", "artifact": "core-api", "reads": ("load",)},)})

    def test_an_empty_declaration_resolves_to_an_empty_mapping(self):
        self.assertEqual(resolve_producers({}), {})
        self.assertEqual(resolve_consumers({}), {})

    def test_unreadable_declarations_are_refused(self):
        for bad in (None, [], "core", 7):
            with self.subTest(bad=bad):
                with self.assertRaises(ContractError):
                    resolve_producers(bad)
                with self.assertRaises(ContractError):
                    resolve_consumers(bad)

    def test_a_read_without_producer_artifact_or_reads_is_refused(self):
        for read in ({}, {"producer": "", "artifact": "a", "reads": []},
                     {"producer": "core", "artifact": "", "reads": []},
                     {"producer": "core", "artifact": "a", "reads": "load"}):
            with self.subTest(read=read):
                with self.assertRaises(ContractError):
                    resolve_consumers({"web": [read]})


class ProveTests(unittest.TestCase):
    def test_a_compatible_pair_passes(self):
        verdict = prove_contract(pair())
        self.assertTrue(verdict["compatible"], verdict["reasons"])
        self.assertEqual(verdict["refusals"], [])
        self.assertEqual(verdict["producers"], ["core"])
        self.assertEqual(verdict["consumers"], ["web"])

    def test_a_dropped_exported_name_is_refused_at_its_line(self):
        contract = pair(producers={"core": {"core-api": ["load"]}})
        verdict = prove_contract(contract)
        self.assertFalse(verdict["compatible"])
        refusal = verdict["refusals"][0]
        self.assertEqual((refusal["producer"], refusal["consumer"], refusal["artifact"]),
                         ("core", "web", "core-api"))
        self.assertEqual(refusal["line"], 1)
        self.assertIn("'core' no longer exports save from 'core-api'", refusal["reason"])

    def test_a_dropped_artifact_is_refused(self):
        contract = pair(producers={"core": {"other": ["load", "save"]}})
        verdict = prove_contract(contract)
        self.assertFalse(verdict["compatible"])
        self.assertIn("which 'core' no longer exports", verdict["reasons"][0])

    def test_a_consumer_naming_an_unknown_producer_is_refused(self):
        contract = pair(consumers={"web": [{"producer": "ghost", "artifact": "core-api",
                                            "reads": ["load"]}]})
        verdict = prove_contract(contract)
        self.assertFalse(verdict["compatible"])
        self.assertIn("from 'ghost', which exports nothing", verdict["reasons"][0])

    def test_a_name_exported_by_one_producer_does_not_license_another(self):
        contract = {
            "producers": {"core": {"core-api": ["load"]}, "lib": {"core-api": ["load"]}},
            "consumers": {"web": [{"producer": "lib", "artifact": "core-api",
                                   "reads": ["load"]},
                                  {"producer": "core", "artifact": "core-api",
                                   "reads": ["save"]}]},
        }
        verdict = prove_contract(contract)
        self.assertFalse(verdict["compatible"])
        self.assertEqual([r["line"] for r in verdict["refusals"]], [2])

    def test_a_contract_proving_nothing_is_refused(self):
        for contract in ({"producers": {}, "consumers": {}},
                         {"producers": {"core": {"a": ["x"]}}, "consumers": {}},
                         {"producers": {}, "consumers": {"web": [
                             {"producer": "core", "artifact": "a", "reads": ["x"]}]}}):
            with self.subTest(contract=contract):
                self.assertFalse(prove_contract(contract)["compatible"])

    def test_an_unreadable_contract_is_refused_never_raised(self):
        verdict = prove_contract([{"producers": "core"}])
        self.assertFalse(verdict["compatible"])
        self.assertIn("the contract is unreadable", verdict["reasons"][0])

    def test_render_verdict_names_the_pair_or_every_refusal(self):
        self.assertIn("compatible", render_verdict(prove_contract(pair())))
        refused = render_verdict(prove_contract(pair(producers={"core": {"core-api": []}})))
        self.assertTrue(refused.startswith("refused:\n"))


class CliWiringTests(unittest.TestCase):
    """`otto contract verify` refuses a consumer-incompatible change non-zero."""

    def verify(self, contract) -> tuple[int, str]:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "contract.json"
            path.write_text(json.dumps(contract), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["contract", "verify", "--contract", str(path)])
        return code, out.getvalue()

    def test_a_compatible_pair_exits_zero(self):
        code, out = self.verify(pair())
        self.assertEqual(code, 0, out)
        self.assertIn("compatible", out)

    def test_a_changed_exported_shape_is_refused_non_zero(self):
        code, out = self.verify(pair(producers={"core": {"core-api": ["load"]}}))
        self.assertEqual(code, 1)
        self.assertIn("no longer exports save", out)

    def test_an_unreadable_contract_is_a_usage_failure(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ContractError):
                read_contract(path)


if __name__ == "__main__":
    unittest.main()
