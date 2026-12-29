"""Generate standards-compatible skill packages from canonical Markdown sources."""
from __future__ import annotations

from pathlib import Path
import json
import ctypes
import errno
import os
import stat
import sys
from contextlib import contextmanager
from functools import lru_cache
import re
import shutil
import tempfile
from urllib.parse import quote, unquote
from dataclasses import dataclass

from otto.markdown import markdown_heading_anchors
from . import SkillConfig, documents
from .documents import AgentDocument, discover_documents

# The angle form is a destination only when it starts one (CommonMark); elsewhere "<" and ">" are ordinary
# characters. Keeping the alternatives disjoint means no input can backtrack exponentially.
_LINK = re.compile(r"(!?\[[^\]\n]*\])\((<[^>\n]*>|(?:\\[^\n]|\((?:\\[^\n]|[^()\\\n])*\)|[^()\\\n])+?)\)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
_REFERENCE_DEFINITION = re.compile(r"^([ ]{0,3})\[([^\]\n]+)\]:[ \t]*(.*)$")
_REFERENCE_USE = re.compile(r"(?<!\\)\[([^\]\n]+)\](?:\[([^\]\n]*)\])?")
_REF_TOKEN = re.compile(r"^([ \t]*)(<[^>\n]+>|[^\s\n]+)")
_CODE_SPAN = re.compile(r"(?<!\\)(\x60+)(?!\x60)((?:(?!\n[ \t]*\n).)*?)(?<!\x60)\1(?!\x60)", re.S)


def _active_lines(lines: list[str]) -> list[bool]:
    """Mask fenced code in ordinary, blockquote and simple list containers."""
    result: list[bool] = []
    fence: str | None = None
    size = 0
    quote_depth = 0
    list_indent = 0
    for line in lines:
        plain = line.rstrip("\r\n")
        quotes = re.match(r"^(?:[ ]{0,3}>[ ]?)*", plain).group(0)
        depth = quotes.count(">")
        rest = plain[len(quotes):]
        if fence is not None:
            # A container can end before its unclosed fence; following prose
            # must still be validated, not swallowed by the example.
            indent = len(rest) - len(rest.lstrip(" "))
            if depth < quote_depth or (list_indent and rest.strip() and indent < list_indent):
                fence, size, list_indent = None, 0, 0
            else:
                inner = rest[list_indent:] if list_indent else rest
                result.append(False)
                if re.fullmatch(r"[ ]{0,3}" + re.escape(fence) + "{" + str(size) + r",}[ \t]*", inner):
                    fence, size, list_indent = None, 0, 0
                continue
        item = re.match(r"^([ ]{0,3}(?:[-+*]|\d{1,9}[.)])[ \t]+)", rest)
        prefix = len(item.group(1)) if item else 0
        inner = rest[prefix:]
        opening = re.match(r"^[ ]{0,3}(\x60{3,}|~{3,})", inner)
        if opening:
            fence, size = opening.group(1)[0], len(opening.group(1))
            quote_depth, list_indent = depth, prefix
            result.append(False)
        else:
            result.append(True)
    # Retain list containers across lazy paragraph continuations. A code
    # block in a list starts four columns beyond its innermost item indent;
    # lesser indentation can contain live links and must be validated.
    previous_blank = True
    previous_depth = 0
    indented_context: tuple[int, tuple[tuple[int, int], ...]] | None = None
    list_stack: list[tuple[int, int]] = []  # marker column, content column
    list_quote_depth = 0
    uncertain_quote_container = False
    for index, line in enumerate(lines):
        plain = line.rstrip("\r\n")
        quote = re.match(r"^(?:[ ]{0,3}>[ ]?)+", plain)
        depth = quote.group(0).count(">") if quote else 0
        content = plain[len(quote.group(0)):] if quote else plain
        if not content.strip():
            # An unquoted blank ends a blockquote; a quoted blank retains it.
            if not quote and list_quote_depth:
                list_stack.clear()
                list_quote_depth = 0
                uncertain_quote_container = False
                indented_context = None
            previous_blank = True
            previous_depth = depth
            continue
        if depth != list_quote_depth:
            list_stack.clear()
            uncertain_quote_container = False
            list_quote_depth = depth
        # Expand indentation from the actual column after quote markers.
        # When the separator is a tab, CommonMark consumes one expanded space
        # for marker separation; the remainder contributes to indentation.
        prefix = quote.group(0) if quote else ""
        start_column = len(prefix.expandtabs(4))
        whitespace = content[:len(content) - len(content.lstrip(" \t"))]
        leading = len((prefix + whitespace).expandtabs(4)) - start_column
        if quote and prefix.endswith(">") and content.startswith("\t"):
            leading -= 1
        marker = re.match(r"^([ ]*)([-+*]|\d{1,9}[.)])([ \t]+)", content)
        # Tabs in up to three indentation columns before a quoted list
        # marker are measured at their physical tab stops.
        split_tab_marker = None
        if quote and "\t" in whitespace and leading <= 3:
            split_tab_marker = re.match(r"^([ \t]+)([-+*]|\d{1,9}[.)])([ \t]+)", content)
            marker = marker or split_tab_marker
        if (not marker and quote and prefix.endswith(">") and content.startswith("\t")
                and re.match(r"^(?:[-+*]|\d{1,9}[.)])[ \t]+", content.lstrip(" \t"))):
            # The tab straddles marker whitespace and indentation. Until this
            # quote closes, retain potentially live list content for checking.
            uncertain_quote_container = True
        if marker and (len(marker.group(1)) < 4 or list_stack):
            marker_column = leading if split_tab_marker else len(marker.group(1))
            while list_stack and marker_column < list_stack[-1][1]:
                list_stack.pop()
            marker_end = marker_column + len(marker.group(2))
            content_column = len((prefix + marker.group(0)).expandtabs(4)) - start_column
            if split_tab_marker and prefix.endswith(">") and content.startswith("\t"):
                content_column -= 1
            # CommonMark treats more than four padding columns as one; the
            # remainder is content, often an indented code example.
            if content_column - marker_end > 4:
                content_column = marker_end + 1
            list_stack.append((marker_column, content_column))
        elif previous_blank:
            while list_stack and leading < list_stack[-1][1]:
                list_stack.pop()
        threshold = (list_stack[-1][1] if list_stack else 0) + 4
        indented = leading >= threshold
        context = (depth, tuple(list_stack))
        eligible = result[index] and not marker and indented and not uncertain_quote_container
        starts_block = previous_blank or depth > previous_depth
        if eligible and (indented_context == context or starts_block):
            result[index] = False
            indented_context = context
        else:
            indented_context = None
        previous_blank = False
        previous_depth = depth
    return result


@lru_cache(maxsize=128)
def _real_anchors(text: str) -> frozenset[str]:
    """Use shared GitHub slug rules without accepting headings in fences."""
    lines = text.splitlines(keepends=True)
    active = _active_lines(lines)
    visible = "".join(
        line if keep else ("\n" if line.endswith("\n") else "")
        for line, keep in zip(lines, active)
    )
    return frozenset(anchor for _, _, anchor in markdown_heading_anchors(visible))


def _ref_key(label: str) -> str:
    return " ".join(label.split()).casefold()


def _mask_code_spans(line: str) -> str:
    # Keep offsets stable so the original source can be rewritten exactly.
    return _CODE_SPAN.sub(lambda match: "".join("\n" if ch == "\n" else "\r" if ch == "\r" else " " for ch in match.group(0)), line)


def _rewrite_links(source: AgentDocument, root: Path, *, portable: bool = False,
                   inventory: tuple[AgentDocument, ...] | None = None) -> str:
    """Validate and rewrite inline and full/collapsed/shortcut reference links."""
    lines = source.body.splitlines(keepends=True)
    active = _active_lines(lines)
    definitions: set[str] = set()
    destinations: dict[int, tuple[int, int, str, str]] = {}
    definition_lines: set[int] = set()

    def rewrite_address(address: str) -> str:
        if not address:
            return address
        # CommonMark backslash escapes apply to ASCII punctuation in destinations.
        address = re.sub(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])", r"\1", address)
        if address.startswith("#"):
            fragment = unquote(address[1:])
            if fragment and fragment not in _real_anchors(source.body):
                raise ValueError(f"{source.relative}: missing heading in {address}")
            return address
        if address.startswith("/"):
            raise ValueError(
                f"{source.relative}: absolute filesystem link is not portable: {address}"
            )
        if address.lower().startswith("file:") or re.match(r"^[A-Za-z]:", address):
            raise ValueError(
                f"{source.relative}: file: or absolute filesystem link is not portable: {address}"
            )
        if _SCHEME.match(address):
            # Canonical guidance links emitted by the role views are not
            # arbitrary external URLs. Verify exact source identity/fragment
            # against the same complete inventory, without following an edge.
            if address.startswith(("otto:", "workspace:")):
                identity, _, fragment = address.partition("#")
                identity, _, _ = identity.partition("?")
                identity = unquote(identity)
                if inventory is None:
                    raise ValueError(f"{source.relative}: guidance link needs the resolved inventory: {address}")
                target = documents.qualified_source_target(inventory, identity)
                if fragment and target.is_file() and target.suffix.lower() == ".md":
                    if unquote(fragment) not in _real_anchors(target.read_text(encoding="utf-8")):
                        raise ValueError(f"{source.relative}: missing heading in {address}")
            return address
        pathpart, sep, anchor = address.partition("#")
        pathpart, _, query = pathpart.partition("?")
        unresolved = source.path.parent / unquote(pathpart)
        target = unresolved.resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"{source.relative}: link escapes checkout: {address}")
        if not target.exists():
            raise ValueError(f"{source.relative}: missing link target: {address}")
        if anchor and target.is_file() and target.suffix.lower() == ".md":
            if unquote(anchor) not in _real_anchors(target.read_text(encoding="utf-8")):
                raise ValueError(f"{source.relative}: missing heading in {address}")
        relative = target.relative_to(root)
        if portable:
            if source.source_root and relative.is_relative_to(source.source_root) and target.suffix == ".md":
                result = source.origin + ":" + quote(
                    relative.relative_to(source.source_root).with_suffix("").as_posix(), safe="/-._~")
            else:
                result = source.origin + ":resource/" + quote(relative.as_posix(), safe="/-._~")
        else:
            result = "repo/" + quote(relative.as_posix(), safe="/-._~")
        if query:
            result += "?" + query
        if sep:
            result += "#" + anchor
        return result

    # Definitions may follow uses and may put the destination on an indented
    # next line. Missing definitions cannot silently become plain prose.
    for index, line in enumerate(lines):
        if not active[index]:
            continue
        quote_prefix = re.match(r"^(?:[ ]{0,3}>[ ]?)*", line).group(0)
        definition = _REFERENCE_DEFINITION.match(line[len(quote_prefix):].rstrip("\r\n"))
        if definition is None:
            continue
        key = _ref_key(definition.group(2))
        if not key or key in definitions:
            raise ValueError(f"{source.relative}: invalid or duplicate reference [{key}]")
        raw = definition.group(3)
        if raw.strip():
            destination_line = index
            token = _REF_TOKEN.match(raw)
            if token is None:
                raise ValueError(f"{source.relative}: unsupported reference [{key}]")
            begin = len(quote_prefix) + definition.start(3) + token.start(2)
            finish = len(quote_prefix) + definition.start(3) + token.end(2)
        else:
            destination_line = index + 1
            if (destination_line >= len(lines) or not active[destination_line]
                    or not lines[destination_line].strip()):
                raise ValueError(f"{source.relative}: reference [{key}] has no destination")
            next_line = lines[destination_line]
            next_prefix = re.match(r"^(?:[ ]{0,3}>[ ]?)*", next_line).group(0)
            if next_prefix.count(">") != quote_prefix.count(">"):
                raise ValueError(f"{source.relative}: reference [{key}] has no destination")
            token = _REF_TOKEN.match(next_line[len(next_prefix):])
            if token is None:
                raise ValueError(f"{source.relative}: reference [{key}] has no destination")
            begin, finish = (position + len(next_prefix) for position in token.span(2))
            definition_lines.add(destination_line)
        original = lines[destination_line][begin:finish]
        address = original[1:-1] if original.startswith("<") and original.endswith(">") else original
        if not address:
            raise ValueError(f"{source.relative}: empty reference destination [{key}]")
        definitions.add(key)
        destinations[destination_line] = (begin, finish, original, address)
        definition_lines.add(index)

    masked_lines = _mask_code_spans("".join(line if keep else " " * (len(line.rstrip("\r\n"))) + ("\n" if line.endswith("\n") else "") for line, keep in zip(lines, active))).splitlines(keepends=True)
    for index, line in enumerate(lines):
        if not active[index] or index in definition_lines:
            continue
        masked = masked_lines[index]
        for match in reversed(list(_LINK.finditer(masked))):
            masked = (masked[:match.start()]
                      + " " * (match.end() - match.start())
                      + masked[match.end():])
        checkbox = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+\[([ xX])\]", masked)
        for match in _REFERENCE_USE.finditer(masked):
            if checkbox and checkbox.start(1) - 1 == match.start():
                continue
            if match.group(1).startswith("^"):
                continue  # Footnote syntax is not a Markdown link.
            label = match.group(2) if match.group(2) else match.group(1)
            key = _ref_key(label)
            if key not in definitions:
                raise ValueError(f"{source.relative}: undefined reference [{key}]")

    for index, line in enumerate(lines):
        if not active[index]:
            continue
        masked = masked_lines[index]
        replacements: list[tuple[int, int, str]] = []
        for match in _LINK.finditer(masked):
            actual = _LINK.fullmatch(line[match.start():match.end()])
            assert actual is not None
            label, raw = actual.groups()
            quoted = re.match(r'^(<[^>\n]*>|\S+)(\s+"[^"\n]*")?$', raw)
            if quoted is None:
                raise ValueError(f"{source.relative}: unsupported Markdown link {raw!r}")
            address, suffix = quoted.group(1), quoted.group(2) or ""
            angle = address.startswith("<") and address.endswith(">")
            address = address[1:-1] if angle else address
            rewritten = rewrite_address(address)
            rewritten = f"<{rewritten}>" if angle else rewritten
            replacements.append(
                (match.start(), match.end(),
                 label + "(" + rewritten + suffix + ")")
            )
        if index in destinations:
            begin, finish, token, address = destinations[index]
            rewritten = rewrite_address(address)
            if rewritten != address:
                value = f"<{rewritten}>" if token.startswith("<") else rewritten
                replacements.append((begin, finish, value))
        for begin, finish, value in sorted(replacements, reverse=True):
            line = line[:begin] + value + line[finish:]
        lines[index] = line
    return "".join(lines)


