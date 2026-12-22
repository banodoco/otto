"""Pinned CPU image, role bindings and startup checks for the AWS worker (AW-2).

This module is the offline *build the isolated runtime* deliverable. It turns
the pinned spec in ``image.toml`` into three things an operator can inspect
before a paid deployment:

1. a **pinned CPU image spec** — an immutable base, a foreign-architecture
   refusal, four independently pinned runtime components (``omp``, the
   separately pinned ``watcher``, ``patch`` and ``proof``) plus a pinned
   ``chromium`` browser a proof run needs on the worker;
2. **role bindings** — the four separated identities the checklist asks for
   (provisioning, task execution, application task, cleanup);
3. **startup checks** — a worker installs a profile into a clean home and then
   *refuses* a mismatched revision or access it was not assigned.

The spec also states the raised fleet host cap (``host.cap``) the image is
reviewed against, so a proof run needs nothing from the owner's machine.

It is deliberately offline. It imports only the standard library, never calls
AWS and never builds, pushes or runs an image. ``install`` writes files into a
caller-supplied home directory; ``check_startup`` reads them back. The focused
proof in ``tests/aws/test_image.py`` installs the pinned profile twice in
disposable temporary homes, once per profile, with sockets blocked.

The Astrid installer fixture that FQ-1 owns (``Astrid env/install.sh``,
``env/dev/omp-issue.sh`` and Otto ``tests/fleet/test_astrid_start.py``) is
**not yet in this repository**. AW-2 therefore ships its own offline profile
installer and home fixture as the contract FQ-1's installer must satisfy: an
installation is a ``profile.json`` receipt plus one pinned file per component,
and the startup check below is the seam. No image is faked.

See ``README.md`` next to this file for the checklist mapping.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

# The workspace runtime declaration owns the capability vocabulary; this image
# layer is validated against it rather than keeping a second list. The import is
# deferred so the module still loads as a file path, and falls back to the
# repository root when it is executed without the package on ``sys.path``.


def capability_schema() -> frozenset[str]:
    """The capability vocabulary a profile's layers are checked against."""

    try:
        from otto.config import runtime_capability_schema
    except ImportError:  # pragma: no cover - a checkout run without the package
        if str(Path(__file__).resolve().parents[3]) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
        from otto.config import runtime_capability_schema
    return runtime_capability_schema()


# The build never touches AWS. This flag is asserted by the tests so that a
# future edit cannot quietly turn the offline definition into a live caller.
MODE = "offline"

# Runtime components, each pinned independently. The watcher is separate from
# the runtime on purpose: an unavailable watcher must fail the startup check on
# its own, not ride along with ``omp``.
COMPONENTS = ("omp", "watcher", "patch", "proof")

# The browser a proof run needs on the worker (chunk C3). Its release train is
# four-part (``MAJOR.MINOR.PATCH.BUILD``), so it carries its own exact-pin rule
# rather than the runtime components' three-part one; it is still never a
# floating tag. ``IMAGE_COMPONENTS`` is everything an install writes and the
# startup check refuses.
BROWSER_COMPONENT = "chromium"
BROWSER_PACKAGE = "chromium-browser"
BROWSER_PIN = re.compile(r"^\d+\.\d+\.\d+(\.\d+)?$")
IMAGE_COMPONENTS = COMPONENTS + (BROWSER_COMPONENT,)

# The four separated identities from the checklist's "Before apply" step 4.
ROLE_NAMES = ("provisioning", "task-execution", "application", "cleanup")

# The accelerator this image is reviewed for. Anything else is a different
# image with its own review.
CPU = "cpu"


# The raised fleet host cap this image is reviewed against (chunk C3). The
# image states the number of hosts it may sit in; a value above the planning
# ceiling is refused rather than silently accepted.
HOST_CAP_FIELD = "cap"
HOST_CAP_CEILING = 16


# The base apt packages every profile installs (F8/P1). Each carries an exact
# pin -- ``MAJOR.MINOR.PATCH`` with an optional ``-N`` Debian revision -- and a
# floating pin is refused. ``git-lfs`` is required: a worker must hydrate the
# real LFS objects a task references (astrid checkpoints, model archives), so
# its absence is refused like a floating pin rather than silently accepted.
PACKAGES_FIELD = "packages"
LFS_PACKAGE = "git-lfs"
PACKAGE_PIN = re.compile(r"^\d+\.\d+\.\d+(?:-\d+)?$")

