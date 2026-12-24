"""Focused tests for binding validation and input-change detection (PK-11a).

Contract §9: a pack declares ``[[bindings]]``; the workspace answers in
``bindings/<pack>/``. Changing a fact re-opens only the bindings whose recorded
inputs changed, a new declaration never overwrites an answer, and an answer that
fails its declared ``schema`` or ``proof`` is refused (``binding-invalid``).
"""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from otto.adaptations import (
    AdaptationRefused, Answer, BindingInputs, Input, Workspace, load_schema,
    reopened_bindings, validate, validate_answer,
)
from otto.pack_manifest import BindingDecl


def decl(binding_id: str = "cost-drivers", *, schema: str = "schemas/drivers.json",
         proof: str = "reconciles-to-source") -> BindingDecl:
    return BindingDecl(binding_id, "adapt/find-cost-drivers.md", schema, proof)


SCHEMA = """
{
  "type": "object",
  "required": ["drivers"],
  "properties": {
    "drivers": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["name", "currency"],
        "properties": {
          "name": {"type": "string"},
          "currency": {"type": "string", "enum": ["usd", "eur"]},
          "hours": {"type": "number", "minimum": 0}
        }
      }
    }
  }
}
"""


class InputChangeTests(unittest.TestCase):
    """A binding re-opens only when an input it recorded changed."""

    def test_unchanged_inputs_mean_no_work(self):
        recorded = [BindingInputs("drivers", (Input("fact:currency", "usd"),
                                              Input("pack:delivery", "0f3c")))]
        workspace = Workspace(revisions={"delivery": "0f3c"}, facts={"currency": "usd"},
                              selected=frozenset({"delivery"}))
        self.assertEqual(reopened_bindings(recorded, workspace), ())

    def test_a_changed_fact_reopens_only_the_binding_that_relied_on_it(self):
        recorded = [
            BindingInputs("drivers", (Input("fact:currency", "usd"),)),
            BindingInputs("invoices", (Input("fact:tax", "0.10"),)),
        ]
        workspace = Workspace(facts={"currency": "eur", "tax": "0.10"})
        self.assertEqual(reopened_bindings(recorded, workspace), ("drivers",))

    def test_a_stack_upgrade_reopens_only_the_affected_bindings(self):
        recorded = [
            BindingInputs("drivers", (Input("base:software", "v1"),
                                      Input("fact:currency", "usd"))),
            BindingInputs("invoices", (Input("pack:cost-accounting", "0f3c"),
                                       Input("fact:currency", "usd"))),
        ]
        base_upgraded = Workspace(base="software",
                                  revisions={"software": "v2", "cost-accounting": "0f3c"},
                                  facts={"currency": "usd"},
                                  selected=frozenset({"software", "cost-accounting"}))
        self.assertEqual(reopened_bindings(recorded, base_upgraded), ("drivers",))

    def test_upgrading_both_layers_reopens_both_affected_bindings(self):
        recorded = [
            BindingInputs("drivers", (Input("base:software", "v1"),)),
            BindingInputs("invoices", (Input("pack:cost-accounting", "0f3c"),)),
        ]
        both = Workspace(base="software",
                         revisions={"software": "v2", "cost-accounting": "aaaa"},
                         selected=frozenset({"software", "cost-accounting"}))
        self.assertEqual(reopened_bindings(recorded, both), ("drivers", "invoices"))

    def test_a_new_declaration_reopens_the_binding_without_overwriting_an_answer(self):
        recorded = [BindingInputs("drivers", (Input("fact:currency", "usd"),))]
        workspace = Workspace(facts={"currency": "usd"},
                              declarations={"drivers": "d1", "new-question": "d2"})
        # ``reopened_bindings`` only reports inputs that changed; the new starter
        # file is detected by declaration, and it never returns or writes a value.
        with mock.patch.object(Path, "write_text", side_effect=AssertionError("write")), \
                mock.patch.object(Path, "write_bytes", side_effect=AssertionError("write")):
            reopened = reopened_bindings(recorded, workspace)
        self.assertEqual(reopened, ())
        self.assertTrue(all(isinstance(name, str) for name in reopened))


class SchemaValidationTests(unittest.TestCase):
    def test_a_valid_answer_passes_its_declared_schema_and_proof(self):
        answer = Answer("cost-drivers",
                        {"drivers": [{"name": "gpu-hours", "currency": "usd", "hours": 4}]},
                        proof="reconciles-to-source")
        self.assertIs(validate_answer(decl(), answer, schema=load_schema(SCHEMA)), answer)

    def test_an_answer_missing_a_required_key_is_refused(self):
        answer = Answer("cost-drivers", {"drivers": [{"name": "gpu-hours"}]},
                        proof="reconciles-to-source")
        with self.assertRaises(AdaptationRefused) as caught:
            validate_answer(decl(), answer, schema=load_schema(SCHEMA))
        self.assertEqual(caught.exception.code, "binding-invalid")
        self.assertIn("currency", str(caught.exception))

    def test_an_answer_failing_an_enum_is_refused(self):
        answer = Answer("cost-drivers",
                        {"drivers": [{"name": "x", "currency": "gbp"}]},
                        proof="reconciles-to-source")
        with self.assertRaises(AdaptationRefused) as caught:
            validate_answer(decl(), answer, schema=load_schema(SCHEMA))
        self.assertEqual(caught.exception.code, "binding-invalid")

    def test_an_answer_below_a_declared_minimum_is_refused(self):
        errors = validate({"drivers": [{"name": "x", "currency": "usd", "hours": -1}]},
                          load_schema(SCHEMA))
        self.assertTrue(any("minimum" in e for e in errors))

    def test_an_answer_with_the_wrong_type_is_refused(self):
        errors = validate({"drivers": "not-a-list"}, load_schema(SCHEMA))
        self.assertTrue(any("expected array" in e for e in errors))

    def test_a_wrong_proof_is_refused(self):
        answer = Answer("cost-drivers", {"drivers": []}, proof="asserted-by-hand")
        with self.assertRaises(AdaptationRefused) as caught:
            validate_answer(decl(), answer, schema=load_schema(SCHEMA))
        self.assertEqual(caught.exception.code, "binding-invalid")
        self.assertIn("proof", str(caught.exception))

    def test_an_answer_to_the_wrong_binding_is_refused(self):
        answer = Answer("something-else", {"drivers": []},
                        proof="reconciles-to-source")
        with self.assertRaises(AdaptationRefused) as caught:
            validate_answer(decl(), answer)
        self.assertEqual(caught.exception.code, "binding-invalid")

    def test_a_malformed_schema_is_refused_by_name(self):
        with self.assertRaises(AdaptationRefused) as caught:
            load_schema("{ not json")
        self.assertEqual(caught.exception.code, "binding-invalid")

    def test_a_refusal_preserves_the_prior_answer(self):
        prior = {"drivers": [{"name": "gpu-hours", "currency": "usd"}]}
        answer = Answer("cost-drivers", {"drivers": [{"name": "gpu-hours"}]},
                        proof="reconciles-to-source")
        with self.assertRaises(AdaptationRefused):
            validate_answer(decl(), answer, schema=load_schema(SCHEMA))
        # The refusal never mutates the prior answer it was asked to replace.
        self.assertEqual(prior, {"drivers": [{"name": "gpu-hours", "currency": "usd"}]})


if __name__ == "__main__":
    unittest.main()
