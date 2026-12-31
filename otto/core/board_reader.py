"""The board reader/transport protocol: the read half of the board pack.

P3-F1g lifted the read/transport protocol out of the ``boards`` pack into
``core``.  The ``boards`` pack (its read/watch/journal paths), the ``delivery``
pack (``delivery_guards`` and ``dispatch_ports``) and the runtime read the same
primitives, so philosophy §2 gives them one home in ``core`` -- the leaf a pack
must not reach sideways into a sibling pack for.  The ``gh`` transport stays
behind :class:`ConditionalBoardReader`; nothing here imports the wider ``otto``
package, so every stratum can reach it.

Read is read-only transport: it returns classified comments and a proposed scan
position, and never acknowledges delivery or mutates an accepted cursor.  The
write transport (``post_message``, its effect) lives in the engine; the durable
per-recipient journal and watch loop stay in the ``boards`` pack.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .board_receipts import BoardCommentLocation, BoardReceiptPolicy, receipt_policy_for_read
from .trusted_receipts import ReceiptStoreUnavailableError, ReceiptUnavailableError
from .board_codec import (
    BoardFormatError,
    BoardMessage,
    _HEADER_FIELD_NAMES,
    _validate_header_value,
    parse_message,
    validate_body_form,
)
from .board_vocabulary import (
    ACTIONABLE, INFORMATIONAL, FILTERED_WRONG_RECIPIENT, FILTERED_WRONG_RUN,
    FILTERED_MALFORMED, FILTERED_UNBOUND_SESSION, FILTERED_UNTRUSTED_AUTHOR,
    FILTERED_BROADCAST, FILTERED_UNKNOWN_TYPE, EDIT_CONFLICT, UNVERIFIED_ORIGINAL,
    LOGICAL_CONFLICT, DUPLICATE_LOGICAL, _NON_AUTHORITATIVE, INTERRUPT_TYPES,
)


# --- Board codec: canonical markers and the continuation/segment grammar ---
# One owner for the wire grammar a board message carries beyond its header:
# the ``message_id`` envelope marker, the reserved successor marker, and the
# ``otto-board-continuation`` line linking one board's segments. The write
# path (``post_message``) and every read/watch/journal/send caller import
# these rather than re-deriving the strings or re-parsing the line.

MESSAGE_ID_MARKER = "message_id: "
SUCCESSOR_MARKER_PREFIX = "otto-board-successor: "

_CONTINUATION = re.compile(
    r"^otto-board-continuation:[ \t]+(successor|predecessor)=(\S+)[ \t]+"
    r"board=(\S+)[ \t]+run=(\S+)[ \t]*$", re.MULTILINE)
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")


def message_marker(message: "BoardMessage | str") -> str:
    """The canonical envelope marker naming one message's stable id.

    ``message`` is a :class:`BoardMessage` or the bare id; the one marker
    grammar is ``message_id: <id>``.
    """
    message_id = message.message_id if isinstance(message, BoardMessage) else message
    _validate_header_value("message id", message_id)
    return MESSAGE_ID_MARKER + message_id


def is_successor_marker(marker) -> bool:
    """Whether ``marker`` is the reserved continuation (successor) marker."""
    return isinstance(marker, str) and marker.startswith(SUCCESSOR_MARKER_PREFIX)


def segment_key(repository: str, issue: int) -> str:
    """The stable ``owner/name#issue`` key naming one board segment."""
    return f"{repository}#{issue}"


def successor_marker(repository: str, issue: int) -> str:
    """One reserved marker per predecessor, even for a conflicting caller."""
    return SUCCESSOR_MARKER_PREFIX + segment_key(repository, issue)


def continuation_line(field: str, *, key: str, board: str, run: str) -> str:
    """Render one continuation marker line; :func:`continuation_link` parses it."""
    if field not in ("successor", "predecessor"):
        raise ValueError("continuation field must be successor or predecessor")
    return f"otto-board-continuation: {field}={key} board={board} run={run}"


def continuation_link(body, field: str):
    """Parse one exact successor/predecessor marker line, or None."""
    if not isinstance(body, str):
        return None
    found = None
    for line in body.splitlines():
        if not line.startswith("otto-board-continuation:"):
            continue
        match = _CONTINUATION.fullmatch(line)
        if match is None:
            raise BoardReadError("board issue carries a malformed continuation marker")
        if match.group(1) != field:
            continue
        if found is not None:
            raise BoardReadError("board issue carries duplicate continuation markers")
        target = match.group(2)
        repo, sep, number = target.partition("#")
        if (not sep or not _REPOSITORY.fullmatch(repo) or not number.isdigit()
                or int(number) < 1):
            raise BoardReadError(f"unverifiable continuation target {target!r}")
        found = {"repository": repo, "issue": int(number),
                 "board": match.group(3), "run": match.group(4)}
    return found


# --- Read/watch transport -------------------------------------------------
# HB-2a (evidence/hb-1.md sections 5.2 and 5.4). Read is read-only transport:
# it returns classified comments and a proposed scan position, and never
# acknowledges delivery or mutates an accepted cursor. Watch combines the
# same reader with a durable per-recipient journal and a caller-supplied
# adapter seam; no host adapter ships here (HB-3 owns that).

COMMENTS_CAP = 2500
_INFORMATIONAL_TYPES = frozenset({"STATUS", "ACK", "INTERVENTION"})
# OTTO-WR-4: a NACK rejects a DECISION and is wake-worthy; an ACK only
# acknowledges receipt and is not.
_DEFAULT_ACTIONABLE_TYPES = frozenset({"REQUEST", "DECISION", "DONE", "BLOCKED", "NACK"})
_PAGE_SIZE = 100
MAX_SEGMENTS = 100


# --- Opus 5.5 invariant 2: recipient liveness, post-time drift, interrupt gate ---
# A post is always delivered; these seams decide only whether the *same* act may
# also wake the recipient, and refuse a speculative wake when the reader could
# not reach the recipient's controller. Pure over their inputs: no store, no
# timer, no network. A relay or the `otto board post` verb supplies the live
# observation and acts on the returned reason.