# The startup verification a worker runs before it accepts work (P3). The
# command is invoked with the injected runner and must exit 0; ``sync-omp
# --check`` proves the OMP ``modelRoles`` mirror the routing document (no drift)
# and writes nothing, so a drifted worker refuses work instead of running on a
# stale mirror.
STARTUP_FIELD = "startup"
STARTUP_MODEL_ROUTING_FIELD = "model_routing"
SYNC_OMP_COMMAND = ("python3", "-m", "otto.runtime.routing", "sync-omp", "--check")

# The tools the worker image installs which must actually run before it accepts
# work (chunk C11). Each is invoked as ``<tool> --version`` and must exit 0 with
# non-empty, tool-identifying output, so a zero-byte shim fails the preflight
# instead of being trusted. The runner is injected at the call site so this
# module keeps its offline guarantee and imports no ``subprocess``.
DEFAULT_TOOLS = ("omp", "uv", LFS_PACKAGE)

# A runner takes an ``argv`` sequence and returns ``(returncode, output)``.
Runner = Callable[[Sequence[str]], tuple[int, str]]

# Exact ``MAJOR.MINOR.PATCH`` pins only. A floating tag, a range or a channel
# name is refused before an installation is trusted.
EXACT_PIN = re.compile(r"^\d+\.\d+\.\d+$")

# Digest shape shared with the AW-1 planner.
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")

# A tool identifies itself by opening the line with its own name -- optionally
# reached through a path -- and coupling a version to it on that line, across
# ``/`` or whitespace and an optional ``v``/``version`` label: ``omp/17.4.0``,
# ``uv 0.13.17 (...)``, ``git version 2.43.0`` and ``omp v1.2`` all identify the
# tool, while ``luv 1.0.0`` and ``chomp 1.0.0`` do not. Because the name must
# open the line, a banner that merely mentions the tool beside a number
# (``[ERROR] uv 0.4.0 ...``, ``bash: uv 0.4.0: permission denied``,
# ``uv: error: ...``) never identifies it.
TOOL_VERSION = re.compile(r"\d+\.\d+")
# A line carrying a failure word is a banner, never a version report, even when
# it opens with the tool name and a version (``uv 0.4.0: cannot ...``).
TOOL_FAILURE = re.compile(
    r"(?<![\w-])(?:err(?:or)?|fatal|warn(?:ing)?|fail(?:ed|ure|s)?|"
    r"not\s+found|not\s+installed|no\s+such\s+file|permission\s+denied|"
    r"refused|unrecogni[sz]ed|traceback|cannot|can't)\b",
    re.IGNORECASE)

# Where an installation lives inside a home, mirroring the Astrid convention.
MANAGED_DIR = Path(".astrid/managed")
MANIFEST_NAME = "profile.json"
COMPONENT_DIR = "components"

# The home the worker owns inside the image.
DEFAULT_HOME = "/home/worker"


@dataclass(frozen=True)
class Finding:
    """A single spec, role or startup failure or advisory note."""

    code: str
    field: str
    message: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"[{self.code}] {self.field}: {self.message}"


class ImageRejected(Exception):
    """Raised when the spec or an install is refused."""

    def __init__(self, findings: Sequence[Finding]):
        self.findings = list(findings)
        super().__init__("; ".join(f.code for f in self.findings))

    @property
    def codes(self) -> set[str]:
        return {f.code for f in self.findings}


def _text(value: Any) -> str:
    """Return a stripped string for a scalar, or "" for anything else."""

    if isinstance(value, str):
        return value.strip()
    return ""


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _sequence(value: Any) -> Sequence[Any]:
    if isinstance(value, (list, tuple)):
        return value
    return ()


def default_spec_path() -> Path:
    return Path(__file__).resolve().with_name("image.toml")


def load_spec(path: str | Path | None = None) -> dict[str, Any]:
    """Load the pinned spec from ``path`` (default: next to this module)."""

    resolved = Path(path) if path is not None else default_spec_path()
    spec = tomllib.loads(Path(resolved).read_text(encoding="utf-8"))
    rejections = validate_spec(spec)
    if rejections:
        raise ImageRejected(rejections)
    return spec


