"""``otto.tool_runner`` — run one declared pack tool, isolated (PK-7).

A pack ships runnable tools (``[[contributes.tools]]`` in ``pack.toml``), but
shipping one is not authority to run it. Execution is the **third decision** of
the pack contract (§1): installation authenticates bytes, selection activates
data, and execution needs a **named authority** plus a **tamper-before-execution
byte check** — for **every** origin (``wheel``, ``git``, ``local``). A wheel pin
alone is never execution authority, and ``bootstrap.py`` wires packs without ever
granting them.

The named authority is ``.otto/trust.toml``, read **only** from the immutable
Git object by :func:`otto.policies.read_source_trust` — never from the working
tree of the checkout asking, so a dirty tree or a moved ``origin/main`` cannot
grant itself the right to run code. A grant names the tool, its pack and origin,
the exact ``sha256`` of the pack bytes it approves, and the trusted executable
record to run; the runner re-hashes the pack's real bytes against that digest
immediately before spawning, so tampered bytes never reach a process.

The child is spawned from an explicit argv and an explicit **environment
allowlist**: an operation outside the tool's declared set, or a free-form ``--``
passthrough, is refused *before* anything is spawned; no token or credential in
Otto's own environment (and no venv re-entry variable) reaches the child; Otto's
venv is never mutated; and no ambient policy directory (for example a workspace
``.desloppify/``) is read — the tool runs only against the declared input root
and the declared output paths (pack contract §8).

Refusal site (pack contract §14): ``otto/tool_runner.py`` for ``untrusted-tool``
(no matching grant) and ``operation-not-declared`` (an argv outside the tool's
declared operations), plus ``untrusted-bytes`` for a byte check that fails.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping
import os
import re
import subprocess
import tomllib

from . import policies
from .outcomes import Refused
from .pack_manifest import pack_digest

__all__ = [
    "SITE",
    "TRUST_PATH",
    "DEFAULT_TRUST_REF",
    "ENV_ALLOWLIST",
    "ToolRefused",
    "ToolDecl",
    "ToolGrant",
    "TrustGrants",
    "declared_tools",
    "parse_trust",
    "load_trust",
    "child_environment",
    "pack_executable",
    "build_argv",
    "run_tool",
]

#: The one refusal site this module owns (pack contract §14).
SITE = "otto/tool_runner.py"

#: The ref-only trust grant, read at the immutable Git OID (pack contract §4).
TRUST_PATH = policies.DEFAULT_TRUST_PATH
DEFAULT_TRUST_REF = policies.DEFAULT_POLICY_REF

#: Refusal codes. The contract names the surfaces by phrase (``untrusted tool``,
#: ``operation not declared``); a code is one token, so the phrase lives in the
#: detail exactly as ``pack_manifest`` carries ``floating-ref``.
UNTRUSTED_TOOL = "untrusted-tool"
UNTRUSTED_BYTES = "untrusted-bytes"
OPERATION_NOT_DECLARED = "operation-not-declared"
UNKNOWN_TOOL = "unknown-tool"
AMBIGUOUS_TOOL = "ambiguous-tool"
DECLARATION = "tool-declaration"
ESCAPE = "escape"
TRUST = "trust"

#: The child's environment is an explicit **allowlist**. Nothing else crosses the
#: boundary, so no token, key or credential in Otto's own environment
#: (``GITHUB_TOKEN``, ``AWS_*``, ``SSH_AUTH_SOCK``, ...) and no variable that
#: re-enters Otto's own venv (``VIRTUAL_ENV``, ``PYTHONPATH``, ``PYTHONHOME``,
#: ``PIP_*``) reaches a pack tool.
ENV_ALLOWLIST = frozenset({
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LANGUAGE",
    "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_NUMERIC", "TZ", "TERM",
    "TMPDIR", "TMP", "TEMP",
})

TRUST_SCHEMA = 1
TRUST_TOP_LEVEL_KEYS = frozenset({"schema", "grant"})
GRANT_KEYS = frozenset({"tool", "pack", "origin", "sha256", "executable", "operations"})
GRANT_REQUIRED = ("tool", "pack", "origin", "sha256", "executable")
TOOL_KEYS = frozenset({"id", "operations"})

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class ToolRefused(Refused):
    """A refused tool execution, on the framework's one refusal channel.

    A ``Refused`` (and so a ``ValueError``) carrying a bare ``code`` from this
    module's vocabulary; the ``site`` extra names the contract's refusal site.
    """

    site = SITE

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code, detail, site=SITE)


@dataclass(frozen=True)
class ToolDecl:
    """A pack's declared ``[[contributes.tools]]`` entry — **data, never authority**.

    The declaration says what *may* be asked of the tool; it grants nothing.
    Execution additionally needs a matching :class:`ToolGrant` read from the
    ref-only trust file. ``pack`` is the declaring pack's id, so the grant is
    checked against the pack that actually ships the tool.
    """

    id: str
    operations: tuple[str, ...]
    pack: str = ""


@dataclass(frozen=True)
class ToolGrant:
    """One ``[[grant]]`` in ``.otto/trust.toml``: a named, byte-checked authority.

    ``sha256`` is the exact digest of the pack bytes this grant approves, so the
    grant authorizes *those* bytes and no others (``origin`` is recorded for the
    review, never for a shortcut: a ``wheel`` pin still needs this grant and the
    same byte check). ``operations`` narrows the grant when non-empty.
    """

    tool: str
    pack: str
    origin: str
    sha256: str
    executable: str
    operations: tuple[str, ...] = ()

    def approves(self, operation: str) -> bool:
        """Whether this grant covers ``operation`` (empty set = the declared set)."""
        return not self.operations or operation in self.operations


@dataclass(frozen=True)
class TrustGrants:
    """The read grant table, with the immutable Git OID it was read from."""

    commit: str
    grants: tuple[ToolGrant, ...] = ()

    def for_tool(self, tool: str) -> ToolGrant | None:
        """The grant naming ``tool``, or ``None`` (the tool is then untrusted)."""
        for grant in self.grants:
            if grant.tool == tool:
                return grant
        return None


def declared_tools(contributes: Mapping[str, Any] | None, *, pack: str = "") -> tuple[ToolDecl, ...]:
    """Read ``[[contributes.tools]]`` out of one pack manifest, as inert data."""
    entries = (contributes or {}).get("tools") or []
    if not isinstance(entries, list):
        raise ToolRefused(DECLARATION, "contributes.tools must be an array of tables")
    declarations = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ToolRefused(DECLARATION, "each contributes.tools entry must be a table")
        unknown = sorted(set(entry) - TOOL_KEYS)
        if unknown:
            raise ToolRefused(DECLARATION, f"unknown contributes.tools key: {unknown[0]}")
        tool_id = entry.get("id")
        if not isinstance(tool_id, str) or not _SLUG.fullmatch(tool_id):
            raise ToolRefused(DECLARATION, f"a tool id must be a lowercase kebab-case slug: {tool_id!r}")
        operations = entry.get("operations")
        if not isinstance(operations, list) or not operations:
            raise ToolRefused(DECLARATION, f"{tool_id}: operations must be a non-empty list")
        for operation in operations:
            if not isinstance(operation, str) or not _SLUG.fullmatch(operation):
                raise ToolRefused(
                    DECLARATION,
                    f"{tool_id}: an operation must be a lowercase kebab-case slug: {operation!r}")
        declarations.append(ToolDecl(tool_id, tuple(operations), pack))
    return tuple(declarations)


def parse_trust(data: Any, *, commit: str = "") -> TrustGrants:
    """Read a ``.otto/trust.toml`` grant file, refusing anything unknown.

    The schema is closed: an unknown top-level key, an unknown grant key or a
    malformed value is refused by name rather than ignored, so a grant that is
    not exactly what its author meant never silently widens execution.
    """
    if not isinstance(data, dict):
        raise ToolRefused(TRUST, "the trust grant must be a table")
    unknown = sorted(set(data) - TRUST_TOP_LEVEL_KEYS)
    if unknown:
        raise ToolRefused(TRUST, f"unknown trust.toml key: {unknown[0]}")
    if data.get("schema") != TRUST_SCHEMA:
        raise ToolRefused(TRUST, f"schema must be {TRUST_SCHEMA}: {data.get('schema')!r}")
    entries = data.get("grant")
    if not isinstance(entries, list):
        raise ToolRefused(TRUST, "trust.toml must carry a [[grant]] array (an empty one "
                                 "trusts nothing, and refuses every tool)")
    grants = tuple(_grant(entry, index) for index, entry in enumerate(entries))
    seen: set[str] = set()
    for grant in grants:
        if grant.tool in seen:
            raise ToolRefused(TRUST, f"duplicate trust grant for tool {grant.tool!r}")
        seen.add(grant.tool)
    return TrustGrants(commit, grants)


def _grant(entry: Any, index: int) -> ToolGrant:
    where = f"[[grant]] #{index + 1}"
    if not isinstance(entry, dict):
        raise ToolRefused(TRUST, f"{where} must be a table")
    unknown = sorted(set(entry) - GRANT_KEYS)
    if unknown:
        raise ToolRefused(TRUST, f"{where}: unknown key {unknown[0]}")
    missing = [key for key in GRANT_REQUIRED if key not in entry]
    if missing:
        raise ToolRefused(TRUST, f"{where}: missing key {missing[0]}")
    tool = _slug(entry["tool"], f"{where}: tool")
    pack = _slug(entry["pack"], f"{where}: pack")
    origin = entry["origin"]
    if origin not in ("wheel", "git", "local"):
        raise ToolRefused(TRUST, f"{where}: origin must be wheel, git or local: {origin!r}")
    digest = entry["sha256"]
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ToolRefused(TRUST, f"{where}: sha256 must be 64 lowercase hex characters")
    executable = entry["executable"]
    if (not isinstance(executable, str) or not executable.strip()
            or _CONTROL.search(executable)):
        raise ToolRefused(TRUST, f"{where}: executable must be a non-empty, control-free string")
    operations = entry.get("operations", [])
    if not isinstance(operations, list):
        raise ToolRefused(TRUST, f"{where}: operations must be a list when present")
    return ToolGrant(tool, pack, origin, digest, executable,
                     tuple(_slug(name, f"{where}: operation") for name in operations))


def _slug(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _SLUG.fullmatch(value):
        raise ToolRefused(TRUST, f"{label} must be a lowercase kebab-case slug: {value!r}")
    return value


def load_trust(source, *, repo=None, path: str = TRUST_PATH) -> TrustGrants:
    """Read and parse the trust grant, ref-only, from the immutable Git OID.

    The bytes come from :func:`otto.policies.read_source_trust`, which never
    consults the working tree; a missing or unreadable grant is a loud refusal,
    never an empty grant that would silently deny (or worse, silently allow).
    """
    try:
        text, commit = policies.read_source_trust(source, repo=repo, path=path)
    except policies.PolicyError as exc:
        raise ToolRefused(UNTRUSTED_TOOL, f"untrusted tool: {exc}") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ToolRefused(TRUST, f"trusted trust grant at {commit} is not valid TOML: {exc}") from exc
    return parse_trust(data, commit=commit)


def child_environment(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The child's environment: exactly the allowlist, nothing inherited.

    Built from scratch rather than copied and pruned, so a variable added to
    Otto's own environment later cannot leak into a pack tool by default.
    """
    source = os.environ if environ is None else environ
    return {name: source[name] for name in sorted(ENV_ALLOWLIST) if name in source}


