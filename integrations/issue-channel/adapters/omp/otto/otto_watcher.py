#!/usr/bin/env python3
"""Otto board watcher for one OMP session (the Python half of the board transport).

This process is spawned by ``adapters/omp/otto/index.mjs``. It imports the
*current* Otto checkout named by the configuration (``ottoPath``), drives
Otto's real ``watch_board_file`` transport with an injected adapter, and
speaks newline-delimited JSON with the JS side over stdin/stdout.

It never posts to GitHub (read-only ``gh api`` GETs), never interprets a board
body as an instruction, and never resends a wake the extension already
accepted: Otto's durable delivery journal is the cursor of record and the JS
ledger answers reconciliation.

Protocol (one JSON object per line, UTF-8):

  child -> parent
    {"v":1,"type":"ready","sessionId":...,"binding":{...}}
    {"v":1,"type":"wake","event":{"id","issue","actor","url"},"meta":{...}}
    {"v":1,"type":"reconcile","id":...,"digest":...}
    {"v":1,"type":"status","poll":N,"batch":K,"pending":P,"conflicts":C}
    {"v":1,"type":"error","message":...,"fatal":false}

  parent -> child
    {"v":1,"op":"ack","id":...,"ok":true,"receipt":...}
    {"v":1,"op":"ack","id":...,"ok":false,"reason":...}
    {"v":1,"op":"receipt","id":...,"status":"woken"|"unknown","receipt":...}
    {"v":1,"op":"stop"}

Run it directly only for debugging; ``index.mjs`` supplies OTTO_OMP_CONFIG.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

PROTOCOL_VERSION = 1


def _fail(message: str, code: int = 2):
    sys.stderr.write(f"otto-watcher: {message}\n")
    sys.stderr.flush()
    raise SystemExit(code)


class StopWatcher(Exception):
    """The parent asked this watcher to stop."""


class Transport:
    """Request/response framing over the parent pipes, with a stop channel."""

    def __init__(self, stdin, stdout, ack_timeout: float):
        self._stdout = stdout
        self._inbox: "queue.Queue[str]" = queue.Queue()
        self._ack_timeout = ack_timeout
        self._stop = threading.Event()
        self._reader = threading.Thread(target=self._read, args=(stdin,), daemon=True)
        self._reader.start()

    def _read(self, stdin):
        for line in stdin:
            line = line.strip()
            if line:
                self._inbox.put(line)
        # EOF: the parent went away.
        self._stop.set()
        self._inbox.put("")

    def send(self, obj):
        self._stdout.write(json.dumps(obj, sort_keys=True) + "\n")
        self._stdout.flush()

    def request(self, obj, *, timeout: float | None = None):
        """Send one request and wait for the parent's single reply."""
        deadline = time.monotonic() + (timeout if timeout is not None else self._ack_timeout)
        self.send(obj)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("no reply from the extension")
            try:
                line = self._inbox.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError("no reply from the extension") from None
            if not line:
                raise StopWatcher()
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("op") == "stop":
                raise StopWatcher()
            if message.get("op") in ("ack", "receipt"):
                if message.get("v", PROTOCOL_VERSION) != PROTOCOL_VERSION:
                    raise StopWatcher()
                return message
            # Unknown frames are ignored; only reply frames resolve a request.

    def stop_requested(self) -> bool:
        return self._stop.is_set()

    def drain_stop(self):
        """Consume any queued stop frame without blocking the poll loop."""
        while True:
            try:
                line = self._inbox.get_nowait()
            except queue.Empty:
                return
            if not line:
                self._stop.set()
                return
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("op") == "stop":
                self._stop.set()
                return


class JsonAdapter:
    """Otto delivery adapter that relays to the extension and awaits its ack.

    ``deliver_one`` returns ``woken`` only after the extension confirms a
    durable local enqueue; a rejection is an affirmative non-submission
    (``refused``) and a missing/timed-out reply is ``unknown`` so the journal
    pauses instead of blind-resending. ``reconcile`` asks the extension's
    durable ledger whether a previously signalled identity was accepted.
    """

    def __init__(self, transport: Transport, *, repository: str, ack_timeout: float):
        from otto.packs.boards import boards  # imported by the caller's configured path

        self._transport = transport
        self._repository = repository
        self._ack_timeout = ack_timeout
        self._DeliveryOutcome = boards.DeliveryOutcome

    @staticmethod
    def event_id(comment) -> str:
        return comment.logical_id or f"{comment.segment_issue}#{comment.comment_id}"

    def _event(self, comment) -> dict:
        return {
            "id": self.event_id(comment),
            "issue": f"https://github.com/{self._repository}/issues/{comment.segment_issue}",
            "actor": comment.author or "",
            "url": comment.url or "",
        }

    def deliver_one(self, comment):
        event = self._event(comment)
        message = comment.message
        reply = self._transport.request({
            "v": PROTOCOL_VERSION,
            "type": "wake",
            "event": event,
            "meta": {
                "run": message.run if message else None,
                "from": message.from_role if message else None,
                "fromSession": message.from_session if message else None,
                "to": message.to_role if message else None,
                "toSession": message.to_session if message else None,
                "messageType": message.message_type if message else None,
                "replyTo": message.reply_to if message else None,
                "digest": comment.digest,
                "commentId": comment.comment_id,
                "segmentIssue": comment.segment_issue,
                "logicalId": comment.logical_id,
                "classification": comment.classification,
                "reason": comment.reason,
            },
        }, timeout=self._ack_timeout)
        if reply.get("ok") is True:
            receipt = reply.get("receipt")
            if not isinstance(receipt, str) or not receipt.strip():
                return self._DeliveryOutcome("unknown", reason="extension ack carried no receipt")
            return self._DeliveryOutcome("woken", receipt=receipt)
        reason = reply.get("reason")
        return self._DeliveryOutcome("refused",
                                     reason=reason if isinstance(reason, str) and reason
                                     else "extension refused the wake")

    def reconcile(self, entry):
        identity = entry.logical_id or entry.key
        reply = self._transport.request({
            "v": PROTOCOL_VERSION,
            "type": "reconcile",
            "id": identity,
            "digest": entry.digest,
        }, timeout=self._ack_timeout)
        if (reply.get("status") == "woken" and isinstance(reply.get("receipt"), str)
                and reply["receipt"].strip()):
            return self._DeliveryOutcome("woken", receipt=reply["receipt"])
        reason = reply.get("reason")
        return self._DeliveryOutcome(
            "unknown", reason=reason if isinstance(reason, str) and reason
            else "extension ledger has no receipt for this identity")


