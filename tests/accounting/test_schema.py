"""CA-1a.0: the local accounting schemas and the seeded ``pricing.yaml``.

Three things are pinned here on purpose:

* the **frozen HB-5 v1 row** — its field sets and the exact bytes of one row are
  asserted against the live ``otto.usage`` implementation and a recorded hash,
  so a later change to the v1 contract fails loudly instead of silently;
* the **v2 leaf row** — the canonical ``invocation_id`` is the origin-lineage
  identity, and a cross-version read is refused in both directions;
* the **``pricing.yaml``** schema — the shipped template parses and validates,
  the past-edit lint is append-only, and ``unpriced`` is never a silent ``$0``.
"""
import json
from hashlib import sha256
from pathlib import Path
import unittest

from otto import usage
from otto.accounting import schema

# The exact stored bytes of one HB-5 v1 row (canonical JSON plus the trailing
# newline ``append_record`` writes) and its SHA-256, recorded before any v2
# work. If this fails, the v1 contract moved and the freeze is broken.
V1_FIXTURE_LINE = (
    '{"actor":"worker-1","basis":"runtime-observed",'
    '"event_id":"a25db6cb2081931686a78c8a301b1f85755f33d59ec5d9f54e8c465dc3fdaecc",'
    '"evidence":"receipt-1","host_binding":"binding-1","invocation_id":"inv-1",'
    '"model":"m","observed_at":"2026-12-10T01:00:00Z","override":null,'
    '"provider":"p","reasoning_effort":"high","role":"worker","route":"N",'
    '"run":"run-1","schema":1,"supersedes":null,"task":"HB-5",'
    '"tokens":{"input":10,"output":5,"total":15}}\n'
)
V1_FIXTURE_SHA256 = "ab119ae830942f41811c1a67418f091a586f4ebb4b75d5117e60f37277679a50"

# The seeded template ships beside the module it documents.
TEMPLATE = Path(schema.__file__).with_name("pricing.template.yaml")


def v1_event():
    """Rebuild the frozen v1 row through the live HB-5 implementation."""
    return usage.make_record(
        invocation_id="inv-1", run="run-1", actor="worker-1",
        host_binding="binding-1", observed_at="2026-12-10T01:00:00Z",
        route="N", role="worker", task="HB-5", basis="runtime-observed",
        evidence="receipt-1", reasoning_effort="high", provider="p",
        model="m", override=None, tokens={"input": 10, "output": 5, "total": 15})


def v2_row(**overrides):
    values = {
        "root_session_id": "root-1", "entry_id": "entry-1",
        "session_timestamp": "2026-12-01T00:00:00Z",
        "run": "run-1", "actor": "worker-1", "host_binding": "binding-1",
        "observed_at": "2026-12-01T00:00:01Z", "route": "N", "role": "worker",
        "task": "CA-1a.0", "basis": "runtime-observed", "evidence": "receipt-1",
        "project": "otto", "workspace": "otto-dev", "lane": "live-improvement-loop",
        "agent_type": "task",
        "tokens": {"input": 10, "output": 5, "total": 15,
                   "cache_read": 2, "cache_write": 1, "reasoning": 3},
    }
    values.update(overrides)
    return schema.make_v2_row(**values)


def pricing_doc(**overrides):
    doc = {"schema": 1, "models": {
        "team/model-a": [{"effective_from": "2026-01-01T00:00:00Z",
                          "basis": "per_token",
                          "rates": {"input": 1.0, "output": 2.0}}]}}
    doc.update(overrides)
    return doc