def pack_executable(grant: ToolGrant, pack_root) -> str:
    """The granted executable, resolved against the **byte-checked** pack root.

    The digest check above hashes ``pack_root``, so a granted executable that
    names a *path* must resolve inside those same bytes — never against the
    workspace input root, whose same-named file the byte check never approved.
    Three cases, and only three: an **absolute** path is used exactly as given
    (a system interpreter is not pack content); a **bare** name — one with no
    path separator at all — is left for ``PATH`` lookup, because it names no
    pack-relative file; and a relative *path* (``tools/reconcile``, ``./x``)
    resolves under ``pack_root``. ``./x`` is a path, not a bare name:
    ``PurePosixPath("./x").parent`` normalizes away the ``./`` and would
    otherwise be mistaken for ``PATH`` lookup, running the workspace's
    same-named decoy instead of the bytes the check approved. A path that
    climbs out of ``pack_root`` is refused, since it would execute bytes the
    check approved only by trying to escape them.
    """
    executable = str(grant.executable)
    path = PurePosixPath(executable)
    bare = "/" not in executable and "\\" not in executable
    if path.is_absolute() or bare:
        return executable
    if ".." in path.parts:
        raise ToolRefused(
            ESCAPE,
            f"the grant's executable must stay inside the pack: {executable!r}")
    return str(Path(pack_root) / path)


