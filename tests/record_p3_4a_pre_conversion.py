#!/usr/bin/env python3
"""Re-derive the P3-4a T1 parity witness from the pre-conversion catalogue.

``tests/test_p3_4a_template_to_pack.py`` replays
``dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-4a-t1-parity.json``
against the converted, pack-declared catalogue. That witness is only a proof if
it records what the *pre-conversion* implementation produced, so this script
never calls the converted reader: it loads the reader from ``<ref>:otto/templates.py``
(``git show``) and runs it over the working tree's own resource bytes.

The merge with ``main`` moved the bytes under ``guidance/**`` and ``templates/**``
that the digests cover, so the witness is re-derived on the merged tree — never
hand-edited and never re-recorded from the converted code, which would make the
comparison a tautology::

    python3 tests/record_p3_4a_pre_conversion.py            # rewrite the witness
    python3 tests/record_p3_4a_pre_conversion.py --ref <sha>

The pre-conversion reader is behaviour-identical across the branch base and the
ref used here for every fact recorded below (the difference between them is in
``_record_errors``, not in the organisation catalogue); the ref is pinned so a
future reader change cannot silently move the witness.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import types

REPO = Path(__file__).resolve().parents[1]
#: The pre-conversion ``otto/templates.py``, pinned to the ``main`` this branch
#: merged (the Core literal catalogue the card converts into pack declarations).
DEFAULT_REF = "b98bd550849519757cda30e461ecd7e48d7e2a9e"
WITNESS = (REPO / "dev/projects/p3-strata-cli-and-pack-composition/evidence/"
           "p3-4a-t1-parity.json")
#: The override sets the previous-package diff resolves, in order.
OVERRIDES = ({}, {"check-in-cadence": 30}, {"check-in-cadence": 30, "status-size": 4})
#: Anchors probed beside each entry's own inventory. None is replaceable in any
#: shipped template, so a widened inventory shows up here as an admitted anchor.
UNLISTED_ANCHORS = ("otto:roles/chairman", "otto:settings", "otto:workstreams/review")


def pre_conversion_reader(ref: str):
    """The catalogue implementation as of ``ref``, loaded beside this tree."""
    source = subprocess.run(["git", "show", f"{ref}:otto/templates.py"], cwd=REPO,
                            check=True, capture_output=True, text=True).stdout
    name = "otto._p3_4a_pre_conversion_templates"
    module = types.ModuleType(name)
    module.__package__ = "otto"
    # Pin ``__file__`` into this checkout so ``_STARTER_ROOT`` and the resource
    # locator read the working tree, not the ref's blob.
    module.__file__ = str(REPO / "otto/templates.py")
    sys.modules[name] = module
    exec(compile(source, f"<{ref}:otto/templates.py>", "exec"), module.__dict__)
    # Refuse to record from a reader that already carries the conversion: a
    # witness re-recorded from the converted code would compare it with itself.
    converted = [attribute for attribute in ("organisation_templates", "PACKS_ROOT",
                                             "TEMPLATE_CAPABILITY")
                 if hasattr(module, attribute)]
    if converted:
        raise SystemExit(f"{ref}:otto/templates.py already carries the conversion "
                         f"({', '.join(converted)}); pass the revision that still "
                         "holds the Core-literal catalogue")
    if not hasattr(module, "ORGANISATION_CATALOGUE"):
        raise SystemExit(f"{ref}:otto/templates.py exposes no ORGANISATION_CATALOGUE; "
                         "it is not the pre-conversion catalogue")
    return module


def facts(reader) -> dict:
    """Every fact the T1 witness records, read from the pre-conversion reader."""
    names = sorted(reader.ORGANISATION_CATALOGUE)
    entries, selections, resources = {}, {}, {}
    replaceable, settings, starters, legacy = {}, {}, {}, {}
    for name in names:
        bundle = reader.organisation_bundle(name)
        selections[name] = asdict(reader.organisation_selection(name))
        resources[name] = dict(bundle.resources)
        entries[name] = json.loads(json.dumps(asdict(bundle.entry)))
        anchors = sorted(set(bundle.entry.replaceable) | set(UNLISTED_ANCHORS))
        replaceable[name] = {anchor: bundle.may_replace(anchor) for anchor in anchors}
        resolved = []
        for overrides in OVERRIDES:
            try:
                resolved.append({key: json.loads(json.dumps(asdict(setting)))
                                 for key, setting in bundle.resolve_settings(overrides).items()})
            except ValueError as exc:
                resolved.append({"refused": str(exc).replace(name, "<name>")})
        settings[name] = resolved
        legacy[name] = reader.legacy_selection(name, bundle.entry)
        starters[name] = {
            relative: hashlib.sha256(content).hexdigest()
            for relative, content in reader.workspace_files(
                reader.organisation_selection(name)).items()}
    vision_off = {
        relative: hashlib.sha256(content).hexdigest()
        for relative, content in reader.workspace_files(None, vision=False).items()}
    return {"names": names, "selections": selections, "resources": resources,
            "entries": entries, "replaceable": replaceable, "settings": settings,
            "starters": starters, "vision_off": vision_off, "legacy": legacy}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default=DEFAULT_REF,
                        help=f"the pre-conversion reader's revision (default {DEFAULT_REF})")
    parser.add_argument("--out", default=str(WITNESS), help="where to write the witness")
    arguments = parser.parse_args()
    sys.path.insert(0, str(REPO))
    recorded = facts(pre_conversion_reader(arguments.ref))
    Path(arguments.out).write_text(json.dumps(recorded, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8")
    print(f"wrote {arguments.out} from {arguments.ref}:otto/templates.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
