"""Read-only run preparation and start checks.

``run prepare`` explains a candidate run against the workspace's configured
trusted repository and ref, and ``run check-start`` re-observes that source
and compares a supplied run record before dispatch. Neither command launches
anything, updates a pin, repairs a record or creates an approval.

Both commands delegate the source and selection inspection to the engine's
``inspect_current_delivery`` (``otto.transitions``) rather than re-implementing
it, so an advertised ref that moved, drifted selected records and uncheckable
evidence refuse in the same way here as in the delivery guard.

Findings stay in two separate lists. Blockers are mismatches, missing or
stale required identity and unverifiable evidence. Owner decisions are
outstanding decisions a person must make; each names its deciding role and
the exact clearing step. A decision is never reported as a blocker, and
clearing blockers never creates the owner's decision. The exit status is
zero only when there are no blockers and no outstanding owner decisions.
"""
from argparse import Namespace
from pathlib import Path
import json

from .config import read_declaration
from .core.delivery import RUN_CONTEXT, SELECTION, validate_planning_trust
from .transitions import inspect_current_delivery


IDENTITY_FIELDS = ("repository", "ref", "source")
# Every field a run record must carry, besides its owner decisions. The
# binding fields mirror the delivery guard's selection and run context, so
# the same receipts and Run start binding are checked at start time.
RECORD_FIELDS = IDENTITY_FIELDS + tuple(
    name for name in SELECTION + RUN_CONTEXT if name != "source")
DECISION_FIELDS = {"id", "deciding_role", "clearing_step", "evidence"}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate record key {key}")
        result[key] = value
    return result


def _trust(workspace):
    """The configured trusted origins and ref, or the reason there are none."""
    declaration, _ = read_declaration(workspace.root / "otto.toml")
    return validate_planning_trust(declaration.get("delivery"))


def _candidate(workspace, source, selection):
    candidate = {"repositories": [], "ref": None, "source": source, **selection}
    try:
        origins, ref = _trust(workspace)
    except (OSError, UnicodeError, ValueError):
        return candidate
    candidate["repositories"] = sorted(origins)
    candidate["ref"] = ref
    return candidate


def _parse_owner_decisions(values):
    decisions, errors = [], []
    seen = set()
    for value in values or ():
        parts = value.split("|") if isinstance(value, str) else []
        if len(parts) != 3 or not all(part.strip() for part in parts):
            errors.append(f"owner decision must be ID|DECIDING-ROLE|CLEARING-STEP: {value!r}")
            continue
        decision = {"id": parts[0].strip(), "deciding_role": parts[1].strip(),
                    "clearing_step": parts[2].strip()}
        if decision["id"] in seen:
            errors.append(f"duplicate owner decision {decision['id']}")
            continue
        seen.add(decision["id"])
        decisions.append(decision)
    return decisions, errors


def _record_owner_decisions(record, blockers):
    decisions = []
    raw = record.get("owner_decisions", [])
    if not isinstance(raw, list):
        blockers.append("record owner_decisions must be an array")
        return decisions
    seen = set()
    for entry in raw:
        if (not isinstance(entry, dict) or not set(entry) <= DECISION_FIELDS
                or set(entry) < {"id", "deciding_role", "clearing_step"}
                or not all(isinstance(entry[key], str) and entry[key].strip()
                           for key in entry)):
            blockers.append(f"record owner decision is malformed: {entry!r}")
            continue
        if entry["id"] in seen:
            blockers.append(f"duplicate owner decision {entry['id']}")
            continue
        seen.add(entry["id"])
        decisions.append({key: entry[key] for key in
                          ("id", "deciding_role", "clearing_step", "evidence") if key in entry})
    return decisions


def _inspect(workspace, values, blockers, *, composed=None):
    arguments = Namespace(**{name: values.get(name) for name in SELECTION + RUN_CONTEXT})
    findings, scopes = inspect_current_delivery(workspace, arguments, composed=composed)
    for finding in findings:
        if finding not in blockers:
            blockers.append(finding)
    diagnostics = [f"live scope {lane} {project} {task}: {scope}"
                   for lane, project, task, scope in scopes]
    return diagnostics


def _report(command, candidate, blockers, owner_decisions, diagnostics=()):
    return {"command": command, "read_only": True, "candidate": candidate,
            "blockers": blockers, "owner_decisions": owner_decisions,
            "diagnostics": list(diagnostics),
            "refused": bool(blockers or owner_decisions)}