def build_argv(grant: ToolGrant, operation: str, *, root: str,
               outputs: Iterable[str] = (), executable: str | None = None
               ) -> tuple[str, ...]:
    """The one argv shape a tool runs: the trusted executable, the operation, the
    declared input root and the declared output paths — and nothing else.

    ``executable`` overrides the grant's own string with the already-resolved
    path :func:`pack_executable` returns, so the program executed is the one the
    byte check approved; without it the grant's executable is used verbatim.
    """
    argv = [executable if executable is not None else grant.executable,
            operation, "--root", str(root)]
    for output in outputs:
        argv += ["--out", str(output)]
    return tuple(argv)


def declared_path(workspace, value, label: str) -> str:
    """Bind a caller-supplied input root or output to a workspace-relative path.

    An absolute path, a ``..`` segment or an empty value is refused, so a run
    can only ever touch the workspace it declared; ``.`` is the workspace root.
    """
    if not str(value).strip():
        raise ToolRefused(ESCAPE, f"{label} must not be empty")
    posix = PurePosixPath(str(value))
    if posix.is_absolute() or ".." in posix.parts:
        raise ToolRefused(ESCAPE, f"{label} must stay inside the workspace: {value!r}")
    return posix.as_posix()


def _run_process(argv: tuple[str, ...], *, env: Mapping[str, str], cwd: str) -> int:
    """The one place a pack process is created. ``argv`` is a list, never a shell."""
    return subprocess.Popen(list(argv), env=dict(env), cwd=cwd).wait()


