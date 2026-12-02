"""The README's pillar list is generated from dev/vision.md, the one home of the vision.

Each pillar shows its title, its one-line statement and a link to the full text.
Regenerate with: python3 tests/test_readme.py --write
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from otto.markdown import markdown_heading_anchors  # noqa: E402

VISION = "dev/vision.md"
README = "README.md"
START, END = "<!-- generated:pillars:start -->", "<!-- generated:pillars:end -->"


def pillars(text: str) -> list[tuple[str, str, str]]:
    """Return (title, statement, anchor) for each ### pillar under '## Four pillars'."""
    section = text.split("\n## Four pillars\n", 1)[1].split("\n## ", 1)[0]
    anchors = {title: anchor for _, title, anchor in markdown_heading_anchors(text)}
    found = []
    for heading, body in re.findall(r"(?m)^### (.+)\n\n(.*)$", section):
        title = re.sub(r"^\d+\.\s*", "", heading).strip()
        statement = body.strip().strip("*").strip()
        found.append((title, statement, anchors[heading.strip()]))
    if len(found) != 4:
        raise ValueError(f"{VISION} must have four ### pillars, each followed by a bold statement")
    return found


def expected() -> str:
    readme = (ROOT / README).read_text(encoding="utf-8")
    items = [f"{n}. **{title}** — {statement} [Read more →]({VISION}#{anchor})"
             for n, (title, statement, anchor) in enumerate(pillars((ROOT / VISION).read_text(encoding="utf-8")), 1)]
    before, rest = readme.split(START, 1)
    _, after = rest.split(END, 1)
    return before + START + "\n" + "\n".join(items) + "\n" + END + after


class ReadmeTests(unittest.TestCase):
    def test_pillars_match_the_vision(self):
        self.assertEqual((ROOT / README).read_text(encoding="utf-8"), expected(),
                         f"{README}'s pillars are stale; edit {VISION}, then run python3 tests/test_readme.py --write")


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        (ROOT / README).write_text(expected(), encoding="utf-8")
    else:
        unittest.main()
