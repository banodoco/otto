"""The ``[skills]`` declaration schema — one workspace's skill namespace and paths (P3-R1.2).

``otto.toml``'s ``[skills]`` table names a workspace's authored Markdown
sources and the generated packages written beside them.  The ``workspace``
reader (:mod:`otto/config`) parses the table and the ``guidance`` pack consumes
the parsed record, so the schema itself has one home below both — here, in
``core``, exactly like the ``otto.toml`` grammar P3-F1n lifted beside it.
:mod:`otto.skills` re-exports every name, so existing importers are unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re


def _single_name(value: str, field_name: str) -> str:
    if (not isinstance(value, str) or not value or value in (".", "..")
            or not value.isprintable() or any(char in value for char in '/\\:<>"|?*')):
        raise ValueError(f"{field_name} must be a nonempty portable filename or prefix")
    return value


def _legacy_path(value: Path) -> Path:
    try:
        path = Path(value)
    except TypeError as exc:
        raise ValueError("legacy_owned_dirs entries must be checkout-relative paths") from exc
    if (path.is_absolute() or not path.parts or ".." in path.parts
            or not path.as_posix().isprintable()
            or any(char in path.as_posix() for char in "\\:")):
        raise ValueError("legacy_owned_dirs entries must be nonempty checkout-relative paths")
    return path


def _validate_generated_header(header: str) -> None:
    if (not isinstance(header, str) or not header.isprintable()
            or header.count("{source}") != 1
            or any(c in header.replace("{source}", "") for c in "{}")):
        raise ValueError("generated_header must be one printable line with exactly one {source} placeholder")


def _checkout_relative_path(value, name: str) -> Path:
    path = Path(value)
    if (path.is_absolute() or not path.parts or ".." in path.parts
            or any(c in path.as_posix() for c in "\\\r\n")):
        raise ValueError(f"{name} must be a nonempty checkout-relative path")
    return path


@dataclass(frozen=True)
class SkillConfig:
    """One workspace's skill namespace and checkout-relative source/output paths."""

    namespace: str
    source_root: Path
    output: Path

    # Compatibility settings are opt-in; the normal namespace rules stay strict.
    generated_header: str | None = field(default=None, kw_only=True)
    lock_name_override: str | None = field(default=None, kw_only=True)
    lock_stage_prefix_override: str | None = field(default=None, kw_only=True)
    probe_stage_prefix_override: str | None = field(default=None, kw_only=True)
    build_stage_prefix_override: str | None = field(default=None, kw_only=True)
    legacy_owned_dirs: tuple[Path, ...] = field(default=(), kw_only=True)
    legacy_retire_names: tuple[str, ...] = field(default=(), kw_only=True)
    path_based_link_ownership: bool = field(default=False, kw_only=True)

    # The declaration names the workspace independently of its skill namespace.
    workspace_name: str | None = field(default=None, kw_only=True)
    replacements: tuple[tuple[str, str], ...] = field(default=(), kw_only=True)
    # The single per-operation override inventory an organisation declares. When
    # set, every replacement source must appear here; ``None`` preserves the
    # legacy unselected behaviour (no organisation inventory to enforce).
    replaceable: frozenset[str] | None = field(default=None, kw_only=True)
    # Named additive overlays: (name, packaged target canonical ID, workspace source).
    overlays: tuple[tuple[str, str, str], ...] = field(default=(), kw_only=True)
    declared_pin: tuple[str, str | None] | None = field(default=None, kw_only=True)
    # The canonical IDs of inherited guidance the selected organisation's
    # operating model activates. ``None`` means no organisation is selected, so
    # no inherited role or workstream is active: its text stays available in the
    # package for inspection and becomes active only when chosen (TM-1 §4.1).
    activation: frozenset[str] | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*-", self.namespace):
            raise ValueError("skill namespace must be lowercase kebab-case with a trailing hyphen")
        for name in ("source_root", "output"):
            object.__setattr__(self, name, _checkout_relative_path(getattr(self, name), name))
        if self.generated_header is not None:
            _validate_generated_header(self.generated_header)
        for name in ("lock_name_override", "lock_stage_prefix_override",
                     "probe_stage_prefix_override", "build_stage_prefix_override"):
            value = getattr(self, name)
            if value is not None:
                _single_name(value, name)
        for name, normalize in (("legacy_owned_dirs", _legacy_path),
                                ("legacy_retire_names", lambda value: _single_name(value, "legacy_retire_names"))):
            values = getattr(self, name)
            if not isinstance(values, (tuple, list)):
                raise ValueError(f"{name} must be a sequence of entries")
            object.__setattr__(self, name, tuple(normalize(value) for value in values))
        if not isinstance(self.path_based_link_ownership, bool):
            raise ValueError("path_based_link_ownership must be a bool")
        name = self.workspace_name if self.workspace_name is not None else self.namespace[:-1]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError("workspace_name must be lowercase kebab-case")
        object.__setattr__(self, "workspace_name", name)
        pairs = self.replacements
        if not isinstance(pairs, (tuple, list)) or any(
                not isinstance(pair, (tuple, list)) or len(pair) != 2
                or any(not isinstance(value, str) or not value for value in pair)
                for pair in pairs):
            raise ValueError("guidance replacements must be pairs of canonical IDs")
        object.__setattr__(self, "replacements", tuple(tuple(pair) for pair in pairs))
        activation = self.activation
        if activation is not None:
            if isinstance(activation, (str, bytes)) or not isinstance(
                    activation, (tuple, list, set, frozenset)):
                raise ValueError("activation must be a sequence of canonical IDs")
            if any(not isinstance(value, str) or not value for value in activation):
                raise ValueError("activation entries must be nonempty canonical IDs")
            object.__setattr__(self, "activation", frozenset(activation))
        replaceable = self.replaceable
        if replaceable is not None:
            if isinstance(replaceable, (str, bytes)) or not isinstance(
                    replaceable, (tuple, list, set, frozenset)):
                raise ValueError("replaceable must be a sequence of canonical IDs")
            if any(not isinstance(value, str) or not value for value in replaceable):
                raise ValueError("replaceable entries must be nonempty canonical IDs")
            object.__setattr__(self, "replaceable", frozenset(replaceable))
        overlays = self.overlays
        if (not isinstance(overlays, (tuple, list)) or any(
                not isinstance(item, (tuple, list)) or len(item) != 3
                or any(not isinstance(value, str) or not value for value in item)
                for item in overlays)
                or len({item[0] for item in overlays}) != len(overlays)):
            raise ValueError("guidance overlays must be uniquely named (name, target, source) triples")
        object.__setattr__(self, "overlays", tuple(tuple(item) for item in overlays))

    def overlays_for(self, canonical_id: str) -> tuple[tuple[str, str], ...]:
        """Name and workspace-relative source of each overlay on one document."""
        return tuple((name, source) for name, target, source in self.overlays
                     if target == canonical_id)

    @property
    def marker(self) -> str:
        return f".{self.namespace}generated"

    @property
    def lock_name(self) -> str:
        return self.lock_name_override or f".{self.namespace}skills-build.lock"

    @property
    def lock_content(self) -> bytes:
        return f"{self.namespace}skill-build-lock-v1\n".encode("ascii")

    @property
    def lock_stage_prefix(self) -> str:
        return self.lock_stage_prefix_override or f".{self.namespace}skills-lock-"

    @property
    def probe_stage_prefix(self) -> str:
        return self.probe_stage_prefix_override or f".{self.namespace}skills-probe-"

    @property
    def build_stage_prefix(self) -> str:
        return self.build_stage_prefix_override or f".{self.namespace}skills-build-"

    @property
    def install_stage_prefix(self) -> str:
        return f".{self.namespace}stage-"

    @property
    def repo_link(self) -> str:
        return "../" * (len(self.output.parts) + 1)