def render_skill(doc: AgentDocument, root: Path, *, config: SkillConfig | None = None,
                 inventory: tuple[AgentDocument, ...] | None = None, composed=None,
                 use_index=None) -> str:
    if not doc.skill or doc.skill_name is None:
        raise ValueError(f"{doc.relative}: not opted in as a skill")
    if doc.kind in {"role", "workstream"}:
        from otto.config import load_skill_config
        from ..packs.guidance.workstreams import render_guidance
        root = Path(root).resolve()
        if config is None and (root / "otto.toml").is_file():
            config = load_skill_config(root)
        if config is None:
            config = SkillConfig(doc.namespace, doc.source_root, Path(".generated/skills"))
        if inventory is None:
            inventory = discover_documents(root, config, composed=composed, include_replaced=True)
            doc = documents._lookup(inventory, doc.canonical_id)
        if not doc.active or not doc.skill:
            raise ValueError(f"{doc.canonical_id}: not a selected skill")
        content = render_guidance(doc, inventory, root, config, portable=False, composed=composed,
                                  use_index=use_index)
    else:
        content = _rewrite_links(doc, doc.root or Path(root).resolve(), inventory=inventory)
    header = ""
    if doc.origin == "otto":
        header = f"<!-- Generated from {doc.canonical_id}; Otto {doc.package_version}. -->\n\n"
    elif config is not None and config.generated_header is not None:
        source = doc.source_path
        header = config.generated_header.replace("{source}", source) + "\n\n"
    return ("---\n"
            f"name: {doc.skill_name}\n"
            f"description: {json.dumps(doc.description, ensure_ascii=False)}\n"
            "---\n\n" + header + content.lstrip("\n").rstrip("\n") + "\n")


