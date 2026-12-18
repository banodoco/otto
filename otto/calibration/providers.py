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
from otto.calibration.proxy import AllowlistProxy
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
        "cost": {"input": 1.0, "output": 5.0, "cacheRead": 0.1, "cacheWrite": 1.25},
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
        "cost": {"input": 3.0, "output": 15.0, "cacheRead": 0.3, "cacheWrite": 3.75},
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

TARGETS = ("read", "grep", "glob", "edit", "write")
FILE_TOOLS = TARGETS + ("ast_edit",)
DISPATCH_TOOLS = FILE_TOOLS + ("bash",)
REPLAY_TOOLS = FILE_TOOLS
READONLY_TOOLS = ("read", "grep", "glob")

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


def _yml_block(provider: str) -> str:
    text = _read_text(_models_yml_path())
    match = re.search(rf"(?ms)^  {re.escape(provider)}:\s*\n.*?(?=^  [^ \n]|\Z)", text)
    return match.group(0) if match else ""


def _yml_base_url(provider: str) -> str:
    match = re.search(r"(?m)^    baseUrl: (\S+)\s*$", _yml_block(provider))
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


def _aws_sigv4() -> bool:
    if os.environ.get("REPLAY_AWS_SIGV4") == "1":
        return True
    if _aws_bearer():
        return False
    return any(all(os.environ.get(name) for name in group) for group in SIGV4_SOURCES)


def _aws_forward(mounted: Sequence[Path] = ()) -> dict[str, str]:
    _reject_file_credentials(mounted)
    env = {name: os.environ[name] for name in AWS_ENV if os.environ.get(name)}
    env["AWS_REGION"] = env.get("AWS_REGION", "") or "us-east-1"
    env.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    # Never let the SDK fall back to the link-local metadata service.
    env["AWS_EC2_METADATA_DISABLED"] = "true"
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
        key = os.environ.get("REPLAY_MODAL_API_KEY", "")
        if not key:
            raise RuntimeError(f"No {arm} credential. Set REPLAY_MODAL_API_KEY.")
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


def estimate_cost(arm: str, tokens: dict) -> float | None:
    """Cost in USD, or ``None`` when the arm's pricing is unknown.

    ``None`` — never ``0.0`` — so a caller can tell "free" from "unpriced".
    """
    cost = arm_spec(arm).cost
    if not cost:
        return None
    return (
        tokens.get("input", 0) * cost.get("input", 0)
        + tokens.get("output", 0) * cost.get("output", 0)
        + tokens.get("cacheRead", 0) * cost.get("cacheRead", 0)
        + tokens.get("cacheWrite", 0) * cost.get("cacheWrite", 0)
    ) / 1_000_000


def _provider_api_key(arm: str) -> str:
    spec = arm_spec(arm)
    if spec.auth == "vertex":
        return "<authenticated>"
    if spec.auth == "bedrock" and _aws_sigv4():
        return "<authenticated>"
    return "REPLAY_PROVIDER_KEY"


