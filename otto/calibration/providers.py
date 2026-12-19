"""Declarative model routes and the isolated actor turn runner.

Every route a calibration run may use is declared once in :data:`ARMS`. Nothing
downstream needs to know whether an arm is served by Modal, Bedrock, Vertex, a
local Ollama, or the OpenAI API: the arm names its provider, model, API flavour,
thinking mode and price, and this module turns that into an OMP configuration.

Two invariants are load-bearing and are never relaxed:

* **Secrets live only in the child environment.** They are never placed in
  argv, ``models.yml``, ``request.json`` or ``audit.json``. A dry run sees
  placeholders only.
* **An integrity violation is terminal.** A turn that answers under the wrong
  model, calls a tool it was not granted, emits a malformed stream, or tries to
  fetch a remote during evaluation is never retried: retrying would launder the
  violation into an apparently clean sample. Retries exist solely for positively
  identified transient network faults.
"""

from __future__ import annotations

import datetime
import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, Sequence

from otto.calibration.models import INTEGRITY_OK, ArmSpec
from otto.calibration.proxy import AllowlistProxy, UnixAllowlistProxy
from otto.calibration import sandbox as _sandbox
from otto.calibration import snapshot as _snapshot

# --------------------------------------------------------------------------
# Declarative routes
# --------------------------------------------------------------------------

MODAL_COMPAT = {
    "supportsDeveloperRole": True,
    "supportsReasoningEffort": True,
    "reasoningContentField": "reasoning_content",
}
BEDROCK_CACHE_COMPAT = {
    "promptCacheMode": "explicit",
    "promptCacheMaximumCheckpoints": 4,
    "supportsLongPromptCacheRetention": True,
}
OLLAMA_PLACEHOLDER = "ollama-local"


_ARM_TABLE: dict[str, dict] = {
    "kimi": {
        "provider": "modal-kimi",
        "model": "moonshotai/Kimi-K3.1-Pro",
        "api": "openai-completions",
        "auth": "modal",
        "url_env": ["REPLAY_MODAL_URL"],
        "yml_provider": "modal-kimi",
        "context_window": 262144,
        "max_tokens": 65536,
        "reasoning": True,
        "thinking": {"mode": "effort", "efforts": ["low", "medium", "high"], "default": "high"},
        "compat": MODAL_COMPAT,
    },
    "astra": {
        "provider": "replay-openai",
        "model": "gpt-6.3-astra",
        "api": "openai-responses",
        "auth": "openai",
        "url": "https://api.openai.com/v1",
        "context_window": 262144,
        "max_tokens": None,
        "reasoning": True,
        "thinking": {"mode": "effort", "efforts": ["low", "medium", "high"], "default": "high"},
    },
    "deepseek": {
        "provider": "modal-deepseek-nf",
        "model": "deepseek-ai/DeepSeek-V4.1-1216",
        "api": "openai-completions",
        "auth": "modal",
        "url_env": ["REPLAY_DEEPSEEK_URL"],
        "yml_provider": "modal-deepseek-nf",
        "context_window": 262144,
        "max_tokens": 65536,
        "reasoning": True,
        "thinking": {
            "mode": "effort",
            "efforts": ["low", "medium", "high", "xhigh"],
            "default": "high",
        },
        "compat": MODAL_COMPAT,
        "cost": {"input": 0.25, "output": 1.0, "cacheRead": 0.005, "cacheWrite": 0},
        "identity_scope": "OMP selector only, serving revision unverified",
    },
    "deepseek-flash": {
        "provider": "modal-deepseek",
        "model": "deepseek-ai/DeepSeek-V4.1-Flash-1214",
        "api": "openai-completions",
        "auth": "modal",
        "url_env": ["REPLAY_DEEPSEEK_FLASH_URL", "REPLAY_DEEPSEEK_URL"],
        "yml_provider": "modal-deepseek",
        "context_window": 262144,
        "max_tokens": 65536,
        "reasoning": True,
        "thinking": {
            "mode": "effort",
            "efforts": ["low", "medium", "high", "xhigh"],
            "default": "high",
        },
        "compat": MODAL_COMPAT,
        "cost": {"input": 0.25, "output": 1.0, "cacheRead": 0.005, "cacheWrite": 0},
        "identity_scope": "OMP selector only, serving revision unverified",
    },
    "haiku": {
        "provider": "aws",
        "model": "us.anthropic.claude-haiku-5-5",
        "api": "bedrock-converse-stream",
        "auth": "bedrock",
        "url": "https://bedrock-runtime.us-east-1.amazonaws.com",
        "context_window": 1000000,
        "max_tokens": 64000,
        "reasoning": True,
        "thinking": {"mode": "anthropic-adaptive", "efforts": ["low", "medium", "high"], "default": "high"},
        "compat": BEDROCK_CACHE_COMPAT,
        "cost": {"input": 0.10, "output": 0.50, "cacheRead": 0.01, "cacheWrite": 0.125},
    },
    "sonnet": {
        "provider": "aws",
        "model": "us.anthropic.claude-sonnet-5-5",
        "api": "bedrock-converse-stream",
        "auth": "bedrock",
        "url": "https://bedrock-runtime.us-east-1.amazonaws.com",
        "context_window": 1000000,
        "max_tokens": 64000,
        "reasoning": True,
        "thinking": {"mode": "anthropic-adaptive", "efforts": ["low", "medium", "high"], "default": "high"},
        "compat": BEDROCK_CACHE_COMPAT,
        "cost": {"input": 2.0, "output": 10.0, "cacheRead": 0.20, "cacheWrite": 2.50},
    },
    "opus": {
        "provider": "aws",
        "model": "us.anthropic.claude-opus-5-5",
        "api": "bedrock-converse-stream",
        "auth": "bedrock",
        "url": "https://bedrock-runtime.us-east-1.amazonaws.com",
        "context_window": 1000000,
        "max_tokens": 64000,
        "reasoning": True,
        "thinking": {"mode": "anthropic-adaptive", "efforts": ["low", "medium", "high"], "default": "high"},
        "compat": BEDROCK_CACHE_COMPAT,
        "cost": {"input": 4.0, "output": 20.0, "cacheRead": 0.40, "cacheWrite": 5.00},
        "identity_scope": "OMP selector only, serving revision unverified",
    },
    "helium": {
        "provider": "gcp-native",
        "model": "gemini-helium",
        "api": "google-vertex",
        "auth": "vertex",
        "url": "https://aiplatform.googleapis.com",
        "context_window": 1048576,
        "max_tokens": 65536,
        "reasoning": True,
        "thinking": {"mode": "google-level", "efforts": ["minimal", "low", "medium", "high", "xhigh"], "default": "high"},
        "cost": {"input": 1.5, "output": 7.5, "cacheRead": 0.075, "cacheWrite": 0},
    },
    "neon": {
        "provider": "gcp-native",
        "model": "gemini-4-neon",
        "api": "google-vertex",
        "auth": "vertex",
        "url": "https://aiplatform.googleapis.com",
        "context_window": 1048576,
        "max_tokens": 65536,
        "reasoning": True,
        "thinking": {"mode": "google-level", "efforts": ["low", "medium", "high"], "default": "high"},
        "cost": {"input": 3.0, "output": 15.0, "cacheRead": 0.15, "cacheWrite": 0},
    },
    "qwen4": {
        "provider": "modal-qwen4",
        "model": "Qwen/Qwen4-35B-A3B",
        "api": "openai-completions",
        "auth": "modal",
        "url_env": ["REPLAY_QWEN4_URL"],
        "yml_provider": "modal-qwen4",
        "context_window": 1048576,
        "max_tokens": 262144,
        "reasoning": True,
        "thinking": {"mode": "effort", "efforts": ["low", "high", "xhigh"], "default": "high"},
        "compat": MODAL_COMPAT,
        "cost": {"input": 0.06, "output": 0.36, "cacheRead": 0.003, "cacheWrite": 0},
    },
    "qwen": {
        "provider": "replay-ollama",
        "model": None,
        "api": "openai-completions",
        "auth": "ollama",
        "url": "http://127.0.0.1:11434/v1",
        "context_window": 32768,
        "max_tokens": 8192,
        "reasoning": False,
        "thinking": None,
        "compat": {"supportsDeveloperRole": False, "supportsReasoningEffort": False},
    },
}