def expected_packages(root: Path, config: SkillConfig, *,
                      composed=None) -> dict[str, tuple[str, str]]:
    if composed is not None:
        composed.require_composable()
    root = Path(root).resolve()
    result = {}
    inventory = discover_documents(root, config, composed=composed, include_replaced=True)
    # Validate the original package links before any retirement, including
    # non-published documents and replaced originals. Ordinary links do not
    # follow a local replacement.
    for doc in inventory:
        if doc.origin == "otto":
            _rewrite_links(doc, doc.root, inventory=inventory)
    # Generate skills only for the chosen operating model: an inherited role or
    # workstream without a selection stays available for inspection, not active.
    active = tuple(doc for doc in inventory if doc.active)
    use_index = None
    for doc in active:
        if doc.skill:
            # Reverse links depend on the complete inventory, not on this
            # workstream. Rebuild once per invocation so edits stay visible.
            if doc.kind == "workstream" and not doc.replaced_by and use_index is None:
                from ..packs.guidance.workstreams import guidance_uses
                use_index = guidance_uses(root, config, inventory, composed=composed)
            source = doc.source_path + "\n"
            if doc.origin == "otto":
                source = (f"otto:{doc.source_path}\nversion: {doc.package_version}\n"
                          f"sha256: {doc.content_sha256}\n")
            result[doc.skill_name] = (
                render_skill(doc, root, config=config, inventory=inventory, composed=composed,
                             use_index=use_index),
                source,
            )
    return dict(sorted(result.items()))


