"""``otto.executor_manifest`` — the ``otto-cli-executor/1`` CLI-executor contract.

A **CLI executor** is a pack that turns one frozen request into one process and
one receipt. Routing picks the model, allocation picks the executor and billing,
the host picks the machine, and the pack only translates: **core never names a
CLI**. Core loads a pack by ``id``, refuses an unknown, unpinned or unevidenced
one, and owns custody, secrecy, timeouts and receipts. A pack may report facts;
it can never grant authority.

This module freezes the declared shape and its loader. It is the only place the
schema, the placeholder set, the reducer registry and the receipt are declared,
so every later card (the runner, the seam removals, the packs) **reads** it and
adds no field of its own.

Declared schema (``executor.toml``)::

    schema = "otto-cli-executor/1"      # required; any other value is refused
    id = "muse"                          # required; lowercase kebab-case slug
    binary = "muse"                      # required; a bare name, resolved by probe
    version_argv = ["--version"]         # optional; argv array, never a shell string
    argv = ["exec", "--provider", "{provider}", "--model", "{model}"]
    prompt = "stdin"                     # "stdin" or "file"; never argv

    # A CLI without a provider option may instead declare fixed_provider
    # at top level, and must bind exactly that provider in [models].
    [models]                             # required iff argv uses {provider}/{model}
    meta = "meta"

    [effort]                             # required iff argv uses {effort}
    high = "high"

    [capabilities]                       # every flag stays false until its probe passes
    supports_resume = false
    supports_subagents = false

    [process]
    grace_seconds = 5.0
    [process.exit]                       # exit code -> one of the four endings
    "0" = "success"
    "2" = "quota"
    [process.signal]
    SIGINT = "interrupted"

    [output]
    format = "jsonl"                     # jsonl | json | text
    [output.pointers]                    # JSON pointers (RFC 6901), never code
    final = "/result/text"
    model = "/model"
    usage = "/usage"
    session = "/session_id"
    [output.reducers]                    # closed, core-owned reducers only
    usage = "last"

    [security]
    key_env = ["MUSE_API_KEY"]           # requests intersected with core policy

    [install]                            # a pinned source and the artifact digest
    source = "https://example.invalid/muse/1.2.3"
    version = "1.2.3"
    artifact_sha256 = "...."

    [billing]                            # metered execution needs an enforceable basis
    metered = false
    basis = "none"

    [delivery]                           # optional; absent means cold-only
    resume_argv = ["exec", "--resume", "{session}"]

The loader refuses, each with its own message:

* an unknown ``schema``;
* an **unknown placeholder** — ``argv`` members come from one closed set
  (``{provider}``, ``{model}``, ``{effort}``, ``{prompt_file}``), enumerated once;
* a **shell string where an ``argv`` array is required**;
* a **prompt passed through argv** — the prompt travels on ``stdin`` or a file,
  never on ``argv``;
* a **credential name that is not a request intersected with core policy**, and
  in particular a **GitHub or fleet token**, which can never be requested;
* a **digest mismatch** between the pack and the owner-approved digests;
* a ``[capabilities]`` flag set ``true`` before its probe passes;
* a **metered pack without an enforceable basis**;
* a ``[delivery]`` block that names an unknown field, a ``[delivery].resume_argv``
  that is a shell string rather than an argv array or does not name ``{session}``,
  a ``{session}`` placeholder outside ``[delivery].resume_argv``, or a resume
  recipe that disagrees with ``supports_resume`` or the ``session`` output pointer.

A pack that is simply **not owner-approved** loads **disabled** and receives no
credentials — community contributions are disabled by default, and a PR may
**add** a pack but never **enable** one. Enabling is the owner-approved digest
record and nothing else.

Pure standard library.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
import hashlib
import re
import tomllib

from otto.core.invocation_id import InvocationIdentityError, canonical_invocation_id as _identity

__all__ = [
    "SCHEMA",
    "PACK_KIND",
    "MANIFEST_FILENAME",
    "PLACEHOLDERS",
    "PROMPT_CHANNELS",
    "RESUME_PLACEHOLDERS",
    "DELIVERY_KEYS",
    "REDUCERS",
    "REDUCER_REGISTRY",
    "OUTPUT_FORMATS",
    "OUTPUT_POINTERS",
    "CLASSIFICATIONS",
    "CAPABILITIES",
    "RESUME_REFUSALS",
    "BILLING_BASES",
    "ENFORCEABLE_BILLING",
    "CORE_CREDENTIAL_POLICY",
    "USAGE_KEYS",
    "UNKNOWN",
    "ExecutorManifestError",
    "ApprovedExecutor",
    "ApprovedExecutors",
    "ExecutorManifest",
    "ExecutorReceipt",
    "SessionBinding",
    "resume_refusal",
    "manifest_digest",
    "canonical_invocation_id",
    "receipt_scalar",
    "normalise_usage",
    "parse_executor_manifest",
    "load_executor_manifest",
]


SCHEMA = "otto-cli-executor/1"
PACK_KIND = "cli-executor"
MANIFEST_FILENAME = "executor.toml"

#: The one closed placeholder set. ``{prompt}`` is deliberately absent: a prompt
#: never travels through argv, so its use is the dedicated "prompt in argv"
#: refusal rather than an ordinary unknown placeholder.
PLACEHOLDERS = ("provider", "model", "effort", "prompt_file")
PROMPT_CHANNELS = ("stdin", "file")

#: ``{session}`` is the observed session identity a resume recipe substitutes.
#: It is valid **only** inside ``[delivery].resume_argv`` — never a launch
#: argument — so the closed set here is the launch set plus ``session``.
RESUME_PLACEHOLDERS = PLACEHOLDERS + ("session",)

#: The one optional ``[delivery]`` field. ``[delivery].live``, ``[delivery].hook``
#: and vendor event names are deliberately absent: they conflate CLI execution
#: with host lifecycle, which this contract never owns.
DELIVERY_KEYS = ("resume_argv",)

#: The one closed, core-owned reducer registry. Packs ship **zero executable
#: logic**; a reducer is added here only against a real fixture. ``last``/``max``
#: read a **cumulative snapshot** stream, ``sum``/``count`` read **incremental**
#: usage, and ``first``/``min`` are the natural duals.
REDUCERS = ("first", "last", "sum", "max", "min", "count")

OUTPUT_FORMATS = ("jsonl", "json", "text")
OUTPUT_POINTERS = ("final", "model", "usage", "session")
CLASSIFICATIONS = ("success", "quota", "interrupted", "uncertain")
CAPABILITIES = ("supports_resume", "supports_subagents", "supports_streaming", "supports_usage")

#: The D1 refusal matrix. Resume is refused — never silently downgraded — when
#: the pack declares no recipe, the session is still live, or the request crosses
#: the bound principal, workspace, executor, generation or session format.
RESUME_REFUSALS = (
    "cold-only",
    "live-session",
    "principal-mismatch",
    "workspace-mismatch",
    "executor-mismatch",
    "stale-generation",
    "incompatible-format",
)

#: Metered execution needs an **enforceable** basis (PE-D3): independently
#: observable billing or a pre-authorized, externally enforceable maximum
#: liability. A declared budget or a process timeout alone is not a cap.
BILLING_BASES = (
    "none",
    "observable_billing",
    "enforceable_maximum_liability",
    "declared_budget",
    "process_timeout",
)
ENFORCEABLE_BILLING = ("observable_billing", "enforceable_maximum_liability")

#: Core policy: the credential names core is willing to expose. A pack's
#: ``key_env`` is a **request intersected with this set**, never a permission.
CORE_CREDENTIAL_POLICY = frozenset(
    {
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "META_API_KEY",
        "MUSE_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "MISTRAL_API_KEY",
        "XAI_API_KEY",
    }
)

#: GitHub and fleet tokens can never be requested, whatever the pack declares.
_FORBIDDEN_TOKEN_NAMES = frozenset(
    {"GITHUB_TOKEN", "GH_TOKEN", "GH_PAT", "GITHUB_PAT", "OTTO_FLEET_TOKEN", "FLEET_TOKEN"}
)
_FORBIDDEN_TOKEN_PREFIXES = ("GITHUB_", "GH_", "OTTO_FLEET_", "FLEET_")

#: Missing receipt values read ``unknown`` — never normalised to ``0``.
UNKNOWN = "unknown"
USAGE_KEYS = ("input", "output", "total", "cache_read", "cache_write", "reasoning")

_TOP_LEVEL = (
    "schema", "id", "binary", "version_argv", "argv", "prompt",
    "models", "fixed_provider", "effort", "capabilities", "process", "output", "security",
    "install", "billing", "delivery",
)
_REQUIRED_TOP_LEVEL = ("schema", "id", "binary", "argv", "prompt", "install")
_PROCESS_KEYS = ("grace_seconds", "exit", "signal")
_OUTPUT_KEYS = ("format", "pointers", "reducers", "final_when", "complete_when", "usage_keys")
_SECURITY_KEYS = ("key_env",)
_INSTALL_KEYS = ("source", "version", "artifact_sha256")
_BILLING_KEYS = ("metered", "basis")

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
_BINARY = re.compile(r"[A-Za-z0-9._+/-]+")
_ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_TOKEN = re.compile(r"[a-z0-9][a-z0-9_-]*")


class ExecutorManifestError(ValueError):
    """A declaration that cannot be trusted is refused, never defaulted."""


# --------------------------------------------------------------------------- #
# small validators — every one fails closed
# --------------------------------------------------------------------------- #
def _table(value, label):
    if isinstance(value, Mapping):
        return dict(value)
    raise ExecutorManifestError(f"{label} must be a table: {value!r}")


def _no_unknown_keys(table, allowed, label):
    unknown = sorted(set(table) - set(allowed))
    if unknown:
        raise ExecutorManifestError(f"{label}: unknown field {unknown[0]!r}")


def _text(value, label):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ExecutorManifestError(f"{label} must be a non-empty, unpadded string: {value!r}")
    return value


def _token(value, label):
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise ExecutorManifestError(f"{label} must be a lowercase token: {value!r}")
    return value


def _slug(value, label):
    if not isinstance(value, str) or not _SLUG.fullmatch(value):
        raise ExecutorManifestError(f"{label} must be a lowercase kebab-case slug: {value!r}")
    return value


def _digest(value, label):
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise ExecutorManifestError(f"{label} must be a lowercase sha256 hex digest: {value!r}")
    return value


def _flag(value, label):
    if not isinstance(value, bool):
        raise ExecutorManifestError(f"{label} must be true or false: {value!r}")
    return value


def _number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ExecutorManifestError(f"{label} must be a non-negative number: {value!r}")
    return float(value)


def _string_list(value, label):
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ExecutorManifestError(f"{label} must be an array of strings, not a shell string: {value!r}")
    out = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item:
            raise ExecutorManifestError(f"{label}[{index}] must be a non-empty string: {item!r}")
        out.append(item)
    if not out:
        raise ExecutorManifestError(f"{label} must name at least one argument")
    return tuple(out)


def _pointer(value, label):
    if not isinstance(value, str) or not value.startswith("/"):
        raise ExecutorManifestError(f"{label} must be a JSON pointer starting with '/': {value!r}")
    return value


def _placeholders(tokens, allowed=PLACEHOLDERS):
    """Every placeholder across ``tokens``, refusing a malformed brace or unknown name."""
    found = []
    for token in tokens:
        stripped = _PLACEHOLDER.sub("", token)
        if "{" in stripped or "}" in stripped:
            raise ExecutorManifestError(f"malformed placeholder in argv token {token!r}")
        for name in _PLACEHOLDER.findall(token):
            if name == "prompt":
                raise ExecutorManifestError(
                    "a prompt must travel on stdin or a file, never through argv ({prompt})")
            if name not in allowed:
                raise ExecutorManifestError(
                    f"unknown placeholder {{{name}}}; the closed set is "
                    f"{', '.join('{' + p + '}' for p in allowed)}")
            found.append(name)
    return found


def _is_forbidden_credential(name):
    return name in _FORBIDDEN_TOKEN_NAMES or name.startswith(_FORBIDDEN_TOKEN_PREFIXES)


# --------------------------------------------------------------------------- #
# owner-approved digests — the only thing that enables a pack
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ApprovedExecutor:
    """One pack the owner has approved, by manifest **and** artifact digest."""
    id: str
    manifest_sha256: str
    artifact_sha256: str


@dataclass(frozen=True)
class ApprovedExecutors:
    """The owner-approved digest record. Absence here is the disabled default."""
    entries: Mapping[str, ApprovedExecutor]

    @classmethod
    def none(cls) -> "ApprovedExecutors":
        return cls(MappingProxyType({}))

    @classmethod
    def from_mapping(cls, data: Mapping) -> "ApprovedExecutors":
        entries: dict[str, ApprovedExecutor] = {}
        for pack_id, spec in _table(data, "approved").items():
            _slug(pack_id, "approved pack id")
            spec = _table(spec, f"approved[{pack_id!r}]")
            _no_unknown_keys(spec, ("manifest_sha256", "artifact_sha256"), f"approved[{pack_id!r}]")
            try:
                manifest = spec["manifest_sha256"]
                artifact = spec["artifact_sha256"]
            except KeyError as exc:
                raise ExecutorManifestError(
                    f"approved[{pack_id!r}] is missing {exc.args[0]!r}") from None
            entries[pack_id] = ApprovedExecutor(
                id=pack_id,
                manifest_sha256=_digest(manifest, f"approved[{pack_id!r}].manifest_sha256"),
                artifact_sha256=_digest(artifact, f"approved[{pack_id!r}].artifact_sha256"),
            )
        return cls(MappingProxyType(entries))

    def get(self, pack_id: str) -> ApprovedExecutor | None:
        return self.entries.get(pack_id)


# --------------------------------------------------------------------------- #
# the manifest
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ExecutorManifest:
    """One validated ``executor.toml``.

    ``enabled`` is true only for an owner-approved pack whose manifest and
    artifact digests both match; a pack that is not approved is disabled and
    ``key_env`` (the grant) is empty — a request is never a permission.
    """
    id: str
    schema: str
    binary: str
    version_argv: tuple[str, ...]
    argv: tuple[str, ...]
    delivery_resume_argv: tuple[str, ...] | None
    prompt: str
    models: Mapping[str, str]
    effort: Mapping[str, str]
    capabilities: Mapping[str, bool]
    grace_seconds: float
    exit_codes: Mapping[int, str]
    signals: Mapping[str, str]
    output_format: str
    pointers: Mapping[str, str]
    reducers: Mapping[str, str]
    final_when: Mapping[str, str | bool]
    complete_when: Mapping[str, str | bool]
    usage_keys: Mapping[str, str]
    requested_key_env: tuple[str, ...]
    key_env: tuple[str, ...]
    install_source: str
    install_version: str
    artifact_sha256: str
    manifest_sha256: str
    metered: bool
    billing_basis: str
    enabled: bool
    fixed_provider: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            **({"fixed_provider": self.fixed_provider} if self.fixed_provider else {}),
            "schema": self.schema,
            "binary": self.binary,
            "version_argv": list(self.version_argv),
            "argv": list(self.argv),
            "delivery_resume_argv": (
                list(self.delivery_resume_argv) if self.delivery_resume_argv is not None else None),
            "prompt": self.prompt,
            "models": dict(self.models),
            "effort": dict(self.effort),
            "capabilities": dict(self.capabilities),
            "grace_seconds": self.grace_seconds,
            "exit_codes": {str(k): v for k, v in self.exit_codes.items()},
            "signals": dict(self.signals),
            "output_format": self.output_format,
            "pointers": dict(self.pointers),
            "reducers": dict(self.reducers),
            "final_when": dict(self.final_when),
            "complete_when": dict(self.complete_when),
            "usage_keys": dict(self.usage_keys),
            "requested_key_env": list(self.requested_key_env),
            "key_env": list(self.key_env),
            "install_source": self.install_source,
            "install_version": self.install_version,
            "artifact_sha256": self.artifact_sha256,
            "manifest_sha256": self.manifest_sha256,
            "metered": self.metered,
            "billing_basis": self.billing_basis,
            "enabled": self.enabled,
        }


def manifest_digest(text: str | bytes) -> str:
    """The sha256 of the exact manifest bytes (UTF-8 for ``str``)."""
    data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    return hashlib.sha256(data).hexdigest()


def _parse_process(table, label):
    table = _table(table, label)
    _no_unknown_keys(table, _PROCESS_KEYS, label)
    grace = _number(table.get("grace_seconds", 0), f"{label}.grace_seconds")
    exits = {}
    for raw, classification in _table(table.get("exit", {}), f"{label}.exit").items():
        try:
            code = int(raw)
        except (TypeError, ValueError):
            raise ExecutorManifestError(f"{label}.exit key {raw!r} must be an integer exit code") from None
        if code < 0:
            raise ExecutorManifestError(f"{label}.exit key {raw!r} must be a non-negative exit code")
        if classification not in CLASSIFICATIONS:
            raise ExecutorManifestError(
                f"{label}.exit[{raw!r}] must be one of {', '.join(CLASSIFICATIONS)}: {classification!r}")
        exits[code] = classification
    signals = {}
    for name, classification in _table(table.get("signal", {}), f"{label}.signal").items():
        _text(name, f"{label}.signal key")
        if classification not in CLASSIFICATIONS:
            raise ExecutorManifestError(
                f"{label}.signal[{name!r}] must be one of {', '.join(CLASSIFICATIONS)}: {classification!r}")
        signals[name] = classification
    return grace, MappingProxyType(exits), MappingProxyType(signals)


def _parse_output(table, label):
    table = _table(table, label)
    _no_unknown_keys(table, _OUTPUT_KEYS, label)
    fmt = table.get("format", "text")
    if fmt not in OUTPUT_FORMATS:
        raise ExecutorManifestError(f"{label}.format must be one of {', '.join(OUTPUT_FORMATS)}: {fmt!r}")
    pointers = {}
    for role, pointer in _table(table.get("pointers", {}), f"{label}.pointers").items():
        if role not in OUTPUT_POINTERS:
            raise ExecutorManifestError(
                f"{label}.pointers: unknown role {role!r}; the known roles are {', '.join(OUTPUT_POINTERS)}")
        pointers[role] = _pointer(pointer, f"{label}.pointers[{role!r}]")
    reducers = {}
    for role, reducer in _table(table.get("reducers", {}), f"{label}.reducers").items():
        if role not in OUTPUT_POINTERS:
            raise ExecutorManifestError(
                f"{label}.reducers: unknown role {role!r}; the known roles are {', '.join(OUTPUT_POINTERS)}")
        if reducer not in REDUCERS:
            raise ExecutorManifestError(
                f"{label}.reducers[{role!r}] must name a core reducer ({', '.join(REDUCERS)}): {reducer!r}")
        reducers[role] = reducer
    # Optional literal event selectors. An item containing text (a command,
    # progress report or tool output) need not be the assistant's final reply.
    def selector(key):
        rules = _table(table.get(key, {}), f"{label}.{key}")
        if rules and fmt == "text":
            raise ExecutorManifestError(f"{label}.{key} needs structured output")
        return MappingProxyType({_pointer(k, key): v if type(v) is bool else _text(v, key)
                                 for k, v in rules.items()})

    usage_keys = _table(table.get("usage_keys", {}), f"{label}.usage_keys")
    _no_unknown_keys(usage_keys, USAGE_KEYS, f"{label}.usage_keys")
    if usage_keys and "usage" not in pointers:
        raise ExecutorManifestError(f"{label}.usage_keys requires a usage pointer")
    return (fmt, MappingProxyType(pointers), MappingProxyType(reducers),
            selector("final_when"), selector("complete_when"),
            MappingProxyType({k: _text(v, k) for k, v in usage_keys.items()}))


def _parse_security(table, label):
    table = _table(table, label)
    _no_unknown_keys(table, _SECURITY_KEYS, label)
    if "key_env" not in table:
        return ()
    raw = table["key_env"]
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise ExecutorManifestError(f"{label}.key_env must be an array of strings, not a shell string: {raw!r}")
    names = tuple(raw)
    out = []
    for name in names:
        if not isinstance(name, str) or not name:
            raise ExecutorManifestError(f"{label}.key_env entries must be non-empty strings: {name!r}")
        if not _ENV_NAME.fullmatch(name):
            raise ExecutorManifestError(f"{label}.key_env entry {name!r} is not a valid environment name")
        if _is_forbidden_credential(name):
            raise ExecutorManifestError(
                f"{label}.key_env names {name!r}, a GitHub or fleet token; these can never be requested")
        if name not in CORE_CREDENTIAL_POLICY:
            raise ExecutorManifestError(
                f"{label}.key_env names {name!r}, which is not a request intersected with core policy")
        out.append(name)
    if len(set(out)) != len(out):
        raise ExecutorManifestError(f"{label}.key_env must not repeat a name")
    return tuple(out)


def _parse_install(table, label):
    table = _table(table, label)
    _no_unknown_keys(table, _INSTALL_KEYS, label)
    for key in _INSTALL_KEYS:
        if key not in table:
            raise ExecutorManifestError(f"{label} is missing {key!r}")
    return (
        _text(table["source"], f"{label}.source"),
        _text(table["version"], f"{label}.version"),
        _digest(table["artifact_sha256"], f"{label}.artifact_sha256"),
    )


def _parse_delivery(table, label, capabilities, pointers):
    """The optional ``[delivery]`` block — absent means cold-only.

    A present ``resume_argv`` must be an argv array, must name ``{session}``, and
    must agree with the declared ``supports_resume`` capability and the
    ``session`` output pointer that carries the observed identity.
    """
    table = _table(table, label)
    _no_unknown_keys(table, DELIVERY_KEYS, label)
    if "resume_argv" not in table:
        return None
    argv = _string_list(table["resume_argv"], f"{label}.resume_argv")
    used = _placeholders(argv, allowed=RESUME_PLACEHOLDERS)
    if "session" not in used:
        raise ExecutorManifestError(
            f"{label}.resume_argv must name the session with {{session}}")
    if "supports_resume" not in capabilities:
        raise ExecutorManifestError(
            f"{label}.resume_argv declares a resume recipe but "
            "[capabilities].supports_resume is not declared")
    if "session" not in pointers:
        raise ExecutorManifestError(
            f"{label}.resume_argv declares a resume recipe but [output.pointers].session is absent; "
            "the observed session identity cannot be read")
    return argv


def _parse_mapping_of_text(table, label, key_label):
    table = _table(table, label)
    out = {}
    for key, value in table.items():
        out[_token(key, f"{label} key ({key_label})")] = _text(value, f"{label}[{key!r}]")
    return MappingProxyType(out)


def parse_executor_manifest(
    text: str,
    *,
    approved: ApprovedExecutors | None = None,
    source: str = f"<{MANIFEST_FILENAME}>",
) -> ExecutorManifest:
    """Parse and validate one ``executor.toml`` from ``text``.

    Every refusal fires here; nothing is defaulted on an unreadable input. The
    digest is taken over the exact ``text``, so an approved pack cannot be
    edited in place without changing its ``id``'s approved digest.
    """
    if isinstance(text, bytes):
        raise ExecutorManifestError("parse_executor_manifest expects str; use load_executor_manifest for bytes")
    digest = manifest_digest(text)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ExecutorManifestError(f"{source}: not valid TOML: {exc}") from None

    data = _table(data, source)
    _no_unknown_keys(data, _TOP_LEVEL, source)
    for key in _REQUIRED_TOP_LEVEL:
        if key not in data:
            raise ExecutorManifestError(f"{source}: missing required field {key!r}")

    schema = _text(data["schema"], f"{source}: schema")
    if schema != SCHEMA:
        raise ExecutorManifestError(
            f"{source}: unknown schema {schema!r}; the only supported schema is {SCHEMA!r}")
    pack_id = _slug(data["id"], f"{source}: id")
    binary = _text(data["binary"], f"{source}: binary")
    if not _BINARY.fullmatch(binary) or " " in binary:
        raise ExecutorManifestError(f"{source}: binary must be a bare executable name: {binary!r}")

    prompt = data["prompt"]
    if prompt not in PROMPT_CHANNELS:
        raise ExecutorManifestError(
            f"{source}: prompt must be one of {', '.join(PROMPT_CHANNELS)}: {prompt!r}")

    argv = _string_list(data["argv"], f"{source}: argv")
    version_argv = _string_list(data["version_argv"], f"{source}: version_argv") if "version_argv" in data else ()

    models = _parse_mapping_of_text(data.get("models", {}), f"{source}: models", "provider")
    effort = _parse_mapping_of_text(data.get("effort", {}), f"{source}: effort", "level")

    used = _placeholders(version_argv + argv)
    fixed_provider = None
    if "fixed_provider" in data:
        fixed_provider = _token(data["fixed_provider"], f"{source}: fixed_provider")
        if "provider" in used or models != {fixed_provider: fixed_provider}:
            raise ExecutorManifestError(
                f"{source}: fixed_provider requires one identical [models] entry and no {{provider}} argument")
    if "prompt_file" in used:
        if prompt != "file":
            raise ExecutorManifestError(
                f"{source}: argv uses {{prompt_file}} but prompt is {prompt!r}; {{prompt_file}} needs prompt = \"file\"")
    if prompt == "file" and "prompt_file" not in argv_placeholders(argv):
        raise ExecutorManifestError(
            f"{source}: prompt = \"file\" requires {{prompt_file}} in argv")
    if ("provider" in used or "model" in used) and not models:
        raise ExecutorManifestError(
            f"{source}: argv uses {{provider}}/{{model}} but declares no [models]")
    if "effort" in used and not effort:
        raise ExecutorManifestError(f"{source}: argv uses {{effort}} but declares no [effort]")

    capabilities = {}
    for name, value in _table(data.get("capabilities", {}), f"{source}: capabilities").items():
        if name not in CAPABILITIES:
            raise ExecutorManifestError(
                f"{source}: capabilities: unknown flag {name!r}; the known flags are {', '.join(CAPABILITIES)}")
        if _flag(value, f"{source}: capabilities[{name!r}]"):
            raise ExecutorManifestError(
                f"{source}: capability {name!r} is true before its probe passes; capabilities stay inert until probed")
        capabilities[name] = False

    grace, exit_codes, signals = _parse_process(data.get("process", {}), f"{source}: process")
    output_format, pointers, reducers, final_when, complete_when, usage_keys = _parse_output(
        data.get("output", {}), f"{source}: output")
    delivery_resume_argv = _parse_delivery(
        data.get("delivery", {}), f"{source}: delivery", capabilities, pointers)
    requested_key_env = _parse_security(data.get("security", {}), f"{source}: security")
    install_source, install_version, artifact_sha256 = _parse_install(data["install"], f"{source}: install")

    billing = _table(data.get("billing", {}), f"{source}: billing")
    _no_unknown_keys(billing, _BILLING_KEYS, f"{source}: billing")
    metered = _flag(billing.get("metered", False), f"{source}: billing.metered")
    billing_basis = billing.get("basis", "none")
    if billing_basis not in BILLING_BASES:
        raise ExecutorManifestError(
            f"{source}: billing.basis must be one of {', '.join(BILLING_BASES)}: {billing_basis!r}")
    if metered and billing_basis not in ENFORCEABLE_BILLING:
        raise ExecutorManifestError(
            f"{source}: metered execution needs an enforceable basis "
            f"({' or '.join(ENFORCEABLE_BILLING)}), not {billing_basis!r}")

    approved = approved or ApprovedExecutors.none()
    entry = approved.get(pack_id)
    enabled = False
    granted: tuple[str, ...] = ()
    if entry is not None:
        if entry.manifest_sha256 != digest:
            raise ExecutorManifestError(
                f"{source}: manifest digest mismatch for {pack_id!r}: "
                f"approved {entry.manifest_sha256}, computed {digest}")
        if entry.artifact_sha256 != artifact_sha256:
            raise ExecutorManifestError(
                f"{source}: executable artifact digest mismatch for {pack_id!r}: "
                f"approved {entry.artifact_sha256}, declared {artifact_sha256}")
        enabled = True
        granted = requested_key_env

    return ExecutorManifest(
        id=pack_id,
        schema=schema,
        binary=binary,
        version_argv=version_argv,
        argv=argv,
        delivery_resume_argv=delivery_resume_argv,
        prompt=prompt,
        models=models,
        fixed_provider=fixed_provider,
        effort=effort,
        capabilities=MappingProxyType(capabilities),
        grace_seconds=grace,
        exit_codes=exit_codes,
        signals=signals,
        output_format=output_format,
        pointers=pointers,
        reducers=reducers,
        final_when=final_when, complete_when=complete_when, usage_keys=usage_keys,
        requested_key_env=requested_key_env,
        key_env=granted,
        install_source=install_source,
        install_version=install_version,
        artifact_sha256=artifact_sha256,
        manifest_sha256=digest,
        metered=metered,
        billing_basis=billing_basis,
        enabled=enabled,
    )


def argv_placeholders(argv):
    """The placeholders used by ``argv`` alone (no validation side effects)."""
    return set(_PLACEHOLDER.findall(" ".join(argv)))


def load_executor_manifest(
    path,
    *,
    approved: ApprovedExecutors | None = None,
) -> ExecutorManifest:
    """Read ``executor.toml`` from ``path`` and validate it against ``approved``."""
    from pathlib import Path

    file = Path(path)
    text = file.read_bytes().decode("utf-8")
    return parse_executor_manifest(text, approved=approved, source=str(file))


# --------------------------------------------------------------------------- #
# the closed, core-owned reducer registry (zero executable pack logic)
# --------------------------------------------------------------------------- #
def _numeric(values):
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ExecutorManifestError(f"reducer needs numeric values, got {value!r}")
    return list(values)


def _reduce_first(values):
    return values[0] if values else None


def _reduce_last(values):
    return values[-1] if values else None


def _reduce_sum(values):
    return sum(_numeric(values))


def _reduce_max(values):
    return max(values) if values else None


def _reduce_min(values):
    return min(values) if values else None


def _reduce_count(values):
    return len(values)


#: ``last``/``max`` read a cumulative snapshot stream; ``sum``/``count`` read
#: incremental usage. Both are core-owned pure functions: a pack supplies data
#: and names a reducer, never code.
REDUCER_REGISTRY = MappingProxyType(
    {
        "first": _reduce_first,
        "last": _reduce_last,
        "sum": _reduce_sum,
        "max": _reduce_max,
        "min": _reduce_min,
        "count": _reduce_count,
    }
)


# --------------------------------------------------------------------------- #
# the receipt
# --------------------------------------------------------------------------- #
def receipt_scalar(value):
    """A receipt scalar, with a missing value ``unknown`` — never ``0``."""
    if value is None:
        return UNKNOWN
    if isinstance(value, str) and not value.strip():
        return UNKNOWN
    return value


def normalise_usage(usage: Mapping | None) -> dict:
    """The token usage block, with every absent count ``unknown`` — never ``0``."""
    usage = usage or {}
    if not isinstance(usage, Mapping):
        raise ExecutorManifestError(f"usage must be a table: {usage!r}")
    out = {}
    for key in USAGE_KEYS:
        if key not in usage:
            out[key] = UNKNOWN
            continue
        value = usage[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ExecutorManifestError(f"usage[{key!r}] must be a non-negative whole number: {value!r}")
        out[key] = value
    for key, value in usage.items():
        if key not in out:
            out[key] = value
    return out


def canonical_invocation_id(*, pack_id: str, root_session_id: str, entry_id: str, timestamp: str) -> str:
    """The canonical ``invocation_id`` — ``CA-1a.0``'s origin-lineage identity.

    Delegates to :func:`otto.core.invocation_id.canonical_invocation_id`, the one
    authoritative home (re-exported by :mod:`otto.accounting.schema`), so the
    executor receipt and the release gate share a single id. The unit of
    identity is the assistant message's
    ``(root_session_id, entry_id, timestamp)`` triple — never the file path — so
    a copy, a fork or a retry of the same attempt collapses to one row.

    ``pack_id`` is **not** part of the identity: it is a required
    :class:`ExecutorReceipt` field that joins the receipt to accounting at the
    value level, so it is validated here but never hashed. A blank input, or an
    identity the canonical home refuses, is an :class:`ExecutorManifestError`.
    """
    for label, value in (
        ("pack_id", pack_id),
        ("root_session_id", root_session_id),
        ("entry_id", entry_id),
        ("timestamp", timestamp),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ExecutorManifestError(f"canonical_invocation_id: {label} must be a non-empty string")
    try:
        return _identity(root_session_id=root_session_id, entry_id=entry_id,
                         session_timestamp=timestamp)
    except InvocationIdentityError as exc:
        raise ExecutorManifestError(f"canonical_invocation_id: {exc}") from None


@dataclass(frozen=True)
class ExecutorReceipt:
    """One run's receipt.

    Required: ``invocation_id``, ``pack_id``, ``pack_digest``, ``artifact_digest``
    and ``classification``. Every optional value defaults to ``unknown`` in
    :meth:`to_dict` rather than ``0``. ``coverage`` is ``complete`` or ``partial``;
    ``child_usage`` records **either** child attribution **or** inclusive parent
    usage, never both additively (the caller chooses one field).
    """
    invocation_id: str
    pack_id: str
    pack_digest: str
    artifact_digest: str
    classification: str
    cli_version: str | None = None
    requested_model: str | None = None
    observed_model: str | None = None
    usage: Mapping | None = None
    exit_code: int | None = None
    transcript_sha256: str | None = None
    coverage: str = "complete"

    def __post_init__(self):
        _text(self.invocation_id, "receipt.invocation_id")
        _digest(self.pack_digest, "receipt.pack_digest")
        _digest(self.artifact_digest, "receipt.artifact_digest")
        if self.classification not in CLASSIFICATIONS:
            raise ExecutorManifestError(
                f"receipt.classification must be one of {', '.join(CLASSIFICATIONS)}: {self.classification!r}")
        if self.coverage not in ("complete", "partial"):
            raise ExecutorManifestError(f"receipt.coverage must be complete or partial: {self.coverage!r}")
        if self.exit_code is not None and (isinstance(self.exit_code, bool) or not isinstance(self.exit_code, int)):
            raise ExecutorManifestError(f"receipt.exit_code must be an integer: {self.exit_code!r}")

    def to_dict(self) -> dict:
        return {
            "invocation_id": self.invocation_id,
            "pack_id": self.pack_id,
            "pack_digest": self.pack_digest,
            "artifact_digest": self.artifact_digest,
            "cli_version": receipt_scalar(self.cli_version),
            "requested_model": receipt_scalar(self.requested_model),
            "observed_model": receipt_scalar(self.observed_model),
            "usage": normalise_usage(self.usage),
            "exit_code": receipt_scalar(self.exit_code),
            "classification": self.classification,
            "transcript_sha256": receipt_scalar(self.transcript_sha256),
            "coverage": self.coverage,
        }


# --------------------------------------------------------------------------- #
# resume — the D1 [delivery] refusal matrix (custody-fenced, fail closed)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SessionBinding:
    """The identity a session was created under, revalidated before resume.

    ``supports_resume`` is a capability, never an authorization: a resume is
    legal only when the recipe, this binding and the current authority-issued
    custody generation all agree.
    """
    principal: str
    workspace: str
    executor: str
    generation: str
    format: str

    def __post_init__(self):
        for name in ("principal", "workspace", "executor", "generation", "format"):
            _text(getattr(self, name), f"binding.{name}")


def resume_refusal(manifest: "ExecutorManifest", *, bound: "SessionBinding",
                   current: "SessionBinding", session_live: bool) -> str | None:
    """``None`` when resume is permitted, else the D1 refusal reason.

    Resume is refused — never silently downgraded to a cold start — when the pack
    declares no recipe (``cold-only``), the session is still live, or the request
    crosses the bound principal, workspace, executor, generation or session
    format. A caller revalidates before resume and every authoritative write.
    """
    _flag(session_live, "session_live")
    if manifest.delivery_resume_argv is None:
        return "cold-only"
    if session_live:
        return "live-session"
    if current.principal != bound.principal:
        return "principal-mismatch"
    if current.workspace != bound.workspace:
        return "workspace-mismatch"
    if current.executor != bound.executor:
        return "executor-mismatch"
    if current.generation != bound.generation:
        return "stale-generation"
    if current.format != bound.format:
        return "incompatible-format"
    return None