def _coerce_url_env(value: object) -> str | None:
    """Normalise ``url_env`` to a comma-joined string of environment names."""
    if not value:
        return None
    names = [value] if isinstance(value, str) else list(value)  # type: ignore[arg-type]
    joined = ",".join(str(name).strip() for name in names if str(name).strip())
    return joined or None


def _coerce_thinking(mode: str | None, efforts: object, default: str | None) -> tuple[str, tuple[str, ...], str | None]:
    return (mode or "off", tuple(str(e) for e in (efforts or ())), default or None)


def arm_from_mapping(name: str, data: dict) -> ArmSpec:
    """Build an :class:`ArmSpec` from the declarative mapping used by ``ARMS``.

    Accepts both the snake_case keys used here and the camelCase keys a hand
    written ``OTTO_CALIBRATION`` arm file is likely to use.
    """
    thinking = data.get("thinking") or {}
    mode, efforts, default = _coerce_thinking(
        thinking.get("mode"), thinking.get("efforts"), thinking.get("default")
    )
    model = data.get("model")
    if not model:
        if data.get("auth") != "ollama":
            raise ValueError(f"Arm {name!r} must name a model")
        # A local Ollama tag is resolved at run time from REPLAY_OLLAMA_MODEL.
        model = OLLAMA_PLACEHOLDER
    return ArmSpec(
        name=name,
        provider=str(data["provider"]),
        model=model,
        api=str(data["api"]),
        auth=str(data["auth"]),
        thinking_mode=mode,
        efforts=efforts,
        default_thinking=default,
        context_window=data.get("context_window", data.get("contextWindow")),
        max_tokens=data.get("max_tokens", data.get("maxTokens")),
        reasoning=data.get("reasoning"),
        cost=data.get("cost"),
        url=data.get("url"),
        url_env=_coerce_url_env(data.get("url_env")),
        yml_provider=data.get("yml_provider"),
        compat=data.get("compat"),
        identity_scope=data.get("identity_scope"),
    )


ARMS: dict[str, ArmSpec] = {name: arm_from_mapping(name, data) for name, data in _ARM_TABLE.items()}
SUPPORTED: tuple[str, ...] = tuple(ARMS)

MAX_TRANSIENT_RETRIES = 2
RETRY_BACKOFFS = (5, 15)
RETRY_MIN_SECONDS = 30

# A retry needs an explicit transient signal. A bare non-zero exit is a model or
# harness fault and a completed response is never retried.
TRANSIENT = re.compile(
    r"\b(?:429|500|502|503|504)\b"
    r"|rate[ _-]?limit|too many requests|overloaded"
    r"|service unavailable|bad gateway|gateway time-?out"
    r"|connection reset|connection refused|temporarily unavailable|timed out"
    r"|ECONNRESET|ECONNREFUSED|ETIMEDOUT",
    re.IGNORECASE,
)
MODAL_URL = re.compile(r"https://[a-zA-Z0-9.-]+\.modal\.direct/v1")

# SigV4 is selected only by explicit opt-in or a real credential source.
# AWS_REGION alone proves nothing: bearer-token runs set it too.
SIGV4_SOURCES = (
    ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
    ("AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",),
    ("AWS_CONTAINER_CREDENTIALS_FULL_URI",),
    ("AWS_WEB_IDENTITY_TOKEN_FILE",),
)
# Bedrock credential material forwarded verbatim when set.
AWS_ENV = (
    "AWS_REGION",
    "AWS_DEFAULT_REGION",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN",
    "AWS_PROFILE",
    "AWS_ROLE_ARN",
    "AWS_EC2_METADATA_DISABLED",
    "AWS_STS_REGIONAL_ENDPOINTS",
)
# A file-path credential chain is refused outright: the sandbox mounts only the
# candidate tree and a disposable home, so a host path outside those mounts is
# either inert or, worse, a secret the sandbox was never meant to read.
FILE_CREDENTIAL_ENV = (
    "AWS_SHARED_CREDENTIALS_FILE",
    "AWS_CONFIG_FILE",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "GOOGLE_APPLICATION_CREDENTIALS",
)
# A file-sourced Bedrock proxy token: ABSK prefix, no stray whitespace.
BEARER = re.compile(r"ABSK\S*")

# The host catalog's secret helpers. ``omp-secret`` is installed on OMP-managed
# boxes (one with an EC2 instance role, say), ``modal-key.py`` on a local one; a
# host that has either exports no ``REPLAY_*`` credential at all, so the helper is
# asked for the value rather than the run refusing to start.
OMP_SECRET = Path.home() / ".omp/agent/omp-secret"
MODAL_KEY = Path.home() / ".omp/agent/modal-key.py"

TARGETS = ("read", "grep", "glob", "edit", "write")
FILE_TOOLS = TARGETS + ("ast_edit",)
DISPATCH_TOOLS = FILE_TOOLS + ("bash",)
REPLAY_TOOLS = FILE_TOOLS
READONLY_TOOLS = ("read", "grep", "glob")
#: Granted to a delegating actor on top of its dispatch tools, and nothing more:
#: ``task`` is the only way to reach a child, ``hub`` the only way to talk to one.
DELEGATION_TOOLS = ("task", "hub")

# The allowlist-proxy environment a live run sets. It is a forwarded *name* list
# on purpose: Docker's ``--env`` copies the value from the client environment, so
# a name the sandbox does not forward would silently leave the container with no
# proxy at all and therefore no route to any provider.
PROXY_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY")

CONFIG = """autoResume: false
retry:
  modelFallback: false
  usageAwareFallback: false
  fallbackChains:
    default: []
advisor:
  enabled: false
memories:
  enabled: false
mcp:
  enableProjectConfig: false
modelRoles:
  default: {model}
  smol: {model}
  slow: {model}
  plan: {model}
"""

# The delegating variant of :data:`CONFIG`: the actor's own roles keep the actor
# route while ``task``/``smol`` are pointed at the subagent's, so a ``task``
# child can never be served by the actor's model -- nor billed as the actor.
CONFIG_DELEGATED = """autoResume: false
retry:
  modelFallback: false
  usageAwareFallback: false
  fallbackChains:
    default: []
advisor:
  enabled: false
memories:
  enabled: false
mcp:
  enableProjectConfig: false
modelRoles:
  default: {model}
  slow: {model}
  plan: {model}
  smol: {subagent}
  task: {subagent}
"""

# The only values a dry run may ever see. Never a real credential.
DRY_RUN_ENV = {
    "REPLAY_PROVIDER_KEY": "dry-run",
    "AWS_REGION": "us-east-1",
    "GOOGLE_CLOUD_PROJECT": "dry-run",
    "GOOGLE_VERTEX_LOCATION": "global",
    "GOOGLE_CLOUD_ACCESS_TOKEN": "dry-run",
}


# --------------------------------------------------------------------------
# Arm lookup
# --------------------------------------------------------------------------


def arm_spec(arm: str) -> ArmSpec:
    try:
        return ARMS[arm]
    except KeyError:
        raise ValueError(f"Unknown calibration arm: {arm}") from None


def load_custom_arms(path: Path) -> dict[str, ArmSpec]:
    """Load extra arms from a JSON or TOML file.

    The file is either a bare mapping of ``name -> arm`` or wraps it in an
    ``arms`` (or ``[arms]`` table). Custom arms never replace a built-in route.
    """
    path = Path(path)
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        import tomllib

        data = tomllib.loads(path.read_text(encoding="utf-8"))
    table = data.get("arms", data)
    if not isinstance(table, dict):
        raise ValueError(f"{path} does not contain an arm mapping")
    arms: dict[str, ArmSpec] = {}
    for name, entry in table.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Arm {name!r} must be a mapping")
        if name in ARMS:
            raise ValueError(f"Arm {name!r} is a built-in route and cannot be overridden")
        arms[name] = arm_from_mapping(name, entry)
    return arms


