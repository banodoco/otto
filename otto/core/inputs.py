"""The workspace input witness (P1-5).

The one home for the read-time provenance machinery that used to live inside
``otto/config.py``. It owns:

* ``capture_workspace_inputs`` — the scoped context manager that witnesses the
  actual byte versions read within one workspace; and
* ``suspend_workspace_input_capture`` — the scoped exclusion for reads that
  carry their own provenance; and
* ``workspace_input_digest`` — the content digest of one observed input file;
  and
* ``InputReadProvenanceError`` — the refusal raised when an observed read's
  origin cannot be certified.

Backedge cut (P1-5). ``config.py`` no longer installs a process-global audit
hook or rebinds ``os.open`` itself: both now happen here, inside the capture
context, and are undone on the way out. A failed inner workspace therefore
leaves no residue — ``os.open`` is restored, and the one audit hook is inert
(the ``_observe_input_read`` observer returns immediately) whenever no capture
is active. ``A → failing B → A`` in one process re-resolves ``A`` identically.

This module is a leaf: it imports only the standard library, so ``config.py``
(workspace), ``views.py`` and ``checks.py`` (engine) may each read it without a
cycle or an upward edge.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import stat
import sys

__all__ = [
    "InputReadProvenanceError",
    "capture_workspace_inputs",
    "suspend_workspace_input_capture",
    "workspace_input_digest",
]


# Observe ordinary file reads during opted-in adapter initialization,
# view registration and bounded layout certification. The audit hook is
# inert outside those contexts. Nested observers keep the real-root
# witness active during registration against a private candidate root.
_input_read_capture = ContextVar("otto_input_read_capture", default=())
_input_audit_installed = False
_relative_open_origin = ContextVar("otto_relative_open_origin", default=None)
_native_os_open = os.open


class InputReadProvenanceError(ValueError):
    """The actual origin of an observed input cannot be certified."""


def _directory_open_origin(dir_fd):
    """Resolve the directory represented by a live descriptor, or refuse.

    The open audit event does not include dir_fd. Never substitute cwd for
    that descriptor. On systems without a usable descriptor path witness,
    fail closed instead of certifying a guessed dependency.
    """
    try:
        if dir_fd is None:
            return Path.cwd()
        info = os.fstat(dir_fd)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("not a directory descriptor")
        candidates = []
        if sys.platform == "darwin":
            # Darwin's /dev/fd entries are not pathname symlinks. Use the
            # kernel's descriptor-path query with its MAXPATHLEN (1024)
            # buffer; never treat an empty, relative or truncated result
            # as a pathname witness.
            try:
                import fcntl
                raw = fcntl.fcntl(dir_fd, fcntl.F_GETPATH, b"\0" * 1024)
                name, terminator, _ = raw.partition(b"\0")
                if terminator and name:
                    path = Path(os.fsdecode(name))
                    if path.is_absolute():
                        candidates.append(path)
            except (ImportError, AttributeError, OSError, TypeError, ValueError):
                pass
        candidates.extend(Path(fd_root) / str(dir_fd)
                          for fd_root in ("/proc/self/fd", "/dev/fd"))
        for candidate in candidates:
            try:
                directory = candidate.resolve(strict=True)
                named = directory.stat()
            except (OSError, RuntimeError, ValueError):
                continue
            # All pathname mechanisms, including F_GETPATH, must still
            # prove that the name identifies the actual directory opened.
            if (stat.S_ISDIR(named.st_mode)
                    and (named.st_dev, named.st_ino) == (info.st_dev, info.st_ino)):
                return directory
    except (OSError, RuntimeError, ValueError) as exc:
        raise InputReadProvenanceError(
            f"cannot establish directory-relative input read provenance: {exc}") from exc
    raise InputReadProvenanceError(
        "cannot establish directory-relative input read provenance for directory descriptor")


def _witnessed_os_open(path, flags, mode=0o777, *, dir_fd=None):
    """Supply the origin omitted by Python's ordinary os.open audit event.

    Preserve the actual open operation and its dir_fd; only carry its
    proven relative base to the existing observer. An alias imported
    during capture remains inert when there is no active observer.
    """
    origin = None
    if (_input_read_capture.get()
            and flags & os.O_ACCMODE != os.O_WRONLY
            and isinstance(path, (str, bytes, os.PathLike))):
        name = os.fsdecode(path)
        if not Path(name).is_absolute():
            origin = (name, _directory_open_origin(dir_fd))
    token = _relative_open_origin.set(origin)
    try:
        return _native_os_open(path, flags, mode, dir_fd=dir_fd)
    finally:
        _relative_open_origin.reset(token)


def workspace_input_digest(path):
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            return None
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError:
        return None


@dataclass
class _InputReadCapture:
    root: Path
    reads: dict = field(default_factory=dict)
    observed: bool = False


def _observe_input_read(event, args):
    captures = _input_read_capture.get()
    if not captures:
        return
    if event == "otto.input_read_witness":
        for capture in captures:
            capture.observed = True
        return
    if event != "open":
        return
    path, mode, flags = args
    if (not isinstance(path, (str, bytes, os.PathLike))
            or isinstance(flags, int) and flags & os.O_ACCMODE == os.O_WRONLY):
        return
    name = os.fsdecode(path)
    candidate = Path(name)
    if mode is None and not candidate.is_absolute():
        # A low-level relative open without the companion origin may be
        # through a pre-existing alias. The audit event alone cannot tell
        # whether cwd or a directory descriptor was used.
        origin = _relative_open_origin.get()
        if origin is None or origin[0] != name:
            raise InputReadProvenanceError(
                f"{name}: cannot establish directory-relative input read provenance")
        candidate = origin[1] / candidate
    # Reading the digest must not recursively record its own open.
    token = _input_read_capture.set(())
    try:
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError, ValueError) as exc:
            raise InputReadProvenanceError(
                f"{name}: cannot establish input read provenance: {exc}") from exc
        matches = [(capture, resolved.relative_to(capture.root).as_posix())
                   for capture in captures if resolved.is_relative_to(capture.root)]
        if matches:
            digest = workspace_input_digest(resolved)
            for capture, relative in matches:
                capture.reads.setdefault(relative, set()).add(digest)
    finally:
        _input_read_capture.reset(token)


def _ensure_audit_hook():
    """Install the one inert observer, once per process.

    ``sys.addaudithook`` cannot be removed, so the hook is installed here (not
    in ``config.py``) and made inert by ``_observe_input_read`` returning
    immediately whenever no capture is active.
    """
    global _input_audit_installed
    if not _input_audit_installed:
        sys.addaudithook(_observe_input_read)
        _input_audit_installed = True


@contextmanager
def capture_workspace_inputs(root):
    """Retain the actual byte versions read within this workspace.

    This is a conservative input witness for trusted Python file readers,
    not a sandbox or an analysis of arbitrary Python. An observed input
    changed since its read cannot be certified by reusing the loaded module.
    """
    _ensure_audit_hook()
    capture = _InputReadCapture(Path(root).resolve())
    token = _input_read_capture.set((*_input_read_capture.get(), capture))
    previous_open = os.open
    # Only the ordinary os.open seam needs extra provenance. Nested
    # capture restores the outer wrapper; undeclared/ordinary operations
    # outside capture retain the native API and audit behavior.
    os.open = _witnessed_os_open
    try:
        sys.audit("otto.input_read_witness")
        if not capture.observed:
            raise ValueError("cannot establish workspace input read witness")
        yield capture.reads
    finally:
        os.open = previous_open
        _input_read_capture.reset(token)


@contextmanager
def suspend_workspace_input_capture():
    """Exclude independently certified provider-owned source/digest reads.

    A factory's own file reads remain observed; the one identity/evaluation
    batch and grandfather byte verification have their own provenance.
    """
    token = _input_read_capture.set(())
    try:
        yield
    finally:
        _input_read_capture.reset(token)
