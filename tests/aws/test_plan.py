"""AW-1 focused proof: offline deployment preview and checklist validation.

Scope
-----
``deploy/aws/plan/preview.py`` validates an explicit deployment manifest
against the AWS deployment checklist
(``dev/releases/managed-workers/aws.md``) and renders a resource and lifetime
preview. This file is the focused proof for AW-1.

Design rationale and inventory
------------------------------
The checklist asks an operator to *describe* a deployment before touching an
account. The manifest therefore carries the checklist's "Before apply" fields
verbatim: identity (``account``, ``region``, ``deployment_id``), ownership
(``pool_owner``, ``cleanup_owner``, ``escalation_owner``, ``stop_authority``),
the immutable image, the task shape and ``quota``, the approved ``network``,
a bounded ``lifetime``, ``model_routes``, ``attempt_limits`` and the
``resources`` inventory.

The inventory is the checklist's "identify existing versus owned resources"
step made machine-readable. Every resource is ``owned`` or ``shared`` and
records ``persist_at_zero`` (what survives teardown) and ``delete_on_teardown``.
The preview splits the inventory into ``owned``/``shared`` and lists
``persistent_at_zero`` so a reviewer can see what a teardown would remove.

The planner is offline by construction: it imports only the standard library
and never calls AWS. Live account identity, quota and connectivity are
confirmed separately at the live preflight gate, which is why the planner only
*refuses* an obviously bad plan rather than proving a good one.

The focused proof below rejects each named case from the AW-1 card and proves
the offline guarantee.
"""

from __future__ import annotations

import copy
import io
import json
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("aws_plan_preview", ROOT / "deploy/aws/plan/preview.py")
preview = module_from_spec(SPEC)
# Register before execution so the dataclass machinery can resolve the
# module by name (it looks the class's module up in sys.modules).
sys.modules[SPEC.name] = preview
SPEC.loader.exec_module(preview)


def manifest() -> dict:
    """A valid manifest that satisfies the checklist."""

    return {
        "deployment_id": "aw-dev-0001",
        "account": {"id": "123456789012", "name": "astrid-dev"},
        "region": "eu-central-1",
        "pool_owner": "fleet-ops",
        "cleanup_owner": "fleet-ops",
        "escalation_owner": "otto-lead",
        "stop_authority": "fleet-ops",
        "permitted_repositories": ["banodoco/otto"],
        "image": {
            "repository": "123456789012.dkr.ecr.eu-central-1.amazonaws.com/astrid",
            "digest": "sha256:" + "a" * 64,
        },
        "task": {"vcpu": 1, "memory_mib": 2048, "max_parallelism": 2},
        "quota": {"available_vcpu": 8, "available_memory_mib": 16384},
        "network": {
            "vpc_id": "vpc-0abc",
            "subnets": [
                {"id": "subnet-1", "free_addresses": 16, "availability_zone": "eu-central-1a"},
                {"id": "subnet-2", "free_addresses": 16, "availability_zone": "eu-central-1b"},
            ],
            "egress": "nat",
            "endpoints": ["ecr.api", "logs"],
            "cross_region_transfer": False,
            "public_addresses": False,
        },
        "lifetime": {
            "max_seconds": 3600,
            "cleanup_deadline_seconds": 7200,
            "expiry_handler": "scheduled-expiry-lambda",
        },
        "model_routes": ["deepseek-v3"],
        "attempt_limits": {"max_attempts": 3},
        "resources": [
            {"id": "vpc-0abc", "kind": "vpc", "ownership": "shared",
             "persist_at_zero": True, "delete_on_teardown": False},
            {"id": "subnet-1", "kind": "subnet", "ownership": "shared",
             "persist_at_zero": True, "delete_on_teardown": False},
            {"id": "cluster-aw", "kind": "ecs-cluster", "ownership": "owned",
             "persist_at_zero": False, "delete_on_teardown": True},
            {"id": "taskdef-aw", "kind": "task-definition", "ownership": "owned",
             "persist_at_zero": False, "delete_on_teardown": True},
            {"id": "logs-aw", "kind": "log-group", "ownership": "owned",
             "persist_at_zero": True, "delete_on_teardown": True},
        ],
    }