def prepare_run(workspace, args, *, composed=None):
    """Explain the candidate for a run; never write, launch or approve."""
    values = {name: getattr(args, name, None) for name in SELECTION + RUN_CONTEXT}
    owner_decisions, blockers = _parse_owner_decisions(getattr(args, "owner_decision", None))
    selection = {name: values[name] for name in ("release", "lane", "project", "task")}
    candidate = _candidate(workspace, values["source"], selection)
    diagnostics = _inspect(workspace, values, blockers, composed=composed)
    return _report("run prepare", candidate, blockers, owner_decisions, diagnostics)


def _load_record(path):
    with Path(path).open(encoding="utf-8") as stream:
        record = json.load(stream, object_pairs_hook=_unique_pairs)
    if not isinstance(record, dict):
        raise ValueError("run record must be a JSON object")
    return record


def check_start(workspace, args, *, composed=None):
    """Refuse start unless the record matches the re-observed pinned source."""
    blockers = []
    try:
        record = _load_record(args.record)
    except (OSError, UnicodeError, ValueError) as exc:
        return _report("run check-start", _candidate(workspace, None, {}),
                       [f"run record cannot be read: {exc}"], [])
    for name in sorted(set(record) - set(RECORD_FIELDS) - {"owner_decisions"}):
        blockers.append(f"record: unknown field {name}")
    for name in IDENTITY_FIELDS:
        if not isinstance(record.get(name), str) or not record.get(name).strip():
            blockers.append(f"record: missing field {name}")
    try:
        origins, ref = _trust(workspace)
    except (OSError, UnicodeError, ValueError) as exc:
        blockers.append(str(exc))
    else:
        if isinstance(record.get("repository"), str) and record["repository"] not in origins:
            blockers.append("record repository does not match the configured trusted repository")
        if isinstance(record.get("ref"), str) and record["ref"] != ref:
            blockers.append(f"record ref {record['ref']!r} does not match the configured ref {ref!r}")
    owner_decisions = _record_owner_decisions(record, blockers)
    values = {name: record.get(name) for name in SELECTION + RUN_CONTEXT}
    selection = {name: record.get(name) for name in ("release", "lane", "project", "task")}
    candidate = _candidate(workspace, record.get("source"), selection)
    diagnostics = _inspect(workspace, values, blockers, composed=composed)
    return _report("run check-start", candidate, blockers, owner_decisions, diagnostics)


def render(report):
    lines = [f"{report['command']}: {'refused' if report['refused'] else 'ready'} (read-only)"]
    candidate = report["candidate"]
    lines.append(f"candidate: repositories={candidate['repositories']} "
                 f"ref={candidate['ref']} source={candidate['source']} "
                 f"release={candidate.get('release')} lane={candidate.get('lane')} "
                 f"project={candidate.get('project')} task={candidate.get('task')}")
    lines.append("blockers:")
    lines.extend(f"- {blocker}" for blocker in report["blockers"])
    if not report["blockers"]:
        lines.append("- none")
    lines.append("owner decisions:")
    for decision in report["owner_decisions"]:
        lines.append(f"- {decision['id']} (deciding role: {decision['deciding_role']}): "
                     f"{decision['clearing_step']}")
    if not report["owner_decisions"]:
        lines.append("- none")
    if report["diagnostics"]:
        lines.append("diagnostics:")
        lines.extend(f"- {item}" for item in report["diagnostics"])
    return "\n".join(lines) + "\n"


def add_arguments(parser, *, require_record):
    if require_record:
        parser.add_argument("--record", type=Path, required=True,
                            help="JSON run record to compare with the pinned source")
    else:
        for name in SELECTION + RUN_CONTEXT:
            parser.add_argument("--" + name.replace("_", "-"))
        parser.add_argument("--owner-decision", action="append", default=[],
                            metavar="ID|DECIDING-ROLE|CLEARING-STEP",
                            help="one outstanding owner decision; repeat as needed")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")


def run_command(workspace, args, *, composed=None):
    report = (check_start(workspace, args, composed=composed)
              if args.run_command == "check-start"
              else prepare_run(workspace, args, composed=composed))
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render(report), end="")
    return int(report["refused"])