def _output_root(root: Path, config: SkillConfig) -> Path:
    root = Path(root).resolve()
    path = root / config.output
    for item in (path, *path.parents):
        if item == root:
            break
        if item.is_symlink():
            raise ValueError(f"{item}: generated output path cannot be a symlink")
    return path


def _inherited_marker(source: str) -> bool:
    return source.startswith("otto:guidance/")


def _repo_link(config: SkillConfig, source: str) -> str:
    if _inherited_marker(source):
        return os.fspath(documents.package_resource_root().resolve())
    return config.repo_link


def _is_migrable_inherited_repo_link(target: str) -> bool:
    """Whether ``target`` is a prior Otto resource root that ``build`` may retarget.

    Inherited skill packages point ``repo`` at an absolute installed or editable
    Otto resource root (``.../site-packages/otto/_assets`` or a source checkout
    containing ``guidance/``). Switching between editable checkouts and pinned
    wheels moves that root; ``build_packages`` may retarget an already-owned
    inherited package from a prior Otto root, while refusing arbitrary foreign
    directories or relative paths.
    """
    if not os.path.isabs(target):
        return False
    path = Path(target)
    if path.exists():
        return (path / "guidance").is_dir()
    return path.name == "otto" or (path.name == "_assets" and path.parent.name == "otto")


