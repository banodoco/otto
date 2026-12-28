"""AW-4 focused proof: provision and remove the AWS worker stack offline.

The card is ``dev/projects/aws-worker-environment/tasks.md`` row AW-4 and the
checklist is ``dev/releases/managed-workers/aws.md``. The proof drives the
provisioner against ``stack.SimulatedStack`` only, so no account, credential,
socket or billing permission is involved:

- applying the same manifest twice creates each owned resource once;
- a create that fails — or is applied and then loses its reply — is reconciled
  by stable identity, so a lost reply is never launched twice and a definite
  failure stays owed for the next pass; shared resources are never created;
- teardown removes only owned, non-persistent resources and preserves shared
  network/storage, retained evidence and a foreign deployment's resources;
- the expiry handler acts on the retained state alone, so it still removes an
  expired deployment with the coordinator gone;
- two concurrent teardowns serialize, so no resource is deleted twice;
- the package makes no AWS call and reads no credential.
"""

from __future__ import annotations

import io
import json
import socket
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy" / "aws"))

import stack  # noqa: E402  (imported from the deploy tree, not the package)
from stack import (  # noqa: E402
    ExpiryHandler,
    ForeignResource,
    PlanRefused,
    SimulatedStack,
    StackProvisioner,
    UnknownDeployment,
    read_state,
    render_report,
    run_expiry,
)
from stack import provisioner  # noqa: E402

FORBIDDEN_SOURCE_TOKENS = (
    "boto3",
    "botocore",
    "AWS_ACCESS_KEY",
    "AWS_SECRET",
    "AWS_SESSION_TOKEN",
    "os.environ",
    "getenv",
)
SOURCE_FILES = ("__init__.py", "errors.py", "model.py", "provisioner.py", "simulator.py")

EPHEMERAL = {"cluster-aw", "taskdef-aw"}
PERSISTENT = {"logs-aw"}
SHARED = {"vpc-0abc", "subnet-1", "subnet-2"}


def manifest() -> dict:
    """A valid AW-1 deployment manifest."""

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
            {"id": "subnet-2", "kind": "subnet", "ownership": "shared",
             "persist_at_zero": True, "delete_on_teardown": False},
            {"id": "cluster-aw", "kind": "ecs-cluster", "ownership": "owned",
             "persist_at_zero": False, "delete_on_teardown": True},
            {"id": "taskdef-aw", "kind": "task-definition", "ownership": "owned",
             "persist_at_zero": False, "delete_on_teardown": True},
            {"id": "logs-aw", "kind": "log-group", "ownership": "owned",
             "persist_at_zero": True, "delete_on_teardown": True},
        ],
    }


class StackCase(unittest.TestCase):
    """A stack whose shared network already exists in the account."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "stack-state.json"
        self.provider = SimulatedStack()
        for resource_id, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            self.provider.seed(resource_id, kind, "shared", "aw-dev-0001")
        self.provisioner = StackProvisioner(self.provider, self.state, clock=lambda: 1000.0)


class PlanGate(unittest.TestCase):
    """A manifest is previewed, or refused with the planner's own codes."""

    def test_valid_manifest_previews(self) -> None:
        pv = StackProvisioner(SimulatedStack(), "/dev/null").plan(manifest())
        self.assertEqual(pv["deployment_id"], "aw-dev-0001")
        self.assertEqual(sorted(pv["owned"]), sorted(EPHEMERAL | PERSISTENT))

    def test_invalid_manifest_refused(self) -> None:
        bad = manifest()
        bad["region"] = "xx-nowhere-1"
        with self.assertRaises(PlanRefused) as caught:
            StackProvisioner(SimulatedStack(), "/dev/null").plan(bad)
        self.assertIn("region.unapproved", caught.exception.context["codes"])