class FrozenV1Contract(unittest.TestCase):
    """The v1 field sets and bytes must not move."""

    def test_field_sets_match_the_live_v1_implementation(self):
        self.assertEqual(schema.V1_REQUIRED_FIELDS, usage.REQUIRED_FIELDS)
        self.assertEqual(schema.V1_OPTIONAL_FIELDS, usage.OPTIONAL_FIELDS)
        self.assertEqual(schema.V1_EVENT_FIELDS, usage.EVENT_FIELDS)
        self.assertEqual(schema.V1_STORED_FIELDS, usage.STORED_FIELDS)
        self.assertEqual(schema.V1_TOKEN_KEYS, usage.TOKEN_KEYS)
        self.assertEqual(schema.V1_BASES, usage.BASES)

    def test_recorded_fixture_bytes_and_hash_are_unchanged(self):
        line = schema.canonical_json(v1_event()) + "\n"
        self.assertEqual(line, V1_FIXTURE_LINE)
        self.assertEqual(sha256(line.encode("utf-8")).hexdigest(), V1_FIXTURE_SHA256)

    def test_a_v1_row_revalidates_byte_identically(self):
        event = v1_event()
        verified = schema.validate_v1_row(event)
        self.assertEqual(schema.canonical_json(verified), schema.canonical_json(event))
        self.assertEqual(verified["event_id"], event["event_id"])

    def test_a_tampered_v1_row_is_refused(self):
        event = dict(v1_event())
        event["tokens"] = {"input": 99, "output": 5, "total": 15}
        with self.assertRaises(schema.SchemaError):
            schema.validate_v1_row(event)


class V2LeafRow(unittest.TestCase):

    def test_invocation_id_is_the_origin_lineage_identity(self):
        row = v2_row()
        self.assertEqual(row["schema"], schema.SCHEMA_V2)
        self.assertEqual(row["invocation_id"], schema.canonical_invocation_id(
            root_session_id="root-1", entry_id="entry-1",
            session_timestamp="2026-12-01T00:00:00Z"))
        self.assertEqual(schema.read_row(row)[0], schema.SCHEMA_V2)

    def test_a_copy_or_fork_collapses_to_one_identity(self):
        first, second = v2_row(), v2_row()
        self.assertTrue(schema.lineage_matches(first, second))
        self.assertEqual(first["invocation_id"], second["invocation_id"])

    def test_a_divergent_collision_shares_identity_but_not_fingerprint(self):
        first = v2_row()
        second = v2_row(tokens={"input": 99, "output": 5, "total": 104})
        self.assertTrue(schema.lineage_matches(first, second))
        self.assertNotEqual(schema.content_fingerprint(first),
                            schema.content_fingerprint(second))

    def test_a_non_canonical_invocation_id_is_refused(self):
        row = v2_row()
        row["invocation_id"] = "0" * 64
        with self.assertRaises(schema.SchemaError):
            schema.validate_v2_row(row)

    def test_unknown_token_keys_are_refused(self):
        with self.assertRaises(schema.SchemaError):
            v2_row(tokens={"input": 1, "output": 1, "total": 2, "cache_hit": 9})

    def test_observed_at_defaults_to_now_when_omitted(self):
        row = v2_row()
        del row["observed_at"]
        del row["event_id"]
        rebuilt = schema.make_v2_row(**{k: v for k, v in row.items() if k != "schema"})
        self.assertIn("observed_at", rebuilt)


class CrossVersionReads(unittest.TestCase):

    def test_a_v2_row_cannot_be_read_as_v1(self):
        row = v2_row()
        row["schema"] = schema.SCHEMA_V1
        with self.assertRaises(schema.SchemaError):
            schema.validate_v1_row(row)

    def test_a_v1_row_cannot_be_read_as_v2(self):
        row = v1_event()
        row["schema"] = schema.SCHEMA_V2
        with self.assertRaises(schema.SchemaError):
            schema.validate_v2_row(row)

    def test_an_unknown_schema_is_refused(self):
        for bad in (None, 0, 3, True, "1"):
            with self.assertRaises(schema.SchemaError):
                schema.detect_schema({"schema": bad})


