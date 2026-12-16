#!/usr/bin/env python3
"""R1.1 proof runner: DS-5 full Marketing view parity evidence.

Independent byte comparison of all 17 Marketing view items (16 custom
views plus default Now) on the actual selected Marketing witness,
old pin vs exact candidate with production declarations.

What this does, end to end, from a clean state:

1. Builds offline wheels (git archive trees, pip wheel --no-build-isolation
   --no-index) for the old pin 2c444949 (v0.3.0) and the candidate tree
   (R11_CANDIDATE_HEAD, default this checkout's HEAD; the receipt's run
   used 19e6c4139829dccbc1b5c98c3d23ef6a48290d03, v0.4.0), using a
   Python 3.11 builder venv seeded with setuptools==84.2.1 + wheel
   (reuses /tmp/ds8-venv when present, else seeds a fresh venv by copying
   the host python3.11 backend, the tests/test_ds8_installed_proof.py
   pattern). Wheel SHA-256 digests are recorded.
2. Installs each wheel in a separate fresh venv (hash-pinned).
3. Clones banodoco/astrid-marketing (depth 1, github only) and asserts
   HEAD == ff9a8107951c5619404c9fd6dac80c02191f2b08.
4. OLD side: disposable copy, runs old otto `skills build`,
   `views generate`, `check` (exits recorded), then extracts the
   17-item manifest (README pieces block, README default-Now block,
   whole views/calendar.md, 4 series blocks, 8 channel blocks,
   2 campaign blocks; block bytes via otto.views._block_regions).
5. CANDIDATE side: second disposable copy. Deletes the old provider
   scripts/workspace.py, adds scripts/candidate_adapter.py exporting
   declared_tables(workspace) / grandfather_boundary(workspace) plus
   named local checks and custom views (see CANDIDATE_ADAPTER below),
   patches otto.toml in the copy only ([adapters] tables/grandfather,
   [kinds.*] fields bindings, [otto] commit/tag = candidate).
   Runs candidate otto skills build / views generate / check and
   extracts the same manifest.
6. Compares SHA-256 per item, prints the table, writes report.json in
   the scratch dir, exits 0 only when every command exit is 0 and all
   17 digests match. Parity is claimed nowhere the digests differ.

Env overrides: R11_CANDIDATE_HEAD, R11_SCRATCH, R11_BUILDER_VENV,
R11_PYTHON (default: python3.11 on PATH).

Usage: python3 dev/projects/declared-workspace-shapes/evidence/r1-1-proof.py
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

REPO = Path(__file__).resolve().parents[4]
OLD_HEAD = "2c444949cf8a691431345c2199ca7df08ca8b65c"
OLD_VERSION = "0.3.0"
CANDIDATE_VERSION = "0.5.0"
WITNESS_HEAD = "ff9a8107951c5619404c9fd6dac80c02191f2b08"
WITNESS_URL = "https://github.com/banodoco/astrid-marketing"
BUILDER_SETUPTOOLS = "84.2.1"

MANIFEST_SNIPPET = r'''
import hashlib, json, sys
from pathlib import Path
root = Path.cwd()
items = []
def add(label, path, block):
    p = root / path
    if block is None:
        data = p.read_bytes()
    else:
        from otto.views import _block_regions
        text = p.read_text(encoding="utf-8")
        _, s, e, _ = _block_regions(text, path)[("block", block)]
        data = text[s:e].encode("utf-8")
    items.append({"item": label, "path": path, "block": block,
                  "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
add("readme-pieces", "README.md", "pieces")
add("readme-now", "README.md", "now")
add("calendar", "views/calendar.md", None)
for p in sorted((root / "series").glob("*/README.md")):
    add(f"series-{p.parent.name}", p.relative_to(root).as_posix(), "pieces")
for p in sorted((root / "channels").glob("[a-z]*.md")):
    add(f"channel-{p.stem}", p.relative_to(root).as_posix(), "pieces")
for p in sorted((root / "campaigns").glob("[a-z]*.md")):
    add(f"campaign-{p.stem}", p.relative_to(root).as_posix(), "work")
assert len(items) == 17, items
assert sum(i["item"].startswith("series-") for i in items) == 4
assert sum(i["item"].startswith("channel-") for i in items) == 8
assert sum(i["item"].startswith("campaign-") for i in items) == 2
print(json.dumps(items, indent=1))
'''

CANDIDATE_ADAPTER = r'''"""Candidate adapter for the Marketing witness (R1.1 evidence, disposable copy).

