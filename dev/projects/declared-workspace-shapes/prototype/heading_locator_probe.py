"""Read-only probe of existing Otto heading/anchor helpers; no consumer code runs."""
from pathlib import Path
import json
import runpy
import sys

otto_root = Path(sys.argv[1])
consumer_root = Path(sys.argv[2])
md = runpy.run_path(str(otto_root / "otto/markdown.py"))
ids = runpy.run_path(str(otto_root / "otto/ids.py"))
rows = []
for path in ("vision/pillars/artistic-ambition.md", "vision/principles/open-by-design.md"):
    text = (consumer_root / path).read_text(encoding="utf-8")
    block = md["section"](text, "Aspirations")
    headings = [(title, anchor) for level, title, anchor in md["markdown_heading_anchors"](text) if level == 3]
    entries = []
    for title, anchor in headings:
        lines = [i for i, line in enumerate(text.splitlines(), 1) if line == "### " + title]
        assert len(lines) == 1, (path, title, lines)
        assert md["section"](block, title, level=3)
        ref = ids["RecordRef"]("goal", path.split("/")[1].removesuffix("s") + ":" + Path(path).stem + "/" + anchor)
        location = ids["SourceLocation"](path, lines[0], anchor)
        entries.append((ref, location))
        rows.append({"source": path, "line": lines[0], "anchor": anchor, "identity": str(ref)})
    resolver = ids["IdResolver"](entries)
    for ref, location in entries:
        assert resolver.refs_at(path, anchor=location.anchor) == (ref,)
        assert resolver.source_for(ref) == location
    assert resolver.refs_at(path, anchor="missing") == ()
try:
    md["section"]("### A\none\n### A\ntwo\n", "A", level=3)
    raise AssertionError("duplicate accepted")
except ValueError as exc:
    assert str(exc) == "expected exactly one '### A' section"
anchors = md["markdown_heading_anchors"]("### A\none\n### A\ntwo\n")
assert anchors == [(3, "A", "a"), (3, "A", "a-1")], anchors
print(json.dumps({"result": "PASS", "baseline_helper_only": True, "rows": rows,
                  "duplicate_section": "refused", "duplicate_anchors": ["a", "a-1"],
                  "unknown_anchor": "empty tuple"}, indent=2))