def validate_spec(spec: Mapping[str, Any]) -> list[Finding]:
    """Validate the pinned spec. Never raises for a malformed spec."""

    findings: list[Finding] = []
    if not isinstance(spec, Mapping):
        return [Finding("spec.invalid", "<root>", "spec must be a mapping")]

    if _text(spec.get("base")).endswith(":latest") or not _text(spec.get("base")):
        findings.append(
            Finding("base.floating", "base", "base image must be named and not a floating tag")
        )
    if not DIGEST.fullmatch(_text(spec.get("base_digest"))):
        findings.append(
            Finding("base.digest_missing", "base_digest", "an immutable base digest is required")
        )
    if _text(spec.get("arch")) != "x86_64":
        findings.append(
            Finding("arch.unsupported", "arch", "the initial trial is pinned to x86_64")
        )
    if _text(spec.get("accelerator")) != CPU:
        findings.append(
            Finding("accelerator.unsupported", "accelerator", "the initial trial is CPU only")
        )
    if not _text(spec.get("worker_user")) or _text(spec.get("worker_user")) == "root":
        findings.append(
            Finding("worker_user.unsafe", "worker_user", "the worker must run as a non-root user")
        )

    profiles = _mapping(spec.get("profiles"))
    if not profiles:
        findings.append(Finding("profile.missing", "profiles", "at least one profile is required"))
    for name, raw in profiles.items():
        profile = _mapping(raw)
        if not _text(profile.get("workspace")):
            findings.append(
                Finding("profile.workspace_missing", f"profiles.{name}.workspace",
                        "a profile must name its workspace")
            )
        for component in COMPONENTS:
            pin = _text(profile.get(component))
            if not EXACT_PIN.fullmatch(pin):
                findings.append(
                    Finding(
                        "pin.floating",
                        f"profiles.{name}.{component}",
                        f"'{component}' must carry an exact MAJOR.MINOR.PATCH pin, not '{pin}'",
                    )
                )
        browser = _text(profile.get(BROWSER_COMPONENT))
        if not BROWSER_PIN.fullmatch(browser):
            findings.append(
                Finding(
                    "browser.floating",
                    f"profiles.{name}.{BROWSER_COMPONENT}",
                    f"'{BROWSER_COMPONENT}' must carry an exact numeric pin, not '{browser}'",
                )
            )

    for finding in validate_roles(spec):
        findings.append(finding)
    for finding in validate_capabilities(spec):
        findings.append(finding)
    for finding in validate_host_cap(spec):
        findings.append(finding)
    for finding in validate_packages(spec):
        findings.append(finding)
    for finding in validate_startup(spec):
        findings.append(finding)
    return findings


def validate_capabilities(
    spec: Mapping[str, Any], *, required: Sequence[str] = ()
) -> list[Finding]:
    """Validate each profile's capability layers against the workspace schema.

    A profile may declare ``capabilities = [...]``: the layers it can provide.
    Every name must come from ``otto.config``'s runtime capability vocabulary,
    and a run may name ``required`` capabilities that some profile must supply.
    """

    findings: list[Finding] = []
    schema = capability_schema()
    profiles = _mapping(spec.get("profiles"))
    provided: set[str] = set()
    for name, raw in profiles.items():
        profile = _mapping(raw)
        declared = profile.get("capabilities")
        if declared is None:
            continue
        label = f"profiles.{name}.capabilities"
        if not isinstance(declared, (list, tuple)):
            findings.append(
                Finding("capability.invalid", label, "capabilities must be an array of names")
            )
            continue
        seen: set[str] = set()
        for layer in declared:
            text = _text(layer)
            if not text or text != layer:
                findings.append(
                    Finding("capability.invalid", label, "each capability must be a name")
                )
                continue
            if text not in schema:
                findings.append(
                    Finding("capability.unknown", label,
                            f"'{text}' is not in the runtime capability schema")
                )
                continue
            if text in seen:
                findings.append(
                    Finding("capability.duplicate", label, f"'{text}' is declared twice")
                )
                continue
            seen.add(text)
        provided |= seen

    for capability in required:
        if _text(capability) not in provided:
            findings.append(
                Finding("capability.unavailable", "capabilities",
                        f"no profile provides the required capability '{_text(capability)}'")
            )
    return findings


def host_cap(spec: Mapping[str, Any]) -> int:
    """Return the declared raised host cap, or ``0`` when it is absent."""

    cap = _mapping(spec.get("host")).get(HOST_CAP_FIELD)
    if isinstance(cap, bool) or not isinstance(cap, int):
        return 0
    return cap


