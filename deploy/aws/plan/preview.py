"""Offline deployment preview for the AWS worker environment (AW-1).

This module turns an explicit *deployment manifest* into a resource and
lifetime preview, and rejects a manifest that violates the AWS deployment
checklist in ``dev/releases/managed-workers/aws.md``.

It is deliberately offline. Importing or running it performs no AWS calls,
opens no sockets and imports no AWS SDK. Live account identity, quota and
connectivity are confirmed separately at the live preflight gate; this tool
exists so an operator can review and refuse a plan before any account is
touched.

The manifest is a plain mapping (JSON or TOML). The fields mirror the
checklist's "Before apply" list:

- ``deployment_id``, ``account``, ``region``
- ``pool_owner``, ``cleanup_owner``, ``escalation_owner``, ``stop_authority``
- ``permitted_repositories``, ``image``, ``model_routes``, ``attempt_limits``
- ``task`` (``vcpu``, ``memory_mib``, ``max_parallelism``) and ``quota``
- ``network`` (``vpc_id``, ``subnets``, ``egress`` ...)
- ``lifetime`` (``max_seconds``, ``cleanup_deadline_seconds``, ``expiry_handler``)
- ``resources`` (owned vs shared, and what survives teardown)

See ``README.md`` next to this file for the full schema and the checklist
mapping.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

# The preview never touches AWS. This flag is asserted by the tests so that a
# future edit cannot quietly turn the offline planner into a live caller.
MODE = "offline"

# Regions approved for the initial standalone ECS Fargate CPU trial. A wider
# rollout pins its own list at the live gate; the offline planner only needs to
# refuse an obviously unapproved target.
APPROVED_REGIONS = frozenset(
    {
        "eu-central-1",
        "eu-west-1",
        "us-east-1",
        "us-west-2",
    }
)

# A managed worker attempt must be bounded. The ceiling is a planning guard,
# not a policy value: the operator picks a shorter lifetime per deployment.
MAX_LIFETIME_SECONDS = 12 * 60 * 60  # 12 hours

# Ownership vocabulary for a resource in the inventory.
OWNED = "owned"
SHARED = "shared"

# Egress choices the checklist asks the operator to make explicitly.
EGRESS_CHOICES = frozenset({"nat", "endpoints", "none"})

REQUIRED_TOP_LEVEL = (
    "deployment_id",
    "pool_owner",
    "escalation_owner",
    "permitted_repositories",
    "image",
    "model_routes",
    "attempt_limits",
)


@dataclass(frozen=True)
class Finding:
    """A single checklist violation or advisory note."""

    code: str
    field: str
    message: str
    severity: str = "reject"

    def __str__(self) -> str:  # pragma: no cover - trivial formatting
        return f"[{self.severity}] {self.code} ({self.field}): {self.message}"


class PlanRejected(Exception):
    """Raised when a manifest fails one or more checklist rejections."""

    def __init__(self, findings: Sequence[Finding]):
        self.findings = list(findings)
        summary = "; ".join(f"{f.code} ({f.field})" for f in self.findings)
        super().__init__(f"deployment manifest rejected: {summary}")

    @property
    def codes(self) -> list[str]:
        return sorted({f.code for f in self.findings})


def _text(value: Any) -> str:
    """Return a stripped string for a scalar, or "" for anything else."""

    if isinstance(value, str):
        return value.strip()
    return ""


def _as_int(value: Any) -> int | None:
    """Return ``value`` as an int, rejecting bools and non-numbers."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    return int(value)


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: Any) -> Sequence[Any]:
    if isinstance(value, (list, tuple)):
        return value
    return ()