class IdempotentApply(StackCase):
    """Applying the same plan twice reconciles instead of duplicating."""

    def test_apply_twice_creates_once(self) -> None:
        first = self.provisioner.apply(manifest())
        self.assertEqual(set(first.created), EPHEMERAL | PERSISTENT)
        self.assertTrue(first.complete)

        second = self.provisioner.apply(manifest())
        self.assertEqual(second.created, ())
        self.assertEqual(set(second.reused), EPHEMERAL | PERSISTENT)
        self.assertTrue(second.complete)

        created = [rid for call, rid in self.provider.calls if call == "create"]
        self.assertEqual(sorted(created), sorted(EPHEMERAL | PERSISTENT))

    def test_apply_persists_state(self) -> None:
        self.provisioner.apply(manifest())
        state = read_state(self.state)
        self.assertIsNotNone(state)
        self.assertEqual(state.deployment_id, "aw-dev-0001")
        self.assertEqual(state.expires_at, 1000.0 + 3600)


class PartialProvision(StackCase):
    """A definite failure stays owed; a later pass creates only what is missing."""

    def test_failed_create_stays_owed(self) -> None:
        self.provider.fail_create.add("taskdef-aw")
        first = self.provisioner.apply(manifest())
        self.assertEqual(set(first.created), (EPHEMERAL | PERSISTENT) - {"taskdef-aw"})
        self.assertEqual(first.failed, ("taskdef-aw",))
        self.assertEqual(first.remaining, ("taskdef-aw",))
        self.assertFalse(first.complete)
        self.assertNotIn("taskdef-aw", self.provider.present)

        self.provider.fail_create.clear()
        second = self.provisioner.apply(manifest())
        self.assertEqual(second.created, ("taskdef-aw",))
        self.assertTrue(second.complete)
        self.assertEqual(self.provider.delete_calls("taskdef-aw"), 0)

    def test_shared_resources_never_created(self) -> None:
        self.provisioner.apply(manifest())
        created = {rid for call, rid in self.provider.calls if call == "create"}
        self.assertEqual(created & SHARED, set())


class LostReply(StackCase):
    """A create whose reply was lost is present, so a retry never relaunches it."""

    def test_lost_reply_is_present_not_double_created(self) -> None:
        self.provider.drop_reply.add("taskdef-aw")
        first = self.provisioner.apply(manifest())
        self.assertIn("taskdef-aw", first.created)
        self.assertEqual(first.failed, ())
        self.assertTrue(first.complete)
        self.assertIn("taskdef-aw", self.provider.present)

        before = sum(1 for call, rid in self.provider.calls if call == "create" and rid == "taskdef-aw")
        second = self.provisioner.apply(manifest())
        after = sum(1 for call, rid in self.provider.calls if call == "create" and rid == "taskdef-aw")
        self.assertEqual(second.created, ())
        self.assertEqual(before, after)


class TeardownPreserves(StackCase):
    """Teardown removes only owned, non-persistent resources."""

    def test_teardown_removes_only_ephemeral(self) -> None:
        self.provisioner.apply(manifest())
        report = self.provisioner.teardown(manifest(), actor="fleet-ops")
        self.assertEqual(set(report.deleted), EPHEMERAL)
        self.assertEqual(set(report.preserved_shared), SHARED)
        self.assertEqual(report.preserved_persistent, ("logs-aw",))
        self.assertEqual(report.owned_running, ())
        self.assertTrue(report.clean)
        self.assertEqual(sorted(r.id for r in report.remaining), sorted(SHARED | PERSISTENT))
        self.assertEqual(sorted(self.provider.present), sorted(SHARED | PERSISTENT))

    def test_teardown_refuses_another_plan(self) -> None:
        self.provisioner.apply(manifest())
        other = manifest()
        other["deployment_id"] = "aw-dev-0002"
        with self.assertRaises(ForeignResource):
            self.provisioner.teardown(other)

    def test_render_report(self) -> None:
        self.provisioner.apply(manifest())
        text = render_report(self.provisioner.teardown(manifest()))
        self.assertIn("cluster-aw", text)
        self.assertIn("logs-aw", text)
        self.assertIn("owned still running: none", text)