def run_tool(tool: str, operation: str, *, declared: ToolDecl, pack_root,
             workspace, root: str = ".", outputs: Iterable[str] = (),
             trust_ref: str = DEFAULT_TRUST_REF, environ: Mapping[str, str] | None = None,
             admission: Iterable[Any] = (), spawn=None) -> int:
    """Run ``operation`` of ``tool`` in isolation; return the child's exit status.

    Every check happens **before** ``spawn`` is reached: the pack must be
    **admitted** by this host (``admission`` — the refusals
    :func:`otto.pack_manifest.admit` returns, the *same* predicate the selection
    reader consults, so a reader and a runner never disagree), the tool must be
    declared, the operation must be in the declared set (and in any narrowing the
    grant names), a matching ref-only grant must exist, and the pack's real bytes
    must hash to the digest that grant approved. ``spawn`` defaults to
    :func:`_run_process` (``subprocess.Popen``) and is injectable so tests can
    verify the argv and environment without executing anything.
    """
    refusals = tuple(admission)
    if refusals:
        raise ToolRefused(refusals[0].code, refusals[0].detail)
    if declared.id != tool:
        raise ToolRefused(DECLARATION, f"declaration is for {declared.id!r}, not {tool!r}")
    if operation not in declared.operations:
        raise ToolRefused(
            OPERATION_NOT_DECLARED,
            f"operation not declared: {operation!r} is not one of "
            f"{list(declared.operations)} for tool {tool!r}")
    grants = load_trust(trust_ref, repo=workspace)
    grant = grants.for_tool(tool)
    if grant is None:
        raise ToolRefused(
            UNTRUSTED_TOOL,
            f"untrusted tool: no .otto/trust.toml grant for {tool!r} at {grants.commit}")
    if declared.pack and grant.pack != declared.pack:
        raise ToolRefused(
            UNTRUSTED_TOOL,
            f"untrusted tool: the grant for {tool!r} names pack {grant.pack!r}, "
            f"not {declared.pack!r}")
    if not grant.approves(operation):
        raise ToolRefused(
            OPERATION_NOT_DECLARED,
            f"operation not declared: the grant for {tool!r} approves "
            f"{list(grant.operations)}, not {operation!r}")
    actual = pack_digest(pack_root)
    if actual != grant.sha256:
        raise ToolRefused(
            UNTRUSTED_BYTES,
            f"untrusted bytes: {declared.pack or tool} hashes to {actual}, "
            f"but the grant approves {grant.sha256}")
    declared_root = declared_path(workspace, root, "root")
    declared_outputs = tuple(declared_path(workspace, output, "output") for output in outputs)
    argv = build_argv(grant, operation, root=declared_root, outputs=declared_outputs,
                      executable=pack_executable(grant, pack_root))
    runtime = _run_process if spawn is None else spawn
    return runtime(argv, env=child_environment(environ), cwd=str(Path(workspace) / declared_root))
