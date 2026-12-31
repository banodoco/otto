"""MQ live adapter: the real GitHub Hub behind :class:`~otto.hosts.quota_register.Hub`.

:class:`GitHubHubClient` implements the ``Hub`` port that :class:`MachineAllocationsPublisher`
publishes through, by calling ``gh api``. It owns no policy: who may write, which audience may
read and what a body may contain are decided by the publisher before and around every call.

* Every request body travels on stdin as JSON (``--input -``), never in argv, so no register
  text is ever visible in a process listing. The only credential, an optional token, travels in
  the child's environment.
* Failures map onto the port's error contract. A call that could not be made, was refused by
  the server with 5xx/429, or timed out on a read is a :class:`HubOutageError`; a write that
  timed out or whose reply could not be read *may* have landed and is a :class:`HubReplyLost`
  (the publisher then reads the Hub before repeating it); any other refusal (401/403/404/422)
  is a plain :class:`HubError`. Nothing is retried here: a failed pass leaves its revisions
  pending and the next pass backfills.
* ``authenticated_writer`` is read from the Hub once and cached for this client, because
  every write of one client is made as one identity; any failure to learn it is an outage,
  so the publisher refuses before writing.
"""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any, Callable, Mapping, Sequence

from .quota_register import HubComment, HubError, HubIssue, HubOutageError, HubReplyLost

DEFAULT_TIMEOUT_SECONDS = 30.0
_HTTP_STATUS = re.compile(r"\(HTTP (\d{3})\)")

Runner = Callable[..., "subprocess.CompletedProcess[str]"]
"""``runner(argv, *, input, env, timeout)`` returns an object with ``returncode``, ``stdout``
and ``stderr`` (text), or raises :class:`subprocess.TimeoutExpired`."""


def _run_process(argv: Sequence[str], *, input: str | None, env: Mapping[str, str] | None,
                 timeout: float) -> "subprocess.CompletedProcess[str]":
    return subprocess.run(list(argv), input=input, capture_output=True, text=True, env=env,
                          timeout=timeout, check=False)


class GitHubHubClient:
    """A :class:`Hub` that talks to GitHub through the ``gh`` CLI."""

    def __init__(self, *, gh_bin: str = "gh", env: Mapping[str, str] | None = None,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS, runner: Runner | None = None) -> None:
        self._gh, self._env, self._timeout = gh_bin, env, timeout
        self._runner: Runner = runner or _run_process
        self._writer: str | None = None

    # ----- transport -----------------------------------------------------------

    def _call(self, operation: str, args: Sequence[str], *, payload: Mapping[str, Any] | None = None,
              mutating: bool = False, accept: Sequence[int] = ()) -> str:
        """Run one ``gh api`` call and return stdout; raise the port's error for any failure.

        ``accept`` lists HTTP statuses that are an answer rather than a failure (empty stdout).
        """

        argv = [self._gh, "api", *args]
        stdin = None
        if payload is not None:
            argv += ["--input", "-"]
            stdin = json.dumps(payload)
        try:
            done = self._runner(argv, input=stdin, env=self._env, timeout=self._timeout)
        except subprocess.TimeoutExpired as error:
            raise self._unknown(operation, mutating, f"timed out after {self._timeout:g}s") from error
        except OSError as error:
            raise HubOutageError(f"{operation}: gh could not be run: {error}") from error
        if done.returncode == 0:
            return done.stdout
        stderr = (done.stderr or "").strip()
        status = _HTTP_STATUS.search(stderr)
        code = int(status.group(1)) if status else None
        if code in accept:
            return ""
        detail = f"{operation}: gh exited {done.returncode}" + (f" (HTTP {code})" if code else "")
        if code is None or code == 429 or code >= 500:
            raise HubOutageError(detail)
        raise HubError(detail)

    @staticmethod
    def _unknown(operation: str, mutating: bool, why: str) -> HubError:
        """A call whose outcome is unknown: a write may have landed, a read cannot have changed anything."""

        if mutating:
            return HubReplyLost(f"{operation}: {why}; the write may have taken effect")
        return HubOutageError(f"{operation}: {why}")

    def _json(self, operation: str, text: str, *, mutating: bool = False) -> Any:
        try:
            return json.loads(text)
        except ValueError as error:
            raise self._unknown(operation, mutating, "the reply is not JSON") from error

    def _object(self, operation: str, args: Sequence[str], *, payload: Mapping[str, Any] | None = None,
                mutating: bool = False) -> dict:
        found = self._json(operation, self._call(operation, args, payload=payload, mutating=mutating),
                           mutating=mutating)
        if not isinstance(found, dict):
            raise self._unknown(operation, mutating, "the reply is not a JSON object")
        return found

    # ----- the port ------------------------------------------------------------

    def authenticated_writer(self) -> str:
        if self._writer is None:
            login = self._call("authenticated_writer", ["user", "--jq", ".login"]).strip()
            if not login:
                raise HubOutageError("authenticated_writer: the Hub returned no login")
            self._writer = login
        return self._writer

    def read_issue(self, repository: str, issue: int) -> HubIssue:
        found = self._object("read_issue", [f"repos/{repository}/issues/{issue}"])
        repo = self._object("read_issue", [f"repos/{repository}"])
        visibility = repo.get("visibility") or ("private" if repo.get("private") else "public")
        return HubIssue(found.get("body") or "", visibility)

    def write_issue_body(self, repository: str, issue: int, body: str) -> None:
        self._call("write_issue_body", ["--method", "PATCH", f"repos/{repository}/issues/{issue}"],
                   payload={"body": body}, mutating=True)

    def list_comments(self, repository: str, issue: int) -> tuple[HubComment, ...]:
        text = self._call("list_comments", ["--paginate", "--slurp",
                                            f"repos/{repository}/issues/{issue}/comments?per_page=100"])
        pages = self._json("list_comments", text)
        if not isinstance(pages, list):
            raise HubOutageError("list_comments: the reply is not a JSON array")
        comments = []
        for page in pages:
            for raw in page if isinstance(page, list) else [page]:
                comments.append(self._comment("list_comments", raw, mutating=False))
        return tuple(comments)

    def create_comment(self, repository: str, issue: int, body: str) -> HubComment:
        raw = self._object("create_comment", ["--method", "POST", f"repos/{repository}/issues/{issue}/comments"],
                           payload={"body": body}, mutating=True)
        return self._comment("create_comment", raw, mutating=True)

    def edit_comment(self, repository: str, issue: int, comment_id: int, body: str) -> HubComment:
        raw = self._object("edit_comment",
                           ["--method", "PATCH", f"repos/{repository}/issues/comments/{comment_id}"],
                           payload={"body": body}, mutating=True)
        return self._comment("edit_comment", raw, mutating=True)

    def delete_comment(self, repository: str, issue: int, comment_id: int) -> None:
        # A 404 means the comment is already gone, which is what deletion wants.
        self._call("delete_comment", ["--method", "DELETE", f"repos/{repository}/issues/comments/{comment_id}"],
                   mutating=True, accept=(404,))

    def _comment(self, operation: str, raw: Any, *, mutating: bool) -> HubComment:
        try:
            return HubComment(int(raw["id"]), (raw.get("user") or {}).get("login") or "",
                              raw.get("body") or "", raw["html_url"])
        except (KeyError, TypeError, ValueError) as error:
            raise self._unknown(operation, mutating, "the comment reply is malformed") from error