def validate_host_cap(spec: Mapping[str, Any]) -> list[Finding]:
    """Validate the raised fleet host cap the worker image is reviewed against."""

    findings: list[Finding] = []
    cap = _mapping(spec.get("host")).get(HOST_CAP_FIELD)
    if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
        findings.append(
            Finding(
                "host.cap_invalid",
                f"host.{HOST_CAP_FIELD}",
                "the raised host cap must be a positive whole number",
            )
        )
        return findings
    if cap > HOST_CAP_CEILING:
        findings.append(
            Finding(
                "host.cap_exceeded",
                f"host.{HOST_CAP_FIELD}",
                f"host cap {cap} exceeds the {HOST_CAP_CEILING}-host planning ceiling",
            )
        )
    return findings


def package_pins(spec: Mapping[str, Any]) -> dict[str, str]:
    """The image's base package pins, keyed by apt package name (F8/P1)."""

    return {str(name): _text(pin) for name, pin in _mapping(spec.get(PACKAGES_FIELD)).items()}


def validate_packages(spec: Mapping[str, Any]) -> list[Finding]:
    """Validate the image's pinned base packages (F8/P1). Never raises.

    ``git-lfs`` is required: a worker must hydrate the real LFS objects a task
    references, so its absence is refused like a floating pin.
    """

    packages = spec.get(PACKAGES_FIELD)
    if packages is None:
        return [Finding("packages.missing", PACKAGES_FIELD,
                        "the image must declare its base packages")]
    if not isinstance(packages, Mapping) or not packages:
        return [Finding("packages.invalid", PACKAGES_FIELD,
                        "packages must be a non-empty mapping of name to pin")]
    findings: list[Finding] = []
    if LFS_PACKAGE not in packages:
        findings.append(Finding("packages.lfs_missing", f"{PACKAGES_FIELD}.{LFS_PACKAGE}",
                                f"the worker image must install '{LFS_PACKAGE}'"))
    for name, raw in packages.items():
        pin = _text(raw)
        if not PACKAGE_PIN.fullmatch(pin):
            findings.append(Finding("package.floating", f"{PACKAGES_FIELD}.{name}",
                                    f"'{name}' must carry an exact pin, not '{pin}'"))
    return findings


def startup_command(spec: Mapping[str, Any]) -> tuple[str, ...]:
    """The worker's startup model-routing command as an argv tuple (P3)."""

    startup = _mapping(spec.get(STARTUP_FIELD))
    return tuple(str(part) for part in _sequence(startup.get(STARTUP_MODEL_ROUTING_FIELD)))


def validate_startup(spec: Mapping[str, Any]) -> list[Finding]:
    """Validate the worker's startup verification (P3). Never raises.

    The worker must run ``sync-omp --check`` before it accepts work: it proves
    the OMP ``modelRoles`` mirror the routing document (no drift) and writes
    nothing. A missing section, a non-command value or any other command is
    refused.
    """

    startup = spec.get(STARTUP_FIELD)
    if startup is None:
        return [Finding("startup.missing", STARTUP_FIELD,
                        "the worker's startup checks are required")]
    if not isinstance(startup, Mapping):
        return [Finding("startup.invalid", STARTUP_FIELD, "startup must be a mapping")]
    label = f"{STARTUP_FIELD}.{STARTUP_MODEL_ROUTING_FIELD}"
    argv = startup.get(STARTUP_MODEL_ROUTING_FIELD)
    if not isinstance(argv, (list, tuple)) or not argv:
        return [Finding("startup.invalid", label,
                        "a startup command must be a non-empty array of arguments")]
    if any(not isinstance(part, str) or not part for part in argv):
        return [Finding("startup.invalid", label,
                        "each startup argument must be a non-empty string")]
    if tuple(argv) != SYNC_OMP_COMMAND:
        return [Finding("startup.sync_omp_missing", label,
                        "the worker must run '" + " ".join(SYNC_OMP_COMMAND) + "' at startup")]
    return []


def _apt_packages(spec: Mapping[str, Any], entry: Mapping[str, Any]) -> str:
    """The exact-pinned apt arguments the recipe installs."""

    items = [f"{BROWSER_PACKAGE}={_text(entry.get(BROWSER_COMPONENT))}"]
    items += [f"{name}={pin}" for name, pin in sorted(package_pins(spec).items())]
    return " ".join(items)


