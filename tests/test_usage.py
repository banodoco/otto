"""HB-5: private append-only model-usage record and public summary.

Covers the frozen v1 store row and the additive v2 leaf row (CA-1a) side by
side. The pre-change v1 fixture -- its exact stored bytes and its SHA-256 --
lives in one home, ``tests/accounting/test_schema.py``, and is re-verified here
*inside a store that also carries v2 rows*.
"""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
import tempfile
import unittest
from pathlib import Path

from otto import cli, usage
from otto.accounting import schema
from tests.accounting.test_schema import V1_FIXTURE_LINE, V1_FIXTURE_SHA256, v1_event


SECRET_PROVIDER = "secret-provider-xyz"
SECRET_MODEL = "secret-model-xyz"
SECRET_OVERRIDE = "secret-override-xyz"
SECRET_EVIDENCE = "secret-evidence-xyz"


def record(**overrides):
    values = {
        "invocation_id": "inv-1", "run": "run-1", "actor": "worker-1",
        "host_binding": "binding-1", "observed_at": "2026-12-10T01:00:00Z",
        "route": "N", "role": "worker", "task": "HB-5",
        "basis": "runtime-observed", "evidence": SECRET_EVIDENCE,
        "reasoning_effort": "high", "provider": SECRET_PROVIDER,
        "model": SECRET_MODEL, "override": SECRET_OVERRIDE,
        "tokens": {"input": 10, "output": 5, "total": 15},
    }
    values.update(overrides)
    return usage.make_record(**values)


def v2_record(**overrides):
    """One valid v2 leaf row built through the live HB-5 writer."""
    values = {
        "root_session_id": "root-1", "entry_id": "entry-1",
        "session_timestamp": "2026-12-01T00:00:00Z",
        "run": "run-1", "actor": "worker-1", "host_binding": "binding-1",
        "observed_at": "2026-12-01T00:00:01Z", "route": "N", "role": "worker",
        "task": "CA-1a", "basis": "runtime-observed", "evidence": SECRET_EVIDENCE,
        "project": "otto", "workspace": "otto-dev", "lane": "live-improvement-loop",
        "agent_type": "task",
        "tokens": {"input": 10, "output": 5, "total": 15,
                   "cache_read": 2, "cache_write": 1, "reasoning": 3},
    }
    values.update(overrides)
    return usage.make_v2_record(**values)


def run_cli(*args):
    output, error = io.StringIO(), io.StringIO()
    with redirect_stdout(output), redirect_stderr(error):
        code = cli.main(list(args))
    return code, output.getvalue(), error.getvalue()


class UsageRecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-usage-")
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name) / "private" / "model-usage.jsonl"

    def lines(self):
        return self.store.read_text(encoding="utf-8").splitlines()

    def test_append_and_summary_groups_by_route_role_task_and_basis(self):
        usage.append_record(self.store, record())
        usage.append_record(self.store, record(
            invocation_id="inv-2", route="X", role="reviewer", task="HB-5",
            basis="self-reported", evidence=None, reasoning_effort=None,
            tokens=None))
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "complete")
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["total_invocations"], 2)
        self.assertEqual(summary["by_basis"],
                         {"runtime-observed": 1, "self-reported": 1})
        self.assertEqual(summary["groups"], [
            {"route": "N", "role": "worker", "task": "HB-5",
             "basis": "runtime-observed", "invocations": 1,
             "effort_known": 1, "effort_unknown": 0},
            {"route": "X", "role": "reviewer", "task": "HB-5",
             "basis": "self-reported", "invocations": 1,
             "effort_known": 0, "effort_unknown": 1},
        ])

    def test_summary_never_exports_private_identities_or_evidence(self):
        usage.append_record(self.store, record())
        rendered = json.dumps(usage.summarize(self.store))
        text = usage.render_summary(usage.summarize(self.store))
        for secret in (SECRET_PROVIDER, SECRET_MODEL, SECRET_OVERRIDE,
                       SECRET_EVIDENCE, "worker-1", "binding-1"):
            self.assertNotIn(secret, rendered)
            self.assertNotIn(secret, text)
        self.assertIn(SECRET_PROVIDER, self.store.read_text(encoding="utf-8"))

    def test_retry_with_same_invocation_and_payload_does_not_double_count(self):
        first = usage.append_record(self.store, record())
        again = usage.append_record(self.store, record())
        self.assertTrue(first.created)
        self.assertFalse(again.created)
        self.assertEqual(again.event["event_id"], first.event["event_id"])
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(usage.summarize(self.store)["total_invocations"], 1)

    def test_correction_appends_superseding_event_and_replaces_grouping(self):
        original = usage.append_record(self.store, record()).event
        correction = usage.make_record(
            invocation_id="inv-1", run="run-1", actor="worker-1",
            host_binding="binding-1", observed_at="2026-12-10T01:05:00Z",
            route="X", role="worker", task="HB-5b", basis="self-reported",
            evidence=None, reasoning_effort="unknown", tokens=None,
            supersedes=original["event_id"])
        outcome = usage.append_record(self.store, correction)
        self.assertTrue(outcome.created)
        self.assertEqual(len(self.lines()), 2)
        events, errors = usage.read_records(self.store)
        self.assertEqual(errors, [])
        self.assertEqual([event["event_id"] for event in events],
                         [original["event_id"], correction["event_id"]])
        summary = usage.summarize(self.store)
        self.assertEqual(summary["total_invocations"], 1)
        self.assertEqual(summary["by_basis"],
                         {"runtime-observed": 0, "self-reported": 1})
        self.assertEqual(summary["groups"][0]["route"], "X")
        self.assertEqual(summary["groups"][0]["task"], "HB-5b")
        # Retrying the correction is also a no-op.
        retry = usage.append_record(self.store, correction)
        self.assertFalse(retry.created)
        self.assertEqual(len(self.lines()), 2)

    def test_changed_payload_without_supersedes_refuses_and_writes_nothing(self):
        usage.append_record(self.store, record())
        before = self.store.read_text(encoding="utf-8")
        with self.assertRaisesRegex(usage.UsageError, "already recorded"):
            usage.append_record(self.store, record(route="X"))
        self.assertEqual(self.store.read_text(encoding="utf-8"), before)

    def test_correction_with_wrong_supersedes_refuses(self):
        usage.append_record(self.store, record())
        with self.assertRaisesRegex(usage.UsageError, "already recorded"):
            usage.append_record(self.store, record(route="X", supersedes="0" * 64))

    def test_supersedes_without_prior_event_refuses(self):
        with self.assertRaisesRegex(usage.UsageError, "no recorded event"):
            usage.append_record(self.store, record(supersedes="0" * 64))
        self.assertEqual(self.lines(), [])

    def test_runtime_observed_requires_evidence_but_self_reported_does_not(self):
        with self.assertRaisesRegex(usage.UsageError, "requires an evidence"):
            record(evidence=None)
        with self.assertRaisesRegex(usage.UsageError, "requires an evidence"):
            record(evidence="  ")
        self.assertEqual(record(basis="self-reported", evidence=None)["basis"],
                         "self-reported")

    def test_validation_rejects_bad_fields(self):
        cases = [
            ({"invocation_id": ""}, "non-empty"),
            ({"route": " "}, "non-empty"),
            ({"basis": "planned"}, "basis must be"),
            ({"observed_at": "not-a-time"}, "ISO 8601"),
            ({"tokens": {"input": -1}}, "non-negative"),
            ({"tokens": {"input": True}}, "non-negative"),
            ({"tokens": {"prompt": 1}}, "unknown token fields"),
            ({"tokens": {}}, "non-empty object"),
            ({"supersedes": "nope"}, "prior event ID"),
        ]
        for overrides, pattern in cases:
            with self.subTest(overrides=overrides):
                with self.assertRaisesRegex(usage.UsageError, pattern):
                    record(**overrides)
        raw = {key: value for key, value in record().items()
               if key not in ("schema", "event_id")}
        with self.assertRaisesRegex(usage.UsageError, "unknown field"):
            usage.validate_record({**raw, "surprise": 1})

    def test_malformed_and_truncated_lines_are_errors_with_location(self):
        usage.append_record(self.store, record())
        good = self.lines()[0]
        tampered = json.loads(good)
        tampered["route"] = "X"
        self.store.write_text("\n".join([
            good,
            "{not json",
            json.dumps(tampered, sort_keys=True),
            "",
            '{"invocation_id": "inv-truncated"',
        ]) + "\n", encoding="utf-8")
        events, errors = usage.read_records(self.store)
        self.assertEqual(len(events), 1)
        self.assertEqual([error["line"] for error in errors], [2, 3, 4, 5])
        for error in errors:
            self.assertTrue(error["location"].endswith(f":{error['line']}"))
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "incomplete")
        self.assertEqual(summary["total_invocations"], 1)
        self.assertEqual([error["line"] for error in summary["errors"]],
                         [2, 3, 4, 5])
        self.assertIn("event_id", summary["errors"][1]["message"])

    def test_append_refuses_on_malformed_or_truncated_store(self):
        self.store.parent.mkdir(parents=True)
        self.store.write_text('{"invocation_id": "x"', encoding="utf-8")
        with self.assertRaisesRegex(usage.UsageError, "truncated"):
            usage.append_record(self.store, record())
        self.store.write_text("{bad}\n", encoding="utf-8")
        with self.assertRaisesRegex(usage.UsageError, "malformed record"):
            usage.append_record(self.store, record())

    def test_conflicting_and_orphan_events_are_excluded_and_reported(self):
        self.store.parent.mkdir(parents=True)
        first = json.dumps(record(), sort_keys=True)
        conflict = json.dumps(record(route="X"), sort_keys=True)
        orphan = json.dumps(record(
            invocation_id="inv-orphan", supersedes="0" * 64), sort_keys=True)
        self.store.write_text("\n".join([first, conflict, orphan]) + "\n",
                              encoding="utf-8")
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "incomplete")
        self.assertEqual(summary["total_invocations"], 0)
        self.assertEqual([error["line"] for error in summary["errors"]], [2, 3])
        self.assertIn("does not supersede", summary["errors"][0]["message"])
        self.assertIn("unknown event", summary["errors"][1]["message"])

    def test_missing_store_is_incomplete_not_zero_coverage(self):
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "incomplete")
        self.assertEqual(summary["total_invocations"], 0)
        self.assertEqual(summary["errors"][0]["line"], None)
        self.assertIn("not found", summary["errors"][0]["message"])

    def test_token_counts_are_unknown_not_zero_until_complete(self):
        usage.append_record(self.store, record())
        usage.append_record(self.store, record(
            invocation_id="inv-2", basis="self-reported", evidence=None,
            tokens=None))
        tokens = usage.summarize(self.store)["token_counts"]
        self.assertEqual(tokens["known_invocations"], 1)
        self.assertEqual(tokens["unknown_invocations"], 1)
        for key in ("input", "output", "total"):
            self.assertIsNone(tokens[key])
            self.assertEqual(tokens[f"{key}_state"], "partial")

    def test_token_counts_sum_when_every_invocation_reports_them(self):
        usage.append_record(self.store, record())
        usage.append_record(self.store, record(
            invocation_id="inv-2", tokens={"input": 1, "output": 2, "total": 3}))
        tokens = usage.summarize(self.store)["token_counts"]
        self.assertEqual((tokens["input"], tokens["output"], tokens["total"]),
                         (11, 7, 18))
        self.assertEqual(tokens["input_state"], "complete")

    def test_cli_record_duplicate_correction_and_summary(self):
        base = ["usage", "record", "--store", str(self.store),
                "--invocation-id", "inv-cli", "--run", "run-1",
                "--actor", "worker-1", "--host-binding", "binding-1",
                "--observed-at", "2026-12-10T01:00:00Z", "--route", "N",
                "--role", "worker", "--task", "HB-5",
                "--basis", "self-reported", "--json"]
        code, output, error = run_cli(*base)
        self.assertEqual((code, error), (0, ""))
        event_id = json.loads(output)["event_id"]
        code, output, error = run_cli(*base)
        self.assertEqual((code, error), (0, ""))
        self.assertTrue(json.loads(output)["duplicate"])
        self.assertEqual(len(self.lines()), 1)
        correction = [arg if arg != "N" else "X" for arg in base]
        correction += ["--supersedes", event_id]
        code, output, error = run_cli(*correction)
        self.assertEqual((code, error), (0, ""), output)
        self.assertTrue(json.loads(output)["created"])
        code, output, error = run_cli("usage", "summary", "--store",
                                      str(self.store), "--json")
        self.assertEqual(code, 0, error)
        summary = json.loads(output)
        self.assertEqual(summary["groups"][0]["route"], "X")
        self.assertEqual(summary["total_invocations"], 1)
        code, output, error = run_cli("usage", "summary", "--store",
                                      str(self.store))
        self.assertEqual(code, 0, error)
        self.assertIn("X worker HB-5 self-reported: 1 invocation(s)", output)

    def test_cli_summary_reports_malformed_store_with_nonzero_exit(self):
        usage.append_record(self.store, record())
        with self.store.open("a", encoding="utf-8") as stream:
            stream.write("{broken\n")
        code, output, error = run_cli("usage", "summary", "--store",
                                      str(self.store), "--json")
        self.assertEqual(code, 1)
        summary = json.loads(output)
        self.assertEqual(summary["coverage"], "incomplete")
        self.assertEqual(summary["errors"][0]["line"], 2)
        self.assertIn(":2", summary["errors"][0]["location"])

    def test_cli_runtime_observed_without_evidence_refuses(self):
        code, output, error = run_cli(
            "usage", "record", "--store", str(self.store),
            "--invocation-id", "inv-x", "--run", "run-1", "--actor", "a",
            "--host-binding", "b", "--route", "N", "--role", "worker",
            "--task", "HB-5", "--basis", "runtime-observed")
        self.assertEqual(code, 1)
        self.assertIn("requires an evidence", error)
        self.assertFalse(self.store.exists())


