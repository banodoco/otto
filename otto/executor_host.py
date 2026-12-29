"""Operator-pinned local CLI executor profiles.

Profiles and executable directories are operator-controlled; packs never grant
authority. This layer only adapts a frozen launch to the existing runner.
"""
from pathlib import Path
import os
import stat

from .executor_manifest import ApprovedExecutors, ExecutorManifestError, load_executor_manifest
from .executor_runner import Request, run_executor, _validate_binary


def load_profile(pack_id, spec):
    if not isinstance(spec, dict) or set(spec) != {
        "manifest", "binary", "manifest_sha256", "artifact_sha256", "home", "scope"
    }:
        raise ExecutorManifestError("executor profile requires manifest, binary, both hashes, home and scope")
    if any(not isinstance(spec[k], str) or not spec[k] for k in spec):
        raise ExecutorManifestError("executor profile fields must be nonempty strings")
    if spec["scope"] not in ("read-only", "workspace-write"):
        raise ExecutorManifestError("executor profile scope must be read-only or workspace-write")
    for field in ("manifest", "binary", "home"):
        if not Path(spec[field]).is_absolute():
            raise ExecutorManifestError(f"executor {field} must be an absolute path")
    home = Path(spec["home"])
    st = home.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ExecutorManifestError("executor home must be a private directory owned by the operator")
    approved = ApprovedExecutors.from_mapping({pack_id: {
        "manifest_sha256": spec["manifest_sha256"], "artifact_sha256": spec["artifact_sha256"]}})
    pack = load_executor_manifest(spec["manifest"], approved=approved)
    if not pack.enabled or pack.id != pack_id:
        raise ExecutorManifestError("executor is disabled or its id does not match the profile")
    if pack.metered or any(pack.capabilities.values()):
        raise ExecutorManifestError("executor requires a capable budget supervisor")
    # These substitutions must be in the pinned recipe, not merely declared.
    args = " ".join(pack.argv)
    if ("{model}" not in args or "{effort}" not in args
            or ("{provider}" not in args and pack.fixed_provider is None)):
        raise ExecutorManifestError("executor argv must bind provider, model and effort")
    _validate_binary(pack, Path(spec["binary"]))
    return pack, approved


def deliver(request, spec):
    pack, approved = load_profile(request.executor, spec)
    if not request.allocation or request.transport != "cli" or not request.model or "/" not in request.model:
        raise ExecutorManifestError("executor requires a frozen CLI allocation with provider/model")
    if spec["scope"] != ("read-only" if request.read_only else "workspace-write"):
        raise ExecutorManifestError("executor profile scope differs from the frozen scope")
    permit = request.appointment.allocation_permit
    binding = permit.get("binding") if isinstance(permit, dict) else None
    if (not request.appointment.workspace_root or not request.workspace_root
            or Path(request.workspace_root).resolve() != Path(request.appointment.workspace_root).resolve()
            or request.model != request.appointment.model
            or request.allocation != request.appointment.allocation
            or not isinstance(binding, dict) or request.allocation != permit.get("selection")
            or request.executor != request.allocation.get("executor")
            or any(binding.get(key) != value for key, value in (
                ("model", request.model), ("transport", request.transport),
                ("effort", request.effort), ("read_only", request.read_only)))):
        raise ExecutorManifestError("request differs from its frozen permit")
    provider, model = request.model.split("/", 1)
    if provider not in pack.models or request.effort not in pack.effort:
        raise ExecutorManifestError("provider or effort absent from executor mapping")
    if request.dry_run:
        return None
    if request.authorize is None:
        raise ExecutorManifestError("executor requires live launch authority")
    return run_executor(Request(
        pack_id=request.executor, provider=provider, model=model, effort=request.effort,
        root_session_id=request.appointment.appointment_id,
        entry_id=request.appointment.appointment_id, timestamp=request.appointment.created_at,
        prompt=request.text, timeout=request.timeout_seconds),
        manifest=spec["manifest"], approved=approved, executable=spec["binary"],
        cwd=request.workspace_root, authorize=request.authorize, host_env={"HOME": spec["home"]})