class SeededTemplate(unittest.TestCase):
    """The shipped ``pricing.yaml`` parses and validates with the stdlib reader."""

    @classmethod
    def setUpClass(cls):
        cls.document = schema.parse_pricing_yaml(TEMPLATE.read_text(encoding="utf-8"))

    def test_the_shipped_template_validates(self):
        pricing = schema.validate_pricing(self.document)
        self.assertEqual(pricing.schema, schema.PRICING_SCHEMA)
        self.assertGreater(len(pricing.models), 0)

    def test_every_routed_model_is_named_or_explicitly_unpriced(self):
        # No model is silently `$0`: each entry carries rates or a reason.
        for entries in self.document["models"].values():
            for entry in entries:
                has_rates = entry.get("rates") is not None
                self.assertTrue(has_rates or entry.get("unpriced"),
                                f"entry without rates or a reason: {entry!r}")

    def test_the_seed_generator_covers_every_model_it_is_given(self):
        seed = schema.seed_pricing(["b/model", "a/model", "a/model"])
        self.assertEqual(sorted(seed["models"]), ["a/model", "b/model"])
        pricing = schema.validate_pricing(seed)
        entry = pricing.rate_for("a/model")
        self.assertTrue(entry.unpriced)
        self.assertIsNone(entry.rates)
        self.assertTrue(entry.reason)


class PricingSchema(unittest.TestCase):

    def test_version_is_the_document_hash(self):
        first = schema.pricing_version(pricing_doc())
        reordered = {"models": pricing_doc()["models"], "schema": 1}
        self.assertEqual(first, schema.pricing_version(reordered))
        changed = pricing_doc()
        changed["models"]["team/model-a"][0]["rates"]["input"] = 9.0
        self.assertNotEqual(first, schema.pricing_version(changed))

    def test_capacity_endpoint_requires_idle_capacity(self):
        missing = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "capacity_endpoint",
             "rates": {"gpu_hour_usd": 3.5}}]}}
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(missing)
        complete = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "capacity_endpoint",
             "rates": {"gpu_hour_usd": 3.5, "idle_capacity_usd": 0.4}}]}}
        entry = schema.validate_pricing(complete).rate_for("m")
        self.assertEqual(entry.basis, schema.BASIS_CAPACITY_ENDPOINT)

    def test_a_rate_that_does_not_match_its_basis_is_refused(self):
        bad = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "host_interval",
             "rates": {"gpu_hour_usd": 3.5}}]}}
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(bad)

    def test_rates_and_unpriced_are_mutually_exclusive(self):
        both = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "per_token",
             "rates": {"input": 1.0}, "unpriced": "why not"}]}}
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(both)
        neither = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "per_token"}]}}
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(neither)

    def test_an_unknown_model_is_a_refusal_never_zero(self):
        pricing = schema.validate_pricing(pricing_doc())
        with self.assertRaises(schema.PricingError):
            pricing.rate_for("team/never-seen")

    def test_entries_must_be_ordered_and_unique(self):
        unsorted_doc = {"schema": 1, "models": {"m": [
            {"effective_from": "2026-06-01T00:00:00Z", "basis": "per_token",
             "rates": {"input": 1.0}},
            {"effective_from": "2026-01-01T00:00:00Z", "basis": "per_token",
             "rates": {"input": 2.0}}]}}
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(unsorted_doc)

    def test_an_unknown_top_level_key_is_refused(self):
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing({"schema": 1, "models": {"m": [
                {"effective_from": "2026-01-01T00:00:00Z", "basis": "per_token",
                 "rates": {"input": 1.0}}]}, "extra": True})

    def test_a_past_entry_cannot_be_edited(self):
        old = pricing_doc()
        new = pricing_doc()
        new["models"]["team/model-a"][0]["rates"]["input"] = 5.0
        with self.assertRaises(schema.PricingError):
            schema.check_no_past_edits(old, new, now="2026-06-01T00:00:00Z")

    def test_a_new_entry_is_an_allowed_append(self):
        old = pricing_doc()
        new = pricing_doc()
        new["models"]["team/model-a"].append(
            {"effective_from": "2027-01-01T00:00:00Z", "basis": "per_token",
             "rates": {"input": 5.0, "output": 8.0}})
        schema.check_no_past_edits(old, new, now="2026-06-01T00:00:00Z")

    def test_a_future_entry_may_still_be_corrected(self):
        future = {"effective_from": "2030-01-01T00:00:00Z", "basis": "per_token",
                  "rates": {"input": 1.0}}
        old = {"schema": 1, "models": {"m": [future]}}
        corrected = {"schema": 1, "models": {"m": [
            {"effective_from": "2030-01-01T00:00:00Z", "basis": "per_token",
             "rates": {"input": 9.0}}]}}
        schema.check_no_past_edits(old, corrected, now="2026-06-01T00:00:00Z")

    def test_a_dropped_past_entry_is_refused(self):
        old = pricing_doc()
        with self.assertRaises(schema.PricingError):
            schema.check_no_past_edits(old, {"schema": 1, "models": {}},
                                       now="2026-06-01T00:00:00Z")