def provider_config(arm: str, *, live: bool = True) -> str:
    """Render the ``models.yml`` for one arm. A dry run never names a real key."""
    spec = arm_spec(arm)
    provider, model = model_for(arm)
    lines = [
        "providers:",
        f"  {provider}:",
        f"    baseUrl: {_base_url(arm)}",
        f"    api: {spec.api}",
        f"    apiKey: {_provider_api_key(arm)}",
        "    models:",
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
        compat = spec.compat
        lines += [
            "        compat:",
            "          supportsDeveloperRole: "
            + ("true" if compat.get("supportsDeveloperRole") else "false"),
            "          supportsReasoningEffort: "
            + ("true" if compat.get("supportsReasoningEffort") else "false"),
        ]
        if compat.get("reasoningContentField"):
            lines.append(f"          reasoningContentField: {compat['reasoningContentField']}")
    return "\n".join(lines) + "\n"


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


def _tool_names(mode: str, readonly: bool) -> tuple[str, ...]:
    if readonly:
        return READONLY_TOOLS
    return DISPATCH_TOOLS if mode == "dispatch" else REPLAY_TOOLS


def _omp_args(omp: str, source: Path, selector: str, thinking: str, tools: Sequence[str],
              timeout: int, *, mode: str, rules_enabled: bool) -> list[str]:
    args = [
        omp, "-p", "--mode", "json", "--cwd", str(source),
        "--model", selector, "--smol", selector, "--slow", selector, "--plan", selector,
        "--thinking", thinking, "--no-prewalk", "--no-title", "--no-extensions",
        "--no-lsp", "--no-pty", "--tools", ",".join(tools),
        "--approval-mode", "write", "--max-time", f"{timeout}s",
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
) -> dict:
    """Run exactly one OMP turn behind an enforced sandbox.

    ``mode="dispatch"`` grants bash plus the file tools with repository rules on
    and one persistent turn; ``mode="replay"`` grants the file tools only, with
    ``--no-rules --no-skills --no-session``.

    Every attempt is audited separately and preserved in ``attempts``. Only a
    transient fault on a violation-free turn is retried, and only while the tree
    is untouched and the budget remains; tokens and cost span every attempt.
    """
    if mode not in ("dispatch", "replay"):
        raise ValueError(f"Unknown actor mode: {mode!r}")
    source = Path(source).resolve(strict=True)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if live and out.is_relative_to(source):
        raise ValueError("Worker evidence must be outside the candidate tree")

    selector = "/".join(model_for(arm))
    thinking = thinking_for(arm)
    tools = _tool_names(mode, readonly)
    allowed_hosts = {provider_host(arm)}
    started = time.monotonic()
    limit = timeout

    proxy: AllowlistProxy | None = None
    try:
        if live and proxy_url is None:
            proxy = AllowlistProxy(
                allowed_hosts, out / "proxy-denied.jsonl", bind_host=proxy_bind_host()
            )
            proxy.__enter__()
            proxy_url = proxy.url

        with tempfile.TemporaryDirectory(prefix="otto-calibration-") as tmp:
            home = Path(tmp).resolve()
            agent = home / ".omp/agent"
            agent.mkdir(parents=True)
            (agent / "config.yml").write_text(CONFIG.format(model=selector), encoding="utf-8")
            (agent / "models.yml").write_text(provider_config(arm, live=live), encoding="utf-8")

            docker = sys.platform == "linux" and _docker_image()
            omp = "omp" if docker else (shutil.which("omp") or str(Path.home() / ".bun/bin/omp"))
            env = dict(
                HOME=str(home),
                TMPDIR=str(home) + "/",
                PI_CODING_AGENT_DIR=str(agent),
                PATH=_data_dir(Path.home()),
                LANG="en_US.UTF-8",
                NO_COLOR="1",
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

            guard, container = _sandbox.actor_sandbox(
                home,
                source,
                live=live,
                mode=mode,
                proxy_port=_proxy_port(proxy, proxy_url) if live else None,
                extra_env_names=sandbox_env_names(arm, live),
            )
            docker_cli = "docker" if container else None
            args = _omp_args(
                omp, source, selector, thinking, tools, timeout, mode=mode, rules_enabled=rules_enabled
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
            env.update(_sandbox_env(arm, True, mounted=(home,)))
            metadata = {
                "arm": arm,
                "selector": selector,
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
                    tempfile.TemporaryFile(mode="w+", errors="replace", dir=out) as events,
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
                result.update(
                    returncode=proc.returncode,
                    timeout=timed_out,
                    elapsed_seconds=round(time.monotonic() - attempt_start, 1),
                    integrity_status=integrity_status(result),
                    estimated_cost_usd=estimate_cost(arm, result["tokens"]),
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
            metadata.update(
                returncode=final["returncode"],
                timeout=final["timeout"],
                elapsed_seconds=round(time.monotonic() - started, 1),
                retries=retries,
                tokens=tokens,
                final_attempt_tokens=final["tokens"],
                estimated_cost_usd=estimate_cost(arm, tokens),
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
        if proxy is not None:
            proxy.__exit__(None, None, None)


def _attempt_record(attempt: dict) -> dict:
    """The full audit of one attempt, preserved even when a later one succeeds."""
    return {
        "returncode": attempt["returncode"],
        "stop": attempt["stop"],
        "integrity_status": attempt["integrity_status"],
        "completed": attempt["completed"],
        "transient_retry": attempt["transient_retry"],
        "tokens": attempt["tokens"],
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
    "PROXY_ENV",
    "FILE_TOOLS",
    "DISPATCH_TOOLS",
    "REPLAY_TOOLS",
    "READONLY_TOOLS",
    "MAX_TRANSIENT_RETRIES",
    "arm_spec",
    "arm_metadata",
    "load_custom_arms",
    "model_for",
    "thinking_for",
    "provider_host",
    "proxy_bind_host",
    "provider_config",
    "credential",
    "estimate_cost",
    "sandbox_env_names",
    "audit_events",
    "audit_file",
    "integrity_status",
    "should_retry",
    "run_omp_turn",
]
