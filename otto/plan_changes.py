"""Use the dated editor for rank changes and whole-plan previews."""

from datetime import datetime, timezone

from . import dated_edit
from .dated_source import TIMES, _check_priority, _require, _text, read_sources


def _observed_at():
    # As in plan.build, a future display clock cannot release pending receipts.
    return datetime.now(timezone.utc).isoformat()


def _resolve(bundle, ref):
    """Only item IDs may be abbreviated. Record dates always use the full key."""
    if "::" in _text(ref, "reference"):
        return ref
    matches = [key for key, row in bundle["nodes"].items()
               if row["kind"] != "record" and row["id"] == ref]
    _require(matches, f"unknown planning ID {ref!r}")
    _require(len(matches) == 1, f"ambiguous ID {ref!r}, use workspace::record::id")
    return matches[0]


def _change(ref, fields, actor):
    _require(isinstance(fields, dict) and fields and fields.keys() <= {*TIMES, "priority"},
             "set requires dates or priority only")
    if fields.get("priority") is not None:
        _check_priority(fields, ref)
    change = {"ref": ref, "set": fields}
    if actor is not None:
        change["actor"] = actor
    return change


def _reference(entry):
    _require(isinstance(entry, dict) and entry.keys() == {"ref", "set"},
             "each change requires exactly ref and set")
    return _text(entry["ref"], "reference")


def _check_snapshot(root, bundle, result):
    # Re-read without overrides. A concurrent change to a replacement target
    # could otherwise disappear beneath the proposed text during evaluation.
    _require(bundle["revision"] == result["before_revision"] == read_sources(root)["revision"],
             "source changed during planning preview")


def reprioritise(root, ref, priority, *, actor=None, at, zone, apply=None):
    """Preview or apply an item override. None removes it and restores inheritance."""
    observed_at = _observed_at()
    bundle = read_sources(root)
    key = _resolve(bundle, ref)
    _require(key in bundle["nodes"] and bundle["nodes"][key]["kind"] != "record",
             "use a task, request or block reference for priority")
    change = _change(key, {"priority": priority}, actor)
    result = dated_edit.preview(root, at=at, zone=zone, change=change, apply=apply,
                                observed_at=observed_at)
    # Applying is already bound to the exact key and source revision under lock.
    if apply is None:
        _check_snapshot(root, bundle, result)
    return result


def preview_batch(root, changes, *, actor=None, at, zone):
    """Preview one combined local patch, with no path to batch application."""
    return _preview_batch(root, changes, actor=actor, at=at, zone=zone, observed_at=_observed_at())


def _preview_batch(root, changes, *, actor, at, zone, observed_at):
    """Stage only dates and rank in a disposable copy of the selected texts. Keys,
    custody and holds cannot change, so the original nodes remain authoritative
    for every targeted edit. Validate bounds and compute impacts only once the
    final texts are assembled, including moves across a block and its members.
    """
    _require(isinstance(changes, list) and changes, "expected a nonempty list of changes")
    bundle = read_sources(root)
    draft = dict(bundle, files=bundle["files"].copy())
    refs, updates, reasons = set(), {}, set()
    for entry in changes:
        key = _resolve(bundle, _reference(entry))
        _require(key not in refs, f"combine all changes for {key} in one set")
        refs.add(key)
        patch, review = dated_edit._changes(draft, _change(key, entry["set"], actor))
        draft["files"].update(patch)
        updates.update(patch)
        reasons.update(review)

    result = dated_edit.preview(root, at=at, zone=zone, change={"replace": updates},
                                observed_at=observed_at)
    _check_snapshot(root, bundle, result)
    result["reasons"] = sorted(reasons.union(result["reasons"]))
    return result


def preview_workspaces(roots, changes, *, actor=None, at, zone):
    """Route qualified changes to private sources and recheck all before returning."""
    observed_at = _observed_at()
    _require(isinstance(roots, (list, tuple)) and roots, "select private workspace roots")
    _require(isinstance(changes, list) and changes, "expected a nonempty list of changes")
    sources, groups = {}, {}
    for root in roots:
        source = read_sources(root)
        name = source["workspace"]
        _require(name not in sources, "a private workspace can appear only once")
        sources[name] = (root, source["revision"])
    for entry in changes:
        parts = _reference(entry).split("::")
        _require(len(parts) in (2, 3) and all(parts), "use a fully qualified workspace reference")
        _require(parts[0] in sources, "unknown workspace in change set")
        groups.setdefault(parts[0], []).append(entry)

    previews = {name: _preview_batch(sources[name][0], groups[name], actor=actor, at=at, zone=zone,
                                     observed_at=observed_at)
                for name in sorted(groups)}
    for name, (root, revision) in sources.items():
        _require((name not in previews or previews[name]["before_revision"] == revision)
                 and read_sources(root)["revision"] == revision,
                 "source changed during multi-workspace preview")
    return dict(schema="otto.plan-preview.v1", private=True, dispatch=False, applied=False,
                can_apply=False, workspaces=previews)
