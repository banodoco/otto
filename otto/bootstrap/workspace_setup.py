"""Workspace setup use cases: ``otto setup``, ``otto upgrade``, ``otto new``.

Decisions and effects only. Each use case takes explicit parameters (never an
``argparse`` namespace), observes through :mod:`otto.engine.repo_setup`, and
returns a :class:`SetupOutcome` the CLI renders; nothing here writes to a stream
or imports :mod:`otto.cli`. A caller's bad input is a :class:`otto.outcomes.Refused`
raised before any write, so the CLI and a library caller see the same refusal
reason.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path

from .. import __version__, views
from ..config import _read_validator, load_workspace
from ..engine.repo_setup import (
    _OTTO_REPOSITORY, _verify_release_pin, apply_setup, preview_setup, _setup_create, _setup_git, _setup_hash, _setup_observe,
    _setup_package, _setup_path, _setup_protected_input, _setup_protected_paths,
    _setup_root, _setup_source, _setup_workflow)
from ..outcomes import Refused
from ..pack_cli import compose_workspace
from ..skills.builder import build_packages
from ..templates import (ALLOCATION_EXAMPLE, PACKAGE_ROOT, allocation_example,
                         compose_selections, create_project, organisation_bundle,
                         workspace_files)


@dataclass(frozen=True)
class SetupOutcome:
    """One setup-family result: the document to print and whether it was refused."""

    payload: dict
    refused: bool
    #: Set when a fresh workspace was created and the caller asked for no review
    #: document: the CLI prints one ``Created <path>`` line instead of the payload.
    created: Path | None = None
    #: Advisories for the diagnostic stream (never part of the decision).
    notes: tuple[str, ...] = ()


def effective_settings(config) -> dict:
    return {"otto": asdict(config.otto) if config.otto else None,
            "organisation": asdict(config.organisation) if config.organisation else None,
            "settings": {key: asdict(value) for key, value in config.settings.items()},
            "scope": "guidance only; operational limits and schedules require authorised bindings"}


def _upgrade_inventory(workspace, bundle) -> dict:
    from ..templates import common_shape

    inventory = effective_settings(workspace.config)
    if bundle:
        inventory.update(entry=asdict(bundle.entry), resources=dict(bundle.resources),
                         manifests=dict(bundle.manifests))
        if bundle.entry.project_templates:
            inventory["common_shape"] = asdict(common_shape(workspace, package_root=bundle.root))
    return inventory


def _inherited_document(key: str) -> bool:
    """Inherited operating procedures, never a workspace-owned copy."""
    return key.startswith(("guidance/", "templates/"))


def _heading_digests(text: str) -> list:
    """Ordered level-2 sections as (anchor, title, SHA-256 of the section body).

    The anchor, not the title, is the identity: a document with two ``## X``
    sections reports ``x`` and ``x-1`` rather than one collapsed entry.
    """
    import hashlib
    from .. import markdown

    return [(anchor, title, hashlib.sha256(body.encode("utf-8")).hexdigest())
            for title, anchor, body in markdown.section_spans(text)]


def heading_changes(before: str, after: str) -> list:
    """Changed, added or removed sections, each with its own authenticated digest."""
    old = {anchor: (title, digest) for anchor, title, digest in _heading_digests(before)}
    new = {anchor: (title, digest) for anchor, title, digest in _heading_digests(after)}
    changes = []
    for anchor in [a for a, _, _ in _heading_digests(before)] + [
            a for a, _, _ in _heading_digests(after) if a not in old]:
        previous, current = old.get(anchor), new.get(anchor)
        if previous == current:
            continue
        changes.append({"heading": (current or previous)[0], "anchor": anchor,
                        "status": "changed" if anchor in old and anchor in new
                        else ("added" if anchor in new else "removed"),
                        "before_sha256": previous[1] if previous else None,
                        "after_sha256": current[1] if current else None})
    return changes


def _upgrade_changes(before: dict, after: dict, current, proposed) -> list:
    from difflib import unified_diff

    changes = []
    for section in ("otto", "organisation", "entry", "settings", "manifests", "resources"):
        old, new = before.get(section) or {}, after.get(section) or {}
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) == new.get(key):
                continue
            change = {"section": section, "key": key, "before": old.get(key), "after": new.get(key)}
            if section == "resources":
                previous, wanted = current.contents.get(key, ""), proposed.contents.get(key, "")
                change.update(before_sha256=old.get(key), after_sha256=new.get(key),
                              inherited=_inherited_document(key), requires_resolution=True,
                              diff=list(unified_diff(
                                  previous.splitlines(keepends=True),
                                  wanted.splitlines(keepends=True),
                                  fromfile=f"before/{key}", tofile=f"after/{key}", n=2)))
                if _inherited_document(key):
                    change["headings"] = heading_changes(previous, wanted)
                change["summary"] = (
                    f"{'inherited procedure' if change['inherited'] else 'resource'} {key} "
                    f"changed ({str(old.get(key))[:12]} -> {str(new.get(key))[:12]}); "
                    "review the diff and resolve it explicitly")
            elif section in ("entry", "manifests"):
                change["requires_resolution"] = True
                change["summary"] = f"declaration {section}.{key} changed; resolve it explicitly"
            changes.append(change)
    return changes


def _upgrade_obligations(workspace, repo, protected):
    """Check selected destinations and replacements without loading adapters."""
    from ..skills.builder import (_assert_package_dir, _output_root, _ownership_layers,
                                 expected_packages)
    from ..skills.documents import discover_documents
    from ..templates import COMMON, vision_summary_view

    def require_visible(path):
        if _setup_protected_input(repo, path, protected):
            raise Refused("upgrade-refused", f"protected upgrade input: {path}")

    targets = {}
    for view in vision_summary_view(workspace):
        target = _setup_path(workspace.root, view.target)
        require_visible(target)
        if target.is_symlink():
            raise Refused("upgrade-refused", f"foreign generated target: {view.target}")
        views._require_owned_target(view, target)
        targets[view.target] = _setup_observe(target)

    common = {}
    if "pack_templates" in workspace.paths:
        for name in COMMON:
            path = workspace.paths["pack_templates"] / name
            require_visible(path)
            common[path.relative_to(workspace.root).as_posix()] = _setup_observe(path)

    config = workspace.skill_config
    replacements, refresh = {}, {}
    output = _output_root(workspace.root, config)
    if config.replacements or workspace.config.organisation:
        # One composition per command, threaded to every reader it runs (PK-5b):
        # a pack-owned generated package is expected under its own layer, so an
        # un-composed upgrade would read a valid pack skill as stale and refuse it.
        composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
        agent = workspace.root / config.source_root
        require_visible(agent)
        for path in agent.rglob("*.md"):
            require_visible(path)
        if config.replacements:
            for doc in discover_documents(workspace.root, config, composed=composed):
                if doc.replaces:
                    replacements[doc.replaces] = {"target": doc.canonical_id, "sha256": doc.content_sha256}
        # Skills are a separate local build, never a second inherited source.
        # Check ownership even for ignored outputs and show the expected delta.
        require_visible(output)
        expected = expected_packages(workspace.root, config, composed=composed)
        actual = {p.name for p in output.iterdir()} if output.exists() else set()
        for name in sorted(actual | expected.keys()):
            directory = output / name
            require_visible(directory)
            for leaf in ("SKILL.md", config.marker):
                require_visible(directory / leaf)
            if name in actual:
                _assert_package_dir(directory, config, stale=name not in expected,
                                    layers=_ownership_layers(config, composed))
            for leaf, content in zip(("SKILL.md", config.marker), expected.get(name, (None, None))):
                path = directory / leaf
                before = _setup_observe(path)
                previous = before["sha256"] if before else None
                desired = _setup_hash(content.encode("utf-8")) if content is not None else None
                if previous != desired:
                    refresh[path.relative_to(workspace.root).as_posix()] = {
                        "before": previous, "after": desired}
    return {"preserved_generated_targets": targets, "retained_replacements": replacements,
            "local_common_pack": common, "generated_refresh": refresh}


def _upgrade_bundles(root, template_version, previous_package, text, repo, protected, *,
                     verify_previous=False):
    """Resolve both ends before validating local declarations against each."""
    from ..config import parse_declaration
    from ..templates import (legacy_selection, organisation_bundle, previous_organisation_bundle,
                             workspace_packs)

    data, source = parse_declaration(text)
    if "organisation" not in data:
        if template_version is not None:
            raise Refused("upgrade-refused", "upgrade cannot select an organisation for an unselected workspace")
        return None, None
    selection = data["organisation"]
    if not isinstance(selection, dict) or not all(
            isinstance(selection.get(k), str) for k in ("name", "version", "sha256")):
        raise source.error(("organisation",), "upgrade needs an exact organisation selection")
    name = selection["name"]
    if verify_previous and previous_package is None:
        raise Refused("upgrade-refused", "checking the previous catalogue requires --previous-package")
    # Keep the workspace's pack choices at both ends. Wheel selections must
    # resolve against the package whose catalogue is being authenticated.
    packs = workspace_packs(root)
    proposed = organisation_bundle(name, packs=packs)
    if template_version is not None and template_version != proposed.selection.version:
        raise Refused("upgrade-refused", f"unavailable organisation {name}@{template_version}")
    matches_installed = all(selection[k] == v for k, v in asdict(proposed.selection).items())
    legacy = legacy_selection(name, proposed.entry)
    if matches_installed and legacy and not previous_package:
        # A legacy pin's digest omits its inherited procedures, so matching the
        # installed bundle cannot certify them unchanged. Refuse rather than
        # report a false "no changes"; the previous package is what lets the
        # omitted procedures be diffed.
        raise Refused("upgrade-refused",
            f"organisation {name}@{proposed.selection.version} predates its inherited "
            "guidance inventory; supply --previous-package to diff it")
    # An already-upgraded declaration can replay as a no-op. CI separately
    # asks to authenticate the previous checkout even when both digests match.
    if matches_installed and not (legacy or verify_previous):
        return proposed, proposed

    if previous_package:
        previous = _setup_root(previous_package)
        assets = previous / "_assets"
        if assets.is_symlink():
            raise Refused("upgrade-refused", "unsafe previous package assets")
        if not assets.exists():
            assets = previous.parent
        for path in (assets / "templates", assets / "guidance", previous / "starter",
                     previous / "packs", assets / "packs"):
            if (path.is_symlink() or _setup_protected_input(repo, path, protected)
                    or any((repo / excluded).is_relative_to(path) for excluded in protected)):
                raise Refused("upgrade-refused", "unsafe or protected previous package")
        try:
            current = previous_organisation_bundle(
                root, name, selection["version"], package=previous, assets=assets)
        except (OSError, ValueError) as exc:
            raise source.error(("organisation", "sha256"),
                               f"cannot resolve pinned resources from the previous package: {exc}") from exc
    else:
        current = organisation_bundle(name, version=selection["version"], packs=packs)
    if current.selection.sha256 != selection["sha256"]:
        raise source.error(("organisation", "sha256"),
                           "cannot resolve pinned resources; supply the matching --previous-package catalogue")
    return current, proposed


def _routing_change_preview(root: Path) -> dict:
    """What the selected template's next declared default would change, read-only.

    ``otto upgrade`` names the routing change beside its own diff, so one review
    covers the whole pin move. The *decision* stays ``otto routing preview`` /
    ``otto routing apply`` — the same preview --> apply contract, one owner — so
    an upgrade never rewrites a workspace's effective table on its own. A
    workspace whose template declares no routing default reports why there is
    nothing to compare rather than refusing the upgrade.
    """
    from . import routing as routing_change

    try:
        change = routing_change.preview_routing_change(workspace=root)
    except (OSError, ValueError) as exc:
        return {"state": "unavailable", "detail": str(exc),
                "preview_command": "otto routing preview"}
    payload = change.to_dict()
    payload["state"] = ("blocked" if change.blockers
                        else "changed" if change.changed else "current")
    payload["preview_command"] = "otto routing preview"
    return payload


def upgrade_workspace(*, root: Path, repo_root: Path | None, protect_paths, template_version,
                      previous_package, pin_commit, pin_tag, authority, owner, intake,
                      apply_id: str | None, verify_previous=False) -> SetupOutcome:
    """Preview (or, with ``apply_id``, apply) one workspace upgrade."""
    from ..config import Pin, upgrade_declaration

    root = _setup_root(root)
    repo = _setup_root(repo_root or Path(_setup_git(root, "rev-parse", "--show-toplevel")))
    if not root.is_relative_to(repo):
        raise Refused("upgrade-refused", "workspace must be inside repository root")
    protected = _setup_protected_paths(repo, protect_paths)
    declaration = _setup_path(root, "otto.toml")
    if declaration.is_symlink() or _setup_protected_input(repo, declaration, protected):
        raise Refused("upgrade-refused", "unsafe or protected workspace declaration")
    identity = _setup_observe(declaration)
    if not identity or identity["kind"] != "file":
        raise Refused("upgrade-refused", "upgrade requires an existing workspace declaration")
    raw = declaration.read_bytes()
    if _setup_hash(raw) != identity["sha256"]:
        raise Refused("upgrade-refused", "workspace declaration changed during upgrade")
    text = raw.decode("utf-8")
    current, proposed = _upgrade_bundles(root, template_version, previous_package, text, repo,
                                         protected, verify_previous=verify_previous)

    if pin_tag is not None and pin_commit is None:
        raise Refused("upgrade-refused", "--pin-tag requires --pin-commit")
    pin = Pin(pin_commit, pin_tag) if pin_commit is not None else None
    before, after, edited = upgrade_declaration(root, text, current, proposed, pin)
    if not after.config.otto and edited != raw:
        raise Refused("upgrade-refused", "upgrade requires an exact Otto commit in the workspace declaration")
    package = _setup_package()
    installed = package["installed_vcs_commit"]
    if pin and installed != pin.commit:
        raise Refused("upgrade-refused", "--pin-commit requires matching installed Otto VCS provenance")
    if installed and (not after.config.otto or installed != after.config.otto.commit):
        raise Refused("upgrade-refused", "installed Otto contradicts workspace pin; select the exact --pin-commit")
    if pin and pin.tag:
        package = _setup_package(asdict(pin), candidate=False)

    obligations = _upgrade_obligations(after, repo, protected)
    old, new = _upgrade_inventory(before, current), _upgrade_inventory(after, proposed)
    if proposed:
        if proposed.entry.project_templates and not any(
                kind.name == "project" and kind.pack for kind in after.record_kinds):
            raise Refused("upgrade-refused", "incompatible organisation selection requires a project pack kind")
        if old.get("common_shape") != new.get("common_shape"):
            raise Refused("upgrade-refused", "incompatible common pack headings or task table require a separate migration")
        for name, manifest in current.manifests.items():
            target = proposed.manifests.get(name)
            if not target or any(manifest.get(k) != target.get(k) for k in ("kind", "documents")):
                raise Refused("upgrade-refused", f"incompatible template {name!r} requires a separate record migration")
    changes = _upgrade_changes(old, new, current, proposed)
    context = {"operation": "upgrade", "before": old, "after": new,
               "previous_resources": str(current.root) if current else None,
               "proposed_resources": str(proposed.root) if proposed else None,
               "declaration": identity, "authority": authority,
               "requested_template_version": template_version,
               "changes": changes,
               # Human preview of every inherited procedure a pin bump would
               # change. Inherited documents are never auto-merged; each needs
               # an explicit decision before the declaration is rewritten.
               "inherited_changes": [change["summary"] for change in changes
                                     if change.get("requires_resolution")],
               "retained_overrides": {
                   key: {"value": setting.value,
                         "default_changed": setting.default != before.config.settings[key].default}
                   for key, setting in after.config.settings.items() if setting.overridden},
               # Read-only: the effective routing table this pin move would
               # produce, its findings and the token `otto routing apply` takes.
               "routing": _routing_change_preview(root),
               "proof_after_apply": ["otto settings",
                                     *(["otto skills build"] if obligations["generated_refresh"] else []),
                                     "otto check"],
               **obligations}
    relative = declaration.relative_to(repo).as_posix()
    files = {relative: edited} if edited != raw else {}
    updates = {relative: {"before": identity, "owner": owner,
                          "authority": authority}} if files else {}
    # Hand an existing workspace the inert example once; never observe or
    # overwrite a copy it already holds, so local rail edits survive a pin bump.
    example = root / ALLOCATION_EXAMPLE
    if not example.exists() and not example.is_symlink():
        files[example.relative_to(repo).as_posix()] = allocation_example()
    options = dict(owner=owner, intake=intake, package=package, context=context,
                   reviewed_updates=updates, protected_paths=protected)
    if apply_id is None:
        result = preview_setup(repo, root, files, **options)
        return SetupOutcome(result, refused=bool(result["refusals"]))
    result = apply_setup(repo, root, files, preview_id=apply_id, **options)
    return SetupOutcome(result, refused=result["status"] not in ("applied", "no-op"))


def setup_workspace(*, root: Path, repo_root: Path, owner: str, intake: str, context_file: Path | None,
                    protect_paths, candidate: bool, ci: bool, apply_id: str | None) -> SetupOutcome:
    """Preview (or, with ``apply_id``, apply) repository setup for an existing workspace."""
    root, repo = _setup_root(root), _setup_root(repo_root)
    if not root.is_relative_to(repo):
        raise Refused("setup-refused", "workspace must be inside repository root")
    protected_paths = _setup_protected_paths(repo, protect_paths)
    for reference in (owner, intake):
        if not _setup_path(root, reference.split("#", 1)[0]).is_file():
            raise Refused("setup-refused", f"local owner/intake record not found: {reference}")
        if _setup_path(root, reference.split("#", 1)[0]).is_symlink():
            raise Refused("setup-refused", f"local owner/intake record must not be a symlink: {reference}")
    declaration = _setup_path(root, "otto.toml")
    if declaration.is_symlink():
        raise Refused("setup-refused", "workspace declaration must not be a symlink")
    if _setup_protected_input(repo, declaration, protected_paths):
        raise Refused("setup-refused", "protected setup workspace declaration")
    if context_file and _setup_protected_input(repo, context_file, protected_paths):
        raise Refused("setup-refused", "protected setup context input")
    config = tomllib.loads(declaration.read_text(encoding="utf-8"))
    pin = config.get("otto")
    if pin is not None and (not isinstance(pin, dict)
                            or not {"commit"} <= set(pin) <= {"commit", "tag"}):
        raise Refused("setup-refused", "setup release pin requires an Otto commit and an optional release tag")
    package = _setup_package(pin, candidate=candidate)
    context = json.loads(context_file.read_text(encoding="utf-8")) if context_file else {}
    if not isinstance(context, dict):
        raise Refused("setup-refused", "setup context must be a JSON object of canonical references and observations")
    files = {".github/ISSUE_TEMPLATE/intake.md":
             (Path(__file__).resolve().parent.parent / "starter/.github/ISSUE_TEMPLATE/intake.md").read_bytes()}
    # The inert example is supplied once, on adoption only, and never re-read or
    # replaced afterwards: an existing copy of any content is left exactly as the
    # workspace holds it.
    example = root / ALLOCATION_EXAMPLE
    if not example.exists() and not example.is_symlink():
        files[example.relative_to(repo).as_posix()] = allocation_example()
    if ci:
        if not package["verified_tag_commit"]:
            raise Refused("setup-refused", "CI setup requires an exact verified release pin; candidate alone is not a pin")
        relative = root.relative_to(repo).as_posix()
        files[".github/workflows/otto-workspace.yml"] = _setup_workflow(relative)
    options = dict(owner=owner, intake=intake, package=package, context=context,
                   protected_paths=protected_paths)
    if apply_id:
        result = apply_setup(repo, root, files, preview_id=apply_id, **options)
        return SetupOutcome(result, refused=result["status"] not in ("applied", "no-op"))
    result = preview_setup(repo, root, files, **options)
    return SetupOutcome(result, refused=bool(result["refusals"]))


def _pack_block(selection) -> str:
    """One ``[[packs]]`` block exactly as the declaration reader accepts it.

    A fresh workspace carries the declarations it was created from, so the bytes
    it was started with and the selection recorded beside them are one record.
    """
    lines = ["[[packs]]", f'id = "{selection.id}"', f'origin = "{selection.origin}"']
    for key in ("repo", "commit", "sha256"):
        value = getattr(selection, key)
        if value is not None:
            lines.append(f'{key} = "{value}"')
    if selection.vendor is not None:
        lines.append(f'{"vendor" if selection.origin == "git" else "path"} = "{selection.vendor}"')
    if selection.select:
        lines.append("select = [" + ", ".join(json.dumps(name) for name in selection.select) + "]")
    return "\n".join(lines) + "\n"


def _pack_tree_files(root: Path) -> dict[str, bytes]:
    """Every authored file under a pack tree, by pack-relative posix path.

    Mirrors the loader's own walk (:func:`otto.pack_manifest._walk`): the derived
    byte-code cache is skipped so a copy is byte-for-byte what the digest covers,
    and the loader has already refused a symlink before this runs.
    """
    files = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or not path.is_file() or path.name.endswith(".pyc"):
            continue
        files[relative.as_posix()] = path.read_bytes()
    return files


def _declared_selection(pack_source: Path):
    """The ``[[packs]]`` selection and its composition an existing workspace declares.

    The very reader a reload uses: a floating ref, a wildcard or duplicate
    ``select``, a duplicate id, a malformed digest, a missing tree and tampered
    ``git`` bytes are each refused here, before the fresh workspace is written.
    """
    source = _setup_root(pack_source)
    try:
        reader = _read_validator(source)
        declared = reader.packs_declaration(reader.data.get("packs"))
    except (OSError, ValueError) as exc:
        raise Refused("new-refused", f"declared pack source is unreadable: {exc}") from None
    if not declared:
        raise Refused("new-refused", f"declared pack source lists no [[packs]] selection: {source}")
    try:
        composed = compose_selections(source, declared)
    except (OSError, ValueError) as exc:
        raise Refused("new-refused", str(exc)) from None
    return source, declared, composed


def create_workspace(directory: Path, name: str | None, *, vision: bool = True,
                     template: str | None = None, pack_source: Path | None = None,
                     preview_only: bool = False, preview_id: str | None = None,
                     repo_root: Path | None = None, pin_commit: str | None = None,
                     pin_tag: str | None = None, ci: bool = False) -> SetupOutcome:
    """Create a fresh workspace without a checkout or adapter.

    ``pack_source`` names an existing workspace whose ``[[packs]]`` selection is
    carried into the fresh one: the declarations are resolved through the same
    reader a reload uses, each pack's bytes are vendored beside them, and the
    template is resolved from that composition — so a ``local`` or vendored
    ``git`` pack ships a workspace template with no Core change. Every refusal
    (filtered, missing, duplicate, tampered) is raised before the target is
    written.
    """
    from ..skills.builder import expected_packages

    notes: list[str] = []

    target = _setup_root(directory)
    if name is None:
        name = re.sub(r"[^a-z0-9]+", "-", target.name.lower()).strip("-")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise Refused("new-refused", "workspace name must be lowercase kebab-case; supply --name")
    if len(name) > 55:
        raise Refused("new-refused", "workspace name must be at most 55 characters; supply --name")
    if target.exists() or target.is_symlink():
        raise Refused("new-refused", f"workspace destination already exists: {target}")

    repo = _setup_root(repo_root) if repo_root is not None else target
    if not target.is_relative_to(repo):
        raise Refused("new-refused", "workspace must be within its repository root")
    # Creation has no declaration to read yet: a fresh workspace's ``otto.toml``
    # is the starter plus this selection's declarations. A template *is* its
    # pack selection (contract §11), so the selection the pack proposes is
    # written here as its ``[[packs]]`` entry: starting with a template then
    # composes exactly what selecting that template would, instead of the fresh
    # workspace inheriting rules while listing no packs. One bundle governs the
    # resolved pin, the bytes it is written into and the selection recorded
    # beside it, so a fresh start and an upgraded equivalent agree. A caller
    # naming an existing workspace carries that workspace's own declared
    # selection (and vendored bytes) through the same composer instead of
    # defaulting to the wheel catalogue alone.
    declared_root = declared = packs = ()
    if pack_source is not None:
        declared_root, declared, packs = _declared_selection(pack_source)
    try:
        bundle = organisation_bundle(template, packs=packs) if template is not None else None
    except (OSError, ValueError) as exc:
        # A filtered selection may simply not publish the requested template, so
        # it resolves to no entry: the refusal names the template it could not
        # find rather than defaulting to the wheel catalogue.
        raise Refused("new-refused", str(exc)) from None
    selection = bundle.selection if bundle is not None else None
    if (pin_commit is None) != (pin_tag is None):
        raise Refused("new-refused", "supply both --pin-commit and --pin-tag")
    pin = {"commit": pin_commit, "tag": pin_tag} if pin_commit is not None else None
    package = _setup_package(pin, candidate=True)
    installed = package["installed_vcs_commit"]
    if installed is not None:
        if not isinstance(installed, str) or not re.fullmatch(r"[0-9a-f]{40}", installed):
            raise Refused("new-refused", "invalid installed Otto commit")
        if pin and pin_commit != installed:
            raise Refused("new-refused", "Otto release pin contradicts the installed VCS commit")
        pin_commit = installed
    if ci and not package["verified_tag_commit"]:
        raise Refused("new-refused", "CI setup requires an exact verified release pin")
    if repo != target:
        _setup_source(repo)  # Refuse the wrong Git root before generating.
    files = workspace_files(selection, vision=vision, packs=packs)
    files["otto.toml"] = (files["otto.toml"].decode("utf-8")
                          .replace('name = "workspace"', f'name = "{name}"')
                          .replace('skill_namespace = "workspace-"', f'skill_namespace = "{name}-"')
                          .encode("utf-8"))
    if pin_commit:
        files["otto.toml"] += f'\n[otto]\ncommit = "{pin_commit}"\n'.encode()
        if pin_tag:
            files["otto.toml"] += f'tag = "{pin_tag}"\n'.encode()
    else:
        notes.append("Unpinned candidate. Supply --pin-commit and --pin-tag for reproducible creation.")
    if declared:
        # The carried declarations are the selection; the template's own preset
        # is derived from the same composition, so a pack already declared is
        # not listed twice (a duplicate id is refused on reopen).
        files["otto.toml"] += ("\n" + "".join(_pack_block(entry) for entry in declared)).encode("utf-8")
        for entry in declared:
            if entry.vendor:
                for relative, content in _pack_tree_files(declared_root / entry.vendor).items():
                    files[f"{entry.vendor}/{relative}"] = content
    presets = bundle.identity.preset if bundle is not None and bundle.identity else ()
    for preset in presets:
        if any(preset.id == entry.id for entry in declared):
            continue
        files["otto.toml"] += f"\n{preset.to_toml()}".encode("utf-8")
    # Generate the exact candidate in scratch, without a live skill install.
    # Relative workspace links and absolute package resource links keep their
    # meaning after publication; the scratch directory itself is not recorded.
    with tempfile.TemporaryDirectory(prefix="otto-new-preview-") as directory:
        stage = Path(directory).resolve()
        for relative, content in sorted(files.items()):
            _setup_create(stage, relative, content)
        (stage / "otto-version.txt").write_text(__version__ + "\n", encoding="utf-8")
        workspace = load_workspace(stage)
        declared, errors = views.load_views(workspace)
        if errors:
            raise Refused("new-refused", "; ".join(errors))
        views.sync(stage, declared)
        if selection:
            build_packages(stage, workspace.skill_config)
        else:
            expected_packages(stage, workspace.skill_config)
        proposed_files = {}
        for path in sorted(stage.rglob("*")):
            relative = path.relative_to(stage).as_posix()
            if path.is_symlink():
                proposed_files[relative] = os.readlink(path)
            elif path.is_file():
                proposed_files[relative] = path.read_bytes()
        if repo != target:
            # GitHub consumes these at repository root, not under a workspace.
            prefix = target.relative_to(repo).as_posix()
            proposed_files = {
                path if path.startswith(".github/") else f"{prefix}/{path}": content
                for path, content in proposed_files.items()
            }
        if ci:
            proposed_files[".github/workflows/otto-workspace.yml"] = _setup_workflow(
                target.relative_to(repo).as_posix())
        options = dict(owner=None, intake=None, package=package, fresh=True,
                       context={"name": name, "vision": vision, "owner_go": "not established",
                                "organisation": asdict(selection) if selection else None})
        preview = preview_setup(repo, target, proposed_files, **options)
        if preview_only:
            return SetupOutcome(preview, refused=bool(preview["refusals"]), notes=tuple(notes))
        # The existing explicit 'new' operation accepts its immediately
        # observed preview; callers can instead require a previously reviewed ID.
        result = apply_setup(repo, target, proposed_files,
                             preview_id=preview_id or preview["preview_id"], **options)
        applied = result["status"] == "applied"
        return SetupOutcome(result, refused=not applied, notes=tuple(notes),
                            created=target if applied and not preview_id else None)


@dataclass(frozen=True)
class ProjectOutcome:
    """A created project pack, and the delivery-link refresh failure if there was one."""

    target: Path
    template: str
    navigation_error: str | None = None


def create_project_pack(*, root: Path | None, slug: str | None, template: str | None,
                        title: str | None) -> ProjectOutcome:
    """Create one project pack inside an existing workspace, or refuse cleanly.

    The workspace supplies the declared pack root and locator; every creation
    refusal belongs to ``create_project`` and precedes any write.
    """
    if not slug:
        raise Refused("new-refused", "project creation needs its slug: "
                      "otto new project <slug> [--template standard|loop]")
    root = root or Path.cwd()
    if not (root / "otto.toml").is_file():
        raise Refused("new-refused", f"project creation requires a workspace declaring otto.toml: {root}")
    template = template or "standard"
    from ..packs.delivery.delivery_navigation import enabled, refresh_after_creation
    workspace = load_workspace(root)
    # One composition for this command, so a pack-declared template resolves
    # exactly as ``otto check`` resolves it (PK-5b).
    composed = compose_workspace(workspace, package_root=PACKAGE_ROOT)
    navigation = enabled(workspace.root)
    target = create_project(workspace, slug, template=template, title=title, composed=composed)
    error = None
    if navigation:
        # The pack now exists. A projection failure is recoverable and must
        # never be reported as a refused creation or retried as a second pack.
        try:
            refresh_after_creation(load_workspace(root), target)
        except (OSError, ValueError) as exc:
            error = str(exc)
    return ProjectOutcome(target, template, error)