def validate(manifest: Mapping[str, Any]) -> list[Finding]:
    """Validate a manifest against the checklist and return all findings.

    The function never raises for a malformed manifest: a missing or
    wrong-typed field becomes a rejection finding so the operator sees the
    whole picture at once.
    """

    findings: list[Finding] = []

    if not isinstance(manifest, Mapping):
        return [Finding("manifest.invalid", "<root>", "manifest must be a mapping")]

    # --- identity and required manifest fields -------------------------------
    for field in REQUIRED_TOP_LEVEL:
        if manifest.get(field) in (None, "", [], {}):
            findings.append(
                Finding("manifest.missing_field", field, f"required field '{field}' is missing")
            )

    account = _mapping(manifest.get("account"))
    if not _text(account.get("id")):
        findings.append(
            Finding("account.unidentified", "account.id", "account id is required for the live preflight")
        )
    if not _text(account.get("name")):
        findings.append(
            Finding("account.unnamed", "account.name", "account must be named, not left anonymous")
        )

    region = _text(manifest.get("region"))
    if not region:
        findings.append(Finding("region.unapproved", "region", "region is required"))
    elif region not in APPROVED_REGIONS:
        findings.append(
            Finding(
                "region.unapproved",
                "region",
                f"region '{region}' is not in the approved set {sorted(APPROVED_REGIONS)}",
            )
        )

    # --- ownership and stop authority ---------------------------------------
    for field in ("pool_owner", "cleanup_owner", "escalation_owner"):
        if not _text(manifest.get(field)):
            code = "cleanup_owner.missing" if field == "cleanup_owner" else f"{field}.missing"
            findings.append(Finding(code, field, f"{field.replace('_', ' ')} is required"))
    if not _text(manifest.get("stop_authority")):
        findings.append(
            Finding(
                "stop_authority.missing",
                "stop_authority",
                "an operator stop authority is required before launch",
            )
        )

    # --- image and runtime ---------------------------------------------------
    image = _mapping(manifest.get("image"))
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", _text(image.get("digest"))):
        findings.append(Finding("image.digest_missing", "image.digest", "image digest is required"))
    if not _text(image.get("repository")):
        findings.append(
            Finding("image.repository_missing", "image.repository", "image repository is required")
        )

    task = _mapping(manifest.get("task"))
    vcpu = _as_number(task.get("vcpu"))
    memory_mib = _as_int(task.get("memory_mib"))
    parallelism = _as_int(task.get("max_parallelism"))
    if vcpu is None or vcpu <= 0:
        findings.append(Finding("task.invalid", "task.vcpu", "task vcpu must be a positive number"))
    if memory_mib is None or memory_mib <= 0:
        findings.append(
            Finding("task.invalid", "task.memory_mib", "task memory_mib must be a positive integer")
        )
    if parallelism is None or parallelism <= 0:
        findings.append(
            Finding(
                "task.invalid",
                "task.max_parallelism",
                "max_parallelism must be a positive integer",
            )
        )

    if not _sequence(manifest.get("model_routes")) or any(not _text(x) for x in _sequence(manifest.get("model_routes"))):
        findings.append(
            Finding("model_routes.missing", "model_routes", "at least one model route is required")
        )
    if not _sequence(manifest.get("permitted_repositories")) or any(not _text(x) for x in _sequence(manifest.get("permitted_repositories"))):
        findings.append(
            Finding(
                "permitted_repositories.missing",
                "permitted_repositories",
                "at least one permitted repository is required",
            )
        )

    attempts = _mapping(manifest.get("attempt_limits"))
    max_attempts = _as_int(attempts.get("max_attempts"))
    if max_attempts is None or max_attempts <= 0:
        findings.append(
            Finding(
                "attempt_limits.missing",
                "attempt_limits.max_attempts",
                "attempt limits must specify a positive whole number of attempts",
            )
        )

    # --- lifetime ------------------------------------------------------------
    lifetime = _mapping(manifest.get("lifetime"))
    max_seconds = _as_int(lifetime.get("max_seconds"))
    if max_seconds is None or max_seconds <= 0:
        findings.append(
            Finding(
                "lifetime.unbounded",
                "lifetime.max_seconds",
                "lifetime must be a positive, finite number of seconds",
            )
        )
    elif max_seconds > MAX_LIFETIME_SECONDS:
        findings.append(
            Finding(
                "lifetime.unbounded",
                "lifetime.max_seconds",
                f"lifetime {max_seconds}s exceeds the {MAX_LIFETIME_SECONDS}s planning ceiling",
            )
        )
    deadline = _as_int(lifetime.get("cleanup_deadline_seconds"))
    if deadline is None or deadline <= 0:
        findings.append(
            Finding(
                "lifetime.cleanup_deadline_missing",
                "lifetime.cleanup_deadline_seconds",
                "a positive cleanup deadline is required",
            )
        )
    elif max_seconds and deadline < max_seconds:
        findings.append(
            Finding(
                "lifetime.cleanup_deadline_missing",
                "lifetime.cleanup_deadline_seconds",
                "cleanup deadline must not precede the maximum lifetime",
            )
        )
    if not _text(lifetime.get("expiry_handler")):
        findings.append(
            Finding(
                "lifetime.expiry_handler_missing",
                "lifetime.expiry_handler",
                "an independent expiry handler is required",
            )
        )

    # --- network and capacity ------------------------------------------------
    network = _mapping(manifest.get("network"))
    subnets = _sequence(network.get("subnets"))
    if not _text(network.get("vpc_id")):
        findings.append(Finding("network.vpc_missing", "network.vpc_id", "an approved VPC is required"))
    if not subnets:
        findings.append(
            Finding("subnet.insufficient", "network.subnets", "no approved subnets were selected")
        )
    else:
        free_addresses = 0
        for index, subnet in enumerate(subnets):
            entry = _mapping(subnet)
            free = _as_int(entry.get("free_addresses"))
            if free is None or free < 0:
                findings.append(
                    Finding(
                        "subnet.insufficient",
                        f"network.subnets[{index}].free_addresses",
                        "each subnet must report its free addresses",
                    )
                )
                continue
            free_addresses += free
        required = 1
        if parallelism is not None and parallelism > 0:
            required = parallelism
        if free_addresses < required:
            findings.append(
                Finding(
                    "subnet.insufficient",
                    "network.subnets",
                    f"{free_addresses} free addresses cannot host {required} tasks",
                )
            )
    egress = _text(network.get("egress"))
    if egress not in EGRESS_CHOICES:
        findings.append(
            Finding(
                "network.egress_unapproved",
                "network.egress",
                f"egress must be one of {sorted(EGRESS_CHOICES)}",
            )
        )

    quota = _mapping(manifest.get("quota"))
    available_vcpu = _as_number(quota.get("available_vcpu"))
    available_memory = _as_int(quota.get("available_memory_mib"))
    if vcpu is not None and parallelism is not None and parallelism > 0:
        needed_vcpu = vcpu * parallelism
        needed_memory = (memory_mib or 0) * parallelism
        if available_vcpu is None or available_vcpu < needed_vcpu:
            findings.append(
                Finding(
                    "quota.insufficient",
                    "quota.available_vcpu",
                    f"quota provides {available_vcpu} vCPU, needs {needed_vcpu}",
                )
            )
        if available_memory is None or available_memory < needed_memory:
            findings.append(
                Finding(
                    "quota.insufficient",
                    "quota.available_memory_mib",
                    f"quota provides {available_memory} MiB, needs {needed_memory}",
                )
            )

    # --- resource inventory --------------------------------------------------
    resources = _sequence(manifest.get("resources"))
    if not resources:
        findings.append(
            Finding("resources.missing", "resources", "the resource inventory must not be empty")
        )
    for index, resource in enumerate(resources):
        entry = _mapping(resource)
        for field in ("id", "kind"):
            if not _text(entry.get(field)):
                findings.append(Finding("resource.identity_missing", f"resources[{index}].{field}",
                                        f"resource {field} is required"))
        ownership = _text(entry.get("ownership"))
        if ownership not in (OWNED, SHARED):
            findings.append(
                Finding(
                    "resource.ownership_unknown",
                    f"resources[{index}].ownership",
                    f"resource '{entry.get('id', index)}' must be '{OWNED}' or '{SHARED}'",
                )
            )
            continue
        for field in ("persist_at_zero", "delete_on_teardown"):
            if not isinstance(entry.get(field), bool):
                findings.append(
                    Finding("resource.invalid_flag", f"resources[{index}].{field}",
                            f"{field} must be an explicit boolean")
                )
        if ownership == SHARED and entry.get("delete_on_teardown") is True:
            findings.append(
                Finding(
                    "resource.shared_deletion",
                    f"resources[{index}]",
                    f"shared resource '{entry.get('id', index)}' must not be marked for deletion",
                )
            )

    return findings