#: The one state meaning the controller was unreachable when the state was read.
UNKNOWN = "UNKNOWN"
#: The states in which a recipient is live and may be woken.
LIVE_STATES = frozenset({"running", "active"})
#: ``INTERRUPT_TYPES`` is the shared vocabulary in :mod:`otto.core.board_vocabulary`;
#: ``correspondence`` and ``comms_inbox`` import it rather than re-declaring a
#: drifting subset.
#: The default promotion window and cap: at most this many `--interrupt` promotions
#: per recipient per window, so a promoted post can never become an off-cron loop.
INTERRUPT_WINDOW_SECONDS = 3600.0
INTERRUPT_CAP = 3


def _age(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m"
    return f"{int(seconds // 3600)}h"


@dataclass(frozen=True)
class RecipientState:
    """A recipient's live wake state, with the age of an ``UNKNOWN`` observation.

    ``UNKNOWN`` means the controller was unreachable when the state was read, not
    that the recipient is stopped: a post is always delivered, and the recipient
    still sees it on its next natural turn.
    """

    state: str
    age_seconds: float | None = None
    detail: str = ""

    @property
    def label(self) -> str:
        if self.state == UNKNOWN and self.age_seconds is not None:
            return f"{UNKNOWN} @{_age(self.age_seconds)}"
        return self.state

    @property
    def live(self) -> bool:
        return self.state.lower() in LIVE_STATES


def recipient_state(state: str | None, *, age_seconds: float | None = None,
                    detail: str = "") -> RecipientState:
    """Normalize a read recipient state; a missing one is ``UNKNOWN``, never live."""
    if not isinstance(state, str) or not state.strip():
        return RecipientState(UNKNOWN, age_seconds, detail)
    return RecipientState(state.strip(), age_seconds, detail)


def wake_decision(recipient: RecipientState) -> tuple[bool, str]:
    """Whether a delivered post may also wake its recipient, with the reason.

    ``UNKNOWN`` (controller unreachable) posts normally and NEVER speculatively
    wakes or boots: a speculative boot could double-run a live job. The reason
    is one line, so a caller can print it verbatim as the explicit warning.
    """
    if recipient.state == UNKNOWN:
        return False, (f"recipient state {recipient.label}: post delivered, "
                       "no speculative wake")
    if recipient.live:
        return True, f"recipient state {recipient.label} is live"
    return False, f"recipient state {recipient.label} is not wakeable"


def drift_warning(snapshot: RecipientState, live: RecipientState) -> str | None:
    """Warn when the live state at post time drifted from the Turn-1 snapshot.

    ``None`` when the two agree, or when the snapshot was already ``UNKNOWN`` (a
    snapshot that never saw a live state cannot drift); otherwise a one-line
    warning naming both, so a post is never silently sent on a stale view.
    """
    if snapshot.state == live.state or snapshot.state == UNKNOWN:
        return None
    return (f"recipient state drifted since the Turn-1 brief: was {snapshot.label}, "
            f"now {live.label}")


def interrupt_gate(message_type: str, *, interrupt: bool, reason: str | None,
                   recent: int = 0, window_seconds: float = INTERRUPT_WINDOW_SECONDS,
                   cap: int = INTERRUPT_CAP) -> str | None:
    """The refusal for an ``--interrupt`` promotion, or ``None`` when allowed.

    ``--interrupt`` promotes a non-interrupt type (``STATUS``, ``ACK``) so it
    wakes its recipient, but only with a nonempty ``--reason`` and within the
    rate cap: at most ``cap`` promotions per ``window_seconds`` per recipient.
    A type that already interrupts is unchanged whatever the flags say.
    """
    if not interrupt or message_type in INTERRUPT_TYPES:
        return None
    if not isinstance(reason, str) or not reason.strip():
        return ("--interrupt of a non-interrupt type needs --reason: a promoted "
                f"{message_type} must say why it wakes its recipient")
    if recent >= cap:
        return (f"--interrupt rate cap reached ({recent}/{cap} in "
                f"{int(window_seconds // 60)}m): a promoted {message_type} waits "
                "for the recipient's next turn")
    return None


class BoardReadError(ValueError):
    """A board observation is incomplete or unverifiable; never an empty board."""


class BoardReceiptReadError(BoardReadError):
    """Receipt evidence is temporarily unavailable. Retry with the cursor held."""


@dataclass(frozen=True)
class FetchResult:
    status: int
    etag: str | None
    payload: object = None


Transport = Callable[[str, "str | None"], FetchResult]


def _gh_transport(endpoint: str, etag: str | None) -> FetchResult:
    """One authenticated conditional GET through the `gh` CLI.

    This scoped path exists because the endpoint-only cache in `otto/gh.py`
    (absent on this base, and not scoped to a credential context where it
    exists) cannot provide the isolation section 5.4 requires; HB-2a supplies
    the scoped wrapper here rather than importing that cache. `gh` exits 1
    on a 304, so the status line, not the exit code, decides.
    """
    command = ["gh", "api", "--hostname", "github.com", "--include",
               "-H", "Accept: application/vnd.github+json"]
    if etag:
        command += ["-H", f"If-None-Match: {etag}"]
    command.append(endpoint)
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                timeout=60, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise BoardReadError(f"gh api GET {endpoint} could not complete") from exc
    parts = re.split(r"\r?\n\r?\n", result.stdout or "", maxsplit=1)
    head, body = parts[0], parts[1] if len(parts) > 1 else ""
    lines = head.splitlines()
    match = re.match(r"HTTP/\S+\s+(\d{3})", lines[0]) if lines else None
    status = int(match.group(1)) if match else None
    response_etag = None
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep and name.strip().lower() == "etag":
            response_etag = value.strip()
    if status == 304:
        return FetchResult(304, response_etag or etag, None)
    if status != 200 or result.returncode:
        raise BoardReadError(f"gh api GET {endpoint} failed (exit {result.returncode or 1})")
    try:
        return FetchResult(200, response_etag, json.loads(body))
    except ValueError as exc:
        raise BoardReadError(f"gh api GET {endpoint} returned invalid JSON") from exc


def _raw_token() -> str:
    """The raw GitHub token this host holds, or "".

    A raw ``GH_TOKEN``/``GITHUB_TOKEN`` wins; else the ``gh`` CLI's own stored
    login is asked for. A GitHub App broker host holds no raw token and refuses
    ``gh auth token`` (exit 4) by design, so an empty answer here is not yet a
    missing credential: `_gh_cli_scope` asks the CLI itself, read-only.
    """
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token:
        return token
    try:
        result = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                capture_output=True,
                                encoding="utf-8", timeout=15, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return ""
    return (result.stdout or "").strip() if result.returncode == 0 else ""


def _gh_cli_scope(*, repository: str | None = None,
                  cwd: Path | str | None = None) -> str | None:
    """A cache scope for a host whose own ``gh`` CLI is the credential, or None.

    The read transport is already a read-only ``gh api`` GET, so a host whose
    ``gh`` answers one authenticated GET can read a board even when it holds no
    raw token and refuses ``gh auth token`` — exactly a GitHub App broker host,
    whose installed wrapper mints a short-lived installation token per call.

    The probe is one strict GET of an endpoint only an authenticated
    installation may read, so a missing ``gh``, the broker's refusal (exit 4),
    any other non-zero exit or unparseable output all leave the context
    unresolved and a genuinely unauthenticated host still fails closed. When
    ``cwd`` is an existing directory (such as a workspace checkout passed via
    ``--root``), the probe runs there so a repository-scoped broker wrapper can
    resolve ``origin`` even when the caller's own cwd is outside a git tree;
    if that still fails and a valid ``owner/name`` ``repository`` is known,
    one broker-scoped ``gh -R <repository> api`` retry of the same endpoint is
    attempted (which an unauthenticated ``gh`` still refuses). The scope is a
    stable label, never a token: one host holds one installation credential,
    and the cache key already names the exact endpoint, so there is nothing
    else to keep apart.
    """
    run_kwargs = {}
    if cwd is not None:
        cwd_path = Path(cwd)
        if cwd_path.is_dir():
            run_kwargs["cwd"] = str(cwd_path)

    def _probe(command: list[str]) -> str | None:
        try:
            result = subprocess.run(command, capture_output=True,
                                    encoding="utf-8", timeout=45, check=False,
                                    **run_kwargs)
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            return None
        if result.returncode:
            return None
        try:
            payload = json.loads(result.stdout or "")
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        return "ctx-gh-cli"

    scope = _probe(["gh", "api", "--hostname", "github.com",
                    "/installation/repositories"])
    if scope is not None:
        return scope
    if isinstance(repository, str) and _REPOSITORY.fullmatch(repository):
        return _probe(["gh", "-R", repository, "api", "--hostname", "github.com",
                       "/installation/repositories"])
    return None


def board_credential_scope(*, repository: str | None = None,
                           cwd: Path | str | None = None) -> str:
    """Fingerprint of the credential context, used only to scope the cache.

    The token itself is never stored or printed. A changed account gets a
    different scope, so a previous account's cached body is never reused. With
    no raw token held, the host's own read-only ``gh`` CLI supplies the context
    (`_gh_cli_scope`); when neither exists this refuses rather than risk
    sharing a cache scope with whatever account wrote the cached body.
    """
    token = _raw_token()
    if not token:
        scope = _gh_cli_scope(repository=repository, cwd=cwd)
        if scope is None:
            raise BoardReadError("cannot establish the GitHub credential context for board reads")
        return scope
    return "ctx-" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


class ConditionalBoardReader:
    """Scoped conditional-GET reader: a per-invocation memo plus a scoped cache.

    Each exact endpoint/page is cached under `(scope, endpoint)`. A 304 is
    usable only with a valid matching cached body. Within one command each
    endpoint is requested once. Failure is visible, never an empty board.
    An optional `coordinator` (see otto/shared_reads.py) coalesces equal reads
    across readers and orders them against invalidations. When one is present
    it *is* the shared memo: the reader keeps no separate copy, so a signed
    invalidation or a sweep from any reader sharing it is observed by every
    one of them. Without one, each reader keeps only its own memo and cache.
    """

    def __init__(self, transport: Transport, *, scope: str,
                 cache_dir: Path | None = None, coordinator=None):
        if not isinstance(scope, str) or not scope:
            raise BoardReadError("board reader needs a nonempty credential scope")
        self._transport = transport
        self.scope = scope
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._coordinator = coordinator
        self._memo: dict[str, object] = {}
        self._stats = {"requests": 0, "cache_hits": 0, "cache_misses": 0}

    @property
    def stats(self) -> dict[str, int]:
        return dict(self._stats)

    @property
    def coordinator(self):
        """The shared read coordinator in front of this reader, or None."""
        return self._coordinator

    def _cache_path(self, endpoint: str) -> Path:
        key = hashlib.sha256(
            f"github.com/vnd.github+json\0{self.scope}\0{endpoint}".encode("utf-8")
        ).hexdigest()
        return self.cache_dir / (key + ".json")  # type: ignore[operator]

    def _load_cached(self, endpoint: str):
        if self.cache_dir is None:
            return None
        try:
            entry = json.loads(self._cache_path(endpoint).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (not isinstance(entry, dict) or entry.get("scope") != self.scope
                or entry.get("endpoint") != endpoint
                or not isinstance(entry.get("etag"), str) or not entry["etag"]
                or "body" not in entry):
            return None
        return entry

    def _store_cached(self, endpoint: str, etag: str, body) -> None:
        if self.cache_dir is None:
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self.cache_dir, prefix=".tmp-",
                                                 suffix=".json")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as stream:
                    json.dump({"scope": self.scope, "endpoint": endpoint,
                               "etag": etag, "body": body}, stream)
                os.replace(temporary, self._cache_path(endpoint))
            except BaseException:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except OSError:
            return  # An unwritable cache only costs the next request.

    def invalidate_endpoint(self, endpoint: str) -> int:
        """Revalidate this exact request on the next read, never reuse it.

        With a coordinator this is the signed-event path: the read the event
        names is refetched instead of served. Without one, the scoped ETag
        cache still revalidates the body conditionally.
        """
        self._memo.pop(endpoint, None)
        if self._coordinator is None:
            return 0
        return self._coordinator.invalidate(self.scope, endpoint)

    def forget_observed(self) -> None:
        """End this command's memo so the next read is a fresh observation.

        A long-lived reader serving repeated polls (see otto/shared_reads.py)
        must not let one poll's memoized page hide a later change. The scoped
        ETag cache still revalidates conditionally, so the fresh observation
        costs one conditional GET per page rather than a body download. With a
        coordinator there is no reader-local memo to end; freshness is driven
        entirely by that reader's invalidation and sweep (see ``get_json``).
        """
        self._memo.clear()

    def get_json(self, endpoint: str):
        """GET one exact endpoint as parsed JSON, memoized for this reader.

        A coordinator, when configured, performs one upstream fetch for all
        simultaneous equal requests and rejects a response superseded by an
        invalidation. It is also the *only* memo the reader keeps: routing
        every read through it (rather than a reader-local copy) is what lets a
        signed invalidation or a sweep from one reader reach every sibling
        reader that shares the coordinator, instead of each serving a page
        another reader had already superseded.
        """
        if self._coordinator is not None:
            return self._coordinator.read(
                self.scope, endpoint, lambda _generation: self._fetch(endpoint))
        if endpoint in self._memo:
            return self._memo[endpoint]
        payload = self._fetch(endpoint)
        self._memo[endpoint] = payload
        return payload

    def _fetch(self, endpoint: str):
        """One conditional GET, revalidated against this scope's cached body."""
        cached = self._load_cached(endpoint)
        etag = cached["etag"] if cached else None
        self._stats["requests"] += 1
        result = self._transport(endpoint, etag)
        if result.status == 304:
            # If-None-Match uses weak comparison: ignore only the W/ prefix,
            # preserving the opaque validator and the original request header.
            if cached is None or (result.etag is not None
                    and result.etag.removeprefix("W/") != cached["etag"].removeprefix("W/")):
                raise BoardReadError(
                    f"board GET {endpoint} returned 304 without a matching cached body")
            self._stats["cache_hits"] += 1
            payload = cached["body"]
        elif result.status == 200:
            self._stats["cache_misses"] += 1
            payload = result.payload
            if result.etag:
                self._store_cached(endpoint, result.etag, payload)
        else:
            raise BoardReadError(f"board GET {endpoint} failed ({result.status})")
        return payload

    def get_issue(self, repository: str, number: int) -> dict:
        payload = self.get_json(f"/repos/{repository}/issues/{number}")
        repo_url = payload.get("repository_url") if isinstance(payload, dict) else None
        if (not isinstance(payload, dict) or type(payload.get("number")) is not int
                or payload["number"] != number
                or ("repository_url" in payload and (
                    not isinstance(repo_url, str)
                    or repo_url.lower() != f"https://api.github.com/repos/{repository}".lower()))):
            raise BoardReadError(f"board issue {repository}#{number} returned a malformed issue")
        return payload

    def get_repository_id(self, repository: str) -> int:
        payload = self.get_json(f"/repos/{repository}")
        if (not isinstance(payload, dict) or type(payload.get("id")) is not int
                or payload["id"] < 1 or not isinstance(payload.get("full_name"), str)
                or payload["full_name"].casefold() != repository.casefold()):
            raise BoardReadError(f"board repository {repository} returned a malformed identity")
        return payload["id"]

    def get_comments_page(self, repository: str, number: int, page: int) -> list:
        endpoint = (f"/repos/{repository}/issues/{number}/comments"
                    f"?per_page={_PAGE_SIZE}&page={page}")
        payload = self.get_json(endpoint)
        if not isinstance(payload, list) or len(payload) > _PAGE_SIZE:
            raise BoardReadError(f"board comments page {endpoint} is malformed")
        return payload


def default_board_reader(cache_dir: Path | None = None, scope: str | None = None,
                         coordinator=None, *, repository: str | None = None,
                         cwd: Path | str | None = None) -> ConditionalBoardReader:
    """The `gh`-backed reader, scoped to the current credential context.

    Pass a `coordinator` (otto/shared_reads.py) to share and order these
    reads across sessions on one account.
    """
    if cache_dir is None and os.environ.get("OTTO_BOARD_CACHE", "1") != "0":
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(
            os.path.expanduser("~"), ".cache")
        cache_dir = Path(base) / "otto" / "board-read"
    elif cache_dir is None and os.environ.get("OTTO_BOARD_CACHE") == "0":
        cache_dir = None
    resolved_scope = scope or board_credential_scope(repository=repository, cwd=cwd)
    return ConditionalBoardReader(_gh_transport, scope=resolved_scope,
                                  cache_dir=cache_dir, coordinator=coordinator)


@dataclass(frozen=True)
class ClassifiedComment:
    comment_id: int
    segment_issue: int
    author: str | None
    url: str | None
    classification: str
    reason: str
    digest: str
    body: str
    message: BoardMessage | None = None
    provenance: "OriginalProvenance | None" = None
    attribution_key: str | None = None

    @property
    def logical_id(self) -> str | None:
        return self.message.message_id if self.message else None


@dataclass(frozen=True)
class OriginalProvenance:
    """Provider observation, not an authorization or delivery receipt.

    GitHub REST comments report creation and last update. Only a valid
    equal pair establishes an unedited provider observation. Missing or
    contradictory evidence never establishes an original.
    """
    status: str
    repository: str
    segment_issue: int
    comment_id: int
    author: str | None
    digest: str
    created_at: str | None
    updated_at: str | None
    reason: str

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def _provider_time(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z", value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _original_provenance(repository, segment, comment_id, author, digest, created, updated):
    first, last = _provider_time(created), _provider_time(updated)
    if first is None or last is None or last < first or not author:
        status, reason = "unverified", "missing or invalid original-comment metadata"
    elif last > first:
        status, reason = "edited", "GitHub updated_at is later than created_at"
    else:
        status, reason = "verified_original", "GitHub created_at equals updated_at"
    return OriginalProvenance(status, repository, segment, comment_id, author, digest,
                              created if isinstance(created, str) else None,
                              updated if isinstance(updated, str) else None, reason)


def _payload_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def verify_board_attribution(reader, policy, *, body, message, provenance):
    """Verify exact provider bytes and current assignment for a parsed message."""
    if provenance.status != "verified_original":
        raise ValueError(f"receipt refused: {provenance.reason}")
    if _payload_digest(body) != provenance.digest:
        raise ValueError("receipt refused: content differs from the native observation")
    repository_id = reader.get_repository_id(provenance.repository)
    location = BoardCommentLocation(repository_id, provenance.segment_issue, provenance.comment_id)
    try:
        return policy.validate(location, transport_scope=reader.scope, body=body,
                               visible_role=message.from_role)
    except ReceiptStoreUnavailableError as exc:
        raise BoardReceiptReadError(f"board comment {location.comment_id}: {exc}") from exc


def _classify(body: str, *, run: str, recipient_role: str,
              recipient_session: str | None, author: str | None,
              trusted_authors, extra_types, actionable_types,
              informational_types,
              session_aliases: tuple[str, ...] = ()) -> tuple[str, str, BoardMessage | None]:
    """Wake filter (section 5.2 step 3). Headers are routing labels, not
    credentials; this grants no permission to act on a message."""
    if trusted_authors is not None and author not in trusted_authors:
        return (FILTERED_UNTRUSTED_AUTHOR,
                f"author {author!r} is not a trusted board author", None)
    try:
        message = parse_message(body, extra_types=extra_types)
    except BoardFormatError as exc:
        if "unknown board message type" in str(exc):
            return (FILTERED_UNKNOWN_TYPE,
                    "unknown message type is never wake-worthy", None)
        return FILTERED_MALFORMED, str(exc), None
    if message.run != run:
        return FILTERED_WRONG_RUN, f"run {message.run!r} does not match {run!r}", message
    if message.to_role != recipient_role:
        return (FILTERED_WRONG_RECIPIENT,
                f"addressed to {message.to_role!r}, not {recipient_role!r}", message)
    if message.to_role == "all" or message.to_session == "all":
        return FILTERED_BROADCAST, "broadcast messages do not wake", message
    if recipient_session is not None:
        if message.to_session is None:
            return (FILTERED_UNBOUND_SESSION,
                    "message has no exact session binding for automatic wake", message)
        if message.to_session != recipient_session and message.to_session not in session_aliases:
            return (FILTERED_WRONG_RECIPIENT,
                    f"addressed to session {message.to_session!r}, "
                    f"not {recipient_session!r}", message)
    else:
        return (FILTERED_UNBOUND_SESSION,
                "reader has no exact recipient session binding for automatic wake", message)
    if message.message_type in informational_types:
        return INFORMATIONAL, f"{message.message_type} traffic does not wake", message
    if message.message_type in actionable_types:
        return ACTIONABLE, f"{message.message_type} addressed to this recipient", message
    return (FILTERED_UNKNOWN_TYPE,
            f"type {message.message_type!r} has no declared wake semantics", message)


def resolve_segments(reader: ConditionalBoardReader, *, repository: str,
                     root_issue: int, run: str, logical_board: str | None = None,
                     ) -> tuple[tuple[int, dict], ...]:
    """Traverse the verified continuation chain from the configured root.

    Readers reject cycles, cross-repository or cross-run/board jumps, and
    successors whose back-link does not name their predecessor. A link in
    ordinary comment text is never followed: only exact issue-body markers
    on the configured chain count.
    """
    if not isinstance(repository, str) or not _REPOSITORY.fullmatch(repository):
        raise BoardReadError(f"invalid board repository {repository!r}")
    if type(root_issue) is not int or root_issue < 1:
        raise BoardReadError("board root issue must be a positive integer")
    _validate_header_value("run", run)
    if logical_board is not None:
        _validate_header_value("logical_board", logical_board)
    segments, visited = [], set()
    current, expected_board = root_issue, logical_board
    predecessor = None
    while True:
        if current in visited:
            raise BoardReadError(f"board continuation cycle at issue {current}")
        if len(segments) >= MAX_SEGMENTS:
            raise BoardReadError("board continuation chain is unreasonably long")
        visited.add(current)
        issue = reader.get_issue(repository, current)
        if (not isinstance(issue.get("comments"), int)
                or isinstance(issue.get("comments"), bool) or issue["comments"] < 0):
            raise BoardReadError(f"board issue {repository}#{current} has no comment count")
        if predecessor is not None:
            back = continuation_link(issue.get("body"), "predecessor")
            if back is None:
                raise BoardReadError(
                    f"continuation issue {repository}#{current} has no predecessor link")
            if (back["repository"] != repository or back["issue"] != predecessor
                    or back["run"] != run
                    or (expected_board is not None and back["board"] != expected_board)):
                raise BoardReadError(
                    f"continuation issue {repository}#{current} back-link does not "
                    f"verify against its predecessor")
        segments.append((current, issue))
        forward = continuation_link(issue.get("body"), "successor")
        if forward is None:
            return tuple(segments)
        if forward["repository"] != repository or forward["run"] != run:
            raise BoardReadError("continuation link jumps repository or run")
        if expected_board is None:
            expected_board = forward["board"]
        elif forward["board"] != expected_board:
            raise BoardReadError("continuation link jumps logical board")
        predecessor, current = current, forward["issue"]


def resolve_plan_segments(reader: ConditionalBoardReader, *, repository: str,
                          root_issue: int, run: str,
                          logical_board: str | None = None,
                          ) -> tuple[tuple[int, dict], ...]:
    """Return the plan's whole board chain, earliest to latest.

    `resolve_segments` walks successors from the configured root, so it finds
    R1.1 cap continuations. A lane or release move instead leaves the earlier
    board linked forward to the new root: walk exact predecessor links back to
    it and verify each reciprocal successor link. Both directions use the
    same cached reader, so no segment is fetched twice.
    """
    forward = resolve_segments(reader, repository=repository, root_issue=root_issue,
                               run=run, logical_board=logical_board)
    segments = list(forward)
    visited = {number for number, _ in segments}
    board = logical_board
    if board is None:
        for _, issue in segments:
            link = continuation_link(issue.get("body"), "successor")
            if link is not None:
                board = link["board"]
                break
    earliest, issue = segments[0]
    while True:
        back = continuation_link(issue.get("body"), "predecessor")
        if back is None:
            return tuple(segments)
        if len(segments) >= MAX_SEGMENTS:
            raise BoardReadError("board continuation chain is unreasonably long")
        if back["repository"] != repository or back["run"] != run:
            raise BoardReadError("continuation link jumps repository or run")
        if board is None:
            board = back["board"]
        elif back["board"] != board:
            raise BoardReadError("continuation link jumps logical board")
        target = back["issue"]
        if target in visited:
            raise BoardReadError(f"board continuation cycle at issue {target}")
        earlier = reader.get_issue(repository, target)
        if (not isinstance(earlier.get("comments"), int)
                or isinstance(earlier.get("comments"), bool)
                or earlier["comments"] < 0):
            raise BoardReadError(
                f"board issue {repository}#{target} has no comment count")
        forward_link = continuation_link(earlier.get("body"), "successor")
        if (forward_link is None or forward_link["repository"] != repository
                or forward_link["issue"] != earliest or forward_link["run"] != run
                or forward_link["board"] != board):
            raise BoardReadError(
                f"earlier board {repository}#{target} does not link forward to "
                f"{repository}#{earliest}")
        visited.add(target)
        segments.insert(0, (target, earlier))
        earliest, issue = target, earlier


@dataclass(frozen=True)
class BoardRead:
    messages: tuple[ClassifiedComment, ...]
    proposed_scan: dict[int, int]
    segments: tuple[int, ...]
    complete: bool
    coverage: dict
    cache_stats: dict
    retry_observations: dict[tuple[int, int], ClassifiedComment] = field(default_factory=dict)


def _scan_floor(scan, watermark, segment: int) -> int:
    floors = [marks.get(segment, 0) for marks in (scan, watermark) if marks]
    return max(floors, default=0)


def _validate_marks(marks, label: str) -> dict[int, int]:
    if marks is None:
        return {}
    if (not isinstance(marks, Mapping)
            or any(type(k) is not int or k < 1 or type(v) is not int or v < 0
                   for k, v in marks.items())):
        raise BoardReadError(f"{label} must map positive issue IDs to nonnegative comment IDs")
    return dict(marks)


def _comment_fields(item, endpoint: str):
    if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] < 1:
        raise BoardReadError(f"board comments page {endpoint} carries a malformed comment")
    body = item.get("body")
    if body is not None and not isinstance(body, str):
        raise BoardReadError(f"board comments page {endpoint} carries a malformed body")
    user = item.get("user")
    author = user.get("login") if isinstance(user, dict) else None
    if author is not None and not isinstance(author, str):
        raise BoardReadError(f"board comments page {endpoint} carries a malformed author")
    url = item.get("html_url") if isinstance(item.get("html_url"), str) else None
    return item["id"], body or "", author, url, item.get("created_at"), item.get("updated_at")


def verify_board_payload(reader, policy, *, repository, segment, payload, extra_types=None):
    """Verify a directly fetched comment using its exact provider permalink."""
    observed = _native_comment(payload, repository, segment)
    message = parse_message(observed.body, extra_types=extra_types)
    validate_body_form(message, extra_types=extra_types)
    verify_board_attribution(reader, policy, body=observed.body, message=message,
                             provenance=observed.provenance)
    return message


def _native_comment(payload, repository, segment):
    comment_id, body, author, url, created, updated = _comment_fields(payload, "board comment")
    expected_url = f"https://github.com/{repository}/issues/{segment}#issuecomment-{comment_id}"
    if not url or url.casefold() != expected_url.casefold():
        raise ValueError("receipt refused: provider permalink differs from the board comment")
    digest = _payload_digest(body)
    proof = _original_provenance(repository, segment, comment_id, author, digest, created, updated)
    return ClassifiedComment(comment_id, segment, author, url, ACTIONABLE, "current retry observation",
                             digest, body, provenance=proof)


def refresh_board_comment(reader, *, repository, segment, comment_id):
    """Revalidate the exact native object immediately before an adapter attempt."""
    endpoint = f"/repos/{repository}/issues/comments/{comment_id}"
    reader.invalidate_endpoint(endpoint)
    try:
        payload = reader.get_json(endpoint)
    except BoardReadError as exc:
        raise BoardReceiptReadError(f"cannot refresh board comment {comment_id}: {exc}") from exc
    observed = _native_comment(payload, repository, segment)
    if observed.comment_id != comment_id:
        raise BoardReadError("board provider returned a different comment")
    return observed


_MAX_PAGES_PER_SEGMENT = COMMENTS_CAP // _PAGE_SIZE + 1


def _iter_segment_comments(reader, repository, segment, *, expected_count=0,
                           coverage=None):
    """Yield (comment fields, page count); a failed page raises, never truncates."""
    page, pages, seen, previous = 1, 0, 0, 0
    while True:
        items = reader.get_comments_page(repository, segment, page)
        pages += 1
        if coverage is not None:
            coverage[segment] = pages
        if pages > _MAX_PAGES_PER_SEGMENT:
            raise BoardReadError(
                f"board issue {repository}#{segment} exceeds the {COMMENTS_CAP}-comment cap")
        for item in items:
            fields = _comment_fields(
                item, f"/repos/{repository}/issues/{segment}/comments?page={page}")
            if fields[0] <= previous:
                raise BoardReadError(f"board issue {repository}#{segment} has repeated or unordered comments")
            previous = fields[0]
            seen += 1
            if seen > COMMENTS_CAP:
                raise BoardReadError(f"board issue {repository}#{segment} exceeds the comment cap")
            yield fields, pages
        if len(items) < _PAGE_SIZE:
            if seen < expected_count:
                raise BoardReadError(
                    f"board issue {repository}#{segment} observation is incomplete: "
                    f"expected at least {expected_count} comments, read {seen}")
            return
        page += 1


def read_board(reader: ConditionalBoardReader, *, repository: str, root_issue: int,
               run: str, logical_board: str | None = None, recipient_role: str,
               recipient_session: str | None = None,
               session_aliases: tuple[str, ...] = (),
               scan: Mapping[int, int] | None = None,
               watermark: Mapping[int, int] | None = None,
               extra_types: Mapping[str, str] | None = None,
               actionable_types=None, informational_types=None,
               trusted_authors=None, known_comments=None, known_conflicts=None,
               known_logical=None, known_unrelated=None, known_filtered_edits=None,
               receipt_policy: BoardReceiptPolicy | None = None,
               hold_for_receipts: bool = False, retry_natives=()) -> BoardRead:
    """Read-only transport (section 5.2): classify every comment after the
    scan/watermark floor, in chain order, and propose a new scan position.

    This never acknowledges delivery, launches anything, or mutates a cursor.
    A failed page or an unverifiable continuation raises BoardReadError, so
    an incomplete observation is never reported as a healthy empty board.
    A receipt policy validates new authority without consuming evidence.
    Durable watches hold the poll when required evidence is unavailable.
    """
    receipt_policy = receipt_policy_for_read(receipt_policy)
    scan = _validate_marks(scan, "scan")
    watermark = _validate_marks(watermark, "watermark")
    _validate_header_value("recipient_role", recipient_role)
    if recipient_session is not None:
        _validate_header_value("recipient_session", recipient_session)
    for alias in session_aliases:
        _validate_header_value("session_alias", alias)
    actionable = (frozenset(actionable_types) if actionable_types is not None
                  else _DEFAULT_ACTIONABLE_TYPES)
    informational = (frozenset(informational_types) if informational_types is not None
                     else _INFORMATIONAL_TYPES)
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    if (set(scan) | set(watermark)) - {n for n, _ in segments}:
        raise BoardReadError("board cursor names an issue outside the verified continuation chain")
    messages, proposed, retry_observations, seen = [], {}, {}, 0
    # Include earlier observations (even below a scan cursor) when checking
    # identity. A native original receipt is not a second logical event.
    # None denotes a disputed identity with no verified original digest.
    logical = dict(known_logical or {})
    pages_by_segment: dict[int, int] = {}
    for segment, _issue in segments:
        floor = _scan_floor(scan, watermark, segment)
        highest = proposed.get(segment, floor)
        for (comment_id, body, author, url, created, updated), _page_count in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"],
                coverage=pages_by_segment):
            seen += 1
            highest = max(highest, comment_id)
            digest = _payload_digest(body)
            native = (segment, comment_id)
            prior = (known_comments or {}).get(native)
            provenance = _original_provenance(repository, segment, comment_id, author,
                                              digest, created, updated)
            if native in retry_natives:
                retry_observations[native] = ClassifiedComment(
                    comment_id, segment, author, url, ACTIONABLE, "current retry observation",
                    digest, body, provenance=provenance)
            recorded_conflict = (segment, comment_id, digest) in (known_conflicts or ())
            unchanged = prior and digest in prior and (
                provenance.status == "verified_original" or recorded_conflict
                or receipt_policy is not None and native in (known_unrelated or ())
                and provenance.status != "edited")
            already_scanned = (comment_id <= floor and (not prior or unchanged)
                               or receipt_policy is not None and unchanged)
            # A journalled disputed observation cannot become a verified
            # logical identity merely because its digest is now known and
            # the provider still reports equal timestamps.
            if recorded_conflict and already_scanned:
                continue
            if receipt_policy is not None and already_scanned:
                # Durable attributed history already seeded the logical map.
                # A watermark without history cannot establish authority.
                continue
            classification, reason, message = _classify(
                body, run=run, recipient_role=recipient_role,
                recipient_session=recipient_session, author=author,
                session_aliases=tuple(session_aliases),
                trusted_authors=trusted_authors, extra_types=extra_types,
                actionable_types=actionable, informational_types=informational)
            # A malformed form is non-authoritative independently of the
            # timestamp evidence; an earlier authoritative native still
            # retains its edit-conflict protection below.
            eligible_form = (classification in (ACTIONABLE, INFORMATIONAL)
                             or receipt_policy is not None and not hold_for_receipts
                             and message is not None and message.run == run)
            if eligible_form:
                try:
                    validate_body_form(message, extra_types=extra_types)
                except BoardFormatError as exc:
                    classification, reason = FILTERED_MALFORMED, str(exc)
                    if receipt_policy is not None:
                        message = None
            attribution_key = None
            wake_eligible = classification in (ACTIONABLE, INFORMATIONAL)
            if receipt_policy is not None and message is not None and message.run == run and (
                    wake_eligible or not hold_for_receipts):
                try:
                    attribution_key = verify_board_attribution(
                        reader, receipt_policy, body=body, message=message, provenance=provenance)
                except ReceiptUnavailableError as exc:
                    if hold_for_receipts and receipt_policy.clock() - _provider_time(created) < receipt_policy.max_age:
                        raise BoardReceiptReadError(f"board comment {comment_id}: {exc}") from exc
                    classification, reason, message = FILTERED_UNTRUSTED_AUTHOR, str(exc), None
                except BoardReadError:
                    raise
                except ValueError as exc:
                    classification, reason, message = FILTERED_UNTRUSTED_AUTHOR, str(exc), None
            elif receipt_policy is not None and not wake_eligible:
                message = None
            was_filtered = native in (known_unrelated or ())
            still_filtered = was_filtered and classification in _NON_AUTHORITATIVE
            recorded_filtered_edit = (segment, comment_id, digest) in (known_filtered_edits or ())
            if recorded_conflict:
                classification, reason = LOGICAL_CONFLICT, "native observation already recorded as disputed"
            elif prior and digest not in prior:
                provenance = replace(provenance, status="edited",
                                     reason="native comment payload changed after observation")
                if not still_filtered:
                    classification, reason = EDIT_CONFLICT, provenance.reason
            elif still_filtered:
                # Missing metadata on the same filtered bytes is not edit
                # evidence. Suppress repeated diagnostics, not authority
                # checks if the observation later crosses into scope.
                if comment_id <= floor and (provenance.status != "edited" or recorded_filtered_edit):
                    continue
            elif classification in (ACTIONABLE, INFORMATIONAL):
                if recorded_filtered_edit:
                    classification, reason = EDIT_CONFLICT, "previously recorded filtered edit entered authoritative scope"
                    already_scanned = False
                elif provenance.status == "edited":
                    classification, reason = EDIT_CONFLICT, provenance.reason
                elif provenance.status != "verified_original":
                    classification, reason = UNVERIFIED_ORIGINAL, provenance.reason
                elif was_filtered and already_scanned:
                    # No new native observation/receipt for this binding.
                    # Do not let a previously filtered ID seed the map.
                    continue
            elif prior and not was_filtered and provenance.status == "edited":
                classification, reason = EDIT_CONFLICT, provenance.reason
            if classification in (ACTIONABLE, INFORMATIONAL):
                identity = message.message_id
                if identity in logical:
                    if logical[identity] == digest:
                        classification, reason = DUPLICATE_LOGICAL, "logical message already observed with this payload"
                    else:
                        classification, reason = LOGICAL_CONFLICT, "logical message id reused without a matching verified original"
                else:
                    logical[identity] = digest
            elif (classification in (EDIT_CONFLICT, UNVERIFIED_ORIGINAL)
                  and message is not None and not prior):
                # A fresh reader must not let a later native comment claim
                # an identity whose earlier original is unverifiable.
                logical.setdefault(message.message_id, None)
            if not already_scanned:
                messages.append(ClassifiedComment(
                    comment_id, segment, author, url, classification, reason,
                    digest, body, message, provenance,
                    attribution_key if classification not in (EDIT_CONFLICT, LOGICAL_CONFLICT,
                                                              UNVERIFIED_ORIGINAL) else None))
        proposed[segment] = highest
    return BoardRead(tuple(messages), proposed, tuple(n for n, _ in segments), True,
                     {"segments": len(segments), "comments_seen": seen,
                      "pages": sum(pages_by_segment.values())},
                     reader.stats, retry_observations)


