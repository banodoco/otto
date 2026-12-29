"""Parse TOML text and retain authored lines without loading a workspace."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import re
import tomllib
from types import MappingProxyType
from typing import Mapping

from ..ids import LocatedError, SourceLocation

KeyPath = tuple[str | int, ...]


@dataclass(frozen=True)
class DeclarationSourceMap:
    """Full structural key paths, including zero-based array-table occurrences."""

    path: str
    locations: Mapping[KeyPath, int]

    def line(self, key_path: KeyPath) -> int:
        """Absent keys point to the closest containing declaration."""
        while key_path not in self.locations and key_path:
            key_path = key_path[:-1]
        return self.locations.get(key_path, 1)

    def location(self, key_path: KeyPath) -> SourceLocation:
        return SourceLocation(self.path, self.line(key_path))

    def error(self, key_path: KeyPath, message: str) -> LocatedError:
        return LocatedError(self.location(key_path), message)


@dataclass(frozen=True)
class _Token:
    text: str
    line: int


def _tokens(text: str) -> list[_Token]:
    """Lex positions only, after tomllib has accepted the complete document.

    Quoted strings (including multiline strings), comments and line breaks
    are kept distinct from the structural delimiters inside them. Scalar
    TOML values are not interpreted here; tomllib is the only value parser.
    """
    newlines = [match.start() for match in re.finditer("\n", text)]
    result = []
    i = 0
    while i < len(text):
        start = i
        char = text[i]
        if char in " \t\r":
            i += 1
            continue
        if char == "#":
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        if char in "\"'":
            width = 3 if text.startswith(char * 3, i) else 1
            i += width
            while i < len(text):
                if char == '"' and text[i] == "\\":
                    i += 2
                    continue
                if text.startswith(char * width, i):
                    i += width
                    if width == 3:
                        while i < len(text) and text[i] == char:
                            i += 1
                    break
                i += 1
        elif char in "\n[]{}=,.":
            i += 1
        else:
            i += 1
            while i < len(text) and text[i] not in " \t\r\n[]{}=,.#\"'":
                i += 1
        result.append(_Token(text[start:i], bisect_right(newlines, start - 1) + 1))
    return result


class _SourceIndexer:
    """Walk the structure of an already valid TOML document."""

    def __init__(self, text: str):
        self.tokens = _tokens(text)
        self.i = 0
        self.locations: dict[KeyPath, int] = {(): 1}
        self.latest: dict[KeyPath, int] = {}

    def peek(self) -> str:
        return self.tokens[self.i].text if self.i < len(self.tokens) else ""

    def pop(self) -> _Token:
        token = self.tokens[self.i]
        self.i += 1
        return token

    def skip_lines(self):
        while self.peek() == "\n":
            self.pop()

    def key(self) -> list[tuple[str, int]]:
        parts = []
        while True:
            token = self.pop()
            # Decode quoted/escaped keys using the same parser as the document.
            name = (next(iter(tomllib.loads(token.text + " = 0")))
                    if token.text.startswith(("'", '"')) else token.text)
            parts.append((name, token.line))
            if self.peek() != ".":
                return parts
            self.pop()

    def assignment(self, parent: KeyPath):
        parts = self.key()
        path = parent
        for name, line in parts:
            path += (name,)
            self.locations.setdefault(path, line)
        self.pop()  # =
        self.skip_lines()
        self.value(path)

    def value(self, path: KeyPath):
        if self.peek() == "[":
            self.pop()
            self.skip_lines()
            index = 0
            while self.peek() != "]":
                child = path + (index,)
                self.locations[child] = self.tokens[self.i].line
                self.value(child)
                self.skip_lines()
                if self.peek() == ",":
                    self.pop()
                    self.skip_lines()
                index += 1
            self.pop()
        elif self.peek() == "{":
            self.pop()
            self.skip_lines()
            while self.peek() != "}":
                self.assignment(path)
                self.skip_lines()
                if self.peek() == ",":
                    self.pop()
                    self.skip_lines()
            self.pop()
        else:
            # A scalar may have multiple lexical tokens (e.g. a float or
            # a local datetime). Its delimiters are outside quoted strings.
            while self.peek() not in {"", "\n", ",", "]", "}"}:
                self.pop()

    def header(self) -> KeyPath:
        opening = self.pop()
        array = self.peek() == "["
        if array:
            self.pop()
        parts = self.key()
        self.pop()
        if array:
            self.pop()
        path: KeyPath = ()
        for index, (name, line) in enumerate(parts):
            path += (name,)
            self.locations.setdefault(path, line)
            last = index == len(parts) - 1
            if last and array:
                occurrence = self.latest.get(path, -1) + 1
                self.latest[path] = occurrence
                path += (occurrence,)
            elif path in self.latest:
                path += (self.latest[path],)
        self.locations[path] = opening.line
        return path

    def index(self) -> Mapping[KeyPath, int]:
        parent: KeyPath = ()
        self.skip_lines()
        while self.peek():
            if self.peek() == "[":
                parent = self.header()
            else:
                self.assignment(parent)
            self.skip_lines()
        return MappingProxyType(self.locations)


def read_declaration(path: Path, *, display_path: str | None = None
                     ) -> tuple[dict, DeclarationSourceMap]:
    """Read one authored TOML declaration and locate its keys at their own lines.

    For Python versions without TOMLDecodeError.lineno, its documented
    message carries the parser line; an EOF error belongs to the EOF line.
    """
    path = Path(path)
    display = display_path if display_path is not None else path.as_posix()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise LocatedError(SourceLocation(display, 1),
                           f"cannot read {display}: {getattr(exc, 'strerror', None) or exc}") from exc
    return parse_declaration(text, display)


def parse_declaration(text: str, display: str = "otto.toml") -> tuple[dict, DeclarationSourceMap]:
    """Parse proposed as well as on-disk declarations without staging a file."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        line = getattr(exc, "lineno", None)
        if line is None:
            position = re.search(r"\(at line (\d+), column \d+\)$", str(exc))
            line = int(position[1]) if position else text.count("\n") + 1
        raise LocatedError(SourceLocation(display, line), f"invalid TOML: {exc}") from exc
    return data, DeclarationSourceMap(display, _SourceIndexer(text).index())