def _canonical(manifest: Mapping[str, Any]) -> str:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), default=str)


def plan_fingerprint(manifest: Mapping[str, Any]) -> str:
    """Return a stable identity for a manifest.

    Applying the same plan twice must reconcile resources by stable identity,
    so the same manifest must always produce the same fingerprint.
    """

    return hashlib.sha256(_canonical(manifest).encode("utf-8")).hexdigest()


def _resource_view(resource: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": _text(resource.get("id")),
        "kind": _text(resource.get("kind")),
        "ownership": _text(resource.get("ownership")),
        "persist_at_zero": bool(resource.get("persist_at_zero")),
        "delete_on_teardown": bool(resource.get("delete_on_teardown")),
    }


def build_preview(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Validate ``manifest`` and return a structured resource/lifetime preview.

    Raises :class:`PlanRejected` if any rejection finding is present.
    """

    findings = validate(manifest)
    rejections = [f for f in findings if f.severity == "reject"]
    if rejections:
        raise PlanRejected(rejections)

    account = _mapping(manifest.get("account"))
    lifetime = _mapping(manifest.get("lifetime"))
    network = _mapping(manifest.get("network"))
    task = _mapping(manifest.get("task"))

    resources = [_resource_view(_mapping(r)) for r in _sequence(manifest.get("resources"))]

    return {
        "deployment_id": _text(manifest.get("deployment_id")),
        "account": {"id": _text(account.get("id")), "name": _text(account.get("name"))},
        "region": _text(manifest.get("region")),
        "plan_fingerprint": plan_fingerprint(manifest),
        "owners": {
            "pool_owner": _text(manifest.get("pool_owner")),
            "cleanup_owner": _text(manifest.get("cleanup_owner")),
            "escalation_owner": _text(manifest.get("escalation_owner")),
            "stop_authority": _text(manifest.get("stop_authority")),
        },
        "task": {
            "vcpu": _as_number(task.get("vcpu")),
            "memory_mib": _as_int(task.get("memory_mib")),
            "max_parallelism": _as_int(task.get("max_parallelism")),
        },
        "network": {
            "vpc_id": _text(network.get("vpc_id")),
            "subnet_count": len(_sequence(network.get("subnets"))),
            "egress": _text(network.get("egress")),
            "endpoints": list(_sequence(network.get("endpoints"))),
            "cross_region_transfer": bool(network.get("cross_region_transfer")),
            "public_addresses": bool(network.get("public_addresses")),
        },
        "lifetime": {
            "max_seconds": _as_int(lifetime.get("max_seconds")),
            "cleanup_deadline_seconds": _as_int(lifetime.get("cleanup_deadline_seconds")),
            "expiry_handler": _text(lifetime.get("expiry_handler")),
            "bounded": True,
        },
        "resources": resources,
        "owned": [r["id"] for r in resources if r["ownership"] == OWNED],
        "shared": [r["id"] for r in resources if r["ownership"] == SHARED],
        "persistent_at_zero": [r["id"] for r in resources if r["persist_at_zero"]],
    }


def render_text(preview: Mapping[str, Any]) -> str:
    """Render a preview mapping as a human-readable operator report."""

    lines: list[str] = []
    lines.append(f"Deployment preview: {preview['deployment_id']}")
    lines.append(f"  account:  {preview['account']['name']} ({preview['account']['id']})")
    lines.append(f"  region:   {preview['region']}")
    lines.append(f"  plan:     {preview['plan_fingerprint']}")
    owners = preview["owners"]
    lines.append(
        "  owners:   pool={pool_owner} cleanup={cleanup_owner} "
        "escalation={escalation_owner} stop={stop_authority}".format(**owners)
    )
    task = preview["task"]
    lines.append(
        f"  task:     {task['vcpu']} vCPU / {task['memory_mib']} MiB "
        f"x {task['max_parallelism']} max parallel"
    )
    network = preview["network"]
    lines.append(
        f"  network:  vpc={network['vpc_id']} subnets={network['subnet_count']} "
        f"egress={network['egress']}"
    )
    lifetime = preview["lifetime"]
    lines.append(
        f"  lifetime: max={lifetime['max_seconds']}s "
        f"cleanup={lifetime['cleanup_deadline_seconds']}s "
        f"expiry={lifetime['expiry_handler']}"
    )
    lines.append("  resources:")
    for resource in preview["resources"]:
        flags = []
        if resource["persist_at_zero"]:
            flags.append("persists-at-zero")
        if resource["delete_on_teardown"]:
            flags.append("delete-on-teardown")
        suffix = f" ({', '.join(flags)})" if flags else ""
        lines.append(
            f"    - {resource['id']} [{resource['ownership']}] "
            f"{resource['kind']}{suffix}"
        )
    lines.append(
        "  persistent at zero workers: "
        + (", ".join(preview["persistent_at_zero"]) or "none")
    )
    return "\n".join(lines)


def load_manifest(path: str | Path) -> Mapping[str, Any]:
    """Load a JSON or TOML manifest from ``path``."""

    text = Path(path).read_text(encoding="utf-8")
    if str(path).endswith(".toml"):
        import tomllib

        return tomllib.loads(text)
    return json.loads(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="preview",
        description="Validate an AWS worker deployment manifest offline and "
        "render a resource and lifetime preview.",
    )
    parser.add_argument("manifest", help="path to a JSON or TOML deployment manifest")
    parser.add_argument(
        "--json", action="store_true", help="emit the structured preview as JSON"
    )
    args = parser.parse_args(argv)

    manifest = load_manifest(args.manifest)
    findings = validate(manifest)
    rejections = [f for f in findings if f.severity == "reject"]
    if rejections:
        print("deployment manifest rejected:", file=sys.stderr)
        for finding in rejections:
            print(f"  {finding}", file=sys.stderr)
        return 2

    preview = build_preview(manifest)
    if args.json:
        print(json.dumps(preview, indent=2, sort_keys=True))
    else:
        print(render_text(preview))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised via subprocess
    raise SystemExit(main())