def attempts_board_message(text: str) -> bool:
    """Whether an unparseable comment was *attempting* a board message.

    The board format is ``name: value`` header lines naming canonical fields,
    a blank line, then the body (:func:`format_message`). A plain human
    comment carries no such header -- prose, or a field block naming no field
    the board has ever declared -- and is not a board message: it must stay
    silently skipped. A comment whose leading block names any canonical header
    field is laid out in the board's own grammar, so a parse failure on it is
    a malformed post a reader must surface, never drop in silence (RM#22: a
    non-canonical ``cc:`` header hid a lane's STATUSes).
    """
    if not isinstance(text, str):
        return False
    for line in re.split(r"\r?\n", text):
        if not line.strip():
            break
        name, colon, _value = line.partition(":")
        if colon and name.strip() in _HEADER_FIELD_NAMES:
            return True
    return False


@dataclass(frozen=True)
class MalformedComment:
    """A comment that tried to be a board message but did not parse.

    The raw :func:`read_messages` transport skips any comment it cannot parse.
    A headerless human comment is not a board message and stays silent; a
    comment laid out in the board's header grammar that fails to parse is a
    real malformed post. This record names what was skipped -- the comment id,
    its author and URL, and the parse error -- so a lane can tell that a post
    never landed instead of reading a short board as complete.
    """
    comment_id: int
    segment_issue: int
    author: str | None
    url: str | None
    error: str

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