def _load_config() -> dict:
    path = os.environ.get("OTTO_OMP_CONFIG")
    if not path:
        _fail("OTTO_OMP_CONFIG is not set")
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _fail(f"cannot read OTTO_OMP_CONFIG {path}: {exc}")
    if not isinstance(data, dict):
        _fail("OTTO_OMP_CONFIG must hold a JSON object")
    return data


def _board_type_extensions(workspace_root: str) -> dict:
    """The workspace's own ``[boards.types]`` declarations, or empty."""
    import tomllib

    toml = Path(workspace_root) / "otto.toml"
    try:
        raw = tomllib.loads(toml.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _fail(f"cannot read workspace declaration {toml}: {exc}")
    types = raw.get("boards", {}).get("types", {})
    if not isinstance(types, dict):
        _fail("[boards.types] must be a table of name -> description")
    return dict(types)


def main() -> int:
    config = _load_config()

    # Isolate the interpreter to the configured current-Otto checkout first,
    # so no ambient otto shadows it.
    otto_path = config["ottoPath"]
    sys.path.insert(0, otto_path)
    try:
        from otto.packs.boards import boards
    except ModuleNotFoundError as exc:
        _fail(f"cannot import otto from ottoPath {otto_path}: {exc}")

    receipt_options = {}
    receipt_read_errors = ()
    if "OTTO_BOARD_RECEIPTS" in os.environ:
        try:
            from otto.bootstrap.board_receipts import configured_reader
            receipt_options["receipt_policy"] = configured_reader()
            receipt_read_errors = (boards.BoardReceiptReadError,)
        except (ImportError, ValueError):
            _fail("Cannot load trusted board receipts. Check the controller binding and Otto pin.")
    extra_types = _board_type_extensions(config["workspace"])
    known_types = set(boards.board_types(extra_types))
    actionable = config.get("actionableTypes")
    if actionable is not None:
        unknown = set(actionable) - known_types
        if unknown:
            _fail(f"actionableTypes names unknown board types: {sorted(unknown)}")

    state_dir = Path(config["stateDir"]).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = state_dir / "board-read"
    delivery_path = state_dir / "delivery.json"

    transport = Transport(sys.stdin, sys.stdout, float(config["ackTimeoutSeconds"]))
    adapter = JsonAdapter(transport, repository=config["repository"],
                          ack_timeout=float(config["ackTimeoutSeconds"]))

    initial = boards.initial_delivery_state(
        repository=config["repository"], root_issue=config["rootIssue"], run=config["run"],
        recipient_role=config["name"], recipient_session=config["session"],
        logical_board=config.get("board"), binding_generation=1)
    # Otto's reader memoizes per instance (a single scheduler slot), so every
    # poll gets a fresh reader; the on-disk ETag cache still spans polls.
    def new_reader():
        return boards.default_board_reader(
            cache_dir=cache_dir, scope="otto-omp:" + config["repository"])

    def emit_error(message: str, fatal: bool = False):
        transport.send({"v": PROTOCOL_VERSION, "type": "error",
                        "message": message, "fatal": fatal})

    poll = 0
    first = True
    interval = float(config["pollSeconds"])
    while True:
        if transport.stop_requested():
            return 0
        capture = first and config.get("baseline", True) and not delivery_path.exists()
        try:
            result = boards.watch_board_file(
                new_reader(), delivery_path, initial, capture=capture,
                adapter=adapter, extra_types=extra_types,
                actionable_types=actionable, trusted_authors=config["trusted"], **receipt_options)
        except boards.BoardReadError as exc:
            emit_error(f"board poll failed: {exc}")
            if first and not isinstance(exc, receipt_read_errors):
                # A first poll that never completes leaves the session unready.
                return 3
            # Keep the durable cursor and retry promptly even before readiness.
            if transport._stop.wait(min(interval, 5) if isinstance(exc, receipt_read_errors) else interval):
                return 0
            continue
        first = False
        poll += 1
        transport.send({
            "v": PROTOCOL_VERSION, "type": "ready" if poll == 1 else "status",
            "sessionId": config["sessionId"], "poll": poll,
            "binding": {"repository": config["repository"], "rootIssue": config["rootIssue"],
                        "run": config["run"], "role": config["name"], "session": config["session"],
                        "board": config.get("board")},
            "batch": len(result.batch), "pending": len(result.pending),
            "conflicts": len(result.conflicts),
        })
        # Blocking here unblocks promptly on a queued stop frame.
        if transport._stop.wait(interval):
            return 0
        transport.drain_stop()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except StopWatcher:
        raise SystemExit(0)
    except KeyboardInterrupt:
        raise SystemExit(130)
