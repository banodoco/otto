"""Read a project's existing tasks.md through the dispatch card port."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace

from .dispatch_types import Card, canonical_scope, canonical_task
from .ids import RecordRef, SourceLocation
from .tables import select_table
from .templates import _task_cell, _task_contract_errors, read_task_rows


_HEADER = ("Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress")


def _local_part(row):
    """Keep local ID checks even when the host resolves a mixed clause."""
    if row.depends_on in {"", "—", "-"}:
        return row
    cells = row.depends_on.split(",")
    local = []
    for cell in cells:
        ref, remainder = _task_cell(cell.strip())
        if not cell.strip():
            raise ValueError(f"tasks.md:{row.line}: empty dependency")
        if ref is not None and not remainder:
            local.append(cell)
    return row if len(local) == len(cells) else replace(row, depends_on=",".join(local))


def project_cards(project, text, *, bind, task_header=None, resolve_dependencies=None) -> tuple[Card, ...]:
    """Bind each live Markdown row in source order without granting authority.

    Supply common_shape(workspace).task_header for a custom pack. The trusted
    cards reader binds (task_ref, TaskRow, zero_based_order) to a Card, including
    source identity, actors, execution facts and any domain-specific gates.
    Local dependencies are additive. A checked box alone never proves closure.
    Optional resolve_dependencies(card, row) maps the entire mixed or prose
    clause to additional task refs and/or condition objects. None means CHECK.
    """
    if not canonical_scope(project).startswith("project:"):
        raise ValueError("expected a canonical project reference")
    prefix = "task:" + project.removeprefix("project:") + "/"
    header = _HEADER if task_header is None else tuple(task_header)
    # Require exactly one contiguous task table before binding any row. The
    # reporting parser alone intentionally skips orphan rows after a break.
    table = select_table(text, owner=RecordRef.parse(project), owner_source=SourceLocation("tasks.md", 1),
                         table="tasks", header=header, layout="omit", leading_token=True)
    rows = read_task_rows(text, header)
    if not rows or table.count != len(rows) or not set(_HEADER[1:]).issubset(header[1:]):
        raise ValueError(f"{project}: missing tasks or ambiguous task header")
    ids = Counter(row.task_id for row in rows if row.well_formed and row.task_id)
    local_rows = rows if resolve_dependencies is None else tuple(map(_local_part, rows))
    errors = _task_contract_errors(local_rows, f"{project}/tasks.md", ids)
    if errors:
        raise errors[0]

    cards = []
    for order, (row, local) in enumerate(zip(rows, local_rows, strict=True)):
        task = prefix + row.task_id
        card = bind(task, row, order)
        if not isinstance(card, Card) or card.task != task:
            raise ValueError(f"{task}: missing or mismatched card binding")
        deps = [canonical_task(dep) for dep in card.dependencies]
        if any(dep.startswith(prefix) and dep[len(prefix):] not in ids for dep in deps):
            raise ValueError(f"{task}: unknown local dependency in card binding")
        conditions = list(card.conditions)
        errors = card.readiness_errors
        if row.depends_on != local.depends_on:
            gates = resolve_dependencies(card, row)
            if gates is None or gates == ():
                errors = (*errors, "unresolved dependency: " + row.depends_on)
            elif not isinstance(gates, tuple):
                raise ValueError(f"{task}: expected tuple of task references or conditions")
            else:
                for gate in gates:
                    if isinstance(gate, Mapping) and gate.get("task") == task:
                        conditions.append(gate)
                    else:
                        dep = canonical_task(gate)
                        if dep.startswith(prefix):
                            raise ValueError(f"{task}: expected external task dependency")
                        deps.append(dep)
        if local.depends_on not in {"", "—", "-"}:
            # The pack contract above checked each reference against the local IDs.
            deps.extend(prefix + _task_cell(cell.strip())[0] for cell in local.depends_on.split(","))
        if task in deps:
            raise ValueError(f"{task}: task cannot depend on itself")
        closed = row.progress.startswith("[x]")
        if closed and card.terminal_evidence is None:
            errors = (*errors, "checked progress requires verified closure")
        cards.append(replace(card, dependencies=tuple(dict.fromkeys(deps)),
                             conditions=tuple(conditions), progress_closed=closed, readiness_errors=errors))
    return tuple(cards)
