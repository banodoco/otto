"""Run the same planted Marketing cases through each configured provider.

Invoke separately with the pinned interpreter on the prepared baseline and
the task interpreter on the prepared candidate. Only temporary copies are
changed. This front door never imports the disabled old candidate adapter.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib
from types import SimpleNamespace

from manager import require_disposable


SYNTHETIC = "projects/ds1-diagnostic/README.md"
ORDINARY = ("Channel", "Planned", "Status", "Approved by", "Link")
PACKAGE = ("Deliverable", *ORDINARY)


def authored_case(channel, *, series="creative-journey", planned="2026-12-07",
                  status="draft", approver="—", link="—", deliverable=None,
                  post_channel=None, duplicate_series=False, indent_channels=False,
                  empty=False):
    """Fixed synthetic authored strings, not expected output from either reader."""
    fields = ["# DS1 diagnostic", "", "**Status:** queued", f"**Series:** {series}"]
    if duplicate_series:
        fields.append(f"**Series:** {series}")
    fields.extend([
        ("  " if indent_channels else "") + f"**Channels:** {'—' if empty else channel}",
        "**Campaign:** —", "", "## Posts", "",
    ])
    header = PACKAGE if deliverable is not None else ORDINARY
    fields.extend(["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)])
    if not empty:
        row = [post_channel or channel, planned, status, approver, link]
        if deliverable is not None:
            row.insert(0, deliverable)
        fields.append("| " + " | ".join(row) + " |")
    return "\n".join(fields) + "\n"


def cases(first, second):
    """name, authored document, expected baseline/candidate acceptance."""
    return (
        ("valid_ordinary", authored_case(first), True, True),
        ("valid_package", authored_case(first, series="made-with-astrid",
                                         deliverable="creative-work"), True, True),
        ("draft_approver", authored_case(first, approver="POM"), False, False),
        ("approved_tbd", authored_case(first, status="approved", approver="TBD"), False, False),
        ("posted_markdown", authored_case(first, status="posted", approver="POM",
                                           link="[post](https://example.test/1)"), True, True),
        ("posted_missing_link", authored_case(first, status="posted", approver="POM"), False, False),
        ("invalid_deliverable", authored_case(first, series="made-with-astrid",
                                               deliverable="unknown"), False, False),
        ("channel_not_in_header", authored_case(first, post_channel=second), False, False),
        ("duplicate_series", authored_case(first, duplicate_series=True), False, False),
        ("two_space_channels", authored_case(first, indent_channels=True), True, True),
        ("empty_channels_empty_posts", authored_case(first, empty=True), True, True),
        ("impossible_date", authored_case(first, planned="2026-02-31"), True, False),
        ("timed_planned", authored_case(first, planned="2026-12-07T12:00Z"), False, False),
    )


def configured_module(root, marker):
    """Read only the declared adapter path; no legacy-import fallback."""
    root = Path(root).resolve()
    config = tomllib.loads((root / "otto.toml").read_text(encoding="utf-8"))
    adapter = config["adapters"]
    relative = adapter["module"]
    expected = ("scripts/ds1/provider.py" if marker["role"] == "candidate"
                else "scripts/workspace.py")
    if relative != expected:
        raise ValueError(f"{marker['role']} must declare {expected}, found {relative}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("configured adapter must be a file in the disposable workspace")
    if marker["role"] == "candidate" and (root / "scripts/workspace.py").exists():
        raise ValueError("candidate legacy adapter has not been disabled")
    if adapter.get("records") != "load_header_links" or config["checks"]["register"] != "register_checks":
        raise ValueError("Marketing provider export declarations changed")
    name = "ds1_diagnostic_provider_" + hashlib.sha256(str(path).encode()).hexdigest()
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load configured provider {relative}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    before = list(sys.path)
    try:
        sys.path.insert(0, str(path.parent))
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = before
    for export in ("load_header_links", "register_checks"):
        if not callable(getattr(module, export, None)):
            raise TypeError(f"configured provider lacks callable {export}")
    return module, relative


def normalized(diagnostic, root):
    """Keep every fixture message and location; unrelated errors fail the run."""
    message = str(diagnostic).replace(str(root) + "/", "")
    source = getattr(diagnostic, "source", None)
    if source is not None and str(source.path).replace("\\", "/").endswith(SYNTHETIC):
        if not re.search(re.escape(SYNTHETIC) + r":\d+:", message):
            message = f"{SYNTHETIC}:{source.line}: {getattr(diagnostic, 'message', message)}"
    # Compare primary refusal locations. The candidate may additionally name
    # the first occurrence in duplicate diagnostics; preserve that in messages.
    locations = [int(hit) for hit in re.findall(r"^" + re.escape(SYNTHETIC) + r":(\d+)(?::|\b)", message)]
    if not locations:
        raise RuntimeError(f"provider failed outside the planted fixture: {message}") from (
            diagnostic if isinstance(diagnostic, BaseException) else None)
    return message, locations


def evaluate(root, marker):
    from otto.config import load_workspace

    root = Path(root).resolve()
    messages, locations, checks_run = [], [], []

    def retain(diagnostic):
        message, lines = normalized(diagnostic, root)
        messages.append(message)
        locations.extend(lines)

    try:
        workspace = load_workspace(root)
        module, relative = configured_module(root, marker)
    except Exception as exc:
        retain(exc)
        return {"accepted": False, "source_lines": sorted(set(locations)),
                "messages": sorted(set(messages)), "checks_run": checks_run,
                "stopped_at": "workspace_or_provider_load"}
    try:
        batch = module.load_header_links(workspace)
        if not hasattr(batch, "records") or not hasattr(batch, "relationships"):
            raise TypeError("records provider did not return a RecordBatch")
    except Exception as exc:
        retain(exc)
    checks = module.register_checks(workspace)
    if not isinstance(checks, (tuple, list)) or not checks:
        raise TypeError("configured check factory must return a nonempty check registry")
    for check in checks:
        checks_run.append(check.id)
        try:
            findings = check.run(SimpleNamespace(workspace=workspace))
            if not isinstance(findings, list) or not all(isinstance(item, str) for item in findings):
                raise TypeError(f"check {check.id} returned an invalid diagnostic list")
            for finding in findings:
                retain(finding)
        except Exception as exc:
            retain(exc)
    return {"accepted": not messages, "source_lines": sorted(set(locations)),
            "messages": sorted(set(messages)), "checks_run": checks_run,
            "provider": relative}


def existing_references(root):
    from otto.config import load_workspace
    from otto.records import read_record

    workspace = load_workspace(root)
    identities = {}
    for name in ("channel", "series"):
        kind = next(kind for kind in workspace.record_kinds if kind.name == name)
        identities[name] = sorted(record.ref.id for path in workspace.sources[name]
                                  for record in read_record(workspace, kind, path).records)
    if len(identities["channel"]) < 2:
        raise ValueError("paired diagnostic requires two existing valid channels")
    if not {"creative-journey", "made-with-astrid"}.issubset(identities["series"]):
        raise ValueError("current ordinary and package series records are missing")
    return identities["channel"][:2]


def run(root, output):
    root = root.resolve()
    marker = require_disposable(root)
    if marker["consumer"] != "marketing" or marker["role"] not in ("baseline", "candidate"):
        raise ValueError("diagnostic cases require prepared Marketing baseline or candidate")
    if (root / SYNTHETIC).exists():
        raise ValueError("synthetic diagnostic path already exists in the source disposable")
    report = {"identity": marker, "fixture_path": SYNTHETIC, "cases": {}}
    ignore = shutil.ignore_patterns(".git", "__pycache__")
    with tempfile.TemporaryDirectory(prefix="otto-ds1-diagnostics-") as temporary:
        scratch = Path(temporary)
        seed = scratch / "seed"
        # Generated skill packages link back to the repo. Copy the links, not
        # their targets, at both stages; keep the generated package bytes.
        shutil.copytree(root, seed, symlinks=True, ignore=ignore)
        # A seed error is outside the fixture and is an explicit setup failure.
        preflight = evaluate(seed, marker)
        if not preflight["accepted"]:
            raise AssertionError("unplanted disposable consumer did not pass its configured checks")
        first, second = existing_references(seed)
        report["selected_channels"] = [first, second]
        for name, authored, baseline_accepts, candidate_accepts in cases(first, second):
            workspace = scratch / name / "workspace"
            shutil.copytree(seed, workspace, symlinks=True, ignore=ignore)
            destination = workspace / SYNTHETIC
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(authored, encoding="utf-8")
            result = evaluate(workspace, marker)
            expected = candidate_accepts if marker["role"] == "candidate" else baseline_accepts
            result.update(expected_accepted=expected,
                          matches_expectation=result["accepted"] == expected,
                          intentional_tightening=baseline_accepts != candidate_accepts)
            if not result["accepted"] and not result["source_lines"]:
                raise AssertionError(f"{name}: refusal has no authored source location")
            report["cases"][name] = result
    report["result"] = "PASS" if all(case["matches_expectation"] for case in report["cases"].values()) else "FAIL"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"result": report["result"], "cases": len(report["cases"]),
                      "role": marker["role"], "output": str(output)}))
    return 0 if report["result"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return run(args.root, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