def codes_for(mutation) -> set[str]:
    """Return the rejection codes produced after applying ``mutation``."""

    bad = manifest()
    mutation(bad)
    return {f.code for f in preview.validate(bad)}


class ChecklistRejections(unittest.TestCase):
    """Each named AW-1 rejection, one subtest per case."""

    def test_rejects_unnamed_account(self):
        self.assertIn("account.unnamed", codes_for(lambda m: m["account"].__setitem__("name", "")))

    def test_rejects_wrong_region(self):
        self.assertIn("region.unapproved", codes_for(lambda m: m.__setitem__("region", "ap-south-1")))

    def test_rejects_missing_cleanup_owner(self):
        self.assertIn("cleanup_owner.missing", codes_for(lambda m: m.__setitem__("cleanup_owner", "")))

    def test_rejects_insufficient_subnet(self):
        def shrink(m):
            m["network"]["subnets"] = [{"id": "subnet-1", "free_addresses": 1}]

        # max_parallelism is 2, so one free address cannot host the pool.
        self.assertIn("subnet.insufficient", codes_for(shrink))

    def test_rejects_insufficient_quota(self):
        self.assertIn(
            "quota.insufficient",
            codes_for(lambda m: m.__setitem__("quota", {"available_vcpu": 1, "available_memory_mib": 1024})),
        )

    def test_attempt_limit_must_be_positive(self):
        for value in (None, 0, -1, True, 1.5):
            with self.subTest(max_attempts=value):
                self.assertIn(
                    "attempt_limits.missing",
                    codes_for(lambda m, v=value: m["attempt_limits"].__setitem__("max_attempts", v)),
                )
        self.assertNotIn(
            "attempt_limits.missing",
            codes_for(lambda m: m["attempt_limits"].__setitem__("max_attempts", 1)),
        )

    def test_rejects_unbounded_lifetime(self):
        for value in (None, 0, -1, preview.MAX_LIFETIME_SECONDS + 1):
            with self.subTest(max_seconds=value):
                self.assertIn(
                    "lifetime.unbounded",
                    codes_for(lambda m, v=value: m["lifetime"].__setitem__("max_seconds", v)),
                )

    def test_rejects_absent_stop_authority(self):
        self.assertIn("stop_authority.missing", codes_for(lambda m: m.__setitem__("stop_authority", "")))

    def test_rejects_shared_resource_marked_for_deletion(self):
        def mark(m):
            m["resources"][0]["delete_on_teardown"] = True

        self.assertIn("resource.shared_deletion", codes_for(mark))

    def test_rejects_nonfinite_quota_and_task_vcpu(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            for section, field in (("quota", "available_vcpu"), ("task", "vcpu")):
                with self.subTest(value=value, field=field):
                    bad = manifest()
                    bad[section][field] = value
                    with self.assertRaises(preview.PlanRejected):
                        preview.build_preview(bad)

    def test_rejects_nonboolean_resource_flags(self):
        for field in ("delete_on_teardown", "persist_at_zero"):
            for value in ("false", "yes", None, 1):
                with self.subTest(field=field, value=value):
                    bad = manifest()
                    bad["resources"][0][field] = value
                    with self.assertRaises(preview.PlanRejected):
                        preview.build_preview(bad)

    def test_rejects_missing_identity_in_manifest_entries(self):
        mutations = (
            lambda m: m.update(permitted_repositories=[None]),
            lambda m: m.update(model_routes=[" "]),
            lambda m: m["image"].update(digest="not-a-digest"),
            lambda m: m["resources"][0].update(id=""),
            lambda m: m["resources"][0].update(kind=""),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                bad = manifest()
                mutate(bad)
                with self.assertRaises(preview.PlanRejected):
                    preview.build_preview(bad)

    def test_rejection_is_raised_by_build_preview(self):
        bad = manifest()
        bad["region"] = "ap-south-1"
        with self.assertRaises(preview.PlanRejected) as ctx:
            preview.build_preview(bad)
        self.assertIn("region.unapproved", ctx.exception.codes)

    def test_collects_multiple_findings_at_once(self):
        bad = manifest()
        bad["region"] = "ap-south-1"
        bad["cleanup_owner"] = ""
        bad["stop_authority"] = ""
        codes = {f.code for f in preview.validate(bad)}
        self.assertEqual(
            {"region.unapproved", "cleanup_owner.missing", "stop_authority.missing"}, codes
        )


class PreviewRendering(unittest.TestCase):
    """A valid manifest renders a resource and lifetime preview."""

    def test_valid_manifest_renders_resource_and_lifetime_preview(self):
        result = preview.build_preview(manifest())
        self.assertEqual(result["deployment_id"], "aw-dev-0001")
        self.assertEqual(result["account"], {"id": "123456789012", "name": "astrid-dev"})
        self.assertEqual(result["region"], "eu-central-1")
        self.assertTrue(result["lifetime"]["bounded"])
        self.assertEqual(result["lifetime"]["max_seconds"], 3600)
        self.assertEqual(result["lifetime"]["cleanup_deadline_seconds"], 7200)
        # Inventory split and the persist-at-zero set come straight from the manifest.
        self.assertEqual(result["owned"], ["cluster-aw", "taskdef-aw", "logs-aw"])
        self.assertEqual(result["shared"], ["vpc-0abc", "subnet-1"])
        self.assertEqual(result["persistent_at_zero"], ["vpc-0abc", "subnet-1", "logs-aw"])

    def test_text_render_names_resources_and_lifetime(self):
        text = preview.render_text(preview.build_preview(manifest()))
        self.assertIn("Deployment preview: aw-dev-0001", text)
        self.assertIn("cluster-aw [owned]", text)
        self.assertIn("vpc-0abc [shared]", text)
        self.assertIn("max=3600s", text)
        self.assertIn("persistent at zero workers: vpc-0abc, subnet-1, logs-aw", text)

    def test_plan_fingerprint_is_stable_and_content_addressed(self):
        first = preview.build_preview(manifest())["plan_fingerprint"]
        second = preview.build_preview(copy.deepcopy(manifest()))["plan_fingerprint"]
        self.assertEqual(first, second)
        changed = manifest()
        changed["deployment_id"] = "aw-dev-0002"
        self.assertNotEqual(first, preview.build_preview(changed)["plan_fingerprint"])


class OfflineGuarantee(unittest.TestCase):
    """The planner makes no AWS calls and no network calls."""

    def test_module_is_offline_and_has_no_aws_sdk(self):
        self.assertEqual(preview.MODE, "offline")
        source = (ROOT / "deploy/aws/plan/preview.py").read_text(encoding="utf-8")
        self.assertNotIn("boto3", source)
        self.assertNotIn("botocore", source)

    def test_preview_runs_with_sockets_blocked(self):
        def explode(*_args, **_kwargs):  # pragma: no cover - must not run
            raise AssertionError("offline preview attempted a network connection")

        original = socket.socket
        socket.socket = explode  # type: ignore[assignment]
        try:
            result = preview.build_preview(manifest())
            self.assertEqual(result["deployment_id"], "aw-dev-0001")
        finally:
            socket.socket = original  # type: ignore[assignment]

    def test_no_aws_modules_imported_by_importing_the_planner(self):
        self.assertNotIn("boto3", sys.modules)
        self.assertNotIn("botocore", sys.modules)


class CommandLine(unittest.TestCase):
    """The operator CLI rejects bad plans and prints good ones."""

    def _run(self, payload: dict) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = preview.main([str(path)])
            return code, out.getvalue(), err.getvalue()

    def test_cli_prints_preview_for_valid_manifest(self):
        code, out, _ = self._run(manifest())
        self.assertEqual(code, 0)
        self.assertIn("Deployment preview: aw-dev-0001", out)

    def test_cli_exits_two_and_reports_rejections(self):
        bad = manifest()
        bad["stop_authority"] = ""
        code, out, err = self._run(bad)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("stop_authority.missing", err)


if __name__ == "__main__":
    unittest.main()
