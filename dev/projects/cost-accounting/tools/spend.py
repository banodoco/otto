#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["google-auth[requests]>=2.38,<3"]
# ///
"""Daily gross cloud costs. Run ./spend.py [YYYY-MM-DD] [--json] [--google-csv FILE].
AWS and Modal use UTC. Google defaults to the console's Pacific day.
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo

GPU = re.compile(r"\b(?:GPU|NVIDIA|[ABHTPLV]\d{1,3}[a-z]*|RTX\s*\d+|GB\d+)\b", re.I)


def setting(key):
    value = os.getenv(key, "").strip()
    if not value:
        raise RuntimeError(f"Configure {key} on the collecting host")
    return value


def charge(rows, kind, name, amount, **dimensions):
    value = D(amount)
    if not value.is_finite():
        raise ValueError("Non-finite provider amount")
    rows[kind, name] += value
    if isinstance(rows, Charges):
        rows.lines.append(dict(category=kind, name=name, amount=value, **dimensions))


class Charges(defaultdict):
    """Keep the original charge dimensions alongside the human-readable rollup."""

    def __init__(self):
        super().__init__(D)
        self.lines = []


def cli(*cmd):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=100)
    if result.returncode:
        # Never include raw CLI output or auth material in reports.
        raise RuntimeError(f"Billing CLI exited {result.returncode}. Check the configured profile.")
    return json.loads(result.stdout, parse_float=D)


def aws(day, end, rows):
    data = cli(
        "aws",
        "ce",
        "get-cost-and-usage",
        "--profile",
        setting("SPEND_AWS_PROFILE"),
        "--region",
        "us-east-1",
        "--time-period",
        f"Start={day},End={end}",
        "--granularity",
        "DAILY",
        "--metrics",
        "UnblendedCost",
        "--group-by",
        "Type=DIMENSION,Key=SERVICE",
        "Type=DIMENSION,Key=USAGE_TYPE",
        "--output",
        "json",
        "--no-cli-pager",
        "--filter",
        '{"Dimensions":{"Key":"RECORD_TYPE","Values":["Usage"]}}',
    )
    (result,) = data["ResultsByTime"]
    if result["TimePeriod"] != {"Start": str(day), "End": str(end)} or data.get("NextPageToken"):
        raise ValueError("AWS returned an incomplete report")
    for item in result["Groups"]:
        service, usage = item["Keys"]
        metric = item["Metrics"]["UnblendedCost"]
        if metric["Unit"] != "USD":
            raise ValueError("Unexpected AWS currency")
        kind, name = "Other", service
        if "Bedrock" in service and "token" in usage.lower():
            kind = "LLM"
            name = re.sub(r"\s*\((?:Amazon )?Bedrock Edition\)$", "", service)
            if name in ("Amazon Bedrock", "Bedrock"):
                name = re.sub(r"^[A-Z0-9]+-", "", usage)
                name = re.split(r"[-_:](?:mantle|input|output|cache|tokens?)\b", name, flags=re.I)[0]
        elif "Bedrock" in service:
            name = usage
        elif m := re.search(r"(?:BoxUsage|SpotUsage|HostBoxUsage|DedicatedUsage):([^: ]+)", usage):
            name = m[1]
            kind = "GPU" if re.match(r"^(?:g|p)\d|^gr\d", name) else "VM"
        elif "SageMaker" in service and (m := re.search(r"ml\.[gp]\d[\w.-]*", usage)):
            kind, name = "GPU", m[0]
        charge(rows, kind, name, metric["Amount"], service=service, usage_type=usage)
    return "Cost Explorer • UTC" + (" • estimated" if result["Estimated"] else "")


def modal(day, end, rows):
    data = cli(
        "modal",
        "billing",
        "report",
        "--start",
        str(day),
        "--end",
        str(end),
        "--profile",
        setting("SPEND_MODAL_PROFILE"),
        "--show-resources",
        "--json",
    )
    for item in data:
        if item["interval_start"][:10] != str(day):
            raise ValueError("Unexpected Modal interval")
        name = item["resource"] or "Unspecified"
        if "token" in name.lower():
            kind, name = "LLM", (item["description"] or item["object_id"]).removeprefix("ep-")
        else:
            kind = "GPU" if GPU.search(name) else "Other"
        charge(
            rows,
            kind,
            name,
            item["cost"],
            resource=item["resource"],
            object_id=item.get("object_id"),
            environment=item.get("environment"),
            description=item.get("description"),
        )
    return "Modal billing • UTC"


def bigquery(day, zone):
    project = setting("SPEND_GOOGLE_PROJECT")
    table = setting("SPEND_GOOGLE_TABLE")
    location = setting("SPEND_GOOGLE_LOCATION")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        raise ValueError("Invalid Google query project")
    if not re.fullmatch(r"[a-z][a-z0-9-]*\.[A-Za-z0-9_]+\.gcp_billing_export_v1_[A-Za-z0-9_]+", table):
        raise ValueError("Expected project.dataset.gcp_billing_export_v1_...")

    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/bigquery.readonly"])
    sql = f"""SELECT service.description, sku.description, currency,
                     SUM(CAST(cost AS NUMERIC)) AS gross
              FROM `{table}`
              WHERE DATE(usage_start_time, @zone) = @day AND cost_type = 'regular'
              GROUP BY 1,2,3"""
    payload = dict(
        query=sql,
        useLegacySql=False,
        location=location,
        maximumBytesBilled="1000000000",
        parameterMode="NAMED",
        timeoutMs=30000,
        queryParameters=[
            dict(name=n, parameterType=dict(type=t), parameterValue=dict(value=v))
            for n, t, v in [("day", "DATE", str(day)), ("zone", "STRING", zone)]
        ],
    )
    with AuthorizedSession(creds) as session:
        response = session.post(
            f"https://bigquery.googleapis.com/bigquery/v2/projects/{project}/queries",
            json=payload,
            timeout=60,
        )
        if response.status_code == 404:
            raise RuntimeError("BigQuery export table unavailable. Backfill may still be pending.")
        response.raise_for_status()
        data = response.json()
        if (
            not data.get("jobComplete")
            or data.get("pageToken")
            or len(data.get("rows", [])) != int(data.get("totalRows", 0))
        ):
            raise RuntimeError("Incomplete BigQuery result. Retry later.")
        for record in data.get("rows", []):
            yield tuple(c["v"] for c in record["f"])


def csv_data(path, day):
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["Date"] == str(day):
                yield (
                    r["Service description"],
                    r["SKU description"],
                    "EUR",
                    r["Usage cost (€)"].replace(",", ""),
                )


def google(day, rows, path, zone):
    source = csv_data(path, day) if path else bigquery(day, zone)
    for service, sku, currency, amount in source:
        if currency != "EUR":
            raise ValueError("Unexpected Google billing currency")
        if re.search(r"\b(?:GPU|NVIDIA)\b", sku, re.I):
            kind, name = "GPU", sku
        elif service in (
            "Vertex AI",
            "Gemini API",
            "Generative Language API",
            "Generative AI API",
        ) and re.search(r"\b(?:tokens?|input|output|caching|context cache)\b", sku, re.I):
            kind = "LLM"
            name = (
                re.split(
                    r"\s+(?:Global|Regional|Text|Image|Audio|Video|Multimodal|Input|Output|Cached|Caching|Tokens?)\b",
                    sku,
                    flags=re.I,
                )[0]
                or sku
            )
        else:
            kind, name = "Other", sku
        charge(rows, kind, name, amount, service=service, sku=sku)
    return ("Google CSV • rounded SKUs" if path else "BigQuery") + " • " + zone


def money(value):
    return str(value.quantize(D("0.01"), rounding=ROUND_HALF_UP))


def report(args):
    day = args.day
    end = day + timedelta(days=1)
    output = {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "date": str(day),
        "basis": "usage before credits",
        "providers": {},
    }
    for provider, currency, fetch in [
        ("AWS", "USD", aws),
        ("Modal", "USD", modal),
        ("Google", "EUR", None),
    ]:
        rows = Charges()
        try:
            if fetch:
                source = fetch(day, end, rows)
            else:
                source = google(day, rows, args.google_csv, args.google_zone)
            if not rows:
                raise RuntimeError("No rows reported. Check date, usage and billing delay.")
            groups = {}
            for kind in ["LLM", "GPU", "VM", "Other"]:
                parts = {k: v for (t, k), v in sorted(rows.items(), key=lambda x: -x[1]) if t == kind}
                groups[kind] = {"total": money(sum(parts.values(), D(0))), "items": parts}
            output["providers"][provider] = dict(
                source=source,
                zone=args.google_zone if provider == "Google" else "UTC",
                currency=currency,
                lines=rows.lines,
                total=money(sum(rows.values(), D(0))),
                groups=groups,
            )
        except Exception as exc:
            output["providers"][provider] = {
                "error": f"{type(exc).__name__}: {exc}"
                if isinstance(exc, RuntimeError) or type(exc) is ValueError
                else type(exc).__name__ + " (check provider login or network)"
            }
    return output


def display(result):
    print(result["date"], "• Usage before credits • recent dates can change")
    for p, r in result["providers"].items():
        if "error" in r:
            print(f"\n{p} unavailable — {r['error']}")
            continue
        print(f"\n{p}  {r['currency']} {r['total']}  ({r['source']})")
        for label, group in r["groups"].items():
            print(f"  {label:<8} {group['total']:>10}")
            for name, value in group["items"].items():
                if value:
                    text = money(value) if abs(value) >= D(".005") else "<0.01" if value > 0 else ">-0.01"
                    print(f"    {text:>15}  {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "day", type=date.fromisoformat, nargs="?", help="YYYY-MM-DD, default yesterday in --google-zone"
    )
    parser.add_argument(
        "--json", action="store_true", help="include unrounded item costs as decimal strings"
    )
    parser.add_argument(
        "--google-csv", type=Path, help="use Google Date › SKU report in EUR instead of BigQuery"
    )
    parser.add_argument(
        "--google-zone", choices=["America/Los_Angeles", "UTC"], default="America/Los_Angeles"
    )
    args = parser.parse_args()
    if args.google_csv and args.google_zone == "UTC":
        parser.error("Google console CSV uses Pacific dates")
    args.day = args.day or datetime.now(ZoneInfo(args.google_zone)).date() - timedelta(days=1)
    result = report(args)
    if args.json:
        print(json.dumps(result, default=str, indent=2, ensure_ascii=False))
    else:
        display(result)
    sys.exit(int(any("error" in r for r in result["providers"].values())))