def validate_roles(spec: Mapping[str, Any]) -> list[Finding]:
    """Validate the four separated role bindings and their scopes."""

    findings: list[Finding] = []
    roles = _mapping(spec.get("roles"))

    for name in ROLE_NAMES:
        if name not in roles:
            findings.append(Finding("role.missing", f"roles.{name}", f"role '{name}' is required"))

    principals = [_text(_mapping(roles.get(name)).get("principal")) for name in ROLE_NAMES]
    if any(principals) and len(set(p for p in principals if p)) != len([p for p in principals if p]):
        findings.append(
            Finding("role.not_separated", "roles", "each role must have a distinct identity")
        )

    provisioning = set(_sequence(_mapping(roles.get("provisioning")).get("actions")))
    cleanup = set(_sequence(_mapping(roles.get("cleanup")).get("actions")))
    application = _sequence(_mapping(roles.get("application")).get("actions"))

    for name in ROLE_NAMES:
        actions = _sequence(_mapping(roles.get(name)).get("actions"))
        if any("*" in _text(action) for action in actions):
            findings.append(
                Finding("role.wildcard", f"roles.{name}.actions",
                        f"role '{name}' must not grant a wildcard action")
            )

    escalated = sorted(set(application) & (provisioning | cleanup))
    if escalated:
        findings.append(
            Finding(
                "role.escalated",
                "roles.application.actions",
                "the application task role carries provisioning or cleanup actions: "
                + ", ".join(escalated),
            )
        )
    return findings


def render_build(spec: Mapping[str, Any], profile: str) -> str:
    """Render the pinned image recipe for ``profile`` as a Dockerfile text."""

    profiles = _mapping(spec.get("profiles"))
    entry = _mapping(profiles.get(profile))
    if profile not in profiles:
        raise ImageRejected([Finding("profile.unknown", "profile", f"unknown profile '{profile}'")])

    lfs_pin = package_pins(spec).get(LFS_PACKAGE, "")
    startup = " ".join(startup_command(spec))
    lines = [
        "# Rendered from deploy/aws/image/image.toml (AW-2).",
        "# Offline artefact for review; not built here.",
        f"FROM {_text(spec.get('base'))}@{_text(spec.get('base_digest'))}",
        f'LABEL org.banodoco.astrid.schema="{spec.get("schema")}"',
        f'LABEL org.banodoco.astrid.profile="{profile}"',
        f'LABEL org.banodoco.astrid.arch="{_text(spec.get("arch"))}"',
        f'LABEL org.banodoco.astrid.accelerator="{_text(spec.get("accelerator"))}"',
        f'LABEL org.banodoco.astrid.browser="{BROWSER_COMPONENT}"',
        f'LABEL org.banodoco.astrid.host_cap="{host_cap(spec)}"',
        f'LABEL org.banodoco.astrid.git_lfs_pin="{lfs_pin}"',
        f'LABEL org.banodoco.astrid.startup_model_routing="{startup}"',
        "ENV "
        + " \\\n    ".join(
            [f'ASTRID_MANAGED_PROFILE="{profile}"']
            + [f'ASTRID_{c.upper()}_PIN="{_text(entry.get(c))}"' for c in IMAGE_COMPONENTS]
        ),
        # A proof run needs a real browser on the worker (chunk C3) and every
        # worker hydrates the objects a task references with git-lfs (F8/P1),
        # so the image installs the pinned browser and base packages instead of
        # reaching for the owner's machine.
        f"RUN apt-get update && apt-get install -y --no-install-recommends "
        f"{_apt_packages(spec, entry)} "
        f"&& rm -rf /var/lib/apt/lists/*",
        f'USER {_text(spec.get("worker_user"))}',
        f"COPY --chown={_text(spec.get('worker_user'))} managed/ "
        f"{DEFAULT_HOME}/{MANAGED_DIR.as_posix()}/",
    ]
    return "\n".join(lines) + "\n"


def _component_text(component: str, pin: str) -> str:
    return (
        "#!/usr/bin/env bash\n"
        "# managed by deploy/aws/image (AW-2); generated, do not edit by hand.\n"
        f"# component: {component}\n"
        f"revision: {pin}\n"
    )


def read_revision(path: Path) -> str:
    """Return the ``revision:`` line recorded in a component file, or ""."""

    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("revision:"):
            return line.split(":", 1)[1].strip()
    return ""