Production declarations through [adapters] tables/grandfather plus named
local policy (exact approval, folder exclusivity) and custom views sourced
from the canonical batch. Adapted from tests/test_ds8_installed_proof.py
CAND_MODULE shapes, with witness-actual series/layouts and no invented
critiques/ledger tables (absent from the ff9a810 witness: no Issue tables
in campaigns or pieces).
"""
import os
import re
from pathlib import PurePosixPath

from otto.checks import Check, DeclaredTable, RowRelation, GrandfatherBoundary
from otto.config import FieldBinding
from otto.records import load_records
from otto.views import View

NONE = {"", "—", "-", "none"}
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)\s]+\)")
LABELS = {"creative-work": "Creative work", "making-of": "Making-of",
          "combined": "Creative work + making-of"}

STATUS = FieldBinding("Status", type="lifecycle",
                      categories={"draft": "waiting", "approved": "active",
                                  "posted": "done"})


def _posts_columns(package):
    cols = []
    if package:
        cols.append(FieldBinding("Deliverable", type="one_of", required=True,
                                 one_of=("creative-work", "making-of", "combined")))
    cols += [
        FieldBinding("Channel", type="ref", required=True, ref="channel"),
        FieldBinding("Planned", type="date", required=True, date_role="happens"),
        STATUS,
        FieldBinding("Approved by", allow_empty=True),
        FieldBinding("Link", allow_empty=True),
    ]
    return tuple(cols)


def _posts_table(package, series_values):
    header = (("Deliverable",) if package else ()) + \
        ("Channel", "Planned", "Status", "Approved by", "Link")
    return tuple(DeclaredTable(name="posts", header=header, owner_kind="piece",
                               heading="Posts", key_column=None,
                               columns=_posts_columns(package),
                               relations=(RowRelation("Channel", "on-channel", "planned"),),
                               unset="TBD", owner_when=(("Series", s),))
                 for s in series_values)


POSTS = _posts_table(True, ("made-with-astrid",)) + \
    _posts_table(False, ("astrid-explainers", "creative-journey", "vision-perspectives"))

TABLES = POSTS


def declared_tables(workspace):
    """Production [adapters] tables export: the declared tables."""
    return TABLES


def grandfather_boundary(workspace):
    """Production [adapters] grandfather export: empty inventory.

    The witness has no grandfathered records: the old check passes on
    the unmodified tree with no exemption mechanism, so {} is exact.
    """
    return GrandfatherBoundary(workspace.root, {})


def _empty(v):
    return v.strip().lower() in NONE


def exact_approval(workspace):
    """Named local policy: listed channel, approval and public-link rules.

    Consumes canonical batch accepted rows and header relationships
    (non-declared on-channel edges = the piece's Channels header).
    Planned format and status vocabulary are enforced by declared-table
    validation (invalid rows reach no accepted row); this check adds
    only the rules declarations cannot express, with the old
    provider's messages.
    """
    errors = []
    batch = load_records(workspace)
    listed_by_ref = {}
    for r in batch.relationships:
        if r.kind == "on-channel" and not getattr(r, "declared_membership", False):
            values = listed_by_ref.setdefault(r.source, [])
            if r.target.id not in values:
                values.append(r.target.id)
    by_ref = {record.ref: record for record in batch.records}
    for table, row in (batch.accepted_rows or ()):
        if table.name != "posts":
            continue
        record = by_ref.get(row.owner)
        if record is None:
            continue
        listed = listed_by_ref.get(record.ref, [])
        post = row.cells
        where = f"{row.source.path}:{row.source.line}:"
        if post.get("Channel", "") not in listed:
            errors.append(f"{where} post channel {post.get('Channel')!r} is not listed in this piece's **Channels:**")
        status = post.get("Status", "")
        if status == "draft" and not _empty(post.get("Approved by", "")):
            errors.append(f"{where} a draft post has no approval; write — in Approved by")
        elif status in ("approved", "posted") and (_empty(post.get("Approved by", "")) or post.get("Approved by") == "TBD"):
            errors.append(f"{where} an {status} post must name who approved this exact post")
        if status == "posted" and not URL.fullmatch(post.get("Link", "")):
            errors.append(f"{where} a posted post must link to the public post")
    return errors


def folder_exclusivity(workspace):
    """Named local policy: a project folder holds a piece or a pack, not both."""
    pieces = {PurePosixPath(path).parent for path in workspace.sources["piece"]}
    packs = {PurePosixPath(path).parent for path in workspace.sources["project"]}
    return [f"{folder}/plan.md:1: a project folder holds a piece (README.md) or a pack "
            f"(plan.md), not both" for folder in sorted(pieces & packs)]


def register_checks(workspace):
    return (
        Check("marketing-exact-approval", "always",
              "Check named exact-approval policy", lambda context: exact_approval(workspace)),
        Check("marketing-project-folders", "always",
              "Check that each project folder is either a piece or a pack",
              lambda context: folder_exclusivity(workspace)),
    )


def _cell(v):
    return v.replace("|", "&#124;")


def _link(title, source, target):
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"


def _names(ids):
    return ", ".join(ids) if ids else "—"


def _replace_block(root, target, name, body):
    from otto.views import _block_regions
    text = (root / target).read_text(encoding="utf-8")
    regions = _block_regions(text, target)
    if ("block", name) not in regions:
        raise ValueError(f"{target} must contain one <!-- block:{name}:start --> and one "
                         f"<!-- block:{name}:end --> line; restore them")
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]


def _table(header, rows, empty):
    if not rows:
        return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def _accepted_posts(workspace):
    """Canonical batch accepted located Posts rows (no re-parsing)."""
    batch = load_records(workspace)
    by_ref = {record.ref: record for record in batch.records}
    rows = [(by_ref.get(row.owner), row)
            for table, row in (batch.accepted_rows or ())
            if table.name == "posts"]
    return batch, rows


def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md",
               "channels/*.md", "campaigns/*.md")

    def graph_links(batch):
        links = {}
        for r in batch.relationships:
            values = links.setdefault((r.source, r.kind), [])
            if r.target.id not in values:
                values.append(r.target.id)
        return links

    def work_list(batch):
        pieces = sorted([r for r in batch.records if r.ref.kind == "piece"],
                        key=lambda r: r.ref.id)
        projects = sorted([r for r in batch.records if r.ref.kind == "project"],
                          key=lambda r: r.ref.id)
        return pieces + projects

    def status_of(r):
        return r.fields.get("Status", "") or "—"

    def readme(root):
        batch = load_records(workspace)
        links = graph_links(batch)
        rows = [[_link(r.title, r.source.path, "README.md"), status_of(r),
                 _names(links.get((r.ref, "in-series"), [])),
                 _names(links.get((r.ref, "on-channel"), [])),
                 _names(links.get((r.ref, "in-campaign"), []))]
                for r in work_list(batch) if r.ref.kind == "piece"]
        return _replace_block(root, "README.md", "pieces", _table(
            ["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))

    def series_page(record):
        def render(root):
            batch = load_records(workspace)
            links = graph_links(batch)
            rows = [[_link(r.title, r.source.path, record.source.path), status_of(r),
                     _names(links.get((r.ref, "on-channel"), [])),
                     _names(links.get((r.ref, "in-campaign"), []))]
                    for r in work_list(batch)
                    if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Channels", "Campaign"], rows,
                "No pieces name this series yet."))
        return render

    def campaign_page(record):
        def render(root):
            batch = load_records(workspace)
            links = graph_links(batch)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind,
                     status_of(r)]
                    for r in work_list(batch)
                    if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(
                ["Work", "Kind", "Status"], rows,
                "No piece or project names this campaign yet."))
        return render

    def channel_page(record):
        def render(root):
            batch, accepted = _accepted_posts(workspace)
            links = graph_links(batch)
            rows = []
            for r in work_list(batch):
                if record.ref.id not in links.get((r.ref, "on-channel"), []):
                    continue
                posts = []
                for owner, row in accepted:
                    if owner is None or owner.ref != r.ref:
                        continue
                    p = row.cells
                    if p.get("Channel") != record.ref.id:
                        continue
                    label = LABELS.get(p.get("Deliverable"))
                    summary = f"{p['Planned']} {p['Status']}"
                    posts.append(f"{summary} — {label}" if label else summary)
                rows.append([_link(r.title, r.source.path, record.source.path),
                             status_of(r),
                             _names(links.get((r.ref, "in-series"), [])),
                             "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Series", "Posts here"], rows,
                "No pieces name this channel yet."))
        return render

    def calendar(root):
        _batch, accepted = _accepted_posts(workspace)
        rows = []
        for record, row in accepted:
            if record is None:
                continue
            post = row.cells
            label = LABELS.get(post.get("Deliverable"))
            title = f"{record.title} — {label}" if label else record.title
            rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"],
                          record.ref.id),
                         [post["Planned"], post["Channel"],
                          _link(title, record.source.path, "views/calendar.md"),
                          post["Status"], post["Approved by"] or "—",
                          post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "",
                          "Every row of every piece's Posts table, across all channels, by planned date (TBD last). Edit the piece's README, then run `otto views generate`. A row here is a plan, not permission to post: each post needs the owner's approval of that exact post first.",
                          "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"],
                                     [r for _, r in rows], "No posts planned yet."), ""])

    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar)]
    batch = load_records(workspace)
    for kind, render, block in (("series", series_page, "pieces"),
                                ("channel", channel_page, "pieces"),
                                ("campaign", campaign_page, "work")):
        for record in sorted([r for r in batch.records if r.ref.kind == kind],
                             key=lambda r: r.ref.id):
            views.append(View(f"{kind}-{record.ref.id}", sources, record.source.path,
                              render(record), region=f"block:{block}"))
    return tuple(views), []
'''


def run(cmd, cwd, env, check=True):
    result = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env,
                            capture_output=True, text=True, encoding="utf-8")
    if check and result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {cmd}\n"
                           f"{result.stdout}\n{result.stderr}")
    return result


def builder_python(scratch, host_python, env):
    """Python 3.11 with setuptools==84.2.1 + wheel, no index consulted."""
    existing = os.environ.get("R11_BUILDER_VENV", "/tmp/ds8-venv")
    candidate = Path(existing) / "bin" / "python"
    if candidate.is_file():
        out = run([candidate, "-c", "import setuptools; print(setuptools.__version__)"],
                  scratch, env, check=False)
        if out.returncode == 0 and out.stdout.strip() == BUILDER_SETUPTOOLS:
            print(f"builder: reuse {candidate} (setuptools {BUILDER_SETUPTOOLS})")
            return candidate
    venv_dir = scratch / "build-venv"
    venv.EnvBuilder(with_pip=True).create(venv_dir)
    py = venv_dir / "bin" / "python"
    site = Path(run([py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                    scratch, env).stdout.strip())
    host_site = Path(run([host_python, "-c",
                          "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                         scratch, env).stdout.strip())
    for name in ("setuptools", "wheel", "_distutils_hack"):
        src = host_site / name
        dst = site / name
        if Path(str(src) + ".py").is_file():
            shutil.copyfile(str(src) + ".py", dst.with_suffix(".py"))
        elif src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
            for sibling in host_site.glob(f"{name}-*.dist-info"):
                shutil.copytree(sibling, site / sibling.name, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("__pycache__"))
        else:
            raise RuntimeError(
                f"host python3.11 lacks {name} at {host_site}; install "
                f"setuptools=={BUILDER_SETUPTOOLS} wheel there or set "
                "R11_BUILDER_VENV to a seeded venv (e.g. /tmp/ds8-venv)")
    out = run([py, "-c", "import setuptools, wheel, setuptools.build_meta; "
                         "print(setuptools.__version__, wheel.__version__)"],
              scratch, env)
    assert out.stdout.strip().split()[0] == BUILDER_SETUPTOOLS, out.stdout
    print(f"builder: seeded {py} ({out.stdout.strip()})")
    return py


def extract_tree(head, dest, env):
    dest.mkdir(parents=True)
    archive = subprocess.run(["git", "-C", str(REPO), "archive", head],
                             capture_output=True, env=env)
    if archive.returncode != 0 or not archive.stdout:
        raise RuntimeError(f"cannot git archive {head}: {archive.stderr.decode()}")
    tar = subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout,
                         capture_output=True)
    if tar.returncode != 0:
        raise RuntimeError(f"tar extract failed for {head}: {tar.stderr.decode()}")


def build_wheel(builder, source, version, wheelhouse, env):
    run([builder, "-m", "pip", "wheel", "--no-deps", "--no-index",
         "--no-build-isolation", "--wheel-dir", wheelhouse, source], source, env)
    wheels = list(wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
    assert len(wheels) == 1, wheels
    sha = hashlib.sha256(wheels[0].read_bytes()).hexdigest()
    return wheels[0], sha


def fresh_venv(host_python, scratch, name, wheelhouse, version, sha, env):
    venv_dir = scratch / name
    venv.EnvBuilder(with_pip=True).create(venv_dir)
    py = venv_dir / "bin" / "python"
    pin = scratch / f"{name}-pin.txt"
    pin.write_text(f"banodoco-otto=={version} --hash=sha256:{sha}\n", encoding="utf-8")
    run([py, "-m", "pip", "install", "--no-index", "--no-deps", "--require-hashes",
         "--find-links", wheelhouse, "--upgrade", "-r", pin], scratch, env)
    otto = venv_dir / "bin" / "otto"
    out = run([otto, "--version"], scratch, env).stdout.strip()
    assert out == f"otto {version}", out
    return py, otto


def copy_witness(source, dest):
    def ignore(dirpath, names):
        return {n for n in names if n in (".git", "__pycache__") or n.endswith(".pyc")}
    shutil.copytree(source, dest, symlinks=True, ignore=ignore)


def front_door(otto, root, env):
    exits = {}
    for label, args in (("skills build", ["skills", "build"]),
                        ("views generate", ["views", "generate"]),
                        ("check", ["check"])):
        result = run([otto, "--root", root, *args], root, env, check=False)
        exits[label] = result.returncode
        print(f"  {label}: exit {result.returncode}")
        if result.returncode != 0:
            print(result.stdout[-4000:] + result.stderr[-4000:])
    return exits


def manifest(py, root, env):
    out = run([py, "-I", "-c", MANIFEST_SNIPPET], root, env).stdout
    return json.loads(out)


def patch_candidate_config(root, candidate_head):
    path = root / "otto.toml"
    text = path.read_text(encoding="utf-8")
    replacements = [
        ('commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"',
         f'commit = "{candidate_head}"'),
        ('tag = "v0.3.0"', 'tag = "v0.5.0"'),
        ('id = { source = "parent" }\n\n[kinds.project]',
         'id = { source = "parent" }\n'
         'fields = {Status = {type = "text", required = true}, '
         'Series = {type = "ref", ref = "series", required = true, '
         'relation = "in-series", role = "member"}, '
         'Channels = {type = "ref", ref = "channel", many = true, '
         'allow_empty = true, relation = "on-channel", role = "planned"}, '
         'Campaign = {type = "ref", ref = "campaign", allow_empty = true, '
         'relation = "in-campaign", role = "included"}}\n\n[kinds.project]'),
        ('folder = "projects"\n',
         'folder = "projects"\n'
         'fields = {Campaign = {type = "ref", ref = "campaign", '
         'allow_empty = true, relation = "in-campaign", role = "included"}}\n'),
        ('id = { source = "parent" }\n\n[kinds.channel]',
         'id = { source = "parent" }\n'
         'fields = {Format = {type = "text", required = true}, '
         'Length = {type = "text", required = true}, '
         'Voice = {type = "text", required = true}, '
         'Tone = {type = "text", required = true}, '
         '"Default channels" = {type = "ref", ref = "channel", many = true, '
         'allow_empty = true, relation = "defaults-to", role = "default"}}\n\n[kinds.channel]'),
        ('files = ["channels/[a-z]*.md"]\n',
         'files = ["channels/[a-z]*.md"]\n'
         'fields = {Platform = {type = "text", required = true}, '
         'Owner = {type = "one_of", required = true, one_of = ["Astrid", "POM"]}, '
         'Handle = {type = "text", required = true}, '
         '"Aspect ratio" = {type = "text", required = true}, '
         '"Max length" = {type = "text", required = true}, '
         '"Who may post" = {type = "text", required = true}}\n'),
        ('files = ["campaigns/[a-z]*.md"]\n',
         'files = ["campaigns/[a-z]*.md"]\n'
         'fields = {Status = {type = "text", required = true}, '
         'Dates = {type = "text", required = true}, '
         'Owner = {type = "text", required = true}}\n'),
        ('module = "scripts/workspace.py"\nrecords = "load_header_links"',
         'module = "scripts/candidate_adapter.py"\n'
         'tables = "declared_tables"\ngrandfather = "grandfather_boundary"'),
    ]
    for old, new in replacements:
        assert text.count(old) == 1, f"candidate patch anchor not unique: {old[:60]!r}"
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def main():
    assert (REPO / "otto" / "__init__.py").is_file(), REPO
    host_python = shutil.which(os.environ.get("R11_PYTHON", "")) or \
        shutil.which("python3.11")
    if not host_python:
        raise SystemExit("python3.11 not found on PATH (set R11_PYTHON)")
    candidate_head = os.environ.get("R11_CANDIDATE_HEAD") or \
        run(["git", "-C", str(REPO), "rev-parse", "HEAD"], REPO, os.environ).stdout.strip()
    scratch_env = os.environ.get("R11_SCRATCH")
    if scratch_env:
        scratch = Path(scratch_env).resolve()
        scratch.mkdir(parents=True, exist_ok=True)
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="r11-proof-")
        scratch = Path(tmp.name).resolve()
    env = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX",
                "PIP_ROOT", "PIP_USER"):
        env.pop(key, None)
    env.update({"PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INDEX": "1",
                "SOURCE_DATE_EPOCH": "1700000000"})
    print(f"scratch: {scratch}")
    print(f"otto repo: {REPO} candidate_head: {candidate_head}")

    builder = builder_python(scratch, host_python, env)
    wheelhouse = scratch / "wheelhouse"
    wheelhouse.mkdir()
    old_source = scratch / "old-source"
    extract_tree(OLD_HEAD, old_source, env)
    cand_source = scratch / "cand-source"
    extract_tree(candidate_head, cand_source, env)
    old_wheel, old_sha = build_wheel(builder, old_source, OLD_VERSION, wheelhouse, env)
    cand_wheel, cand_sha = build_wheel(builder, cand_source, CANDIDATE_VERSION,
                                       wheelhouse, env)
    print(f"old wheel: {old_wheel.name} sha256={old_sha}")
    print(f"candidate wheel: {cand_wheel.name} sha256={cand_sha}")

    old_py, old_otto = fresh_venv(host_python, scratch, "old-venv", wheelhouse,
                                  OLD_VERSION, old_sha, env)
    cand_py, cand_otto = fresh_venv(host_python, scratch, "cand-venv", wheelhouse,
                                    CANDIDATE_VERSION, cand_sha, env)

    witness = scratch / "marketing"
    run(["git", "clone", "--depth", "1", WITNESS_URL, witness], scratch, env)
    head = run(["git", "-C", str(witness), "rev-parse", "HEAD"], scratch, env).stdout.strip()
    if head != WITNESS_HEAD:
        run(["git", "-C", str(witness), "fetch", "--depth", "1", "origin", WITNESS_HEAD],
            scratch, env)
        run(["git", "-C", str(witness), "checkout", WITNESS_HEAD], scratch, env)
        head = run(["git", "-C", str(witness), "rev-parse", "HEAD"], scratch, env).stdout.strip()
    assert head == WITNESS_HEAD, head
    assert (witness / "scripts" / "workspace.py").is_file()
    print(f"witness: {WITNESS_URL} HEAD={head}")

    report = {"old_head": OLD_HEAD, "old_version": OLD_VERSION,
              "old_wheel_sha256": old_sha, "candidate_head": candidate_head,
              "candidate_version": CANDIDATE_VERSION,
              "candidate_wheel_sha256": cand_sha, "witness_head": head}

    print("OLD side (0.3.0, scripts/workspace.py provider):")
    old_copy = scratch / "old-copy"
    copy_witness(witness, old_copy)
    report["old_exits"] = front_door(old_otto, old_copy, env)
    old_manifest = manifest(old_py, old_copy, env)
    report["old_manifest"] = old_manifest

    print("CANDIDATE side (declared, old provider deleted):")
    cand_copy = scratch / "cand-copy"
    copy_witness(witness, cand_copy)
    (cand_copy / "scripts" / "workspace.py").unlink()
    (cand_copy / "scripts" / "candidate_adapter.py").write_text(
        CANDIDATE_ADAPTER, encoding="utf-8")
    patch_candidate_config(cand_copy, candidate_head)
    assert not (cand_copy / "scripts" / "workspace.py").exists()
    report["candidate_exits"] = front_door(cand_otto, cand_copy, env)
    cand_manifest = manifest(cand_py, cand_copy, env)
    report["candidate_manifest"] = cand_manifest

    # DS-9 rehearsal additions: planted stale refusal + revert proof.
    cal = cand_copy / "views" / "calendar.md"
    ctext = cal.read_text(encoding="utf-8")
    planted = ctext.replace("| TBD |", "| STALE-PLANT |", 1) if "| TBD |" in ctext else ctext + "\nSTALE-PLANT\n"
    assert planted != ctext
    cal.write_text(planted, encoding="utf-8")
    stale = subprocess.run([str(cand_otto), "--root", str(cand_copy), "check"], cwd=cand_copy, env=env, capture_output=True, text=True)
    report["stale_check_exit"] = stale.returncode
    report["stale_check_tail"] = (stale.stdout + stale.stderr).strip().splitlines()[-3:]
    shutil.copy2(witness / "scripts" / "workspace.py", cand_copy / "scripts" / "workspace.py")
    shutil.copy2(witness / "otto.toml", cand_copy / "otto.toml")
    _ad = cand_copy / "scripts" / "candidate_adapter.py"
    if _ad.exists(): _ad.unlink()
    _gen = cand_copy / ".generated"
    if _gen.exists(): shutil.rmtree(_gen)
    report["revert_exits"] = front_door(old_otto, cand_copy, env)
    rev_manifest = manifest(old_py, cand_copy, env)
    rev_by = {i["item"]: i for i in rev_manifest}
    report["revert_manifest"] = rev_manifest
    report["revert_matched"] = sum(1 for i in old_manifest if i["sha256"] == rev_by[i["item"]]["sha256"] and i["path"] == rev_by[i["item"]]["path"] and i["block"] == rev_by[i["item"]]["block"])
    print(f"STALE check exit {stale.returncode}; REVERT matched {report['revert_matched']}/17 exits {report['revert_exits']}")

    cand_by_item = {i["item"]: i for i in cand_manifest}
    rows = []
    matched = 0
    for item in old_manifest:
        other = cand_by_item[item["item"]]
        ok = item["sha256"] == other["sha256"] and item["path"] == other["path"] \
            and item["block"] == other["block"]
        matched += ok
        rows.append({**item, "candidate_sha256": other["sha256"],
                     "candidate_bytes": other["bytes"], "match": ok})
        print(f"{'MATCH' if ok else 'DIFF '} {item['item']:42s} "
              f"old={item['sha256']} candidate={other['sha256']} "
              f"bytes {item['bytes']}->{other['bytes']} ({item['path']} [{item['block']}])")
    report["comparison"] = rows
    report["matched"] = matched
    report["total"] = len(rows)
    all_zero = all(v == 0 for v in report["old_exits"].values()) and \
        all(v == 0 for v in report["candidate_exits"].values())
    report["all_exits_zero"] = all_zero
    (scratch / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"RESULT: {matched}/{len(rows)} match; all exits zero: {all_zero}")
    print(f"report: {scratch / 'report.json'}")
    ok = matched == 17 and len(rows) == 17 and all_zero and report["stale_check_exit"] != 0 and report["revert_matched"] == 17 and all(v == 0 for v in report["revert_exits"].values())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
