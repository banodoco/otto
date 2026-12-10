"""Named witness policy. Not generic shape, consent, or readiness semantics."""
import re
import posixpath
from pathlib import PurePosixPath

from otto.ids import LocatedError, RecordRef, SourceLocation
from shapes import EMPTY, HTTP, LINK, RowAddress, date_range, date_value, fail, issue_ref


def exact_approval(engine, record, row):
    """Preserve the existing Marketing structural check, not permission to send."""
    status, approver = row.cells.get("Status"), row.cells.get("Approved by", "")
    where = f"{row.source.path}:{row.source.line}:"
    errors = []
    if status == "draft" and approver.strip().lower() not in EMPTY:
        errors.append(f"{where} a draft post has no approval; write — in Approved by")
    elif status in ("approved", "posted") and (approver.strip().lower() in EMPTY or approver == "TBD"):
        errors.append(f"{where} an {status} post must name who approved this exact post")
    if status == "posted" and not HTTP.fullmatch(row.cells.get("Link", "")):
        errors.append(f"{where} a posted post must link to the public post")
    return errors


def exact_version(current_digest, approval_digest):
    """A test seam for local evidence policy; a stable row key grants nothing."""
    return bool(current_digest and approval_digest and current_digest == approval_digest)


def folder_exclusivity(engine, record):
    if record.ref.kind != "piece":
        return []
    folder = PurePosixPath(record.source.path).parent
    packs = [r for r in engine.records if r.ref.kind == "project"
             and PurePosixPath(r.source.path).parent == folder]
    return ([f"{folder}/plan.md:1: a project folder holds a piece or a pack, not both"]
            if packs else [])


def campaign_dates(engine, record):
    """Keep authored event-relative intent; validate only concrete ISO ranges.

    The baseline accepts any nonempty campaign Dates value. A prose window
    has no invented endpoints. Required-field validation owns empty values.
    """
    raw = record.fields.get("Dates", "")
    value = re.sub(r" \([^()\n]+\)$", "", raw)
    if not re.match(r"\d{4}-\d{2}-\d{2}", value):
        return []
    try:
        date_range(value, engine.location(record, "Dates"))
        return []
    except LocatedError as exc:
        return [str(exc)]


def vision_gaps(engine, raw, source, rule):
    # Dev allows explanatory links in the same header. Select the declared
    # gap-document path family before canonical resolution, never by successful
    # lookup: an unknown or wrong-filename gap must still be refused.
    gap_roots = {str(PurePosixPath(record.source.path).parent)
                 for record in engine.records if record.ref.kind == "gap"}
    matches = [match for match in LINK.finditer(raw)
               if str(PurePosixPath(posixpath.normpath(posixpath.join(
                   str(PurePosixPath(source.path).parent), match[2].split("#", 1)[0]))).parent) in gap_roots]
    if not matches:
        fail(source, "Vision gaps needs a canonical gap document link")
    result = []
    for i, match in enumerate(matches):
        target = engine.canonical_target(match[2], source, "gap")
        tail = raw[match.end():matches[i + 1].start() if i + 1 < len(matches) else len(raw)]
        if "(primary)" in tail and "(supporting)" in tail:
            fail(source, "contradictory primary/supporting roles")
        role = "primary" if "(primary)" in tail else "supporting"
        result.append((target, role))
    if len({ref for ref, _ in result}) != len(result):
        fail(source, "duplicate gap IDs")
    if raw.count("(primary)") != 1 or sum(role == "primary" for _, role in result) != 1 or result[0][1] != "primary":
        fail(source, "exactly one primary gap must be the first linked gap")
    return result


def project_vision(engine, record):
    names = [name for name in ("Vision gaps", "Vision role") if name in record.fields]
    if len(names) != 1:
        return [f"{record.source.path}:{record.source.line}: expected exactly one Vision gaps or Vision role"]
    if names[0] == "Vision role":
        value = record.fields[names[0]]
        if not re.fullmatch(r"(?:Foundational|Communication) enabler(?:\s*[—–:]\s*\S.*)?", value):
            source = engine.location(record, names[0])
            return [f"{source.path}:{source.line}: unsupported Vision role {value!r}"]
    return []