@dataclass(frozen=True)
class _Ownership:
    """One composed layer's generated-package identity (PK-5b).

    A pack's guidance tree is read as its own origin, so the packages it
    contributes are published under the pack's namespace and pack-relative
    source root rather than the workspace's. ``_assert_package_dir`` must
    validate each package's marker against the layer that actually owns it.
    """

    namespace: str
    source_root: Path


def _ownership_layers(config: SkillConfig, composed) -> tuple[_Ownership, ...]:
    """The workspace layer plus each selected pack's own published identity (PK-5b)."""
    layers = [_Ownership(config.namespace, config.source_root)]
    for pack in (composed.packs if composed is not None else ()):
        layers.append(_Ownership(pack.namespace, pack.source_root))
    return tuple(layers)


def _owned_by_layer(source: str, package: Path, layer: _Ownership) -> bool:
    """Whether ``source`` is ``layer``'s own ownership marker for ``package``."""
    match = re.fullmatch(re.escape(layer.source_root.as_posix()) +
                         r"/(?:[^/\\\r\n]+/)*([a-z0-9]+(?:-[a-z0-9]+)*)\.md\n\Z", source)
    return match is not None and package.name == layer.namespace + match.group(1)


def _assert_package_dir(package: Path, config: SkillConfig, *, stale: bool = False,
                        layers: tuple[_Ownership, ...] | None = None,
                        allow_inherited_repo_migration: bool = False) -> None:
    if package.is_symlink() or not package.is_dir():
        raise ValueError(f"package must be a real directory: {package}")
    marker = package / config.marker
    if not marker.is_file() or marker.is_symlink():
        raise ValueError(f"refusing unmanaged generated package: {package}")
    source = marker.read_text(encoding="utf-8")
    if _inherited_marker(source):
        marker_source = re.compile(
            r"otto:guidance/(?:[^/\\\r\n]+/)*([a-z0-9]+(?:-[a-z0-9]+)*)\.md\n"
            r"version: [a-zA-Z0-9.+!_-]+\nsha256: [0-9a-f]{64}\n\Z")
        match = marker_source.fullmatch(source)
        source_path = source.splitlines()[0].removeprefix("otto:")
        owned = match is not None and package.name == "otto-" + match.group(1)
    else:
        owned = any(_owned_by_layer(source, package, layer) for layer in
                    (layers or (_Ownership(config.namespace, config.source_root),)))
        source_path = source.strip()
    if not owned or any(part in (".", "..") for part in source_path.split("/")):
        raise ValueError(f"invalid ownership marker: {package}")
    # Verify every package's SKILL.md before build_packages can retire anything.
    # A symlink with matching bytes is still foreign content and must be refused.
    skill = package / "SKILL.md"
    if skill.is_symlink():
        raise ValueError(f"{package}: refusing symlinked SKILL.md")
    if skill.exists() and not skill.is_file():
        raise ValueError(f"{package}: SKILL.md must be a regular file")
    if stale and not skill.is_file():
        raise ValueError(f"{package}: stale SKILL.md must be a regular file")
    contents = {path.name for path in package.iterdir()}
    if contents - {config.marker, "SKILL.md", "repo"}:
        raise ValueError(f"unmanaged extra files in {package}: {sorted(contents)}")
    # Even obsolete packages must retain an owned, canonical repo entry.
    # Check every member of every package before retiring any stale package.
    link = package / "repo"
    expected_link = _repo_link(config, source)
    if not link.is_symlink():
        raise ValueError(f"{package}: expected canonical repo link")
    actual_link = os.readlink(link)
    if actual_link != expected_link and not (
            allow_inherited_repo_migration
            and _inherited_marker(source)
            and _is_migrable_inherited_repo_link(actual_link)):
        raise ValueError(f"{package}: expected canonical repo link")


