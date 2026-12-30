"""Record what the installed Otto does today on the WOP-1 cases.

Run with the interpreter of an environment that has Otto installed, outside a
source checkout:  python -I probe.py
Every case edits a fresh disposable workspace. Nothing here touches a real one.
Each line is: case id, exit code, first diagnostic or observation.
"""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

OTTO = [sys.executable, "-I", "-m", "otto.cli"]
FIVE = "".join(f"\n## {name}\n\nEnough instruction text to pass.\n" for name in
               ("When to use", "Outcome", "Inputs", "Procedure", "Completion"))
WS = "---\ndescription: Decide something.\n---\n\n# Decide\n" + FIVE


RESOURCES = Path(subprocess.run(
    [sys.executable, "-I", "-c", "from otto.core.resources import PACKAGE_ROOT; print(PACKAGE_ROOT)"],
    capture_output=True, text=True, check=True).stdout.strip())


def run(root, *args):
    done = subprocess.run([*OTTO, *args], cwd=root, capture_output=True, text=True)
    lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
    return done.returncode, lines


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=probe", "-c", "user.email=probe@example.invalid",
                    *args], cwd=root, check=True, capture_output=True)


def report(case, result, note=""):
    code, lines = result
    first = next((line for line in lines if "ERROR" in line or "error" in line), lines[0] if lines else "")
    print(f"{case}\t{code}\t{note or first[:230]}", flush=True)


def kinds(root):
    code, lines = run(root, "guidance", "list", "--json")
    if code:
        return code, lines, {}
    return code, lines, {row["id"]: row["kind"] for row in json.loads("\n".join(lines))}


def copy(source, target):
    # Generated skills link back to the workspace; rebuild them instead.
    shutil.copytree(source, target, symlinks=True,
                    ignore=shutil.ignore_patterns(".generated"))


def append(path, text):
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def pack(root, manifest, documents, select):
    base = root / ".otto/packs/probe"
    write(base / "pack.toml", 'version = 1\nid = "probe"\napplies_to = "*"\n' + manifest)
    for name, text in documents.items():
        write(base / name, text)
    append(root / "otto.toml", '\n[[packs]]\nid = "probe"\norigin = "local"\n'
           f'select = {json.dumps(select)}\npath = ".otto/packs/probe"\n')