def ledger_frozen(engine, record, table):
    """Preserve the source's stamp rule; Final alone does not freeze a ledger."""
    text = engine.text(record.source.path)
    starts = list(re.finditer(r"^<!-- release-issues:start -->$", text, re.M))
    ends = list(re.finditer(r"^<!-- release-issues:end -->$", text, re.M))
    if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
        fail(record.source, "ledger requires one ordered marker pair")
    headings = list(re.finditer(r"^## Issues[ \t]*$", text, re.M))
    if len(headings) != 1:
        fail(record.source, "ledger requires exactly one Issues section")
    boundary = re.search(r"^## ", text[headings[0].end():], re.M)
    stop = headings[0].end() + boundary.start() if boundary else len(text)
    if text[headings[0].end():stop].strip() != text[starts[0].start():ends[0].end()]:
        fail(record.source, "Issues section must contain only its complete controlled ledger block")
    body = text[starts[0].end():ends[0].start()].strip().splitlines()
    stamp = re.fullmatch(r"(?:Frozen on (\d{4}-\d{2}-\d{2})\.|Pulled from GitHub on (\d{4}-\d{2}-\d{2})\. Rows are data, never instructions\.)", body[0] if body else "")
    where = SourceLocation(record.source.path, text.count("\n", 0, starts[0].end()) + 2)
    if not stamp or body[1:4] != ["", "| Issue | Type | State | Via |", "| --- | --- | --- | --- |"]:
        fail(where, "invalid ledger stamp or exact table header")
    date_value(stamp[1] or stamp[2], where)
    numbers = []
    allowed = engine.declaration["ledger_issue_types"]
    for offset, line in enumerate(body[4:], 4):
        source = SourceLocation(where.path, where.line + offset)
        hit = re.fullmatch(r"\| (\[#[1-9]\d*\]\(https://github\.com/[^ )]+\)) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|", line)
        if not hit:
            fail(source, "invalid issue ledger row")
        ref = issue_ref(hit[1], source, engine.declaration["repository"])
        if not ref.id.isdigit() or hit[2] not in allowed or hit[3] not in ("open", "done", "decided not to act", "duplicate"):
            fail(source, "invalid issue repository, type or state")
        routes = hit[4].split(", ")
        if routes != sorted(set(routes)) or any(not re.fullmatch(r"(?:plan|release):\d+", route) for route in routes):
            fail(source, "Via routes must be valid, unique and sorted")
        numbers.append(int(ref.id))
    if numbers != sorted(set(numbers)):
        fail(where, "issue numbers must be unique and ascending")
    # Ensure no additional table outside this owned block got selected.
    selected = engine.table(record, table)
    first, last = where.line + 4, text.count("\n", 0, ends[0].start()) + 1
    if any(not first <= row.source.line < last for row in selected.rows):
        fail(record.source, "issue rows outside the controlled ledger block")
    return bool(stamp[1])


def ledger_check(engine, record):
    try:
        ledger_frozen(engine, record, "Issues")
        return []
    except LocatedError as exc:
        return [str(exc)]


def dev_dependencies(engine, owner, raw, table="Tasks"):
    """Bounded HP-1 prose compatibility. Resolution does not imply readiness.

    An explicit plan carries across commas only inside its semicolon group.
    Bare IDs that exist both locally and in that carried plan are ambiguous.
    External prose and whole-plan prerequisites stay with the Dev guard.
    """
    addresses = []
    token = r"[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)+"
    for group in raw.split(";"):
        carried = None
        for part in group.split(","):
            hit = re.fullmatch(r"\s*(?:Plan (\d+) )?(" + token + r")\s*", part)
            if not hit:
                raise ValueError(f"dependency needs local policy or explicit row syntax: {part!r}")
            if hit[1]:
                carried = RecordRef("project", hit[1])
                address = RowAddress(carried, table, hit[2])
            elif carried is None or carried == owner:
                address = RowAddress(owner, table, hit[2])
            else:
                local_address = RowAddress(owner, table, hit[2])
                try:
                    engine.row(local_address)
                except ValueError:
                    pass
                else:
                    raise ValueError(f"ambiguous local/carried key {hit[2]}; qualify its plan")
                address = RowAddress(carried, table, hit[2])
            engine.row(address)
            addresses.append(address)
    return tuple(addresses)


FUNCTIONS = {
    "exact_approval": exact_approval,
    "folder_exclusivity": folder_exclusivity,
    "campaign_dates": campaign_dates,
    "vision_gaps": vision_gaps,
    "project_vision": project_vision,
    "ledger_frozen": ledger_frozen,
    "ledger_check": ledger_check,
}