class V2LeafStoreTests(unittest.TestCase):
    """CA-1a: v2 leaf rows are read beside the frozen v1 verifier."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-usage-v2-")
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name) / "private" / "model-usage.jsonl"

    def lines(self):
        return self.store.read_text(encoding="utf-8").splitlines()

    def write_lines(self, *events):
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_text("".join(
            json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
            for event in events), encoding="utf-8")

    def test_the_hashed_v1_fixture_re_verifies_byte_identically_beside_v2(self):
        usage.append_record(self.store, v1_event())
        usage.append_record(self.store, v2_record())
        v1_line = self.lines()[0] + "\n"
        self.assertEqual(v1_line, V1_FIXTURE_LINE)
        self.assertEqual(sha256(v1_line.encode("utf-8")).hexdigest(),
                         V1_FIXTURE_SHA256)
        events, errors = usage.read_records(self.store)
        self.assertEqual(errors, [])
        self.assertEqual([event["schema"] for event in events], [1, 2])
        self.assertEqual(events[0], v1_event())
        self.assertEqual(events[0]["event_id"], v1_event()["event_id"])
        summary = usage.summarize(self.store)
        self.assertEqual((summary["schemas"], summary["total_invocations"]),
                         ([1, 2], 2))

    def test_v2_invocation_id_is_the_origin_lineage_identity(self):
        row = v2_record()
        self.assertEqual(row["invocation_id"], schema.canonical_invocation_id(
            root_session_id="root-1", entry_id="entry-1",
            session_timestamp="2026-12-01T00:00:00Z"))
        # A copy or fork of one attempt collapses to one identity; a distinct
        # attempt (a different entry in the same root session) stays distinct.
        self.assertEqual(v2_record()["event_id"], row["event_id"])
        self.assertNotEqual(v2_record(entry_id="entry-2")["invocation_id"],
                            row["invocation_id"])

    def test_an_identical_retry_appends_nothing(self):
        first = usage.append_record(self.store, v2_record())
        again = usage.append_record(self.store, v2_record())
        self.assertTrue(first.created)
        self.assertFalse(again.created)
        self.assertEqual(again.event["event_id"], first.event["event_id"])
        self.assertEqual(len(self.lines()), 1)

    def test_a_v1_row_declaring_v2_is_refused(self):
        row = dict(v1_event())
        row["schema"] = usage.SCHEMA_V2
        self.write_lines(row)
        events, errors = usage.read_records(self.store)
        self.assertEqual(events, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("missing field", errors[0]["message"])
        self.assertEqual(errors[0]["line"], 1)

    def test_a_v2_row_declaring_v1_is_refused(self):
        row = dict(v2_record())
        row["schema"] = usage.SCHEMA
        self.write_lines(row)
        events, errors = usage.read_records(self.store)
        self.assertEqual(events, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("unknown field", errors[0]["message"])

    def test_a_v2_row_cannot_be_built_from_a_v1_field_set(self):
        with self.assertRaisesRegex(usage.UsageError, "required"):
            usage.make_v2_record(**{key: value for key, value in record().items()
                                    if key not in ("schema", "event_id")})

    def test_a_v2_correction_supersedes_and_is_counted_once(self):
        original = usage.append_record(self.store, v2_record()).event
        correction = v2_record(route="X", task="CA-1a-b",
                               supersedes=original["event_id"])
        outcome = usage.append_record(self.store, correction)
        self.assertTrue(outcome.created)
        usage.append_record(self.store, correction)
        self.assertEqual(len(self.lines()), 2)
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "complete")
        self.assertEqual(summary["total_invocations"], 1)
        self.assertEqual(summary["groups"][0]["route"], "X")

    def test_corrections_in_a_mixed_store_are_version_agnostic(self):
        v1_first = usage.append_record(self.store, record()).event
        v2_first = usage.append_record(self.store, v2_record()).event
        usage.append_record(self.store, v2_record(
            route="X", supersedes=v2_first["event_id"]))
        usage.append_record(self.store, record(
            route="X", task="HB-5b", basis="self-reported", evidence=None,
            reasoning_effort=None, tokens=None, supersedes=v1_first["event_id"]))
        summary = usage.summarize(self.store)
        self.assertEqual(summary["coverage"], "complete")
        self.assertEqual(summary["total_invocations"], 2)
        self.assertEqual(summary["schemas"], [1, 2])
        self.assertEqual({group["route"] for group in summary["groups"]}, {"X"})

    def test_the_v2_cache_and_reasoning_detail_is_reported_not_dropped(self):
        usage.append_record(self.store, v2_record())
        summary = usage.summarize(self.store)
        tokens = summary["token_counts"]
        self.assertEqual(
            (tokens["cache_read"], tokens["cache_write"], tokens["reasoning"]),
            (2, 1, 3))
        for key in ("cache_read", "cache_write", "reasoning"):
            self.assertEqual(tokens[f"{key}_state"], "complete")
        self.assertIn("token detail: cache_read=2 (complete)", usage.render_summary(summary))

    def test_a_v1_only_store_summarizes_exactly_as_before(self):
        usage.append_record(self.store, record())
        summary = usage.summarize(self.store)
        # No v2 row: no version list, and exactly the v1 token keys.
        self.assertNotIn("schemas", summary)
        self.assertNotIn("token detail", usage.render_summary(summary))
        self.assertEqual(sorted(summary["token_counts"]),
                         sorted([*usage.TOKEN_KEYS,
                                 *[f"{key}_state" for key in usage.TOKEN_KEYS],
                                 "known_invocations", "unknown_invocations"]))

    def test_an_unknown_v2_token_key_is_refused(self):
        with self.assertRaisesRegex(usage.UsageError, "unknown token field"):
            v2_record(tokens={"input": 1, "output": 1, "total": 2, "cache_hit": 9})

    def test_the_v2_summary_keeps_the_v1_redactions(self):
        usage.append_record(self.store, v2_record(provider=SECRET_PROVIDER,
                                                  model=SECRET_MODEL,
                                                  override=SECRET_OVERRIDE))
        rendered = json.dumps(usage.summarize(self.store))
        text = usage.render_summary(usage.summarize(self.store))
        for secret in (SECRET_PROVIDER, SECRET_MODEL, SECRET_OVERRIDE,
                       SECRET_EVIDENCE, "worker-1", "binding-1"):
            self.assertNotIn(secret, rendered)
            self.assertNotIn(secret, text)

if __name__ == "__main__":
    unittest.main()