def read_messages_with_findings(reader: ConditionalBoardReader, *, repository: str,
                                root_issue: int, run: str,
                                logical_board: str | None = None,
                                extra_types: Mapping[str, str] | None = None,
                                receipt_policy: BoardReceiptPolicy | None = None,
                                ) -> tuple[tuple, tuple[MalformedComment, ...]]:
    """``read_messages`` plus a structured finding for every malformed post.

    Same transport and ``(BoardMessage, created_at)`` message contract as
    :func:`read_messages`; the returned findings name each comment that
    attempted a board message (:func:`attempts_board_message`) but did not
    parse. A headerless human comment stays silent -- it is not a board
    message -- so the ``comms`` callers that legitimately skip prose are
    unaffected.
    """
    receipt_policy = receipt_policy_for_read(receipt_policy)
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    records, findings = [], []
    for segment, _issue in segments:
        for (comment_id, body, author, url, created, updated), _page in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"]):
            try:
                message = parse_message(body, extra_types=extra_types)
            except BoardFormatError as exc:
                if attempts_board_message(body):
                    findings.append(MalformedComment(comment_id, segment, author, url, str(exc)))
                continue
            if receipt_policy is not None:
                if message.run != run:
                    continue
                try:
                    validate_body_form(message, extra_types=extra_types)
                    provenance = _original_provenance(repository, segment, comment_id, author,
                                                      _payload_digest(body), created, updated)
                    verify_board_attribution(
                        reader, receipt_policy, body=body, message=message, provenance=provenance)
                except BoardReadError:
                    raise
                except ValueError as exc:
                    findings.append(MalformedComment(comment_id, segment, author, url, str(exc)))
                    continue
            records.append((message, created))
    return tuple(records), tuple(findings)