def profile_dir(home: str | Path) -> Path:
    return Path(home) / MANAGED_DIR


def read_manifest(home: str | Path) -> dict[str, Any] | None:
    """Return the installed profile receipt for ``home``, or ``None``."""

    path = profile_dir(home) / MANIFEST_NAME
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def install(profile: str, home: str | Path, spec: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Install ``profile`` into ``home`` and return the profile receipt.

    Idempotent: re-running writes identical bytes. This only prepares a clean
    home; it builds no image and calls no provider.
    """

    resolved = spec if spec is not None else load_spec()
    profiles = _mapping(resolved.get("profiles"))
    if profile not in profiles:
        raise ImageRejected([Finding("profile.unknown", "profile", f"unknown profile '{profile}'")])

    rejections = validate_spec(resolved)
    if rejections:
        raise ImageRejected(rejections)

    entry = _mapping(profiles[profile])
    target = profile_dir(home)
    components = target / COMPONENT_DIR
    components.mkdir(parents=True, exist_ok=True)

    pins = {component: _text(entry.get(component)) for component in IMAGE_COMPONENTS}
    for component, pin in pins.items():
        (components / component).write_text(_component_text(component, pin), encoding="utf-8")

    manifest = {
        "schema": int(resolved.get("schema", 1)),
        "profile": profile,
        "workspace": _text(entry.get("workspace")),
        "arch": _text(resolved.get("arch")),
        "accelerator": _text(resolved.get("accelerator")),
        "base_digest": _text(resolved.get("base_digest")),
        "components": pins,
    }
    (target / MANIFEST_NAME).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def check_startup(
    profile: str,
    home: str | Path,
    *,
    run: Mapping[str, Any],
    assigned: Sequence[Mapping[str, Any]],
    spec: Mapping[str, Any] | None = None,
) -> list[Finding]:
    """Check an installed profile against the spec and the run's assignment.

    ``run`` is the launch binding ``{workspace, assignment, generation}`` (and
    an optional ``accelerator``). ``assigned`` lists the bindings the
    application task role was granted. Returns every failure; an empty list
    means the worker is eligible for work.
    """

    resolved = spec if spec is not None else load_spec()
    findings: list[Finding] = []
    profiles = _mapping(resolved.get("profiles"))
    entry = _mapping(profiles.get(profile))
    if profile not in profiles:
        return [Finding("profile.unknown", "profile", f"unknown profile '{profile}'")]

    manifest = read_manifest(home)
    if manifest is None:
        return [Finding("install.missing", "install", f"no installed profile in '{home}'")]

    if _text(manifest.get("profile")) != profile:
        findings.append(
            Finding("profile.mismatch", "profile", f"installed '{manifest.get('profile')}'")
        )
    if _text(manifest.get("arch")) != _text(resolved.get("arch")):
        findings.append(
            Finding("arch.mismatch", "arch", f"installed '{manifest.get('arch')}'")
        )
    if _text(resolved.get("accelerator")) != CPU or _text(manifest.get("accelerator")) != CPU:
        findings.append(
            Finding("accelerator.unsupported", "accelerator", "the image is CPU only")
        )
    requested = _text(run.get("accelerator")) or CPU
    if requested != CPU:
        findings.append(
            Finding("accelerator.unsupported", "run.accelerator", f"'{requested}' is not allowed")
        )

    installed_pins = _mapping(manifest.get("components"))
    components_dir = profile_dir(home) / COMPONENT_DIR
    for component in IMAGE_COMPONENTS:
        expected = _text(entry.get(component))
        if _text(installed_pins.get(component)) != expected:
            findings.append(
                Finding("pin.mismatch", f"components.{component}",
                        f"receipt records '{installed_pins.get(component)}', expected '{expected}'")
            )
        actual = read_revision(components_dir / component)
        if not actual:
            findings.append(
                Finding("component.missing", f"components.{component}",
                        f"'{component}' is not installed")
            )
        elif actual != expected:
            findings.append(
                Finding("pin.mismatch", f"components.{component}",
                        f"'{component}' installed at '{actual}', expected '{expected}'")
            )

    for finding in validate_roles(resolved):
        findings.append(finding)

    workspace = _text(entry.get("workspace"))
    if _text(run.get("workspace")) != workspace:
        findings.append(
            Finding("workspace.mismatch", "run.workspace",
                    f"image profile serves '{workspace}', run named '{run.get('workspace')}'")
        )

    findings.extend(_check_assignment(run, assigned))
    return findings


def _check_assignment(
    run: Mapping[str, Any], assigned: Sequence[Mapping[str, Any]]
) -> list[Finding]:
    """Refuse access the task role was not assigned, distinguishing staleness."""

    workspace = _text(run.get("workspace"))
    assignment = _text(run.get("assignment"))
    generation = _text(run.get("generation"))

    same_scope = [
        grant
        for grant in assigned
        if _text(grant.get("workspace")) == workspace
        and _text(grant.get("assignment")) == assignment
    ]
    if not same_scope:
        return [
            Finding(
                "binding.unassigned",
                "run.assignment",
                f"'{workspace}/{assignment}' is not assigned to this task role",
            )
        ]
    if not any(_text(grant.get("generation")) == generation for grant in same_scope):
        return [
            Finding(
                "binding.stale_generation",
                "run.generation",
                f"generation '{generation}' is not the assigned holder",
            )
        ]
    return []


def _identifies(name: str, text: str) -> bool:
    """Whether ``text`` reports ``name`` and its version, coupled on one line.

    The name opens the line -- optionally reached through a path -- as a whole
    token, and its version follows immediately, across ``/`` or whitespace and an
    optional ``v``/``version`` label: ``omp/17.4.0``, ``uv 0.13.17 (...)``,
    ``git version 2.43.0``, ``omp v1.2``. A longer word containing the name
    (``luv`` for ``uv``, ``chomp`` for ``omp``) does not count, and neither does
    a banner that only mentions the tool beside a number, because the name never
    opens the line there. Returns True as soon as one line reports the tool.
    """

    report = re.compile(
        rf"^[ \t]*(?:\S*/)?{re.escape(name)}(?:/|\s+(?:version\s+)?v?)"
        rf"{TOOL_VERSION.pattern}", re.IGNORECASE)
    return any(report.match(line) and not TOOL_FAILURE.search(line)
               for line in text.splitlines())


def preflight_tool(tool: str, *, run: Runner) -> list[Finding]:
    """Run ``<tool> --version`` through ``run`` and require it to identify itself.

    ``run`` is injected (``argv`` -> ``(returncode, output)``) so this module
    keeps its offline guarantee and imports no ``subprocess``; it must translate
    a missing or non-executable file -- a zero-byte shim -- into a non-zero
    returncode rather than raising. A path is run as given but matched by its
    basename, so ``/usr/local/bin/uv`` may report ``uv 0.5.1``. Returns every
    failure; an empty list means the tool ran and named itself.
    """

    name = _text(tool)
    if not name:
        return [Finding("tool.unnamed", "tool", "a preflight tool must be named")]
    base = Path(name).name
    if not base:
        return [Finding("tool.unnamed", name, f"'{name}' is not a tool name")]
    try:
        result = run([name, "--version"])
    except Exception as exc:
        return [Finding("tool.version_failed", name, f"'{name} --version' did not run: {exc}")]
    if not isinstance(result, tuple) or len(result) != 2:
        return [
            Finding(
                "tool.version_failed",
                name,
                f"'{name} --version' returned {result!r}, expected (returncode, output)",
            )
        ]
    returncode, output = result
    if type(returncode) is not int:
        return [
            Finding(
                "tool.version_failed",
                name,
                f"'{name} --version' returned a non-integer status {returncode!r}",
            )
        ]
    if returncode != 0:
        return [Finding("tool.version_failed", name, f"'{name} --version' exited {returncode}")]
    if not isinstance(output, str):
        return [
            Finding(
                "tool.version_failed",
                name,
                f"'{name} --version' returned non-text output {output!r}",
            )
        ]
    text = output.strip()
    if not text:
        return [Finding("tool.version_empty", name, f"'{name} --version' produced no output")]
    if not _identifies(base, text):
        return [
            Finding(
                "tool.version_unidentified",
                name,
                f"'{name} --version' output does not name the tool: {text!r}",
            )
        ]
    return []


def preflight_tools(tools: Iterable[str] = DEFAULT_TOOLS, *, run: Runner) -> list[Finding]:
    """Refuse every installed tool whose ``<tool> --version`` does not identify it.

    ``tools`` is materialised exactly once, so a one-shot iterable (a generator)
    is checked rather than silently skipped by the emptiness test. A value that is
    not an iterable of names -- a bare string, ``bytes``/``bytearray``, a mapping,
    or a non-iterable such as ``123`` -- is refused as ``tool.invalid`` rather
    than iterated into nonsense or raising out of the preflight.
    """

    if isinstance(tools, (str, bytes, bytearray, Mapping)) or not isinstance(tools, Iterable):
        return [
            Finding("tool.invalid", "tools", "tools must be an iterable of names, not a single value")
        ]
    names = tuple(tools)
    if not names:
        return [Finding("tool.none", "tools", "no tools to preflight")]
    findings: list[Finding] = []
    for tool in names:
        findings.extend(preflight_tool(tool, run=run))
    return findings


def preflight_command(argv: Sequence[str], *, run: Runner) -> list[Finding]:
    """Run one startup command through ``run`` and require it to exit 0 (P3).

    ``run`` is injected (``argv`` -> ``(returncode, output)``) so this module
    keeps its offline guarantee and imports no ``subprocess``. A non-zero exit
    -- drift under ``sync-omp --check``, or a missing module -- refuses the
    worker. Returns every failure; an empty list means the command exited 0.
    """

    command = tuple(str(part) for part in argv)
    if not command:
        return [Finding("startup.invalid", "command", "a startup command must not be empty")]
    label = " ".join(command)
    try:
        result = run(command)
    except Exception as exc:
        return [Finding("startup.failed", label, f"'{label}' did not run: {exc}")]
    if not isinstance(result, tuple) or len(result) != 2:
        return [
            Finding("startup.failed", label,
                    f"'{label}' returned {result!r}, expected (returncode, output)")
        ]
    returncode, output = result
    if type(returncode) is not int:
        return [
            Finding("startup.failed", label,
                    f"'{label}' returned a non-integer status {returncode!r}")
        ]
    if returncode != 0:
        detail = str(output).strip().splitlines()
        tail = f": {detail[-1]}" if detail else ""
        return [Finding("startup.failed", label, f"'{label}' exited {returncode}{tail}")]
    return []


def preflight_startup(spec: Mapping[str, Any], *, run: Runner) -> list[Finding]:
    """Run the spec's startup verification through ``run`` (P3)."""

    return preflight_command(startup_command(spec), run=run)


def is_ready(findings: Sequence[Finding]) -> bool:
    return not findings


def render_report(profile: str, findings: Sequence[Finding]) -> str:
    if not findings:
        return f"{profile}: eligible for work"
    lines = [f"{profile}: refused ({len(findings)} finding(s))"]
    lines.extend(f"  {finding}" for finding in findings)
    return "\n".join(lines)


def _parse_grant(text: str) -> dict[str, str]:
    parts = text.split(":")
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("grant must be WORKSPACE:ASSIGNMENT:GENERATION")
    return {"workspace": parts[0], "assignment": parts[1], "generation": parts[2]}


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - via subprocess
    parser = argparse.ArgumentParser(
        prog="image",
        description="Pinned CPU image, role bindings and startup checks (AW-2, offline).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("render", help="render the pinned image recipe")
    render.add_argument("--profile", required=True)
    render.add_argument("--spec")

    build = sub.add_parser("install", help="install a profile into a clean home")
    build.add_argument("--profile", required=True)
    build.add_argument("--home", required=True)
    build.add_argument("--spec")

    check = sub.add_parser("check", help="run the startup checks for an installed profile")
    check.add_argument("--profile", required=True)
    check.add_argument("--home", required=True)
    check.add_argument("--workspace", required=True)
    check.add_argument("--assignment", required=True)
    check.add_argument("--generation", required=True)
    check.add_argument("--grant", action="append", type=_parse_grant, default=[])
    check.add_argument("--spec")

    args = parser.parse_args(argv)
    spec = load_spec(args.spec) if getattr(args, "spec", None) else load_spec()

    if args.command == "render":
        print(render_build(spec, args.profile))
        return 0
    if args.command == "install":
        install(args.profile, args.home, spec)
        print(f"installed {args.profile} into {args.home}")
        return 0

    run = {
        "workspace": args.workspace,
        "assignment": args.assignment,
        "generation": args.generation,
    }
    findings = check_startup(args.profile, args.home, run=run, assigned=args.grant, spec=spec)
    print(render_report(args.profile, findings))
    return 0 if is_ready(findings) else 2


if __name__ == "__main__":  # pragma: no cover - exercised via subprocess
    raise SystemExit(main())