class CreditPools(unittest.TestCase):

    def test_an_unknown_balance_is_none_never_zero(self):
        doc = pricing_doc(credit_pools=[{"name": "pool-a", "basis": "per_token",
                                         "balance_usd": schema.UNKNOWN}])
        pool = schema.validate_pricing(doc).credit_pools[0]
        self.assertIsNone(pool.balance_usd)
        self.assertIsNot(pool.balance_usd, 0)

    def test_pools_are_ordered_deterministically(self):
        doc = pricing_doc(credit_pools=[
            {"name": "pool-b", "basis": "per_token", "balance_usd": 1},
            {"name": "pool-a", "basis": "per_token", "balance_usd": 2}])
        pools = schema.validate_pricing(doc).credit_pools
        self.assertEqual([pool.name for pool in pools], ["pool-a", "pool-b"])

    def test_a_duplicate_or_unknown_basis_pool_is_refused(self):
        duplicate = pricing_doc(credit_pools=[
            {"name": "pool-a", "basis": "per_token", "balance_usd": 1},
            {"name": "pool-a", "basis": "per_token", "balance_usd": 2}])
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(duplicate)
        unknown = pricing_doc(credit_pools=[
            {"name": "pool-a", "basis": "per_month", "balance_usd": 1}])
        with self.assertRaises(schema.PricingError):
            schema.validate_pricing(unknown)


class PricingSubsetReader(unittest.TestCase):

    def test_it_reads_mappings_sequences_and_scalars(self):
        parsed = schema.parse_pricing_yaml(
            "schema: 1\n"
            "models:\n"
            "  team/model:\n"
            "    - effective_from: \"2026-01-01T00:00:00Z\"\n"
            "      basis: per_token\n"
            "      rates:\n"
            "        input: 1.5\n"
            "        output: 2\n"
            "credit_pools: []\n")
        self.assertEqual(parsed["schema"], 1)
        self.assertEqual(parsed["models"]["team/model"][0]["rates"],
                         {"input": 1.5, "output": 2})
        self.assertEqual(parsed["credit_pools"], [])

    def test_a_tab_is_refused(self):
        with self.assertRaises(schema.PricingError):
            schema.parse_pricing_yaml("schema:\t1\n")

    def test_a_non_empty_flow_collection_is_refused(self):
        with self.assertRaises(schema.PricingError):
            schema.parse_pricing_yaml("models: [a, b]\n")

    def test_a_duplicate_key_is_refused(self):
        with self.assertRaises(schema.PricingError):
            schema.parse_pricing_yaml("schema: 1\nschema: 2\n")

    def test_json_text_is_not_silently_accepted(self):
        with self.assertRaises(schema.PricingError):
            schema.parse_pricing_yaml(json.dumps({"schema": 1}))


if __name__ == "__main__":
    unittest.main()
