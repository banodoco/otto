"""Focused tests for the ``otto-cli-executor/1`` contract and its loader.

The refusal matrix is the point: every fixture here must be **refused** with its
own message, and the receipt must read ``unknown`` — never ``0`` — when a value
is absent.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from otto.accounting import schema
from otto.core import invocation_id as identity
from otto.executor_manifest import (
    ApprovedExecutors,
    ExecutorManifestError,
    ExecutorReceipt,
    REDUCER_REGISTRY,
    RESUME_REFUSALS,
    SessionBinding,
    UNKNOWN,
    canonical_invocation_id,
    load_executor_manifest,
    manifest_digest,
    normalise_usage,
    parse_executor_manifest,
    receipt_scalar,
    resume_refusal,
)

ARTIFACT = "b" * 64

VALID = f'''
schema = "otto-cli-executor/1"
id = "muse"
binary = "muse"
version_argv = ["--version"]
argv = ["exec", "--provider", "{{provider}}", "--model", "{{model}}", "--prompt-file", "{{prompt_file}}"]
prompt = "file"

[models]
meta = "meta"

[effort]
high = "high"

[capabilities]
supports_resume = false
supports_subagents = false

[process]
grace_seconds = 5
[process.exit]
"0" = "success"
"2" = "quota"
[process.signal]
SIGINT = "interrupted"

[output]
format = "jsonl"
[output.pointers]
final = "/result/text"
model = "/model"
usage = "/usage"
session = "/session_id"
[output.reducers]
usage = "last"

[security]
key_env = ["MUSE_API_KEY"]

[install]
source = "https://example.invalid/muse/1.2.3"
version = "1.2.3"
artifact_sha256 = "{ARTIFACT}"

[billing]
metered = false
basis = "none"
'''

#: ``VALID`` plus the D1 ``[delivery]`` recipe, consistent with the declared
#: ``supports_resume`` capability and the ``session`` output pointer.
RESUMABLE = VALID + '''
[delivery]
resume_argv = ["exec", "--resume", "{session}"]
'''


def approved_for(text: str, *, artifact: str = ARTIFACT, pack_id: str = "muse") -> ApprovedExecutors:
    return ApprovedExecutors.from_mapping(
        {pack_id: {"manifest_sha256": manifest_digest(text), "artifact_sha256": artifact}}
    )


def parse(text: str, **kwargs):
    return parse_executor_manifest(text, **kwargs)


class ValidManifestTests(unittest.TestCase):
    def test_approved_pack_loads_enabled_with_its_credential_grant(self):
        manifest = parse(VALID, approved=approved_for(VALID))
        self.assertEqual(manifest.id, "muse")
        self.assertTrue(manifest.enabled)
        self.assertEqual(manifest.key_env, ("MUSE_API_KEY",))
        self.assertEqual(manifest.requested_key_env, ("MUSE_API_KEY",))
        self.assertEqual(manifest.prompt, "file")
        self.assertEqual(manifest.pointers["usage"], "/usage")
        self.assertEqual(manifest.exit_codes[2], "quota")
        self.assertEqual(manifest.signals["SIGINT"], "interrupted")
        self.assertEqual(manifest.reducers["usage"], "last")
        self.assertEqual(manifest.manifest_sha256, manifest_digest(VALID))

    def test_unapproved_pack_is_disabled_and_receives_no_credentials(self):
        manifest = parse(VALID)
        self.assertFalse(manifest.enabled)
        self.assertEqual(manifest.key_env, ())
        self.assertEqual(manifest.requested_key_env, ("MUSE_API_KEY",))

    def test_a_pack_whose_approval_differs_is_a_digest_mismatch(self):
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(VALID, approved=ApprovedExecutors.from_mapping(
                {"muse": {"manifest_sha256": "c" * 64, "artifact_sha256": ARTIFACT}}))
        self.assertIn("manifest digest mismatch", str(ctx.exception))

    def test_artifact_digest_mismatch_is_refused(self):
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(VALID, approved=approved_for(VALID, artifact="d" * 64))
        self.assertIn("artifact digest mismatch", str(ctx.exception))

    def test_load_from_path_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "executor.toml"
            path.write_text(VALID, encoding="utf-8")
            manifest = load_executor_manifest(path, approved=approved_for(VALID))
            self.assertTrue(manifest.enabled)
            self.assertEqual(manifest.id, "muse")


class RefusalMatrixTests(unittest.TestCase):
    def assert_refused(self, text: str, *needles: str):
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        message = str(ctx.exception)
        for needle in needles:
            self.assertIn(needle, message)
        return message

    def test_unknown_schema(self):
        self.assert_refused(VALID.replace("otto-cli-executor/1", "otto-cli-executor/2"), "unknown schema")

    def test_missing_required_field(self):
        self.assert_refused(VALID.replace('binary = "muse"\n', ""), "missing required field 'binary'")

    def test_unknown_top_level_field(self):
        self.assert_refused(VALID.replace('schema = "otto-cli-executor/1"',
                                          'schema = "otto-cli-executor/1"\nbogus = 1'),
                            "unknown field 'bogus'")

    def test_shell_string_where_argv_array_is_required(self):
        text = VALID.replace(
            'argv = ["exec", "--provider", "{provider}", "--model", "{model}", "--prompt-file", "{prompt_file}"]',
            'argv = "exec --provider {provider} --model {model}"')
        self.assert_refused(text, "argv", "shell string")

    def test_unknown_placeholder(self):
        self.assert_refused(VALID.replace('"{provider}"', '"{secret}"'), "unknown placeholder {secret}")

    def test_prompt_passed_through_argv(self):
        text = VALID.replace(
            'argv = ["exec", "--provider", "{provider}", "--model", "{model}", "--prompt-file", "{prompt_file}"]',
            'argv = ["exec", "--prompt", "{prompt}"]').replace('prompt = "file"', 'prompt = "stdin"')
        self.assert_refused(text, "never through argv")

    def test_prompt_file_placeholder_needs_prompt_file(self):
        text = VALID.replace('prompt = "file"', 'prompt = "stdin"')
        self.assert_refused(text, "needs prompt = \"file\"")

    def test_prompt_file_requires_the_placeholder(self):
        text = VALID.replace(', "--prompt-file", "{prompt_file}"', "")
        self.assert_refused(text, "requires {prompt_file} in argv")

    def test_github_token_can_never_be_requested(self):
        self.assert_refused(VALID.replace('["MUSE_API_KEY"]', '["GITHUB_TOKEN"]'),
                            "GitHub or fleet token", "can never be requested")

    def test_fleet_token_can_never_be_requested(self):
        self.assert_refused(VALID.replace('["MUSE_API_KEY"]', '["OTTO_FLEET_TOKEN"]'),
                            "GitHub or fleet token")

    def test_secret_name_outside_core_policy(self):
        self.assert_refused(VALID.replace('["MUSE_API_KEY"]', '["SOME_RANDOM_SECRET"]'),
                            "not a request intersected with core policy")

    def test_capability_true_before_probe(self):
        self.assert_refused(VALID.replace("supports_resume = false", "supports_resume = true"),
                            "before its probe passes")

    def test_unknown_capability_flag(self):
        self.assert_refused(VALID.replace("supports_resume = false", "supports_telepathy = false"),
                            "unknown flag 'supports_telepathy'")

    def test_metered_without_enforceable_basis(self):
        self.assert_refused(VALID.replace("[billing]\nmetered = false\nbasis = \"none\"",
                                          "[billing]\nmetered = true\nbasis = \"process_timeout\""),
                            "metered execution needs an enforceable basis")

    def test_metered_with_observable_billing_is_allowed(self):
        manifest = parse(VALID.replace("[billing]\nmetered = false\nbasis = \"none\"",
                                       "[billing]\nmetered = true\nbasis = \"observable_billing\""))
        self.assertTrue(manifest.metered)
        self.assertEqual(manifest.billing_basis, "observable_billing")

    def test_unknown_reducer_from_the_closed_registry(self):
        self.assert_refused(VALID.replace('usage = "last"', 'usage = "median"'),
                            "must name a core reducer")

    def test_unknown_output_pointer_role(self):
        self.assert_refused(VALID.replace('session = "/session_id"', 'cost = "/cost"'),
                            "unknown role 'cost'")

    def test_unknown_billing_basis(self):
        self.assert_refused(VALID.replace('basis = "none"', 'basis = "vibes"'),
                            "billing.basis must be one of")

    def test_missing_install_digest(self):
        self.assert_refused(VALID.replace(f'artifact_sha256 = "{ARTIFACT}"\n', ""),
                            "install", "artifact_sha256")

    def test_effort_placeholder_needs_effort_table(self):
        text = VALID.replace(', "--prompt-file", "{prompt_file}"',
                             ', "--prompt-file", "{prompt_file}", "{effort}"')
        text = text.replace('[effort]\nhigh = "high"\n', "")
        self.assert_refused(text, "declares no [effort]")


class DeliveryTests(unittest.TestCase):
    def test_resume_recipe_is_optional_and_absent_is_cold_only(self):
        manifest = parse(VALID)
        self.assertIsNone(manifest.delivery_resume_argv)
        self.assertIsNone(manifest.to_dict()["delivery_resume_argv"])

    def test_a_consistent_resume_recipe_is_accepted(self):
        manifest = parse(RESUMABLE)
        self.assertEqual(manifest.delivery_resume_argv, ("exec", "--resume", "{session}"))
        self.assertEqual(manifest.to_dict()["delivery_resume_argv"], ["exec", "--resume", "{session}"])

    def test_resume_recipe_requires_the_supports_resume_capability(self):
        text = RESUMABLE.replace("supports_resume = false\n", "")
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        self.assertIn("supports_resume is not declared", str(ctx.exception))

    def test_resume_recipe_requires_the_session_output_pointer(self):
        text = RESUMABLE.replace('session = "/session_id"\n', "")
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        self.assertIn("[output.pointers].session is absent", str(ctx.exception))

    def test_resume_recipe_must_name_the_session(self):
        text = RESUMABLE.replace('resume_argv = ["exec", "--resume", "{session}"]',
                                 'resume_argv = ["exec", "--resume"]')
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        self.assertIn("must name the session", str(ctx.exception))

    def test_session_placeholder_is_valid_only_in_resume_argv(self):
        text = VALID.replace('"--prompt-file", "{prompt_file}"]',
                             '"--prompt-file", "{prompt_file}", "{session}"]')
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        self.assertIn("unknown placeholder {session}", str(ctx.exception))

    def test_resume_argv_must_be_an_array_not_a_shell_string(self):
        text = RESUMABLE.replace('resume_argv = ["exec", "--resume", "{session}"]',
                                 'resume_argv = "exec --resume {session}"')
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(text)
        self.assertIn("resume_argv", str(ctx.exception))
        self.assertIn("shell string", str(ctx.exception))

    def test_unknown_delivery_field_is_refused(self):
        with self.assertRaises(ExecutorManifestError) as ctx:
            parse(RESUMABLE + "live = true\n")
        self.assertIn("delivery: unknown field 'live'", str(ctx.exception))

    def test_resume_refusal_matrix(self):
        manifest = parse(RESUMABLE)
        bound = SessionBinding(principal="p", workspace="w", executor="muse",
                               generation="g1", format="omp-jsonl")

        def current(**over):
            data = dict(principal="p", workspace="w", executor="muse",
                        generation="g1", format="omp-jsonl")
            data.update(over)
            return SessionBinding(**data)

        self.assertIsNone(resume_refusal(manifest, bound=bound, current=current(), session_live=False))
        # No recipe is cold-only: resume is never silently substituted.
        self.assertEqual(resume_refusal(parse(VALID), bound=bound, current=current(), session_live=False),
                         "cold-only")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(), session_live=True),
                         "live-session")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(principal="q"), session_live=False),
                         "principal-mismatch")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(workspace="x"), session_live=False),
                         "workspace-mismatch")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(executor="codex"), session_live=False),
                         "executor-mismatch")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(generation="g2"), session_live=False),
                         "stale-generation")
        self.assertEqual(resume_refusal(manifest, bound=bound, current=current(format="other"), session_live=False),
                         "incompatible-format")
        self.assertEqual(set(RESUME_REFUSALS), {
            "cold-only", "live-session", "principal-mismatch", "workspace-mismatch",
            "executor-mismatch", "stale-generation", "incompatible-format",
        })


class ReducerRegistryTests(unittest.TestCase):
    def test_registry_is_closed_and_core_owned(self):
        self.assertEqual(set(REDUCER_REGISTRY), {"first", "last", "sum", "max", "min", "count"})

    def test_sum_reads_incremental_and_last_reads_a_snapshot(self):
        self.assertEqual(REDUCER_REGISTRY["sum"]([1, 2, 3]), 6)
        self.assertEqual(REDUCER_REGISTRY["last"]([1, 2, 3]), 3)
        self.assertEqual(REDUCER_REGISTRY["max"]([1, 9, 3]), 9)
        self.assertEqual(REDUCER_REGISTRY["count"]([1, 2, 3]), 3)
        self.assertIsNone(REDUCER_REGISTRY["first"]([]))


class ReceiptTests(unittest.TestCase):
    def test_missing_values_read_unknown_never_zero(self):
        receipt = ExecutorReceipt(
            invocation_id="inv-1", pack_id="muse",
            pack_digest="a" * 64, artifact_digest="b" * 64,
            classification="success", usage={"input": 10},
        )
        row = receipt.to_dict()
        self.assertEqual(row["cli_version"], UNKNOWN)
        self.assertEqual(row["observed_model"], UNKNOWN)
        self.assertEqual(row["exit_code"], UNKNOWN)
        self.assertEqual(row["usage"]["input"], 10)
        self.assertEqual(row["usage"]["output"], UNKNOWN)
        self.assertEqual(row["usage"]["cache_read"], UNKNOWN)
        self.assertNotEqual(row["usage"]["output"], 0)

    def test_unknown_classification_and_coverage_are_refused(self):
        with self.assertRaises(ExecutorManifestError):
            ExecutorReceipt(invocation_id="inv-1", pack_id="muse",
                            pack_digest="a" * 64, artifact_digest="b" * 64, classification="maybe")
        with self.assertRaises(ExecutorManifestError):
            ExecutorReceipt(invocation_id="inv-1", pack_id="muse",
                            pack_digest="a" * 64, artifact_digest="b" * 64,
                            classification="success", coverage="most")

    def test_scalar_and_usage_helpers(self):
        self.assertEqual(receipt_scalar(None), UNKNOWN)
        self.assertEqual(receipt_scalar("   "), UNKNOWN)
        self.assertEqual(receipt_scalar(0), 0)
        self.assertEqual(normalise_usage(None)["total"], UNKNOWN)
        with self.assertRaises(ExecutorManifestError):
            normalise_usage({"input": True})


class InvocationIdTests(unittest.TestCase):
    def test_copy_fork_or_retry_collapses_to_one_id(self):
        first = canonical_invocation_id(pack_id="muse", root_session_id="root",
                                        entry_id="e1", timestamp="2026-12-23T10:00:00Z")
        again = canonical_invocation_id(pack_id="muse", root_session_id="root",
                                        entry_id="e1", timestamp="2026-12-23T10:00:00Z")
        self.assertEqual(first, again)
        other = canonical_invocation_id(pack_id="muse", root_session_id="root",
                                        entry_id="e2", timestamp="2026-12-23T10:00:00Z")
        self.assertNotEqual(first, other)

    def test_pack_id_is_not_part_of_the_identity(self):
        # ``pack_id`` is a required ``ExecutorReceipt`` field, not a salt: the
        # same origin-lineage attempt joins to one id across executors (F1). It
        # is only validated here, so two packs share the id but not the receipt.
        muse = canonical_invocation_id(pack_id="muse", root_session_id="root",
                                       entry_id="e1", timestamp="2026-12-23T10:00:00Z")
        codex = canonical_invocation_id(pack_id="codex", root_session_id="root",
                                        entry_id="e1", timestamp="2026-12-23T10:00:00Z")
        self.assertEqual(muse, codex)

    def test_it_delegates_to_the_canonical_identity_home(self):
        # The executor receipt and the release gate share one identity: this
        # function is ``otto.core.invocation_id.canonical_invocation_id`` (also
        # re-exported as ``otto.accounting.schema.canonical_invocation_id``), and
        # the shared fixture resolves to its recorded id, while a distinct
        # attempt (only ``entry_id`` differs) stays distinct.
        same = schema.IDENTITY_FIXTURE
        computed = canonical_invocation_id(
            pack_id="muse", root_session_id=same["root_session_id"],
            entry_id=same["entry_id"], timestamp=same["session_timestamp"])
        self.assertEqual(computed, schema.IDENTITY_FIXTURE_ID)
        self.assertEqual(computed, identity.IDENTITY_FIXTURE_ID)
        self.assertEqual(computed, identity.canonical_invocation_id(**same))
        self.assertEqual(computed, schema.canonical_invocation_id(**same))
        distinct = schema.DISTINCT_ATTEMPT_FIXTURE
        self.assertEqual(
            canonical_invocation_id(pack_id="muse", root_session_id=distinct["root_session_id"],
                                    entry_id=distinct["entry_id"],
                                    timestamp=distinct["session_timestamp"]),
            schema.DISTINCT_ATTEMPT_FIXTURE_ID)
        self.assertNotEqual(computed, schema.DISTINCT_ATTEMPT_FIXTURE_ID)

    def test_blank_identity_is_refused(self):
        for label in ("pack_id", "root_session_id", "entry_id", "timestamp"):
            identity = {"pack_id": "muse", "root_session_id": "root",
                        "entry_id": "e1", "timestamp": "t"}
            identity[label] = "   "
            with self.assertRaises(ExecutorManifestError):
                canonical_invocation_id(**identity)


if __name__ == "__main__":
    unittest.main()