def _check_output(output: Path, expected: dict[str, tuple[str, str]], config: SkillConfig,
                  *, layers: tuple[_Ownership, ...] | None = None) -> None:
    if not output.exists():
        if expected:
            raise ValueError("generated skill packages are missing")
        return
    if not output.is_dir():
        raise ValueError("generated skills root is not a directory")
    actual = {child.name for child in output.iterdir()}
    if actual != set(expected):
        raise ValueError(f"generated skill names differ: missing={sorted(set(expected)-actual)}, extra={sorted(actual-set(expected))}")
    for name, (content, source) in expected.items():
        package = output / name
        _assert_package_dir(package, config, layers=layers)
        if (package / "SKILL.md").read_text(encoding="utf-8") != content:
            raise ValueError(f"{name}: generated SKILL.md is stale")
        if (package / config.marker).read_text(encoding="utf-8") != source:
            raise ValueError(f"{name}: ownership/source marker is stale")


def check_packages(root: Path, config: SkillConfig, *, composed=None) -> list[str]:
    """Report drift without changing generated packages."""
    root = Path(root).resolve()
    try:
        _check_output(_output_root(root, config),
                      expected_packages(root, config, composed=composed), config,
                      layers=_ownership_layers(config, composed))
        return []
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


def _build_output(output: Path, expected: dict[str, tuple[str, str]], config: SkillConfig,
                  *, layers: tuple[_Ownership, ...] | None = None) -> list[str]:
    actions = []
    # Validate every existing package before any destructive or corrective write.
    # A foreign package must not leave an earlier owned package half-retired.
    existing = {item.name: item for item in output.iterdir()}
    for name, package in sorted(existing.items()):
        _assert_package_dir(package, config, stale=name not in expected, layers=layers,
                            allow_inherited_repo_migration=True)
    for name, (content, source) in expected.items():
        package = output / name
        if package.exists() or package.is_symlink():
            _assert_package_dir(package, config, layers=layers,
                                allow_inherited_repo_migration=True)
            if _inherited_marker((package / config.marker).read_text(encoding="utf-8")) != _inherited_marker(source):
                raise ValueError(f"{name}: refusing a change of package origin")
            if _inherited_marker(source):
                link = package / "repo"
                expected_link = _repo_link(config, source)
                if os.readlink(link) != expected_link:
                    link.unlink()
                    link.symlink_to(expected_link, target_is_directory=True)
                    actions.append(f"repo {name}")
        else:
            package.mkdir()
            (package / config.marker).write_text(source, encoding="utf-8")
            (package / "repo").symlink_to(_repo_link(config, source), target_is_directory=True)
            actions.append(f"created {name}")
        skill = package / "SKILL.md"
        if skill.is_symlink():
            raise ValueError(f"{name}: refusing symlinked SKILL.md")
        if not skill.is_file() or skill.read_text(encoding="utf-8") != content:
            # Verify a refresh may write the existing file, then stage the new
            # bytes before replacement so a failed write cannot truncate it.
            if skill.exists():
                with skill.open("r+", encoding="utf-8"):
                    pass
            staged = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=package,
                                                 delete=False) as pending:
                    staged = Path(pending.name)
                    pending.write(content)
                if skill.exists():
                    os.chmod(staged, skill.stat().st_mode & 0o777)
                os.replace(staged, skill)
            finally:
                if staged is not None:
                    staged.unlink(missing_ok=True)
            actions.append(f"updated {name}")
        if (package / config.marker).read_text(encoding="utf-8") != source:
            (package / config.marker).write_text(source, encoding="utf-8")
            actions.append(f"source {name}")
    for extra in sorted(set(existing) - set(expected)):
        target = existing[extra]
        shutil.rmtree(target)
        actions.append(f"retired {extra}")
    _check_output(output, expected, config, layers=layers)
    return actions


