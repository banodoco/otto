"""Slice 4: the independent external watchdog for the Otto controller.

One AWS Lambda, run every five minutes by EventBridge, that reads
``workspace/otto-controller/status/status.json`` and pages a human when the
controller's heartbeat is missing, unreadable, malformed or stale, or alert
delivery has been impaired for ten minutes. It is the only thing that can notice
a controller that is not running, so it shares nothing with it but the S3 object:
no controller code, no SQLite outbox, no GitHub credential.

It **never repairs anything**. There is no SSM call, no restart document and no
instance authority here: systemd restarts a crashed process on the host, and this
function only tells a person. Its IAM needs ``s3:GetObject`` on the status key,
``s3:GetObject``/``PutObject`` on the watchdog state key and publish rights on
the one destination.

Destination (``NOTIFY_DESTINATION``): ``sns`` (``SNS_TOPIC_ARN``; refused unless
the topic has a confirmed subscriber) or ``discord`` (``DISCORD_WEBHOOK_URL``).
Unset or unusable means the page is *not delivered*: the outage stays open, the
summary says ``unconfigured``/``degraded`` and every later run retries. A page
is recorded as paged only after the destination returned a receipt.

Environment: ``WATCHDOG_BUCKET`` (required), ``STATUS_KEY``, ``WATCHDOG_STATE_KEY``,
``MAX_STATUS_AGE_SEC`` (600), ``REMINDER_SEC`` (21600), ``DRY_RUN``.

Standard library plus ``boto3`` (present in the Lambda runtime, imported lazily).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

DEFAULT_STATUS_KEY = "workspace/otto-controller/status/status.json"
DEFAULT_STATE_KEY = "workspace/otto-controller/status/watchdog-state.json"
DEFAULT_MAX_AGE_SEC = 600
DELIVERY_GRACE_SEC = 600
DELIVERY = "delivery"
DEFAULT_REMINDER_SEC = 21600
#: A heartbeat stamped further ahead than this is malformed, not fresh.
FUTURE_SKEW_SEC = 120
STATUS_VERSION = 1
STATE_VERSION = 1
HTTP_TIMEOUT_SEC = 10

HEALTHY, STALE, MALFORMED, MISSING, UNREADABLE = "healthy", "stale", "malformed", "missing", "unreadable"


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    text = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _int_env(raw: Any, default: int) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


# --------------------------------------------------------------------------- #
# the verdict: a pure function over the status document
# --------------------------------------------------------------------------- #
def schema_problems(status: Any) -> list[str]:
    """Everything wrong with ``status`` against the published schema (empty: valid)."""
    if not isinstance(status, dict):
        return ["status is not a JSON object"]
    problems: list[str] = []
    if status.get("version") != STATUS_VERSION:
        problems.append(f"version is {status.get('version')!r}, expected {STATUS_VERSION}")
    if _parse_ts(status.get("tick_at")) is None:
        problems.append("tick_at is missing or not a timestamp")
    if not isinstance(status.get("holder"), str) or not status.get("holder"):
        problems.append("holder is missing")
    rows = status.get("schedules")
    if not isinstance(rows, list) or not rows:
        problems.append("schedules is missing or empty")
        return problems
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row.get("name"):
            problems.append(f"schedules[{index}] has no name")
            continue
        if not isinstance(row.get("enabled"), bool):
            problems.append(f"schedules[{index}].enabled is not a boolean")
        for field in ("next_run_at", "last_run_at"):
            value = row.get(field)
            if value is not None and _parse_ts(value) is None:
                problems.append(f"schedules[{index}].{field} is not a timestamp")
    return problems


def evaluate(status: Any, *, now: datetime, max_age: int) -> dict:
    """``{kind, healthy, age, reasons}`` for one decoded status document."""
    problems = schema_problems(status)
    if problems:
        return {"kind": MALFORMED, "healthy": False, "age": None, "reasons": problems[:5]}
    age = int((now - _parse_ts(status["tick_at"])).total_seconds())
    if age < -FUTURE_SKEW_SEC:
        return {"kind": MALFORMED, "healthy": False, "age": age,
                "reasons": [f"tick_at is {-age}s in the future"]}
    if age > max_age:
        return {"kind": STALE, "healthy": False, "age": age,
                "reasons": [f"tick_at is {age}s old (> {max_age}s)"]}
    if "delivery" in status:
        delivery = status["delivery"]
        if (not isinstance(delivery, dict) or delivery.get("status") not in ("ok", "degraded", "unconfigured")
                or any(type(delivery.get(k)) is not int or delivery[k] < 0
                       for k in ("pending", "oldest_pending_age_s"))):
            return {"kind": MALFORMED, "healthy": False, "age": age, "reasons": ["invalid delivery health"]}
        since = _parse_ts(delivery.get("degraded_since"))
        oldest = delivery["oldest_pending_age_s"]
        pending = delivery["pending"]
        if ((pending and oldest + age >= DELIVERY_GRACE_SEC)
                or (delivery["status"] != "ok" and
                    (since is None or (now - since).total_seconds() >= DELIVERY_GRACE_SEC))):
            return {"kind": DELIVERY, "healthy": False, "age": age,
                    "reasons": [f"Alert delivery {delivery['status']}: {pending} pending, oldest {oldest}s"]}
    return {"kind": HEALTHY, "healthy": True, "age": age, "reasons": []}


# --------------------------------------------------------------------------- #
# the state machine: a pure function over (state, verdict)
# --------------------------------------------------------------------------- #
def empty_state() -> dict:
    return {"version": STATE_VERSION, "outage": False, "kind": None, "first_bad_at": None,
            "paged_at": None, "last_reason": "", "updated_at": None}


def plan(state: Mapping[str, Any], verdict: Mapping[str, Any], *, now: datetime,
         reminder_sec: int) -> list[dict]:
    """The notices this run owes. Bookkeeping is applied by :func:`run` only on a receipt."""
    base = {**empty_state(), **{k: v for k, v in state.items() if k in empty_state()}}
    if verdict["healthy"]:
        if base["outage"] and base["paged_at"]:
            return [{"kind": "recovery", "severity": "info", "key": f"otto-watchdog-recovery:{base['first_bad_at']}",
                     "title": "Otto controller recovered",
                     "body": f"Controller health restored (outage began {base['first_bad_at']})."}]
        return []
    first = base["first_bad_at"] if base["outage"] and base["first_bad_at"] else _iso(now)
    paged_at = _parse_ts(base["paged_at"]) if base["outage"] else None
    if paged_at is not None and (now - paged_at).total_seconds() < reminder_sec:
        return []
    window = "initial" if paged_at is None else _iso(now)
    return [{"kind": "page", "severity": "urgent", "key": f"otto-watchdog-page:{first}:{window}",
             "title": ("Otto controller alert delivery impaired" if verdict["kind"] == DELIVERY
                       else f"Otto controller heartbeat {verdict['kind']}"),
             "body": "; ".join(verdict["reasons"]) or verdict["kind"]}]


# --------------------------------------------------------------------------- #
# destinations: a receipt or an explanation, never a guess
# --------------------------------------------------------------------------- #
def _sns_notifier(topic_arn: str, sns: Any) -> Callable[[dict], dict]:
    def send(notice: dict) -> dict:
        try:
            attributes = sns.get_topic_attributes(TopicArn=topic_arn).get("Attributes") or {}
            confirmed = int(attributes.get("SubscriptionsConfirmed", 0))
        except Exception as exc:  # noqa: BLE001 - unknown audience fails closed
            return {"ok": False, "error": f"SNS audience unreadable: {type(exc).__name__}"}
        if confirmed < 1:
            return {"ok": False, "error": "SNS topic has no confirmed subscriber"}
        try:
            out = sns.publish(TopicArn=topic_arn, Subject=notice["title"][:100],
                              Message=f"{notice['title']}\n\n{notice['body']}\n\nkey:{notice['key']}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"SNS publish failed: {type(exc).__name__}"}
        message_id = out.get("MessageId") if isinstance(out, dict) else None
        return {"ok": bool(message_id), "receipt": message_id,
                **({} if message_id else {"error": "SNS returned no MessageId"})}
    return send


def _discord_notifier(url: str, opener: Callable[..., Any] | None = None) -> Callable[[dict], dict]:
    opener = opener or urllib.request.urlopen

    def send(notice: dict) -> dict:
        target = url + ("&" if "?" in url else "?") + "wait=true"
        body = json.dumps({"content": f"**{notice['title']}**\n{notice['body']}\nkey:{notice['key']}"[:1900]})
        request = urllib.request.Request(target, data=body.encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "otto-controller-watchdog/1"})
        try:
            with opener(request, timeout=HTTP_TIMEOUT_SEC) as response:
                message_id = str(json.loads((response.read() or b"{}").decode("utf-8")).get("id") or "")
        except urllib.error.HTTPError as exc:
            return {"ok": False, "error": f"Discord HTTP {exc.code}"}
        except Exception as exc:  # noqa: BLE001 - a lost reply is not delivery
            return {"ok": False, "error": f"Discord send failed: {type(exc).__name__}"}
        return {"ok": bool(message_id), "receipt": message_id or None,
                **({} if message_id else {"error": "Discord reply carried no message id"})}
    return send


def build_notifier(env: Mapping[str, str], sns: Any = None) -> tuple[Callable[[dict], dict] | None, str]:
    """``(notifier, problem)``: exactly one destination, or why there is none."""
    kind = (env.get("NOTIFY_DESTINATION") or "").strip().lower()
    if kind == "sns":
        topic = env.get("SNS_TOPIC_ARN", "").strip()
        if not topic:
            return None, "NOTIFY_DESTINATION=sns but SNS_TOPIC_ARN is unset"
        if sns is None:
            import boto3  # noqa: PLC0415 - present in the Lambda runtime
            sns = boto3.client("sns", region_name=topic.split(":")[3] if topic.count(":") >= 5 else None)
        return _sns_notifier(topic, sns), ""
    if kind == "discord":
        url = env.get("DISCORD_WEBHOOK_URL", "").strip()
        if not url.startswith("https://"):
            return None, "NOTIFY_DESTINATION=discord but DISCORD_WEBHOOK_URL is not an https URL"
        return _discord_notifier(url), ""
    return None, "no destination configured (NOTIFY_DESTINATION=sns|discord)"


# --------------------------------------------------------------------------- #
# S3 I/O
# --------------------------------------------------------------------------- #
def _read_json(s3: Any, bucket: str, key: str) -> tuple[Any, str | None, str]:
    """``(document, error, kind)`` with kind ``ok`` | ``missing`` | ``unreadable`` | ``malformed``."""
    try:
        obj = s3.get_object(Bucket=bucket, Key=key)
        body = obj["Body"].read() if hasattr(obj["Body"], "read") else obj["Body"]
    except Exception as exc:  # noqa: BLE001
        text = f"{type(exc).__name__}: {exc}"
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""
        if code in ("NoSuchKey", "404") or "NoSuchKey" in text:
            return None, "object does not exist", "missing"
        return None, text[:200], "unreadable"
    try:
        return json.loads(bytes(body).decode("utf-8") if isinstance(body, (bytes, bytearray)) else body), None, "ok"
    except (ValueError, UnicodeDecodeError) as exc:
        return None, f"not JSON: {type(exc).__name__}", "malformed"


def _write_json(s3: Any, bucket: str, key: str, document: Mapping[str, Any]) -> None:
    s3.put_object(Bucket=bucket, Key=key, ContentType="application/json",
                  Body=(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))


# --------------------------------------------------------------------------- #
# one pass
# --------------------------------------------------------------------------- #
def run(env: Mapping[str, str], *, now: datetime | None = None, s3: Any = None,
        notifier: Callable[[dict], dict] | None = None, sns: Any = None) -> dict:
    """One watchdog pass; returns a summary and never raises for an expected fault."""
    moment = now or datetime.now(timezone.utc)
    bucket = (env.get("WATCHDOG_BUCKET") or "").strip()
    summary: dict = {"ok": True, "dry_run": str(env.get("DRY_RUN") or "") == "1",
                     "notices": [], "errors": []}
    if not bucket:
        return {**summary, "ok": False, "errors": ["WATCHDOG_BUCKET is not set"]}
    if s3 is None:
        import boto3  # noqa: PLC0415 - present in the Lambda runtime
        s3 = boto3.client("s3")
    status_key = env.get("STATUS_KEY") or DEFAULT_STATUS_KEY
    state_key = env.get("WATCHDOG_STATE_KEY") or DEFAULT_STATE_KEY

    document, error, kind = _read_json(s3, bucket, status_key)
    if kind == "ok":
        verdict = evaluate(document, now=moment, max_age=_int_env(env.get("MAX_STATUS_AGE_SEC"), DEFAULT_MAX_AGE_SEC))
    else:
        verdict = {"kind": kind, "healthy": False, "age": None, "reasons": [f"status.json {kind}: {error}"]}
    summary["verdict"] = verdict

    state_doc, state_error, state_kind = _read_json(s3, bucket, state_key)
    if state_kind == "ok" and isinstance(state_doc, dict):
        state = state_doc
    else:
        state = {}
        if state_kind != "missing":
            summary["errors"].append(f"watchdog state {state_kind}: {state_error}; treating as first run")
    base = {**empty_state(), **{k: v for k, v in state.items() if k in empty_state()}}

    notices = plan(state, verdict, now=moment, reminder_sec=_int_env(env.get("REMINDER_SEC"), DEFAULT_REMINDER_SEC))
    summary["notices"] = notices
    next_state = dict(base)
    if verdict["healthy"]:
        if not notices:  # nothing was ever paged for this outage: nothing to announce
            next_state = empty_state()
    else:
        if not base["outage"]:
            next_state.update(outage=True, first_bad_at=_iso(moment), paged_at=None)
        next_state.update(kind=verdict["kind"], last_reason="; ".join(verdict["reasons"])[:500])

    if notices and not summary["dry_run"]:
        if notifier is None:
            notifier, problem = build_notifier(env, sns=sns)
        else:
            problem = ""
        for notice in notices:
            result = notifier({**notice}) if notifier else {"ok": False, "error": problem}
            notice["delivery"] = {k: v for k, v in result.items() if k in ("ok", "receipt", "error")}
            if result.get("ok"):
                if notice["kind"] == "page":
                    next_state["paged_at"] = _iso(moment)
                else:
                    next_state = empty_state()
            else:
                summary["errors"].append(f"{notice['kind']} not delivered: {result.get('error')}")
    next_state["updated_at"] = _iso(moment)
    if not summary["dry_run"]:
        try:
            _write_json(s3, bucket, state_key, next_state)
        except Exception as exc:  # noqa: BLE001 - reported, never raised
            summary["errors"].append(f"could not persist watchdog state: {type(exc).__name__}")
    summary["state"] = next_state
    summary["ok"] = not summary["errors"]
    return summary


def _dry_run_override(event: Any) -> str | None:
    if isinstance(event, dict) and "dry_run" in event:
        return "1" if event["dry_run"] in (True, 1, "1", "true", "True") else "0"
    return None


def handler(event: Any = None, context: Any = None) -> dict:  # noqa: ARG001 - Lambda signature
    env = dict(os.environ)
    override = _dry_run_override(event)
    if override is not None:
        env["DRY_RUN"] = override
    return run(env)


lambda_handler = handler