class ForeignInfrastructure(StackCase):
    """Another deployment's resources are itemised, never deleted."""

    def test_foreign_preserved(self) -> None:
        self.provider.seed("shared-alb", "load-balancer", "shared", "other-deployment-77")
        self.provisioner.apply(manifest())
        report = self.provisioner.teardown(manifest())
        self.assertIn("shared-alb", report.foreign)
        self.assertIn("shared-alb", self.provider.present)
        self.assertEqual(self.provider.delete_calls("shared-alb"), 0)


class ExpiryDuringOutage(StackCase):
    """Expiry acts on the retained state file alone, with no coordinator."""

    def test_expiry_is_quiet_before_the_deadline(self) -> None:
        self.provisioner.apply(manifest())
        handler = ExpiryHandler(self.provider, self.state)
        self.assertIsNone(handler.run(now=4599.0))
        self.assertIn("cluster-aw", self.provider.present)

    def test_expiry_removes_ephemeral_from_state_alone(self) -> None:
        self.provisioner.apply(manifest())
        # A brand-new handler has no manifest and no coordinator: only the
        # retained state file on disk.
        report = ExpiryHandler(self.provider, self.state).run(now=4600.0)
        self.assertIsNotNone(report)
        self.assertEqual(report.reason, "expiry")
        self.assertEqual(report.actor, "expiry-handler")
        self.assertEqual(set(report.deleted), EPHEMERAL)
        self.assertEqual(sorted(r.id for r in report.remaining), sorted(SHARED | PERSISTENT))
        self.assertEqual(report.owned_running, ())
        self.assertTrue(report.clean)
        self.assertEqual(sorted(self.provider.present), sorted(SHARED | PERSISTENT))

    def test_run_expiry_wrapper(self) -> None:
        self.provisioner.apply(manifest())
        report = run_expiry(self.state, self.provider, now=4600.0)
        self.assertEqual(set(report.deleted), EPHEMERAL)

    def test_expiry_removes_nothing_twice(self) -> None:
        self.provisioner.apply(manifest())
        ExpiryHandler(self.provider, self.state).run(now=4600.0)
        again = ExpiryHandler(self.provider, self.state).run(now=4700.0)
        self.assertEqual(again.deleted, ())

    def test_expiry_without_state_is_refused(self) -> None:
        with self.assertRaises(UnknownDeployment):
            run_expiry(Path(self.tmp.name) / "absent.json", self.provider)


class ConcurrentTeardown(StackCase):
    """Two teardowns serialize; no resource is deleted twice."""

    def test_two_teardowns_delete_once(self) -> None:
        self.provisioner.apply(manifest())
        reports: list = []
        errors: list = []
        barrier = threading.Barrier(2)

        def run() -> None:
            try:
                barrier.wait()
                reports.append(self.provisioner.teardown(manifest(), actor=threading.current_thread().name))
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(self.provider.delete_calls("cluster-aw"), 1)
        self.assertEqual(self.provider.delete_calls("taskdef-aw"), 1)
        combined = sorted(rid for report in reports for rid in report.deleted)
        self.assertEqual(combined, sorted(EPHEMERAL))
        for report in reports:
            self.assertTrue(report.clean)
            self.assertEqual(self.provider.delete_calls("logs-aw"), 0)