def main():
    scratch = Path(tempfile.mkdtemp(prefix="wop1-")).resolve()
    seed = scratch / "seed"
    code, lines = run(scratch, "new", str(seed), "--template", "software")
    if code:
        raise SystemExit("\n".join(lines))
    git(seed, "init", "-q")
    n = 0

    def fresh():
        nonlocal n
        n += 1
        root = scratch / f"case-{n}"
        copy(seed, root)
        return root

    def check(root, *args):
        run(root, "views", "generate")
        code, lines = run(root, "skills", "build")
        return (code, lines) if code else run(root, "check", *args)

    report("control", check(fresh()))
    # --- proposed declaration paths ---
    for case, text in {
        "toml-guidance-types": '\n[guidance.types]\nphilosophy = "reference"\n',
        "toml-guidance-sections": '\n[guidance]\nsections = [{ guide = "start" }]\n',
        "toml-guidance-placements": '\n[guidance.placements]\n"otto:workstreams/plan" = "ingest"\n',
        "toml-guidance-collections": '\n[guidance.collections.philosophy]\nat = "philosophy"\n',
    }.items():
        root = fresh()
        append(root / "otto.toml", text)
        report(case, check(root))
    root = fresh()
    pack(root, '[contributes.guidance_types]\nrunbook = "workstream"\n', {}, ["runbook"])
    report("pack-guidance-types", check(root))
    root = fresh()
    pack(root, '[requires]\ncapabilities = ["typed-guidance"]\n'
         '[contributes.guidance_types]\nrunbook = "workstream"\n', {}, ["runbook"])
    report("pack-typed-capability/hand-edited", check(root))
    root = fresh()
    declaration = (root / "otto.toml").read_text(encoding="utf-8")
    pack(root, '[requires]\ncapabilities = ["typed-guidance"]\n'
         '[contributes.guidance_types]\nrunbook = "workstream"\n', {}, ["runbook"])
    (root / "otto.toml").write_text(declaration, encoding="utf-8")
    report("pack-typed-capability/packs-add",
           run(root, "packs", "add", "probe", "--origin", "local", "--select", "runbook"))
    root = fresh()
    pack(root, '[contributes.workstreams.foo]\nsource = "workstreams/foo.md"\n',
         {"workstreams/foo.md": WS.replace("---\n", "---\notto_type: workstream\n", 1)}, ["foo"])
    report("pack-typed-page/hand-edited", check(root))
    root = fresh()
    pack(root, '[contributes.organisation_templates.studio]\nversion = "1"\n'
         '[contributes.organisation_templates.studio.guidance_types]\nprinciple = "reference"\n',
         {}, ["studio"])
    report("template-guidance-types", check(root))
    report("cli-type-filter", run(fresh(), "guidance", "list", "--type", "workstream"))
    # --- reader ---
    root = fresh()
    write(root / "agent/note.md", "---\notto_type: reference\ndescription: A page.\n---\n\n# Page\n")
    report("reader-otto-type", check(root))
    root = fresh()
    write(root / "agent/book.md", "---\ntype: book\nowner: Sam\n---\n\nA loose note.\n")
    report("reader-loose-note", check(root))
    root = fresh()
    for path in ("workstreams/decide.md", "review/decide.md", "shared/workstreams/deep/decide.md"):
        write(root / "agent" / path, WS)
    code, lines, found = kinds(root)
    for key, kind in sorted(found.items()):
        if key.endswith("/decide"):
            report("reader-path-kind", (code, []), f"{key} -> {kind}")
    root = fresh()
    pack(root, '[contributes.workstreams.foo]\nsource = "workstreams/foo.md"\n',
         {"workstreams/foo.md": WS, "workstreams/deeper/foo.md": WS}, ["foo"])
    code, lines, found = kinds(root)
    report("pack-same-stem", (code, lines), ", ".join(sorted(k for k in found if k.startswith("pack:"))))
    # --- current structure and history ---
    base = fresh()
    code, lines = run(base, "new", "project", "demo", "--template", "loop")
    if code:
        raise SystemExit("\n".join(lines))
    plan = base / "projects/demo/plan.md"
    rounds = base / "projects/demo/rounds.md"
    tasks = base / "projects/demo/tasks.md"
    check(base)
    git(base, "add", "-A")
    git(base, "commit", "-qm", "base")
    body = scratch / "body.md"
    body.write_text("Probe.\n", encoding="utf-8")

    def branch():
        nonlocal n
        n += 1
        root = scratch / f"case-{n}"
        copy(base, root)
        return root

    def pair(case, root):
        report(case + "/snapshot", check(root))
        git(root, "add", "-A")
        git(root, "commit", "-qm", "candidate")
        report(case + "/base", run(root, "check", "--base", "HEAD~1", "--body-file", str(body)))

    root = branch()
    write(root / "projects/demo/notes.md", "# Loose note\n")
    pair("loop-loose-note", root)
    root = branch()
    path = root / rounds.relative_to(base)
    path.write_text(path.read_text().replace("## Stop rule", "## Stopping"), encoding="utf-8")
    pair("loop-lost-heading", root)
    root = branch()
    path = root / plan.relative_to(base)
    path.write_text("".join(line for line in path.read_text().splitlines(True)
                            if not line.startswith("**Template:**")), encoding="utf-8")
    pair("loop-lost-selector", root)
    # An existing implicit project that loses a common heading.
    root = branch()
    run(root, "new", "project", "implicit")
    path = root / "projects/implicit/plan.md"
    path.write_text("".join(line for line in path.read_text().splitlines(True)
                            if not line.startswith("**Template:**")), encoding="utf-8")
    check(root)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "implicit")
    path.write_text(path.read_text().replace("## Completion", "## Finish"), encoding="utf-8")
    pair("implicit-lost-heading", root)
    path.write_text(path.read_text().replace("**Status:**", "**Template:** standard\n\n**Status:**", 1),
                    encoding="utf-8")
    report("explicit-lost-heading/snapshot", check(root))
    # The same loss when the workspace keeps its own copy of the common trio.
    root = branch()
    shutil.copytree(RESOURCES / "templates/project", root / "common")
    append(root / "otto.toml", '\n[paths]\npack_templates = "common"\n')
    run(root, "new", "project", "implicit")
    path = root / "projects/implicit/plan.md"
    path.write_text("".join(line for line in path.read_text().splitlines(True)
                            if not line.startswith("**Template:**")), encoding="utf-8")
    report("implicit-local-base/control", check(root))
    git(root, "add", "-A")
    git(root, "commit", "-qm", "implicit")
    path.write_text(path.read_text().replace("## Completion", "## Finish"), encoding="utf-8")
    pair("implicit-local-base-lost-heading", root)
    root = branch()
    path = root / tasks.relative_to(base)
    append(path, "\n| Task / outcome | Route | Depends on | Scope | Focused proof |\n"
           "| --- | --- | --- | --- | --- |\n| DE-1 Ship it | N | — | One file | |\n")
    report("blank-focused-proof/snapshot", check(root))
    # --- loss detector and coverage ---
    code = ("from otto.shrinkage import analyze_diff as a\n"
            "d=lambda p,m,q:f'diff --git a/{p} b/{p}\\n--- a/{p}\\n+++ b/{p}\\n@@ -1,3 +1,2 @@\\n'+m+q\n"
            "print('comment-only',[f.kind for f in a(d('tests/test_a.py','-# note\\n',' x = 1\\n')).findings])\n"
            "print('ticked-box',[f.kind for f in a(d('p/tasks.md','-- [ ] Ship\\n','+- [x] Ship\\n')).findings])\n"
            "print('lost-test',[f.kind for f in a(d('tests/test_a.py','-def test_b():\\n-    pass\\n',' x = 1\\n')).findings])\n"
            "from otto.core.resources import PACKAGE_ROOT as r\n"
            "from otto.checks import COVERAGE_MANIFEST as m\n"
            "print('coverage-floor manifest in installed package:',(r/m).is_file())\n")
    done = subprocess.run([sys.executable, "-I", "-c", code], cwd=scratch, capture_output=True, text=True)
    for line in (done.stdout or done.stderr).splitlines():
        report("detector", (done.returncode, []), line)
    shutil.rmtree(scratch)


if __name__ == "__main__":
    main()