def _url_env_names(spec: ArmSpec) -> tuple[str, ...]:
    return tuple(name for name in (spec.url_env or "").split(",") if name)


def _ollama_model() -> str:
    model = os.environ.get("REPLAY_OLLAMA_MODEL", "")
    if not re.fullmatch(r"qwen[a-z0-9.-]*:[A-Za-z0-9._-]+", model) or "cloud" in model.lower():
        raise ValueError("Set REPLAY_OLLAMA_MODEL to an exact local Qwen tag")
    return model


def model_for(arm: str) -> tuple[str, str]:
    """Return the ``(provider, model)`` selector OMP must report back."""
    spec = arm_spec(arm)
    if spec.auth == "ollama":
        return spec.provider, _ollama_model()
    return spec.provider, spec.model


def arm_for_selector(selector: str) -> str | None:
    """The built-in arm serving ``provider/model``, or ``None`` if none does.

    A reviewer names a route exactly as OMP reports it back --
    ``aws/us.anthropic.claude-opus-5-5`` -- and the arm table is the only place
    that knows what configuration such a route needs. Matching the pair, never the
    provider alone, keeps a selector from resolving to an arm it is not.
    """
    wanted = selector.strip()
    for name, spec in ARMS.items():
        if f"{spec.provider}/{spec.model}" == wanted:
            return name
    return None


def thinking_for(arm: str) -> str:
    """Resolve the OMP ``--thinking`` level, honouring ``REPLAY_THINKING``.

    An override the arm cannot express is an error: silently falling back to the
    arm's own default would run a different configuration than the one asked for.
    """
    spec = arm_spec(arm)
    override = os.environ.get("REPLAY_THINKING", "").strip()
    efforts = list(spec.efforts)
    if not override:
        return spec.default_thinking or "off"
    if override == "off" or override in efforts:
        return override
    raise ValueError(
        f"Thinking level {override!r} unsupported by arm {arm!r} "
        f"(allowed: {', '.join(['off', *efforts])})"
    )


def arm_metadata(arm: str) -> dict:
    spec = arm_spec(arm)
    provider, model = model_for(arm)
    return dict(
        arm=arm,
        provider=provider,
        model=model,
        api=spec.api,
        auth=spec.auth,
        host=provider_host(arm),
        thinking=thinking_for(arm),
        context_window=spec.context_window,
        max_tokens=spec.max_tokens,
        reasoning=spec.reasoning,
        cost=spec.cost,
        identity_scope=spec.identity_scope,
    )


# --------------------------------------------------------------------------
# Endpoints, credentials and pricing
# --------------------------------------------------------------------------


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _models_yml_path() -> Path:
    override = os.environ.get("REPLAY_MODELS_YML")
    return Path(override) if override else Path.home() / ".omp/agent/models.yml"


#: ``baseUrl`` as either catalog form spells it: ``    baseUrl: https://x`` (the
#: 2-space YAML the pre-17.4 releases wrote) or ``  "baseUrl": "https://x",`` (the
#: JSON OMP 17.4.0 writes).
_CATALOG_BASE_URL = re.compile(r"""^\s*"?baseUrl"?\s*:\s*"?([^\s",]+)"?\s*,?\s*$""", re.MULTILINE)


def _json_providers(text: str) -> dict | None:
    """The catalog's ``providers`` mapping when it is JSON, else ``None``.

    OMP 17.4.0 writes ``models.yml`` as JSON even though the name says YAML, and
    earlier releases wrote 2-space YAML. Both forms are read here, JSON first, so
    a host's catalog is never silently invisible.
    """
    try:
        data = json.loads(text)
    except ValueError:
        return None
    providers = data.get("providers") if isinstance(data, dict) else None
    return providers if isinstance(providers, dict) else None


def _yml_block(provider: str) -> str:
    """One provider's block from the host catalog, in whichever form it is written."""
    text = _read_text(_models_yml_path())
    providers = _json_providers(text)
    if providers is not None:
        block = providers.get(provider)
        return json.dumps(block, indent=2) if isinstance(block, dict) else ""
    match = re.search(rf"(?ms)^  {re.escape(provider)}:\s*\n.*?(?=^  [^ \n]|\Z)", text)
    return match.group(0) if match else ""


def _yml_base_url(provider: str) -> str:
    match = _CATALOG_BASE_URL.search(_yml_block(provider))
    return match.group(1) if match else ""


def _base_url(arm: str) -> str:
    spec = arm_spec(arm)
    url = ""
    for name in _url_env_names(spec):
        url = os.environ.get(name, "")
        if url:
            break
    if not url and spec.yml_provider:
        url = _yml_base_url(spec.yml_provider)
    if not url:
        url = spec.url or ""
    if spec.auth == "modal" and not MODAL_URL.fullmatch(url):
        names = " or ".join(_url_env_names(spec)) or spec.url_env or "the endpoint env"
        raise ValueError(f"Set {names} to the Modal {arm} v1 endpoint")
    return url


def provider_host(arm: str) -> str:
    """The ``hostname[:port]`` a run must be allowed to reach, for allowlisting."""
    from urllib.parse import urlsplit

    parts = urlsplit(_base_url(arm))
    host = parts.hostname or ""
    if not host:
        raise ValueError(f"Arm {arm!r} has no resolvable endpoint")
    return f"{host}:{parts.port}" if parts.port else host


def provider_hosts(arm: str, subagent_arm: str | None = None) -> set[str]:
    """Every host one run must be allowed to reach: the actor's, plus a child's.

    A delegating run reaches a second provider, and the allowlist proxy would
    otherwise refuse the child's own calls.
    """
    hosts = {provider_host(arm)}
    if subagent_arm is not None and subagent_arm != arm:
        hosts.add(provider_host(subagent_arm))
    return hosts