class CommandLine(StackCase):
    """The operator CLI previews a good plan and refuses a bad one."""

    def test_plan_prints_preview(self) -> None:
        path = Path(self.tmp.name) / "manifest.json"
        path.write_text(json.dumps(manifest()), encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = provisioner.main(["plan", str(path)])
        self.assertEqual(code, 0)
        self.assertIn("Deployment preview: aw-dev-0001", out.getvalue())

    def test_plan_refuses_bad_manifest(self) -> None:
        bad = manifest()
        bad["region"] = "xx-nowhere-1"
        path = Path(self.tmp.name) / "bad.json"
        path.write_text(json.dumps(bad), encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            code = provisioner.main(["plan", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("region.unapproved", err.getvalue())


class OfflineGuarantee(StackCase):
    """The stack package makes no AWS call and no network call."""

    def test_mode_is_offline(self) -> None:
        self.assertEqual(stack.MODE, "offline")

    def test_no_socket_is_opened(self) -> None:
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network")):
            self.provisioner.apply(manifest())
            self.provisioner.teardown(manifest())

    def test_source_has_no_sdk_or_credentials(self) -> None:
        for name in SOURCE_FILES:
            text = (ROOT / "deploy" / "aws" / "stack" / name).read_text(encoding="utf-8")
            for token in FORBIDDEN_SOURCE_TOKENS:
                self.assertNotIn(token, text, f"{name} must not reference {token}")


from stack import StackError, StackState, write_state  # noqa: E402
import subprocess  # noqa: E402


class RegressionFindings(unittest.TestCase):
    """The six blocking findings from the Lead review of PR #597."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _stack(self, clock=lambda: 1000.0):
        state = self.dir / "stack-state.json"
        provider = SimulatedStack()
        for rid, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            provider.seed(rid, kind, "shared", "aw-dev-0001")
        return StackProvisioner(provider, state, clock=clock), provider, state

    # finding 1: foreign / cross-deployment resources are never hijacked
    def test_foreign_resource_sharing_id_is_refused(self) -> None:
        prov, provider, _ = self._stack()
        provider.seed("cluster-aw", "ecs-cluster", "owned", "foreign-dep-999")
        with self.assertRaises(ForeignResource):
            prov.apply(manifest())
        self.assertEqual(provider.delete_calls("cluster-aw"), 0)

    def test_second_deployment_cannot_overwrite_state(self) -> None:
        prov, _provider, state = self._stack()
        prov.apply(manifest())
        other = manifest()
        other["deployment_id"] = "aw-dev-0002"
        with self.assertRaises(ForeignResource):
            prov.apply(other)
        self.assertEqual(read_state(state).deployment_id, "aw-dev-0001")

    def test_teardown_without_state_is_refused(self) -> None:
        prov, provider, _ = self._stack()
        provider.seed("cluster-aw", "ecs-cluster", "owned", "aw-dev-0001")
        with self.assertRaises(UnknownDeployment):
            prov.teardown(manifest())
        self.assertEqual(provider.delete_calls("cluster-aw"), 0)

    def test_expiry_never_deletes_foreign_owner(self) -> None:
        prov, provider, state = self._stack()
        prov.apply(manifest())
        provider.seed("cluster-aw", "ecs-cluster", "owned", "foreign-dep-999")
        ExpiryHandler(provider, state).run(now=4600.0)
        self.assertEqual(provider.delete_calls("cluster-aw"), 0)

    # finding 2: a retry must not extend the deadline
    def test_retry_preserves_deadline(self) -> None:
        prov, provider, state = self._stack(clock=lambda: 1000.0)
        prov.apply(manifest())
        prov._clock = lambda: 4500.0
        prov.apply(manifest())
        self.assertEqual(read_state(state).expires_at, 4600.0)
        self.assertIsNotNone(ExpiryHandler(provider, state).run(now=4600.0))

    # finding 3: an interrupted apply is still discoverable by expiry
    def test_crash_mid_apply_leaves_state(self) -> None:
        prov, provider, state = self._stack()
        original = provider.create
        calls = {"n": 0}

        def flaky(resource, deployment_id):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("provider exploded")
            return original(resource, deployment_id)

        provider.create = flaky
        with self.assertRaises(RuntimeError):
            prov.apply(manifest())
        self.assertTrue(state.exists())
        self.assertEqual(read_state(state).deployment_id, "aw-dev-0001")
        self.assertIsNotNone(ExpiryHandler(provider, state).run(now=4600.0))

    # finding 4: malformed state is refused, never silently defaulted
    def test_malformed_state_is_refused(self) -> None:
        state = self.dir / "stack-state.json"
        good = {
            "version": 1, "deployment_id": "aw-dev-0001", "fingerprint": "f",
            "expires_at": 4600.0, "expiry_handler": "x", "resources": [], "present": [],
        }
        cases = {
            "truncated": "{not json",
            "empty": "   ",
            "null deadline": json.dumps({**good, "expires_at": None}),
            "nan deadline": json.dumps({**good, "expires_at": float("nan")}),
            "string deadline": json.dumps({**good, "expires_at": "soon"}),
            "bool version": json.dumps({**good, "version": True}),
            "string present": json.dumps({**good, "present": "abc"}),
        }
        for label, text in cases.items():
            state.write_text(text, encoding="utf-8")
            with self.assertRaises(StackError, msg=label):
                read_state(state)

    # finding 5: canonical locking and atomic writes
    def test_symlinked_path_shares_one_lock(self) -> None:
        real = self.dir / "real"
        real.mkdir()
        alias = self.dir / "alias"
        alias.symlink_to(real, target_is_directory=True)
        self.assertEqual(
            provisioner._canonical(real / "s.json"),
            provisioner._canonical(alias / "s.json"),
        )

    def test_nested_acquisition_does_not_deadlock(self) -> None:
        state = self.dir / "stack-state.json"
        done: list = []

        def run() -> None:
            with provisioner._exclusive(state):
                with provisioner._exclusive(state):
                    done.append(True)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(timeout=5)
        self.assertEqual(done, [True])

    def test_concurrent_writes_do_not_race(self) -> None:
        state = self.dir / "stack-state.json"
        prov, _provider, _ = self._stack()
        prov.apply(manifest())
        errors: list = []

        def run() -> None:
            try:
                write_state(state, read_state(state))
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])

    # finding 6: the documented CLI runs as a script and refuses bad input
    def test_cli_script_form_and_bad_input(self) -> None:
        script = ROOT / "deploy" / "aws" / "stack" / "provisioner.py"
        path = self.dir / "m.json"
        path.write_text(json.dumps(manifest()), encoding="utf-8")
        good = subprocess.run(
            [sys.executable, str(script), "plan", str(path)],
            capture_output=True, text=True,
        )
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("Deployment preview: aw-dev-0001", good.stdout)

        missing = subprocess.run(
            [sys.executable, str(script), "plan", str(self.dir / "nope.json")],
            capture_output=True, text=True,
        )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("no manifest", missing.stderr)

        bad = self.dir / "bad.json"
        bad.write_text("{ not json", encoding="utf-8")
        broken = subprocess.run(
            [sys.executable, str(script), "plan", str(bad)],
            capture_output=True, text=True,
        )
        self.assertEqual(broken.returncode, 2)



class SecondReviewFindings(unittest.TestCase):
    """The four blocking P1 findings from the Lead re-review of PR #597
    (2026-12-20T06:22Z): shared-resource sharing, strict state validation,
    finite expiry instants and unlisted owned resources."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _stack(self, shared_owner: str):
        state = self.dir / "stack-state.json"
        provider = SimulatedStack()
        for rid, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            provider.seed(rid, kind, "shared", shared_owner)
        return StackProvisioner(provider, state, clock=lambda: 1000.0), provider, state

    # finding 1: a shared resource belongs to no single deployment
    def test_shared_resource_without_owner_is_not_hijacked(self) -> None:
        prov, provider, _ = self._stack("")
        result = prov.apply(manifest())
        self.assertTrue(result.complete, result)
        self.assertEqual(result.foreign, ())
        self.assertEqual(
            {rid for call, rid in provider.calls if call == "create"} & SHARED, set()
        )
        report = prov.teardown(manifest())
        self.assertEqual(set(report.preserved_shared), SHARED)
        self.assertEqual(report.foreign, ())
        self.assertEqual(set(report.deleted), EPHEMERAL)

    def test_second_deployment_shares_the_first_deployments_network(self) -> None:
        self._stack("aw-dev-0001")  # first deployment already holds the network
        other = manifest()
        other["deployment_id"] = "aw-dev-0002"
        second = StackProvisioner(
            SimulatedStack(), self.dir / "second.json", clock=lambda: 1000.0
        )
        for rid, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            second.transport.seed(rid, kind, "shared", "aw-dev-0001")
        result = second.apply(other)  # must not raise ForeignResource
        self.assertTrue(result.complete, result)
        self.assertEqual(result.foreign, ())
        report = second.teardown(other)
        self.assertEqual(set(report.preserved_shared), SHARED)
        self.assertEqual(report.foreign, ())

    def test_remaining_includes_shared_under_no_owner(self) -> None:
        prov, _provider, _ = self._stack("")
        self.assertEqual({r.id for r in prov.remaining(manifest())}, SHARED)

    # finding 2: malformed state is refused, never silently defaulted
    def test_present_field_is_strictly_validated(self) -> None:
        good = {
            "version": 1, "deployment_id": "aw-dev-0001", "fingerprint": "f",
            "expires_at": 4600.0, "expiry_handler": "x", "resources": [], "present": [],
        }
        for bad in ("", False, 0, {}, None, [123], [None]):
            with self.assertRaises(StackError, msg=repr(bad)):
                StackState.from_dict({**good, "present": bad})

    def test_string_boolean_resource_flag_is_refused(self) -> None:
        state = self.dir / "boolstate.json"
        state.write_text(
            json.dumps({
                "version": 1, "deployment_id": "aw-dev-0001", "fingerprint": "f",
                "expires_at": 4600.0, "expiry_handler": "x", "present": [],
                "resources": [{
                    "id": "keep-me", "kind": "ebs", "ownership": "owned",
                    "persist_at_zero": False, "delete_on_teardown": "false",
                }],
            }),
            encoding="utf-8",
        )
        with self.assertRaises(StackError):
            read_state(state)

    # finding 3: an expiry instant must be finite
    def test_non_finite_expiry_instant_is_refused(self) -> None:
        prov, provider, state = self._stack("")
        prov.apply(manifest())
        for bad in (float("nan"), float("inf"), float("-inf"), "soon", True):
            with self.assertRaises(StackError, msg=repr(bad)):
                ExpiryHandler(provider, state).run(now=bad)
        self.assertIn("cluster-aw", provider.present)

    # finding 4: an owned resource the plan does not list is surfaced, not dropped
    def test_teardown_surfaces_unlisted_owned_resource(self) -> None:
        prov, provider, _ = self._stack("")
        prov.apply(manifest())
        provider.seed("orphan-aw", "ecs-cluster", "owned", "aw-dev-0001")
        report = prov.teardown(manifest())
        self.assertIn("orphan-aw", report.owned_running)
        self.assertFalse(report.clean)
        self.assertEqual(provider.delete_calls("orphan-aw"), 0)

    def test_expiry_surfaces_unlisted_owned_resource(self) -> None:
        prov, provider, state = self._stack("")
        prov.apply(manifest())
        provider.seed("orphan-aw", "ecs-cluster", "owned", "aw-dev-0001")
        report = ExpiryHandler(provider, state).run(now=4600.0)
        self.assertIsNotNone(report)
        self.assertIn("orphan-aw", report.owned_running)
        self.assertFalse(report.clean)
        self.assertEqual(provider.delete_calls("orphan-aw"), 0)


class ThirdReviewFindings(unittest.TestCase):
    """The Lead's second re-review of PR #597 (2026-12-20T08:20Z): the clock
    must be validated, state writes must be finite, and a repeated resource id
    must be refused rather than collapse to last-write-wins."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.state = self.dir / "stack-state.json"

    def _provider(self) -> SimulatedStack:
        provider = SimulatedStack()
        for rid, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            provider.seed(rid, kind, "shared", "aw-dev-0001")
        return provider

    def _duplicating_manifest(self) -> dict:
        bad = manifest()
        bad["resources"] = [
            {"id": "cluster-aw", "kind": "ecs-cluster", "ownership": "shared",
             "persist_at_zero": True, "delete_on_teardown": False},
        ] + list(bad["resources"])
        return bad

    # finding 1: an unvalidated clock must never reach the deadline
    def test_non_finite_or_non_numeric_clock_is_refused(self) -> None:
        for bad in (float("nan"), float("inf"), float("-inf"), True, "1000"):
            prov = StackProvisioner(self._provider(), self.state, clock=lambda b=bad: b)
            with self.assertRaises(StackError, msg=repr(bad)):
                prov.apply(manifest())
        self.assertFalse(self.state.exists())

    def test_write_state_refuses_non_finite_expiry(self) -> None:
        state = StackState(deployment_id="aw-dev-0001", fingerprint="f",
                           expires_at=float("nan"), expiry_handler="x",
                           resources=(), present=())
        with self.assertRaises(StackError):
            provisioner.write_state(self.state, state)

    # finding 2: a repeated resource id is refused, never last-write-wins
    def test_duplicate_manifest_ids_are_refused(self) -> None:
        prov = StackProvisioner(self._provider(), self.state, clock=lambda: 1000.0)
        with self.assertRaises(StackError):
            prov.apply(self._duplicating_manifest())

    def test_duplicate_id_cannot_hide_a_foreign_owned_resource(self) -> None:
        provider = self._provider()
        provider.seed("cluster-aw", "ecs-cluster", "owned", "foreign-dep-999")
        prov = StackProvisioner(provider, self.state, clock=lambda: 1000.0)
        with self.assertRaises(StackError):
            prov.apply(self._duplicating_manifest())

    def test_duplicate_ids_in_retained_state_are_refused(self) -> None:
        payload = {
            "version": 1, "deployment_id": "aw-dev-0001", "fingerprint": "f",
            "expires_at": 4600.0, "expiry_handler": "x", "present": [],
            "resources": [
                {"id": "logs-aw", "kind": "log-group", "ownership": "owned",
                 "persist_at_zero": True, "delete_on_teardown": True},
                {"id": "logs-aw", "kind": "log-group", "ownership": "owned",
                 "persist_at_zero": False, "delete_on_teardown": True},
            ],
        }
        with self.assertRaises(StackError):
            StackState.from_dict(payload)


class FourthReviewFindings(unittest.TestCase):
    """The Lead's third re-review of PR #597 (2026-12-20T10:16Z): a blank or
    non-string deployment_id must be refused, never normalized to ""."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "stack-state.json"

    def _provider(self) -> SimulatedStack:
        provider = SimulatedStack()
        for rid, kind in (("vpc-0abc", "vpc"), ("subnet-1", "subnet"), ("subnet-2", "subnet")):
            provider.seed(rid, kind, "shared", "aw-dev-0001")
        # An unowned row whose id the manifest also names: a blank identity would
        # let ``apply`` reuse it as if this deployment owned it.
        provider.seed("cluster-aw", "ecs-cluster", "owned", "")
        return provider

    def test_blank_or_non_string_deployment_id_is_refused(self) -> None:
        for bad in ("   ", 123, ""):
            prov = StackProvisioner(self._provider(), self.state, clock=lambda: 1000.0)
            bad_manifest = manifest()
            bad_manifest["deployment_id"] = bad
            with self.assertRaises(PlanRefused, msg=repr(bad)) as caught:
                prov.plan(bad_manifest)
            self.assertIn("manifest.missing_field", caught.exception.context["codes"])
            # apply() refuses on the same plan, and never persists a record that
            # read_state would later refuse to load.
            with self.assertRaises(PlanRefused):
                prov.apply(bad_manifest)
        self.assertFalse(self.state.exists())

    def test_write_state_refuses_a_blank_deployment_id(self) -> None:
        state = StackState(deployment_id="   ", fingerprint="f", expires_at=1.0,
                           expiry_handler="x", resources=(), present=())
        with self.assertRaises(StackError):
            provisioner.write_state(self.state, state)
        self.assertFalse(self.state.exists())


if __name__ == "__main__":
    unittest.main()