def read_messages(reader: ConditionalBoardReader, *, repository: str, root_issue: int,
                  run: str, logical_board: str | None = None,
                  extra_types: Mapping[str, str] | None = None,
                  receipt_policy: BoardReceiptPolicy | None = None) -> tuple:
    """Every parsed board message in chain order, with its native ``created_at``.

    A read-only, recipient-unfiltered view over the same transport
    :func:`read_board` uses. The ``comms`` verb needs this for two things the
    recipient-filtered classification cannot give it: the ask index that
    ``--for-ask`` validates against, and the just-posted comment's authoritative
    ``created_at`` for its ``reply due by`` receipt. A comment that does not
    parse as a message is skipped rather than failing the read -- it is not an
    ask. A caller that must tell a skipped *board* post from a plain human
    comment reads :func:`read_messages_with_findings` instead, which reports
    every header-shaped comment that failed to parse. A configured receipt
    policy also omits messages that cannot establish broker attribution."""
    return read_messages_with_findings(
        reader, repository=repository, root_issue=root_issue, run=run,
        logical_board=logical_board, extra_types=extra_types, receipt_policy=receipt_policy)[0]


def capture_watermark(reader: ConditionalBoardReader, *, repository: str,
                      root_issue: int, run: str,
                      logical_board: str | None = None) -> dict[int, int]:
    """Pre-launch watermark (section 5.2 step 1): the highest comment ID per
    segment now. Save this with the intended binding before launch; a first
    STATUS after launch must confirm the binding without resetting it."""
    segments = resolve_plan_segments(reader, repository=repository, root_issue=root_issue,
                                     run=run, logical_board=logical_board)
    watermark = {}
    for segment, _issue in segments:
        highest = 0
        for (comment_id, _b, _a, _u, _created, _updated), _p in _iter_segment_comments(
                reader, repository, segment, expected_count=_issue["comments"]):
            highest = max(highest, comment_id)
        watermark[segment] = highest
    return watermark