def _run_script(path: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            [sys.executable, "-I", str(path), *args],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _read_secret(path: Path, name: str) -> str:
    """Read a secret from an executable helper or a keyed text file.

    A missing file yields ``""``; a plain file that does not name the requested
    key is an error, never a whole-file value.
    """
    path = Path(path)
    if not path.is_file():
        return ""
    if path.suffix == ".py":
        command: list[str] | None = [sys.executable, "-I", str(path), name]
    elif os.access(path, os.X_OK):
        command = [str(path), name]
    else:
        command = None
    if command is not None:
        try:
            value = subprocess.check_output(
                command, text=True, stderr=subprocess.DEVNULL, timeout=10
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return ""
        return value.splitlines()[-1] if value else ""
    for line in _read_text(path).splitlines():
        match = re.match(rf"\s*{re.escape(name)}\s*[:=]\s*(\S+)\s*$", line)
        if match:
            return match.group(1)
    # Fail closed: a plain file must name the key it holds. Returning the whole
    # file would hand an unrelated secret to the provider.
    raise RuntimeError(f"{path} has no {name!r} entry")


def _read_modal_key() -> str:
    """A Modal API key from the host's own helpers, or ``""``.

    A host that wires OMP through ``~/.omp/agent/omp-secret`` (or the older local
    ``modal-key.py``) exports no ``REPLAY_MODAL_API_KEY``: the helper *is* the
    credential store, so it is asked for the value.
    """
    for path in (OMP_SECRET, MODAL_KEY):
        if path.is_file():
            value = _read_secret(path, "modal")
            if value:
                return value
    return ""


def _reject_file_credentials(mounted: Sequence[Path] = ()) -> None:
    """Refuse a file-based credential the sandbox was not given.

    A path is acceptable only when it resolves inside one of ``mounted``, the
    directories the actor sandbox actually binds in.
    """
    roots = [Path(root).resolve() for root in mounted]
    for name in FILE_CREDENTIAL_ENV:
        value = os.environ.get(name)
        if not value:
            continue
        resolved = Path(value).resolve()
        if any(resolved.is_relative_to(root) for root in roots):
            continue
        raise RuntimeError(
            f"{name} points outside the sandbox mounts ({value}); refusing to "
            "forward a file-based credential the sandbox cannot read. Export "
            "static keys or mount the file inside the actor home."
        )


def _aws_bearer() -> str:
    for name in ("REPLAY_AWS_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
        token = os.environ.get(name)
        if token:
            return token
    return ""


def _aws_static_keys() -> bool:
    """Whether a static SigV4 key pair is exported into this process."""
    return bool(os.environ.get("AWS_ACCESS_KEY_ID"))


def _aws_sigv4() -> bool:
    """Whether Bedrock is signed with SigV4 rather than a bearer token.

    Explicit opt-in is authoritative, and a bearer token settles the question the
    other way: it is a complete credential on its own. Otherwise any real SigV4
    source counts -- and on an OMP-managed EC2 host that source is the instance
    role, which no environment variable names, so the catalog's secret helper
    standing on the box is what reads as one.
    """
    if os.environ.get("REPLAY_AWS_SIGV4") == "1":
        return True
    if _aws_bearer():
        return False
    declared = any(all(os.environ.get(name) for name in group) for group in SIGV4_SOURCES)
    return declared or OMP_SECRET.exists()


#: The EC2 instance-metadata service, reached only by the trusted supervisor.
IMDS_HOST = "169.254.169.254"
IMDS_TIMEOUT = 2.0


def _fetch_imds_credentials() -> dict[str, str]:
    """Fetch the instance role's temporary STS credentials from IMDSv2.

    This runs in the trusted supervisor, *outside* the actor sandbox, so the
    contained worker never has to dial ``169.254.169.254`` itself -- which an
    isolated network namespace cannot reach anyway. The returned keys are handed
    to the worker as an ordinary environment credential.

    Any failure -- a non-EC2 host, IMDSv1-only, a timeout, a malformed reply --
    yields ``{}``: the caller then simply forwards nothing rather than falling
    back to a metadata path the sandbox can no longer use.
    """
    try:
        token_conn = http.client.HTTPConnection(IMDS_HOST, 80, timeout=IMDS_TIMEOUT)
        try:
            token_conn.request(
                "PUT",
                "/latest/api/token",
                headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
            )
            token = token_conn.getresponse().read().decode("utf-8", "replace").strip()
        finally:
            token_conn.close()
    except (OSError, http.client.HTTPException):
        return {}
    if not token:
        return {}
    headers = {"X-aws-ec2-metadata-token": token}
    try:
        role_conn = http.client.HTTPConnection(IMDS_HOST, 80, timeout=IMDS_TIMEOUT)
        try:
            role_conn.request(
                "GET", "/latest/meta-data/iam/security-credentials/", headers=headers
            )
            roles = role_conn.getresponse().read().decode("utf-8", "replace").split()
        finally:
            role_conn.close()
    except (OSError, http.client.HTTPException):
        return {}
    if not roles:
        return {}
    try:
        creds_conn = http.client.HTTPConnection(IMDS_HOST, 80, timeout=IMDS_TIMEOUT)
        try:
            creds_conn.request(
                "GET", f"/latest/meta-data/iam/security-credentials/{roles[0]}", headers=headers
            )
            payload = json.loads(creds_conn.getresponse().read().decode("utf-8", "replace"))
        finally:
            creds_conn.close()
    except (OSError, http.client.HTTPException, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    key = payload.get("AccessKeyId")
    secret = payload.get("SecretAccessKey")
    if not key or not secret:
        return {}
    return {
        "AWS_ACCESS_KEY_ID": str(key),
        "AWS_SECRET_ACCESS_KEY": str(secret),
        "AWS_SESSION_TOKEN": str(payload.get("Token") or ""),
    }


def _aws_forward(mounted: Sequence[Path] = ()) -> dict[str, str]:
    _reject_file_credentials(mounted)
    env = {name: os.environ[name] for name in AWS_ENV if os.environ.get(name)}
    env["AWS_REGION"] = env.get("AWS_REGION", "") or "us-east-1"
    env.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    # A static key or a bearer token is the whole credential, and the link-local
    # metadata service must never offer a second identity behind its back.
    if _aws_bearer() or _aws_static_keys():
        env["AWS_EC2_METADATA_DISABLED"] = "true"
    elif _aws_sigv4():
        # EC2 instance-role SigV4: the worker runs in an isolated network and
        # cannot reach 169.254.169.254, so this supervisor fetches the role's
        # temporary credentials itself and hands them over; the metadata service
        # stays *disabled* inside the sandbox.
        env["AWS_EC2_METADATA_DISABLED"] = "true"
        env.update(_fetch_imds_credentials())
    return env


def _gcloud_token() -> str:
    gcloud = shutil.which("gcloud")
    if not gcloud:
        return ""
    try:
        return subprocess.check_output(
            [gcloud, "auth", "application-default", "print-access-token"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=60,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _vertex_env(mounted: Sequence[Path] = ()) -> dict[str, str]:
    """The live Vertex environment. A dry run uses :data:`DRY_RUN_ENV` instead."""
    _reject_file_credentials(mounted)
    project = os.environ.get("REPLAY_GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT")
    location = os.environ.get("REPLAY_GCP_LOCATION") or os.environ.get("GOOGLE_VERTEX_LOCATION") or "global"
    token = (
        os.environ.get("REPLAY_GCP_ACCESS_TOKEN")
        or os.environ.get("GOOGLE_CLOUD_ACCESS_TOKEN")
        or _gcloud_token()
    )
    if not project:
        raise RuntimeError("Set REPLAY_GCP_PROJECT or GOOGLE_CLOUD_PROJECT for Vertex")
    if not token:
        raise RuntimeError(
            "No Vertex access token. Authenticate with gcloud or set GOOGLE_CLOUD_ACCESS_TOKEN."
        )
    return {
        "GOOGLE_CLOUD_PROJECT": project,
        "GOOGLE_VERTEX_LOCATION": location,
        "GOOGLE_CLOUD_ACCESS_TOKEN": token,
    }


def credential(arm: str, *, mounted: Sequence[Path] = ()) -> str:
    """Return the live credential, ``"sigv4"`` for SigV4, or ``"ollama-local"``.

    Fails closed: a missing credential is an error, never an empty string, and a
    file-based credential is refused unless ``mounted`` names the directory the
    sandbox binds it from.
    """
    spec = arm_spec(arm)
    auth = spec.auth
    if auth == "ollama":
        _check_ollama(model_for(arm)[1])
        return "ollama-local"
    if auth == "modal":
        key = os.environ.get("REPLAY_MODAL_API_KEY", "") or _read_modal_key()
        if not key:
            raise RuntimeError(
                f"No {arm} credential. Set REPLAY_MODAL_API_KEY, or install the "
                "host's ~/.omp/agent/omp-secret helper."
            )
        return key
    if auth == "openai":
        key = os.environ.get("OPENAI_API_KEY", "")
        if not key:
            raise RuntimeError("No astra credential. Set OPENAI_API_KEY.")
        return key
    if auth == "bedrock":
        _reject_file_credentials(mounted)
        if _aws_sigv4():
            return "sigv4"
        token = _aws_bearer()
        if not token:
            raise RuntimeError(
                f"No {arm} credential. Provide a Bedrock bearer token "
                "(REPLAY_AWS_API_KEY / AWS_BEARER_TOKEN_BEDROCK) or set "
                "REPLAY_AWS_SIGV4=1 with AWS credentials."
            )
        return token
    if auth == "vertex":
        return _vertex_env(mounted)["GOOGLE_CLOUD_ACCESS_TOKEN"]
    raise ValueError(f"Unknown calibration arm: {arm}")


def _check_ollama(tag: str) -> None:
    """Confirm the exact tag is installed locally. Never downloads, never clouds."""
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=5)
    try:
        connection.request("GET", "/api/tags")
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("Cannot list local Ollama tags")
        tags = json.loads(response.read(1024 * 1024))["models"]
        if not any(
            row["name"] == tag
            and row.get("size", 0) > 0
            and not row.get("remote_host")
            and not row.get("remote_model")
            for row in tags
        ):
            raise RuntimeError("Requested Qwen tag is not installed locally")
    except (OSError, KeyError, TypeError, ValueError, http.client.HTTPException):
        raise RuntimeError("Local Ollama unavailable or returned invalid tags") from None
    finally:
        connection.close()


def _price(cost: dict, tokens: dict) -> float:
    """USD for one priced route. The single home of the pricing arithmetic."""
    return (
        tokens.get("input", 0) * cost.get("input", 0)
        + tokens.get("output", 0) * cost.get("output", 0)
        + tokens.get("cacheRead", 0) * cost.get("cacheRead", 0)
        + tokens.get("cacheWrite", 0) * cost.get("cacheWrite", 0)
    ) / 1_000_000


def estimate_cost(arm: str, tokens: dict) -> float | None:
    """Cost in USD, or ``None`` when the arm's pricing is unknown.

    ``None`` — never ``0.0`` — so a caller can tell "free" from "unpriced".
    """
    cost = arm_spec(arm).cost
    return _price(cost, tokens) if cost else None


def estimate_cost_for_selector(selector: str, tokens: dict) -> float | None:
    """Cost in USD for an observed ``provider/model`` selector, or ``None``.

    A transcript reports the *observed* selector, never the arm that was asked
    for, so this is how a delegation is priced. An unmatched or unpriced
    selector is ``None``, never ``0.0``: a child nobody can price is unknown
    spend, not free spend.
    """
    for spec in ARMS.values():
        if f"{spec.provider}/{spec.model}" == selector:
            return _price(spec.cost, tokens) if spec.cost else None
    return None


def _provider_api_key(arm: str) -> str:
    spec = arm_spec(arm)
    if spec.auth == "vertex":
        return "<authenticated>"
    if spec.auth == "bedrock" and _aws_sigv4():
        return "<authenticated>"
    return "REPLAY_PROVIDER_KEY"


def _model_entry_lines(arm: str) -> list[str]:
    """One ``models:`` entry for an arm, indented inside its provider block."""
    spec = arm_spec(arm)
    _provider, model = model_for(arm)
    lines = [
        f"      - id: {model}",
        f"        name: {model}",
        "        input: [text, image]",
        f"        contextWindow: {spec.context_window}",
    ]
    if spec.max_tokens is not None:
        lines.append(f"        maxTokens: {spec.max_tokens}")
    lines.append(f"        reasoning: {'true' if spec.reasoning else 'false'}")
    if spec.cost:
        cost = spec.cost
        lines += [
            "        cost:",
            f"          input: {cost.get('input', 0)}",
            f"          output: {cost.get('output', 0)}",
            f"          cacheRead: {cost.get('cacheRead', 0)}",
            f"          cacheWrite: {cost.get('cacheWrite', 0)}",
        ]
    if spec.thinking_mode != "off":
        lines += [
            "        thinking:",
            f"          mode: {spec.thinking_mode}",
            f"          efforts: [{', '.join(spec.efforts)}]",
            f"          defaultLevel: {spec.default_thinking or 'off'}",
        ]
    if spec.compat:
        lines.append("        compat:")
        for key, value in spec.compat.items():
            if isinstance(value, bool):
                rendered = "true" if value else "false"
            else:
                rendered = str(value)
            lines.append(f"          {key}: {rendered}")
    return lines


def provider_configs(*arms: str, live: bool = True) -> str:
    """Render one ``models.yml`` naming every arm, one block per provider.

    A delegating run configures two providers at once, so both blocks are
    written into the one disposable ``models.yml``; two arms of the same
    provider share a block instead of fighting over it. A dry run never names a
    real key, and no secret ever enters this text.
    """
    if not arms:
        raise ValueError("at least one arm is required")
    blocks: dict[str, list[str]] = {}
    for arm in arms:
        spec = arm_spec(arm)
        provider, _model = model_for(arm)
        if provider not in blocks:
            blocks[provider] = [
                f"  {provider}:",
                f"    baseUrl: {_base_url(arm)}",
                f"    api: {spec.api}",
                f"    apiKey: {_provider_api_key(arm)}",
                "    models:",
            ]
        blocks[provider].extend(_model_entry_lines(arm))
    lines = ["providers:"]
    for block in blocks.values():
        lines.extend(block)
    return "\n".join(lines) + "\n"


def provider_config(arm: str, *, live: bool = True) -> str:
    """Render the ``models.yml`` for one arm. A dry run never names a real key."""
    return provider_configs(arm, live=live)


def sandbox_env_names(arm: str, live: bool = True) -> tuple[str, ...]:
    """Names forwarded into the child environment. Values never enter argv.

    A live run routes every provider call through the allowlist proxy, so the
    proxy variables are forwarded alongside the credential: without them a
    containerised actor would have no route to the provider at all.
    """
    if not live:
        return tuple(DRY_RUN_ENV)
    auth = arm_spec(arm).auth
    if auth == "vertex":
        names: tuple[str, ...] = (
            "GOOGLE_CLOUD_PROJECT",
            "GOOGLE_VERTEX_LOCATION",
            "GOOGLE_CLOUD_ACCESS_TOKEN",
        )
    elif auth == "bedrock":
        names = AWS_ENV if _aws_sigv4() else ("REPLAY_PROVIDER_KEY", "AWS_REGION")
    else:
        names = ("REPLAY_PROVIDER_KEY",)
    return names + PROXY_ENV


def _sandbox_env(arm: str, live: bool, mounted: Sequence[Path] = ()) -> dict[str, str]:
    """The child environment for one run. A dry run never sees a credential."""
    if not live:
        return dict(DRY_RUN_ENV)
    auth = arm_spec(arm).auth
    if auth == "vertex":
        return _vertex_env(mounted)
    if auth == "bedrock":
        if _aws_sigv4():
            return _aws_forward(mounted)
        return {"REPLAY_PROVIDER_KEY": _aws_bearer() or credential(arm), "AWS_REGION": "us-east-1"}
    return {"REPLAY_PROVIDER_KEY": credential(arm, mounted=mounted)}


def _combine_env(*envs: dict[str, str]) -> dict[str, str]:
    """Merge credential environments, refusing a silent clash.

    Two routes sharing an environment name is fine only while they agree on its
    value: a disagreement would authenticate one provider with the other's
    credential, so it fails closed rather than being guessed at.
    """
    merged: dict[str, str] = {}
    for env in envs:
        for name, value in env.items():
            if name in merged and merged[name] != value:
                raise ValueError(
                    f"Both routes need {name}, but with different values: give the "
                    "subagent its own provider or credential source")
            merged[name] = value
    return merged


# --------------------------------------------------------------------------
# Auditing one turn
# --------------------------------------------------------------------------

_TOKEN_KEYS = ("input", "output", "cacheRead", "cacheWrite", "reasoningTokens")


def audit_events(lines: Iterable[str], arm: str, tools: Sequence[str]) -> dict:
    """Audit one OMP JSON event stream for identity, tools and well-formedness."""
    provider, model = model_for(arm)
    granted = set(tools)
    reply = ""
    messages: list[tuple] = []
    unexpected: set[str] = set()
    malformed = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            malformed += 1
            continue
        if event.get("type") == "tool_execution_start":
            name = event.get("toolName")
            if name not in granted:
                unexpected.add(str(name))
        if event.get("type") != "message_end":
            continue
        message = event.get("message", {})
        if message.get("role") != "assistant":
            continue
        for part in message.get("content", []):
            if isinstance(part, dict) and part.get("type") == "toolCall" and part.get("name") not in granted:
                unexpected.add(str(part.get("name")))
        reply = "\n".join(
            part["text"]
            for part in message.get("content", [])
            if isinstance(part, dict) and part.get("type") == "text"
        )
        messages.append(
            (
                message.get("provider"),
                message.get("model"),
                message.get("stopReason"),
                message.get("usage") or {},
            )
        )
    model_ok = all((p, m) == (provider, model) for p, m, _, _ in messages)
    return dict(
        reply=reply,
        assistant_messages=len(messages),
        observed=sorted({f"{p}/{m}" for p, m, _, _ in messages}),
        model_ok=model_ok,
        unexpected_tools=sorted(unexpected),
        malformed_lines=malformed,
        stop=messages[-1][2] if messages else None,
        tokens={key: sum((u.get(key) or 0) for _, _, _, u in messages) for key in _TOKEN_KEYS},
    )


def audit_file(path: Path, arm: str, tools: Sequence[str]) -> dict:
    with Path(path).open(errors="replace") as handle:
        return audit_events(handle, arm, tools)


def integrity_status(result: dict) -> str:
    """The terminal integrity label for one audited turn, or ``"ok"``.

    A turn answers under the wrong model, calls a tool it was not granted,
    emits a malformed stream, or tries to escape the sandbox: each is terminal
    and is never retried. Absence of an assistant message is *not* a mismatch —
    a network failure produced no identity evidence at all.
    """
    if (result.get("subagent_usage") or {}).get("unexpected_models"):
        # A child that answered under a route nobody asked for is an identity
        # violation, exactly like the actor answering under the wrong model.
        return "identity_mismatch"
    if result.get("assistant_messages") and not result.get("model_ok"):
        return "identity_mismatch"
    if result.get("unexpected_tools"):
        return "unexpected_tool"
    if result.get("malformed_lines"):
        return "malformed_stream"
    if result.get("cheat_findings"):
        return "cheat_violation"
    return INTEGRITY_OK


def should_retry(
    result: dict,
    *,
    transient: bool,
    tree_unchanged: bool,
    remaining_seconds: float,
    retries: int,
    max_retries: int = MAX_TRANSIENT_RETRIES,
    min_seconds: float = RETRY_MIN_SECONDS,
) -> bool:
    """Whether one attempt may be retried.

    Only a positively identified transient fault on a turn with no integrity
    violation, on an untouched tree, inside the remaining budget, and only a
    handful of times.
    """
    return bool(
        integrity_status(result) == "ok"
        and not result.get("completed")
        and not result.get("timeout")
        and transient
        and tree_unchanged
        and remaining_seconds > min_seconds
        and retries < max_retries
    )



# --------------------------------------------------------------------------
# Delegation accounting
# --------------------------------------------------------------------------

#: The event types an OMP/Pi transcript reports an assistant message on.
ASSISTANT_EVENTS = ("message_end", "message")


def _empty_usage() -> dict:
    """No child ran: a known ``$0.00``, never an unknown ``None``."""
    return {
        "sessions": 0,
        "assistant_messages": 0,
        "by_model": {},
        "tokens": dict.fromkeys(_TOKEN_KEYS, 0),
        "cost_usd": 0.0,
        "cost_known": True,
        "unexpected_models": [],
    }


def collect_subagent_usage(
    home: Path,
    *,
    parent_events_path: Path | None = None,
    allowed_selectors: set[str] | None = None,
) -> dict:
    """Token and USD usage of every child transcript inside a disposable ``home``.

    A delegating actor runs its ``task`` children inside the same disposable
    ``home``, so their transcripts are the only honest record of what the
    delegation actually spent. Usage is grouped by the ``provider/model`` each
    child message *reported* -- never by the route the run asked for -- and
    priced through :func:`estimate_cost_for_selector`.

    ``parent_events_path`` is the actor's own event stream, excluded so the
    actor's spend is never counted a second time as a child's.
    ``allowed_selectors`` names the routes a child may legitimately use; every
    other observed route is listed in ``unexpected_models``.

    Pricing fails closed: if *any* observed model is unpriced, ``cost_known`` is
    ``False`` and ``cost_usd`` is ``None`` -- never a silent ``$0.00``.
    """
    home = Path(home)
    skip = Path(parent_events_path).resolve() if parent_events_path is not None else None
    allowed = set(allowed_selectors) if allowed_selectors is not None else None
    sessions = 0
    assistant_messages = 0
    tokens: dict[str, int] = dict.fromkeys(_TOKEN_KEYS, 0)
    by_model: dict[str, dict] = {}
    paths = sorted(home.rglob("*.jsonl")) if home.is_dir() else []
    for path in paths:
        if skip is not None and path.resolve() == skip:
            continue
        sessions += 1
        for line in _read_text(path).splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue  # a torn tail is not usage
            if not isinstance(event, dict) or event.get("type") not in ASSISTANT_EVENTS:
                continue
            message = event.get("message")
            if not isinstance(message, dict) or message.get("role") != "assistant":
                continue
            usage = message.get("usage")
            usage = usage if isinstance(usage, dict) else {}
            selector = f"{message.get('provider')}/{message.get('model')}"
            row = by_model.setdefault(
                selector, {"assistant_messages": 0, "tokens": dict.fromkeys(_TOKEN_KEYS, 0)})
            row["assistant_messages"] += 1
            assistant_messages += 1
            for key in _TOKEN_KEYS:
                count = int(usage.get(key) or 0)
                row["tokens"][key] += count
                tokens[key] += count
    cost = 0.0
    known = True
    for selector, row in by_model.items():
        priced = estimate_cost_for_selector(selector, row["tokens"])
        row["cost_usd"] = priced
        row["cost_known"] = priced is not None
        if priced is None:
            known = False
        else:
            cost += priced
    return {
        "sessions": sessions,
        "assistant_messages": assistant_messages,
        "by_model": by_model,
        "tokens": tokens,
        "cost_usd": round(cost, 6) if known else None,
        "cost_known": known,
        "unexpected_models": sorted(
            selector for selector in by_model
            if allowed is not None and selector not in allowed),
    }

# --------------------------------------------------------------------------
# Running one turn
# --------------------------------------------------------------------------


def _docker_image() -> str | None:
    image = os.environ.get("REPLAY_OMP_IMAGE")
    if image is not None and not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("REPLAY_OMP_IMAGE must be a local immutable image ID (sha256:<64hex>)")
    return image


def omp_version() -> str:
    image = sys.platform == "linux" and _docker_image()
    if image:
        command = [
            "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--tmpfs", "/tmp",
            "--env", "HOME=/tmp", "--entrypoint=omp", image,
        ]
    else:
        command = [shutil.which("omp") or str(Path.home() / ".bun/bin/omp")]
    return subprocess.check_output(command + ["--version"], text=True, timeout=30).strip()


def _data_dir(root: Path) -> str:
    return os.pathsep.join(
        [
            str(root / ".bun/bin"),
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin",
        ]
    )


def _stop_attempt(proc: subprocess.Popen, docker: str | None, name: str, env: dict) -> None:
    """Kill one worker process group and, under Docker, the container it used."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        pass
    if docker:
        subprocess.run([docker, "rm", "-f", name], env=env, capture_output=True, timeout=15)


def _proxy_port(proxy: AllowlistProxy | None, proxy_url: str | None) -> int | None:
    """The loopback port the sandbox may reach: ours, or the caller's."""
    if proxy is not None:
        return proxy.port
    if not proxy_url:
        return None
    from urllib.parse import urlsplit

    try:
        port = urlsplit(proxy_url).port
    except ValueError:
        return None
    return int(port) if port else None


def proxy_bind_host() -> str:
    """Where the allowlist proxy listens for a given run.

    A containerised actor cannot dial the host's own loopback, so a Linux Docker
    run binds on the bridge gateway (``REPLAY_PROXY_BIND``); on every other
    platform, and by default, the loopback address is the only correct answer.
    """
    if sys.platform != "linux":
        return "127.0.0.1"
    return os.environ.get("REPLAY_PROXY_BIND", "127.0.0.1")


#: Retained alias: ``proxy_bind_host`` is the single exported bind-host source.
_proxy_bind_host = proxy_bind_host


def _tool_names(mode: str, readonly: bool, *, delegating: bool = False) -> tuple[str, ...]:
    if readonly:
        return READONLY_TOOLS
    if mode == "dispatch":
        return (DISPATCH_TOOLS + DELEGATION_TOOLS) if delegating else DISPATCH_TOOLS
    return REPLAY_TOOLS


def _omp_args(omp: str, source: Path, selector: str, thinking: str, tools: Sequence[str],
              timeout: int, *, mode: str, rules_enabled: bool,
              smol: str | None = None) -> list[str]:
    args = [
        omp, "-p", "--mode", "json", "--cwd", str(source),
        "--model", selector, "--smol", smol or selector, "--slow", selector, "--plan", selector,
        "--thinking", thinking, "--no-prewalk", "--no-title", "--no-extensions",
        "--no-lsp", "--no-pty", "--tools", ",".join(tools),
        "--approval-mode", "yolo" if mode == "dispatch" else "write",
        "--max-time", f"{timeout}s",
    ]
    if mode == "replay":
        args += ["--no-rules", "--no-skills", "--no-session"]
    elif not rules_enabled:
        args.append("--no-rules")
    return args


def run_omp_turn(
    arm: str,
    source: Path,
    prompt: str,
    out: Path,
    timeout: int,
    live: bool,
    *,
    mode: str = "dispatch",
    readonly: bool = False,
    rules_enabled: bool = True,
    proxy_url: str | None = None,
    subagent_arm: str | None = None,
    extra_pythonpath: Sequence[Path] = (),
) -> dict:
    """Run exactly one OMP turn behind an enforced sandbox.

    ``mode="dispatch"`` grants bash plus the file tools with repository rules on
    and one persistent turn; ``mode="replay"`` grants the file tools only, with
    ``--no-rules --no-skills --no-session``.

    ``subagent_arm`` (dispatch only) additionally grants ``task``/``hub`` and
    points every ``task`` child at its own route, so the actor may delegate.
    Actor and child spend are then accounted separately -- ``actor_cost_usd``
    against ``subagent_cost_usd`` -- and a child that answered under a route
    nobody asked for is a terminal ``identity_mismatch``.

    ``extra_pythonpath`` names dependency checkouts a dispatch ``bash`` must be
    able to import (``sys.prefix`` and ``sys.base_prefix`` are always readable);
    on Linux a live dispatch gets its allowlist proxy through a Unix-socket
    bridge into the isolated namespace rather than a loopback port.
    """
    if mode not in ("dispatch", "replay"):
        raise ValueError(f"Unknown actor mode: {mode!r}")
    if subagent_arm is not None:
        if mode != "dispatch":
            raise ValueError(f"Subagent delegation needs mode='dispatch', got {mode!r}")
        arm_spec(subagent_arm)  # an unknown route fails before anything runs
    source = Path(source).resolve(strict=True)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if live and out.is_relative_to(source):
        raise ValueError("Worker evidence must be outside the candidate tree")

    selector = "/".join(model_for(arm))
    subagent_selector = "/".join(model_for(subagent_arm)) if subagent_arm is not None else None
    thinking = thinking_for(arm)
    tools = _tool_names(mode, readonly, delegating=subagent_selector is not None)
    allowed_hosts = provider_hosts(arm, subagent_arm)
    started = time.monotonic()
    limit = timeout

    proxy: AllowlistProxy | None = None
    unix_proxy: UnixAllowlistProxy | None = None
    bridge_tmp: tempfile.TemporaryDirectory | None = None
    # A live Linux dispatch runs where the host loopback is unreachable, so the
    # proxy is served on a Unix socket inside a private temp dir and bridged into
    # the namespace; every other platform and mode keeps the loopback TCP proxy.
    bwrap_dispatch = (
        live and proxy_url is None and mode == "dispatch"
        and sys.platform == "linux" and not _docker_image()
    )
    try:
        if bwrap_dispatch:
            bridge_tmp = tempfile.TemporaryDirectory(prefix="otto-calibration-bridge-")
            unix_proxy = UnixAllowlistProxy(
                allowed_hosts, out / "proxy-denied.jsonl",
                Path(bridge_tmp.name) / "proxy.sock",
            )
            unix_proxy.__enter__()
        elif live and proxy_url is None:
            proxy = AllowlistProxy(
                allowed_hosts, out / "proxy-denied.jsonl", bind_host=proxy_bind_host()
            )
            proxy.__enter__()
            proxy_url = proxy.url
        with tempfile.TemporaryDirectory(prefix="otto-calibration-") as tmp:
            home = Path(tmp).resolve()
            agent = home / ".omp/agent"
            agent.mkdir(parents=True)
            # The actor's own stream is written inside the disposable home so the
            # child-usage walk can name and exclude it: actor spend is never
            # counted a second time as a child's.
            events_path = home / "parent-events.jsonl"
            (agent / "config.yml").write_text(
                CONFIG.format(model=selector) if subagent_selector is None
                else CONFIG_DELEGATED.format(model=selector, subagent=subagent_selector),
                encoding="utf-8")
            (agent / "models.yml").write_text(
                provider_configs(arm, *([subagent_arm] if subagent_arm is not None else ()),
                                 live=live),
                encoding="utf-8")

            docker = sys.platform == "linux" and _docker_image()
            omp = "omp" if docker else (shutil.which("omp") or str(Path.home() / ".bun/bin/omp"))
            env = dict(
                HOME=str(home),
                TMPDIR=str(home) + "/",
                PI_CODING_AGENT_DIR=str(agent),
                PATH=os.pathsep.join([str(Path(sys.executable).parent),
                                      _data_dir(Path.home())]),
                PYTHONPATH=os.pathsep.join(
                    [str(source), *[str(path) for path in extra_pythonpath]]),
                LANG="en_US.UTF-8",
                NO_COLOR="1",
                PYTHONDONTWRITEBYTECODE="1",
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                REPLAY_PROVIDER_KEY="dry-run",
            )
            env.pop("GOOGLE_CLOUD_API_KEY", None)
            env.update(_sandbox_env(arm, False))
            if proxy_url:
                # Route every provider call through the allowlist proxy.
                env.update(
                    {
                        "HTTP_PROXY": proxy_url,
                        "HTTPS_PROXY": proxy_url,
                        "http_proxy": proxy_url,
                        "https_proxy": proxy_url,
                        "NO_PROXY": "127.0.0.1,localhost",
                    }
                )

            env_names = list(sandbox_env_names(arm, live))
            if subagent_arm is not None:
                # Both credential sets must survive Docker's ``--env`` copy.
                env_names += [name for name in sandbox_env_names(subagent_arm, live)
                              if name not in env_names]
            guard, container = _sandbox.actor_sandbox(
                home,
                source,
                live=live,
                mode=mode,
                proxy_port=_proxy_port(proxy, proxy_url) if live else None,
                proxy_socket=unix_proxy.path if unix_proxy is not None else None,
                extra_env_names=tuple(env_names),
                extra_pythonpath=tuple(extra_pythonpath),
            )
            docker_cli = "docker" if container else None
            args = _omp_args(
                omp, source, selector, thinking, tools, timeout, mode=mode,
                rules_enabled=rules_enabled, smol=subagent_selector
            )

            def local(command: Sequence[str]) -> subprocess.CompletedProcess:
                return subprocess.run(
                    guard + list(command),
                    cwd=source,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )

            _verify_sandbox(local, source)

            if not live:
                return _dry_run(local, omp, args, selector, tools, source)

            # Only now, after every offline check, does a real credential enter env.
            credentials = _sandbox_env(arm, True, mounted=(home,))
            if subagent_arm is not None:
                credentials = _combine_env(
                    credentials, _sandbox_env(subagent_arm, True, mounted=(home,)))
            env.update(credentials)
            metadata = {
                "arm": arm,
                "selector": selector,
                "subagent_arm": subagent_arm,
                "subagent_selector": subagent_selector,
                "thinking": thinking,
                "mode": mode,
                "tools": list(tools),
                "cap_seconds": limit,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "started": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "allowed_hosts": sorted(allowed_hosts),
            }
            (out / "request.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

            attempts: list[dict] = []
            retries = 0
            while True:
                before = _snapshot.tree_digest(source)
                attempt_start = time.monotonic()
                with (
                    events_path.open("w+", errors="replace") as events,
                    tempfile.TemporaryFile(mode="w+", errors="replace", dir=home) as errors,
                ):
                    proc = subprocess.Popen(
                        guard + args + [prompt],
                        stdin=subprocess.DEVNULL,
                        stdout=events,
                        stderr=errors,
                        cwd=source,
                        env=env,
                        start_new_session=True,
                    )
                    timed_out = False
                    try:
                        proc.wait(timeout=max(0.0, limit - (time.monotonic() - started)))
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        _stop_attempt(proc, docker_cli, container or home.name, env)
                    except KeyboardInterrupt:
                        # A cancelled run stops the worker, then unwinds cleanly.
                        _stop_attempt(proc, docker_cli, container or home.name, env)
                        raise
                    events.seek(0)
                    lines = list(events)
                    result = audit_events(lines, arm, tools)
                    errors.seek(0)
                    stderr = errors.read()

                result["cheat_findings"] = _sandbox.audit_cheat_commands(lines, allowed_hosts)
                # Without the ``task`` tool no child can exist, so a non-delegating
                # turn's child total is a known zero rather than a silent walk.
                usage = (collect_subagent_usage(
                             home, parent_events_path=events_path,
                             allowed_selectors={selector, subagent_selector})
                         if subagent_selector is not None else _empty_usage())
                result["subagent_usage"] = usage
                result["subagent_cost_usd"] = usage["cost_usd"]
                result["actor_cost_usd"] = estimate_cost(arm, result["tokens"])
                result.update(
                    returncode=proc.returncode,
                    timeout=timed_out,
                    elapsed_seconds=round(time.monotonic() - attempt_start, 1),
                    integrity_status=integrity_status(result),
                    estimated_cost_usd=result["actor_cost_usd"],
                )
                result["completed"] = bool(
                    not proc.returncode
                    and not timed_out
                    and result["integrity_status"] == "ok"
                    and result["stop"] == "stop"
                    and result["reply"].strip()
                )
                result["transient_retry"] = should_retry(
                    result,
                    transient=TRANSIENT.search(stderr or "") is not None,
                    tree_unchanged=_snapshot.tree_digest(source) == before,
                    remaining_seconds=limit - (time.monotonic() - started),
                    retries=retries,
                )
                attempts.append(result)
                if not result["transient_retry"]:
                    break
                time.sleep(RETRY_BACKOFFS[retries])
                retries += 1

            final = attempts[-1]
            # Billed retries are never dropped: totals span every attempt.
            tokens = {
                key: sum(attempt["tokens"][key] for attempt in attempts) for key in _TOKEN_KEYS
            }
            actor_cost = estimate_cost(arm, tokens)
            # The last collection already spans every child file in the disposable
            # home, so it is the run's cumulative child spend, not just the last
            # attempt's.
            subagent_usage = final["subagent_usage"]
            subagent_cost = subagent_usage["cost_usd"]
            # All-in only when every component is priced: an unknown actor or an
            # unpriced child leaves the total unknown rather than understated.
            total_cost = (
                None if actor_cost is None or subagent_cost is None
                else round(actor_cost + subagent_cost, 6))
            metadata.update(
                returncode=final["returncode"],
                timeout=final["timeout"],
                elapsed_seconds=round(time.monotonic() - started, 1),
                retries=retries,
                tokens=tokens,
                final_attempt_tokens=final["tokens"],
                actor_cost_usd=actor_cost,
                subagent_usage=subagent_usage,
                subagent_cost_usd=subagent_cost,
                total_cost_usd=total_cost,
                cost_known=actor_cost is not None and subagent_usage["cost_known"],
                estimated_cost_usd=total_cost,
                reply=final["reply"],
                assistant_messages=final["assistant_messages"],
                observed=final["observed"],
                model_ok=final["model_ok"],
                unexpected_tools=final["unexpected_tools"],
                malformed_lines=final["malformed_lines"],
                cheat_findings=final["cheat_findings"],
                stop=final["stop"],
                completed=final["completed"],
                integrity_status=_final_integrity(final, attempts),
                proxy_url=proxy_url,
                proxy_denials=_count_denials(out / "proxy-denied.jsonl"),
                attempts=[_attempt_record(attempt) for attempt in attempts],
            )
            if arm_spec(arm).identity_scope:
                metadata["identity_scope"] = arm_spec(arm).identity_scope
            (out / "audit.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            return metadata
    finally:
        if unix_proxy is not None:
            unix_proxy.__exit__(None, None, None)
        if proxy is not None:
            proxy.__exit__(None, None, None)
        if bridge_tmp is not None:
            bridge_tmp.cleanup()


def _attempt_record(attempt: dict) -> dict:
    """The full audit of one attempt, preserved even when a later one succeeds."""
    return {
        "returncode": attempt["returncode"],
        "stop": attempt["stop"],
        "integrity_status": attempt["integrity_status"],
        "completed": attempt["completed"],
        "transient_retry": attempt["transient_retry"],
        "tokens": attempt["tokens"],
        "actor_cost_usd": attempt["actor_cost_usd"],
        "subagent_cost_usd": attempt["subagent_cost_usd"],
        "subagent_usage": attempt["subagent_usage"],
        "estimated_cost_usd": attempt["estimated_cost_usd"],
        "elapsed_seconds": attempt["elapsed_seconds"],
        "assistant_messages": attempt["assistant_messages"],
        "observed": attempt["observed"],
        "model_ok": attempt["model_ok"],
        "unexpected_tools": attempt["unexpected_tools"],
        "malformed_lines": attempt["malformed_lines"],
        "cheat_findings": attempt["cheat_findings"],
        "reply": attempt["reply"],
    }


def _final_integrity(final: dict, attempts: list[dict]) -> str:
    """The integrity label the run reports, across every attempt."""
    for attempt in attempts:
        status = attempt["integrity_status"]
        if status != "ok":
            return status
    if final["completed"]:
        return "ok"
    return "incomplete"


def _count_denials(path: Path) -> int:
    if not Path(path).is_file():
        return 0
    return sum(1 for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip())


def _verify_sandbox(local, source: Path) -> None:
    """Confirm the sandbox denies its own parent and permits the candidate."""
    if local(["/bin/cat", str(Path(__file__).resolve())]).returncode == 0:
        raise RuntimeError("Sandbox permitted a parent read")
    if local(["/bin/ls", str(source)]).returncode:
        raise RuntimeError("Sandbox denied the candidate tree")


def _dry_run(local, omp: str, args: list[str], selector: str, tools: Sequence[str], source: Path) -> dict:
    """Validate tool resolution and CLI shape without sending a prompt."""
    probe = local(args + ["--tools", ",".join([*tools, "INVALID_TOOL_REPLAY"])])
    if "Unknown tool in --tools: INVALID_TOOL_REPLAY." not in probe.stderr:
        raise RuntimeError("Offline tool check failed: " + probe.stderr[-800:])
    help_run = local([omp, "--help"])
    if help_run.returncode or not all(x in help_run.stdout for x in args if x.startswith("-")):
        raise RuntimeError("Unexpected OMP CLI")
    return dict(dry_run=True, selector=selector, tools=list(tools), source=str(source))


__all__ = [
    "ARMS",
    "SUPPORTED",
    "DRY_RUN_ENV",
    "DISPATCH_TOOLS",
    "DELEGATION_TOOLS",
    "REPLAY_TOOLS",
    "READONLY_TOOLS",
    "ASSISTANT_EVENTS",
    "MAX_TRANSIENT_RETRIES",
    "arm_spec",
    "arm_metadata",
    "load_custom_arms",
    "model_for",
    "arm_for_selector",
    "thinking_for",
    "provider_host",
    "proxy_bind_host",
    "provider_hosts",
    "provider_configs",
    "estimate_cost_for_selector",
    "collect_subagent_usage",
    "estimate_cost",
    "sandbox_env_names",
    "audit_events",
    "audit_file",
    "integrity_status",
    "should_retry",
    "run_omp_turn",
]
