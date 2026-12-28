"""RD-6 installed journey driver. Run with the candidate venv's python -I from a
directory outside the source checkout. Uses only the installed otto CLI and the
installed package API (create_project, delivery_setup have no CLI spelling)."""
import json, os, subprocess, sys, shutil
from pathlib import Path

import otto
from otto.config import load_workspace
from otto.templates import create_project
from otto.packs.delivery.delivery import delivery_setup
from otto import cli as ocli

OUT = Path(sys.argv[1]).resolve()
OTTO = Path(sys.executable).with_name("otto")
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())
if OUT.exists():
    shutil.rmtree(OUT)
OUT.mkdir(parents=True)
ENV = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
BOARD = "https://github.com/banodoco/otto/issues/61"
START = BOARD + "#issuecomment-1"
RECEIPT = BOARD + "#issuecomment-2"
LOG = []


def sh(*args, cwd=None, check=True):
    r = subprocess.run([str(a) for a in args], cwd=cwd or OUT, env=ENV, capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f"{args}: {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def git(repo, *args):
    return sh("git", "-C", repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
              *args).stdout.strip()


def commit(repo, push=True):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fixture", "--allow-empty")
    if push:
        git(repo, "push", "-q", "origin", "HEAD:main")
    return git(repo, "rev-parse", "HEAD")


def run_otto(label, root, *args, expect=None):
    r = sh(OTTO, "--root", root, *args, cwd=OUT, check=False)
    text = (r.stdout + r.stderr).strip()
    LOG.append({"label": label, "argv": ["otto", "--root", str(Path(root).relative_to(OUT)), *args],
                "exit": r.returncode, "output": text})
    print(f"## {label}: exit {r.returncode}")
    print("\n".join(text.splitlines()[:14]))
    if expect is not None and r.returncode != expect:
        raise SystemExit(f"unexpected exit for {label}: {r.returncode}")
    return r


def write(root, path, text):
    p = Path(root) / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def setup_shape(name, nested):
    repo = OUT / name
    origin = OUT / f"{name}-origin.git"
    sh("git", "init", "-q", "--bare", "-b", "main", origin)
    root = repo / "work" / "studio" if nested else repo
    args = ["new", root, "--name", name]
    if nested:
        repo.mkdir()
        sh("git", "init", "-q", "-b", "main", repo)
        write(repo, "local-custody.md", "# Existing repository custody\n")
        commit(repo, push=False)
        args += ["--repo-root", repo]
    r = sh(OTTO, *args, check=False)
    print(f"## {name}: otto new exit {r.returncode}")
    LOG.append({"label": f"{name} otto new", "exit": r.returncode})
    assert r.returncode == 0, r.stderr
    if not nested:
        sh("git", "init", "-q", "-b", "main", repo)
    git(repo, "remote", "add", "origin", origin.as_uri())
    if name == "different-studio":
        cfg = root / "otto.toml"
        cfg.write_bytes(cfg.read_bytes().replace(b'name = "projects"', b'name = "initiatives"')
                        + b'\n[paths]\npipelines = "flows"\n')
    for project in ("first", "second", "loop", "backlog"):
        create_project(load_workspace(root), project, template="loop" if project == "loop" else "standard")
    for project in ("first", "second", "loop"):
        inputs = root / f"projects/{project}/inputs.md"
        text = inputs.read_text()
        line = next(l for l in text.splitlines() if l.startswith("**Run start:**"))
        inputs.write_text(text.replace(line, f"**Run start:** Launched manager-one session-one; "
                                             f"[Run start]({START}); board [61]({BOARD})."))
        tasks = root / f"projects/{project}/tasks.md"
        t = tasks.read_text()
        if "| | | | | | |" in t:
            tasks.write_text(t.replace("| | | | | | |", "| A-1 Work | N | — | src/shared.py | test proof | [ ] |"))
    commit(repo)
    config = root / "otto.toml"
    opts = dict(release="current", lane="continuing", projects=("first", "second", "loop"),
                owner="README.md", intake="agent/triage.md", candidate=True, create_records=True,
                context={"purpose": "RD-6 installed journey fixture"},
                planning_origins=[origin.as_uri()], planning_ref="refs/heads/main")
    unreviewed = delivery_setup(repo, root, **opts)
    reviewed = {config.relative_to(repo).as_posix(): {
        "before": ocli._setup_observe(config), "owner": "README.md",
        "authority": "fixture approved append-only declaration"}}
    preview = delivery_setup(repo, root, reviewed_updates=reviewed, **opts)
    applied = delivery_setup(repo, root, reviewed_updates=reviewed, preview_id=preview["preview_id"], **opts)
    repeat = delivery_setup(repo, root, **opts)
    repeat_apply = delivery_setup(repo, root, preview_id=repeat["preview_id"], **opts)
    rec = {"shape": name, "nested": nested,
           "unreviewed_refusals": unreviewed["refusals"],
           "preview_effects": sorted(e["path"] for e in preview["effects"]),
           "preview_refusals": preview["refusals"], "apply_status": applied["status"],
           "preservation_changes": applied.get("preservation_changes"),
           "repeat_effects": repeat["effects"], "repeat_status": repeat_apply["status"],
           "canonical_paths": preview["context"]["delivery"]["canonical_paths"]}
    print(json.dumps(rec, indent=1))
    LOG.append({"label": f"{name} delivery_setup", **rec})
    assert applied["status"] == "applied" and repeat_apply["status"] == "no-op"
    for kind, path in (("release", "releases/current.md"), ("lane", "releases/current/briefs/continuing.md")):
        p = root / path
        p.write_text(p.read_text().replace("**Status:** queued", "**Status:** active"))
    head = commit(repo)
    run_otto(f"{name} views generate", root, "views", "generate", expect=0)
    run_otto(f"{name} skills build", root, "skills", "build", expect=0)
    head = commit(repo)
    run_otto(f"{name} check", root, "check", expect=0)
    run_otto(f"{name} pipeline show", root, "pipeline", "show", "delivery", "release:current", expect=0)
    run_otto(f"{name} list (package guards)", root, "list", expect=0)
    assert load_workspace(root).config.adapters is None
    return repo, root, head


def ctx(head, **changes):
    data = dict(release="release:current", lane="lane:continuing", project="project:first",
                task="A-1", source=head, run_start=START, authority=RECEIPT,
                manager="manager-one", session="session-one", board=BOARD,
                reservation=RECEIPT, custody=RECEIPT, hold_clearance=RECEIPT,
                review_allowance=RECEIPT, host="verified fixture host", proof_owner="manager-one",
                proof_venue="fixture checkout", proof_command="python -m unittest")
    data.update(changes)
    return [a for k, v in data.items() if v is not None for a in ("--" + k.replace("_", "-"), v)]


def lane_text(release, name, status, *projects):
    return (f"# {name}\n\n**Status:** {status}\n\n## Relationships\n\n| Relation | Target | Role |\n"
            "| --- | --- | --- |\n" + "".join(f"| includes-project | project:{p} | included |\n" for p in projects))


def release_text(name, status, *lanes):
    return (f"# {name}\n\n**Status:** {status}\n\n## Relationships\n\n| Relation | Target | Role |\n"
            "| --- | --- | --- |\n" + "".join(f"| has-lane | lane:{l} | delivery |\n" for l in lanes))


shapes = {}
for name, nested in (("root-workspace", False), ("nested-workspace", True), ("different-studio", True)):
    shapes[name] = setup_shape(name, nested)

# Controls on every shape: baseline read-only dispatch passes from the installed guards.
for name, (repo, root, head) in shapes.items():
    run_otto(f"{name} delivery-ready baseline", root, "transition", "--dry-run", "delivery-ready",
             *ctx(head), expect=0)

repo, root, head = shapes["root-workspace"]
# Session replacement: Run start rebinds to the replacement session; old identity refuses.
inputs = root / "projects/first/inputs.md"
original_inputs = inputs.read_text()
inputs.write_text(original_inputs.replace("manager-one session-one", "manager-one session-two"))
replaced = commit(repo)
run_otto("replacement: old session refused", root, "transition", "--dry-run", "delivery-ready",
         *ctx(replaced), expect=1)
run_otto("replacement: new session accepted", root, "transition", "--dry-run", "delivery-ready",
         *ctx(replaced, session="session-two"), expect=0)
run_otto("replacement: hand-over guidance", root, "guidance", "show", "otto:workstreams/hand-over", expect=0)
inputs.write_text(original_inputs)
head = commit(repo)

# Missing release.
run_otto("refusal: missing release (unknown release id)", root, "transition", "--dry-run", "delivery-ready",
         *ctx(head, release="release:absent"), expect=1)
rel = root / "releases/current.md"
saved = rel.read_text()
rel.unlink()
gone = commit(repo)
run_otto("refusal: missing release record (check)", root, "check", expect=1)
run_otto("refusal: missing release record (transition)", root, "transition", "--dry-run", "delivery-ready",
         *ctx(gone), expect=1)
rel.write_text(saved)
head = commit(repo)

# Unknown project.
run_otto("refusal: unknown project (selection)", root, "transition", "--dry-run", "delivery-ready",
         *ctx(head, project="project:missing"), expect=1)
lane = root / "releases/current/briefs/continuing.md"
saved_lane = lane.read_text()
lane.write_text(saved_lane.replace("| includes-project | project:loop | included |",
                                   "| includes-project | project:loop | included |\n| includes-project | project:missing | included |"))
bad = commit(repo)
run_otto("refusal: unknown project (membership)", root, "transition", "--dry-run", "delivery-ready",
         *ctx(bad), expect=1)
lane.write_text(saved_lane)
head = commit(repo)

# Conflicting active lane assignment.
write(root, "releases/other.md", release_text("other", "active", "competing"))
write(root, "releases/other/briefs/competing.md", lane_text("other", "competing", "active", "first"))
conflict = commit(repo)
run_otto("refusal: conflicting active lane (check)", root, "check", expect=1)
run_otto("refusal: conflicting active lane (transition)", root, "transition", "--dry-run", "delivery-ready",
         *ctx(conflict), expect=1)
(root / "releases/other.md").unlink()
shutil.rmtree(root / "releases/other")
head = commit(repo)

# False done: lane done, project done with open tasks.
lane.write_text(saved_lane.replace("**Status:** active", "**Status:** done"))
for p in ("first", "second", "loop"):
    plan = root / f"projects/{p}/plan.md"
    plan.write_text(plan.read_text().replace("**Status:** queued", "**Status:** done"))
false_done = commit(repo)
run_otto("refusal: false done (check)", root, "check", expect=1)
run_otto("refusal: false done (completion)", root, "transition", "--dry-run", "delivery-completion",
         "--release", "release:current", "--lane", "lane:continuing", "--source", false_done,
         "--completion-evidence", RECEIPT, expect=1)
git(repo, "revert", "--no-edit", "HEAD")
git(repo, "push", "-q", "origin", "HEAD:main")
head = git(repo, "rev-parse", "HEAD")
run_otto("root check after revert", root, "check", expect=0)

# Stale source: origin advanced; old exact commit no longer advertised.
write(root, "projects/second/decision.md", "# Later decision\n")
newer = commit(repo)
run_otto("refusal: stale source", root, "transition", "--dry-run", "delivery-ready",
         *ctx(head), expect=1)
run_otto("stale control: current source accepted", root, "transition", "--dry-run", "delivery-ready",
         *ctx(newer), expect=0)

# Stale adoption preview (delivery_setup API from installed wheel).
nrepo, nroot, _ = shapes["nested-workspace"]
opts = dict(release="current", lane="continuing", projects=("first", "second", "loop"),
            owner="README.md", intake="agent/triage.md", candidate=True)
pv = delivery_setup(nrepo, nroot, **opts)
(nroot / "projects/first/inputs.md").write_text((nroot / "projects/first/inputs.md").read_text() + "\nLater authored decision.\n")
stale = delivery_setup(nrepo, nroot, preview_id=pv["preview_id"], **opts)
print("## refusal: stale adoption preview:", stale["status"], stale.get("refusals"))
LOG.append({"label": "refusal: stale adoption preview", "status": stale["status"], "refusals": stale.get("refusals")})
git(nrepo, "checkout", "-q", "--", ".")

(OUT / "journey-log.json").write_text(json.dumps(LOG, indent=1))
print("DONE", len(LOG))