@contextmanager
def _build_lock(parent: Path, config: SkillConfig):
    """Nonblocking cooperative lock at a stable, owned, non-symlink path."""
    try:
        import fcntl
    except ImportError as exc:
        raise OSError(errno.ENOTSUP, "skill build locking unavailable") from exc
    if not hasattr(os, "O_NOFOLLOW"):
        raise OSError(errno.ENOTSUP, "safe lock opening unavailable")
    path = parent / config.lock_name
    flags = os.O_RDWR | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    # Prepare complete contents before linking the stable lock name. A process
    # death during setup cannot strand a half-written public lock file.
    temp_fd, temp_name = tempfile.mkstemp(prefix=config.lock_stage_prefix, dir=parent)
    try:
        with os.fdopen(temp_fd, "wb") as prepared:
            prepared.write(config.lock_content)
        try:
            os.link(temp_name, path, follow_symlinks=False)
        except FileExistsError:
            pass
    finally:
        os.unlink(temp_name)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("refusing foreign skill build lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("another skill build is in progress") from exc
        identity = os.stat(path, follow_symlinks=False)
        if (info.st_dev, info.st_ino) != (identity.st_dev, identity.st_ino):
            raise ValueError("skill build lock changed during acquisition")
        if os.read(fd, len(config.lock_content) + 1) != config.lock_content:
            raise ValueError("refusing foreign skill build lock")
        yield
    finally:
        os.close(fd)


def _exchange_paths(left: Path, right: Path) -> None:
    """Exchange two existing paths or fail closed if unsupported."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        function = getattr(libc, "renamex_np", None)
        if function is None:
            raise OSError(errno.ENOTSUP, "atomic directory exchange unavailable")
        function.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        result = function(os.fsencode(left), os.fsencode(right), 2)  # RENAME_SWAP
    elif sys.platform.startswith("linux"):
        function = getattr(libc, "renameat2", None)
        if function is None:
            raise OSError(errno.ENOTSUP, "atomic directory exchange unavailable")
        function.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        result = function(-100, os.fsencode(left), -100, os.fsencode(right), 2)  # AT_FDCWD, RENAME_EXCHANGE
    else:
        raise OSError(errno.ENOTSUP, "atomic directory exchange unavailable")
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _probe_exchange(parent: Path, config: SkillConfig) -> None:
    """Verify the actual filesystem supports populated-directory exchange."""
    with tempfile.TemporaryDirectory(prefix=config.probe_stage_prefix, dir=parent) as scratch:
        left, right = Path(scratch) / "left", Path(scratch) / "right"
        left.mkdir()
        right.mkdir()
        (left / "old").touch()
        (right / "new").touch()
        _exchange_paths(left, right)
        if not (left / "new").is_file() or not (right / "old").is_file():
            raise OSError(errno.ENOTSUP, "atomic directory exchange probe failed")


class PublicationCommittedError(OSError):
    """Publication succeeded but a later finalization step failed."""


def build_packages(root: Path, config: SkillConfig, *, composed=None) -> list[str]:
    """Publish an owned real-directory generation using a capability-gated exchange."""
    published = [False]
    try:
        return _build_packages(root, published, config, composed=composed)
    except Exception as exc:
        if published[0]:
            raise PublicationCommittedError(
                f"skill generation published; finalization failed: {exc}"
            ) from exc
        raise


def _build_packages(root: Path, published: list[bool], config: SkillConfig, *,
                    composed=None) -> list[str]:
    root = Path(root).resolve()
    # A refused composition must not create the output directory or its lock;
    # refuse before any write (contract §3, plan invariant 8).
    if composed is not None:
        composed.require_composable()
    layers = _ownership_layers(config, composed)
    output = _output_root(root, config)
    output.parent.mkdir(parents=True, exist_ok=True)
    with _build_lock(output.parent, config):
        _output_root(root, config)  # Refuse a changed or symlinked output path again.
        expected = expected_packages(root, config, composed=composed)
        if output.exists() and not output.is_dir():
            raise ValueError("generated skills root is not a directory")
        initial_stat = output.stat() if output.exists() else None
        initial_identity = ((initial_stat.st_dev, initial_stat.st_ino) if initial_stat else None)
        existing = {item.name: item for item in output.iterdir()} if output.exists() else {}
        for name, package in sorted(existing.items()):
            _assert_package_dir(package, config, stale=name not in expected, layers=layers,
                                allow_inherited_repo_migration=True)
        for name, (content, source) in expected.items():
            package = existing.get(name)
            if package is None:
                continue
            skill = package / "SKILL.md"
            if skill.exists() and skill.read_text(encoding="utf-8") != content:
                with skill.open("r+", encoding="utf-8"):
                    pass
            marker = package / config.marker
            prior_source = marker.read_text(encoding="utf-8")
            if _inherited_marker(prior_source) != _inherited_marker(source):
                raise ValueError(f"{name}: refusing a change of package origin")
            if prior_source != source:
                with marker.open("r+", encoding="utf-8"):
                    pass
        _probe_exchange(output.parent, config)
        with tempfile.TemporaryDirectory(prefix=config.build_stage_prefix, dir=output.parent,
                                         ignore_cleanup_errors=True) as scratch:
            # Keep the staged generation at the public generation's depth so
            # relative repo links resolve to the same workspace during exchange.
            # Populate a child first: copytree onto the stage itself would copy
            # the public root's permissions and expose the stage during building.
            stage = Path(scratch)
            if output.exists():
                seed = stage / ".seed"
                shutil.copytree(output, seed, symlinks=True)
                seed.chmod(0o700)  # A read-only public root must still permit private moves.
                for child in seed.iterdir():
                    os.replace(child, stage / child.name)
                seed.rmdir()
            actions = _build_output(stage, expected, config, layers=layers)
            if not actions and output.exists():
                return actions
            if expected_packages(root, config, composed=composed) != expected:
                raise RuntimeError("skill sources changed during build; retry")
            _output_root(root, config)
            current_stat = output.stat() if output.exists() else None
            current_identity = ((current_stat.st_dev, current_stat.st_ino) if current_stat else None)
            if current_identity != initial_identity:
                raise RuntimeError("skill output changed during build; retry")
            for name, package in sorted(existing.items()):
                _assert_package_dir(package, config, stale=name not in expected, layers=layers,
                                    allow_inherited_repo_migration=True)
            # Initial publication creates an empty owned directory without
            # replacing an existing path; subsequent publication exchanges it.
            created = False
            try:
                if output.exists():
                    shutil.copystat(output, stage)
                else:
                    # Probe and remove the child before chmod: the process umask
                    # may remove owner write permission from the published root.
                    mode_probe = stage / ".mkdir-mode"
                    mode_probe.mkdir()
                    stage_mode = mode_probe.stat().st_mode & 0o7777
                    mode_probe.rmdir()
                    stage.chmod(stage_mode)
                    output.mkdir()
                    created = True
                _exchange_paths(output, stage)
                published[0] = True
            except BaseException:
                if created:
                    output.rmdir()
                raise
            return actions


def _register_skill_package_readers() -> None:
    """Hand the generated-skill-package readers to :mod:`otto.checks` at import.

    §2 forbids ``engine`` from importing ``packs``, so the skills-currency check
    reads the generated packages through the seam instead of importing this
    module.
    """
    from ..checks import register_skill_package_readers
    register_skill_package_readers(check_packages, _output_root, expected_packages)


_register_skill_package_readers()
