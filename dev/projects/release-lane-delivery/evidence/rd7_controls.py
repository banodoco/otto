"""RD-7 refusal controls on disposable copies of the adopted Otto dev clone.

usage: rd7_controls.py <adopted-repo> <base-repo> <scratch-dir>

<adopted-repo> is the clone after the RD-7 apply; <base-repo> a clone at the
pre-apply base. Each control runs in its own `cp -a` copy under <scratch-dir>,
with the installed Otto CLI and delivery_setup (python -I, outside any checkout).
The real clone is never modified.
"""
import json, shutil, subprocess, sys
from pathlib import Path

import otto
from otto import cli as ocli
from otto.packs.delivery.delivery import delivery_setup

adopted, base, scratch = (Path(a).resolve() for a in sys.argv[1:4])
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
OTTO = Path(sys.executable).with_name("otto")
LANE = ("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
        "change-aware-validation", "astrid-dev-adoption")
OPTS = dict(release="workspace-delivery", lane="workspace-delivery", projects=LANE,
            owner="README.md", intake="agent/triage.md", candidate=False, create_records=False,
            context={"purpose": "RD-7 refusal control in a disposable copy"})
TRUST = dict(planning_origins=["https://github.com/banodoco/otto.git", "https://github.com/banodoco/otto"], planning_ref="refs/heads/main")
results = []


def copy(src, name):
    dest = scratch / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, symlinks=True)
    return dest


def otto_cli(repo, *args):
    r = subprocess.run([str(OTTO), "--root", str(repo / "dev"), *args], capture_output=True, text=True,
                       cwd=scratch)
    lines = [l for l in (r.stdout + r.stderr).splitlines()
             if l.startswith("ERROR") or "refused" in l or l.startswith("- ")]
    return r.returncode, lines


def setup(repo, **extra):
    try:
        res = delivery_setup(repo, repo / "dev", **{**OPTS, **extra})
        return res.get("status", "preview"), res.get("refusals") or res.get("reason") or res.get("effects")
    except ValueError as exc:
        return "refused (ValueError)", str(exc)


def record(name, *observations):
    results.append({"control": name, "observations": observations})
    print(f"## {name}")
    for o in observations:
        print("   ", json.dumps(o, default=str)[:400])


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


# 1. Missing parent: unknown release, then the governing has-lane row removed.
c = copy(adopted, "missing-parent")
record("missing parent: unknown release (mechanism)", setup(c, release="absent"))
edit(c / "dev/releases/workspace-delivery.md",
     "| has-lane | lane:workspace-delivery | delivery |\n", "")
record("missing parent: release no longer governs the lane",
       {"check": otto_cli(c, "check")}, {"setup": setup(c)})

# 2. Conflicting lane: a second active release/lane also includes a lane project.
c = copy(adopted, "conflicting-lane")
templates = Path(otto.__file__).parent / "_assets/templates/delivery"
from string import Template
(c / "dev/releases/rival").mkdir(parents=True)
(c / "dev/releases/rival/briefs").mkdir()
(c / "dev/releases/rival.md").write_text(Template((templates / "release.md").read_text()).substitute(
    release="rival", lane="rival", projects="").replace("**Status:** queued", "**Status:** active"))
(c / "dev/releases/rival/briefs/rival.md").write_text(Template((templates / "lane.md").read_text()).substitute(
    release="rival", lane="rival",
    projects="| includes-project | project:release-lane-delivery | included |").replace(
    "**Status:** queued", "**Status:** active"))
record("conflicting active lane", {"check": otto_cli(c, "check")})

# 3. Drifted canonical pipeline: guards must not switch off silently (R B1).
c = copy(adopted, "drifted-pipeline")
edit(c / "dev/pipelines/delivery.toml", 'per_source = "one-or-more"', 'per_source = "any"')
record("drifted pipelines/delivery.toml", {"check": otto_cli(c, "check")}, {"setup": setup(c)})

# 4. Unreviewed configuration change on the pre-apply base is refused.
c = copy(base, "unreviewed-config")
record("unreviewed trust declaration on the base", setup(c, **TRUST))

# 5. Stale preview: a reviewed preview applied after a later authored edit is refused.
c = copy(base, "stale-preview")
config = c / "dev/otto.toml"
reviewed = {"dev/otto.toml": {"before": ocli._setup_observe(config), "owner": "README.md",
                              "authority": "control"}}
preview = delivery_setup(c, c / "dev", reviewed_updates=reviewed, **OPTS, **TRUST)
edit(c / "dev/projects/release-lane-delivery/plan.md", "**Status:** queued", "**Status:** queued ")
res = delivery_setup(c, c / "dev", reviewed_updates=reviewed, preview_id=preview["preview_id"], **OPTS, **TRUST)
record("stale preview after a later authored edit", {"status": res.get("status"), "reason": res.get("reason")},
       {"otto.toml unchanged": ocli._setup_observe(config) == reviewed["dev/otto.toml"]["before"]})

# 6. Conflicting trust declaration on the adopted workspace is refused.
c = copy(adopted, "conflicting-trust")
record("conflicting trust declaration", setup(c, planning_origins=["https://example.invalid/fork.git"],
                                              planning_ref="refs/heads/main"))

(scratch / "controls.json").write_text(json.dumps(results, indent=1, default=str))
