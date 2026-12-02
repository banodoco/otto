"""The README's pillars are generated from dev/vision.md, the one home of the vision.

Regenerate with: python3 tests/test_readme.py --write
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from otto.views import _render_block  # noqa: E402

BLOCKS = (("pillars", "dev/vision.md", "README.md"),)


def expected(name: str, owner: str, target: str) -> str:
    return _render_block(ROOT, name, owner, target)


class ReadmeBlocksTests(unittest.TestCase):
    def test_readme_blocks_match_their_owner(self):
        for name, owner, target in BLOCKS:
            with self.subTest(block=name):
                actual = (ROOT / target).read_text(encoding="utf-8")
                self.assertEqual(actual, expected(name, owner, target),
                                 f"{target} block '{name}' is stale; edit {owner}, then run "
                                 "python3 tests/test_readme.py --write")


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        for name, owner, target in BLOCKS:
            (ROOT / target).write_text(expected(name, owner, target), encoding="utf-8")
    else:
        unittest.main()
