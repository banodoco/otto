"""Run or print every DS-1 proof command on pinned disposable checkouts.

Requires existing local clones containing the listed SHAs and Python >=3.11.
No network clone, GitHub call, product command, publication or push is used.
Every inner command, exit, skipped dependency and log path is recorded.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys


PIN030 = "2c444949cf8a691431345c2199ca7df08ca8b65c"
PIN031 = "c9769e72a1339ca8dcfd9b360374b27e7bab82f9"
PIN040 = "6587318bf07f201d215f6ca859b29c3777e3d076"
MARKETING = "ff9a8107951c5619404c9fd6dac80c02191f2b08"
ASTRID = "c261c5ab845b490e96a41ac0b8f6780bef8e020a"
REQUIRED_ENV = {"ASTRID_DEV_REPOSITORY": "banodoco/astrid-dev"}
MANAGER_RETURN = "https://github.com/banodoco/otto/issues/130#issuecomment-7574346624"
ENVIRONMENT_PROBE = """
import importlib, importlib.metadata, json, sys
if sys.version_info < (3, 11):
    raise SystemExit("DS-1 requires Python >=3.11")
importlib.import_module("setuptools.build_meta")
importlib.import_module("wheel")
versions = {name: importlib.metadata.version(name) for name in ("setuptools", "wheel", "pip")}
if int(versions["setuptools"].split(".", 1)[0]) < 61:
    raise SystemExit("DS-1 offline build requires locally installed setuptools >=61")
print(json.dumps({"executable": sys.executable, "python": sys.version, "backend": "setuptools.build_meta", "versions": versions}))
"""
PACKAGE_PROBE = """
import json, pathlib, sys, otto
location = pathlib.Path(otto.__file__).resolve()
if not location.is_relative_to(pathlib.Path(sys.prefix).resolve()):
    raise SystemExit("Otto import did not come from the selected virtual environment")
print(json.dumps({"executable": sys.executable, "python": sys.version, "otto_version": otto.__version__, "otto_file": str(location), "checkout_sha": sys.argv[1]}))
"""


def plan(args):
    root = args.run_dir.resolve()
    source = args.otto_source.resolve()
    steps = []

    def add(identity, argv, cwd=None, needs=()):
        steps.append({"id": identity, "argv": [str(item) for item in argv],
                      "cwd": str(cwd or root), "needs": list(needs),
                      "env": dict(REQUIRED_ENV)})

    add("environment-preflight", [args.python, "-c", ENVIRONMENT_PROBE])
    add("verify-task-object", ["git", "-C", source, "cat-file", "-e", args.head + "^{commit}"])
    add("verify-base-ancestry", ["git", "-C", source, "merge-base", "--is-ancestor",
                                "737ceadf7a0b139d3eed51942d23de548d83f7f8", args.head],
        needs=["verify-task-object"])
    for label, sha in (("candidate", args.head), ("pin030", PIN030), ("pin031", PIN031), ("pin040", PIN040)):
        checkout = root / ("otto-" + label)
        add("clone-" + label, ["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout", source, checkout],
            needs=["verify-base-ancestry", "environment-preflight"])
        add("checkout-" + label, ["git", "-C", checkout, "checkout", "--quiet", "--detach", sha],
            needs=["clone-" + label])
        environment = root / ("venv-" + label)
        add("venv-" + label, [args.python, "-m", "venv", "--system-site-packages", environment],
            needs=["checkout-" + label])
        add("backend-" + label, [environment / "bin/python", "-c", ENVIRONMENT_PROBE],
            needs=["venv-" + label])
        add("install-" + label, [environment / "bin/python", "-m", "pip", "install",
                                "--no-index", "--disable-pip-version-check", "--no-deps", "--no-build-isolation", checkout],
            needs=["backend-" + label])
        add("package-" + label, [environment / "bin/python", "-c", PACKAGE_PROBE, sha],
            needs=["install-" + label])
    pinned_workspace = root / "otto-dev-pinned"
    add("clone-otto-dev-pinned", ["git", "clone", "--quiet", "--no-hardlinks", "--no-checkout", source, pinned_workspace],
        needs=["verify-base-ancestry", "environment-preflight"])
    add("checkout-otto-dev-pinned", ["git", "-C", pinned_workspace, "checkout", "--quiet", "--detach", args.head],
        needs=["clone-otto-dev-pinned"])
    prototype = root / "otto-candidate/dev/projects/declared-workspace-shapes/prototype"
    manager = prototype / "manager.py"
    candidate_py = root / "venv-candidate/bin/python"
    candidate_cli = root / "venv-candidate/bin/otto"
    marketing_py = root / "venv-pin030/bin/python"
    marketing_cli = root / "venv-pin030/bin/otto"
    astrid_py = root / "venv-pin031/bin/python"
    astrid_cli = root / "venv-pin031/bin/otto"
    otto_pin_cli = root / "venv-pin040/bin/otto"
    add("prepare-marketing", [candidate_py, manager, "prepare", "--consumer", "marketing",
                              "--source", args.marketing_source.resolve(), "--sha", MARKETING,
                              "--target", root / "marketing"], needs=["package-candidate"])
    add("prepare-astrid", [candidate_py, manager, "prepare", "--consumer", "astrid",
                           "--source", args.astrid_source.resolve(), "--sha", ASTRID,
                           "--target", root / "astrid"], needs=["package-candidate"])
    add("prototype-fixtures", [candidate_py, "-m", "unittest", "discover", "-v",
                              "-s", prototype, "-p", "test_*_cases.py"], needs=["package-candidate"])
    add("static-payload", [candidate_py, prototype / "static_check.py"], needs=["package-candidate"])
    add("existing-heading-locator", [candidate_py, prototype / "heading_locator_probe.py",
                                    root / "otto-candidate", root / "astrid/baseline"],
        needs=["prepare-astrid"])
    add("otto-dev-skills-source", [candidate_cli, "--root", root / "otto-candidate/dev", "skills", "build"],
        needs=["package-candidate"])
    add("otto-dev-check-source", [candidate_cli, "--root", root / "otto-candidate/dev", "check"],
        needs=["otto-dev-skills-source"])
    add("otto-dev-skills-pin040", [otto_pin_cli, "--root", pinned_workspace / "dev", "skills", "build"],
        needs=["package-pin040", "checkout-otto-dev-pinned"])
    add("otto-dev-check-pin040", [otto_pin_cli, "--root", pinned_workspace / "dev", "check"],
        needs=["otto-dev-skills-pin040"])
    m_base, m_cand, m_back = (root / "marketing" / role for role in ("baseline", "candidate", "rollback"))
    add("marketing-old-tests", [marketing_py, "-m", "unittest", "discover", "-v", "-s", "tests",
                                "-p", "test_made_with_astrid_posts.py"], m_base,
        needs=["prepare-marketing", "package-pin030"])
    for role, copy, python, cli, package in (
        ("baseline", m_base, marketing_py, marketing_cli, "pin030"),
        ("candidate", m_cand, candidate_py, candidate_cli, "candidate"),
        ("rollback", m_back, marketing_py, marketing_cli, "pin030"),
    ):
        base_needs = ["prepare-marketing", "package-" + package]
        build = "marketing-" + role + "-skills"
        add(build, [cli, "--root", copy, "skills", "build"], needs=base_needs)
        add("marketing-" + role + "-check-initial", [cli, "check"], copy, needs=[build])
        # Initial failures remain recorded. Generation is an independent,
        # explicitly authorized action on this disposable copy.
        add("marketing-" + role + "-generate", [cli, "views", "generate"], copy, needs=base_needs)
        add("marketing-" + role + "-check-generated", [cli, "check"], copy,
            needs=["marketing-" + role + "-generate", build])
        add("marketing-" + role + "-snapshot", [python, manager, "snapshot", "--root", copy,
                                               "--output", root / (role + ".json")],
            needs=["marketing-" + role + "-generate"])
    add("producer-disabled", [candidate_py, manager, "audit", "--root", m_cand], needs=["prepare-marketing"])
    for role, copy, python, package in (("baseline", m_base, marketing_py, "pin030"),
                                        ("candidate", m_cand, candidate_py, "candidate")):
        add("marketing-" + role + "-diagnostics",
            [python, prototype / "diagnostic_cases.py", "--root", copy,
             "--output", root / (role + "-diagnostics.json")],
            needs=["prepare-marketing", "package-" + package])
    add("marketing-diagnostic-parity", [candidate_py, manager, "diagnostics-compare",
                                       "--baseline", root / "baseline-diagnostics.json",
                                       "--candidate", root / "candidate-diagnostics.json"],
        needs=["marketing-baseline-diagnostics", "marketing-candidate-diagnostics"])
    add("marketing-parity", [candidate_py, manager, "compare", "--baseline", root / "baseline.json",
                            "--candidate", root / "candidate.json"],
        needs=["marketing-baseline-snapshot", "marketing-candidate-snapshot", "producer-disabled"])
    add("marketing-second-generate", [candidate_cli, "views", "generate"], m_cand,
        needs=["marketing-candidate-generate"])
    add("marketing-second-snapshot", [candidate_py, manager, "snapshot", "--root", m_cand,
                                      "--output", root / "candidate-second.json"],
        needs=["marketing-second-generate"])
    add("marketing-noop", [candidate_py, manager, "compare", "--baseline", root / "candidate.json",
                          "--candidate", root / "candidate-second.json"],
        needs=["marketing-candidate-snapshot", "marketing-second-snapshot"])
    add("marketing-revert", [candidate_py, manager, "compare", "--baseline", root / "baseline.json",
                            "--candidate", root / "rollback.json"],
        needs=["marketing-baseline-snapshot", "marketing-rollback-snapshot"])
    add("astrid-baseline-check", [astrid_cli, "check"], root / "astrid/baseline",
        needs=["prepare-astrid", "package-pin031"])
    add("astrid-baseline-snapshot", [astrid_py, manager, "snapshot", "--records-only",
                                   "--root", root / "astrid/baseline", "--output", root / "astrid-baseline.json"],
        needs=["prepare-astrid", "package-pin031"])
    add("astrid-independent-slice", [candidate_py, manager, "astrid-slice",
                                    "--root", root / "astrid/candidate",
                                    "--baseline", root / "astrid-baseline.json",
                                    "--output", root / "astrid-slice.json"],
        needs=["astrid-baseline-snapshot", "package-candidate"])
    # Full consumer validity stays on the package this unadopted source pins.
    # Candidate shape computation is the separate independent-slice gate.
    add("astrid-pinned-source-check", [astrid_cli, "check"], root / "astrid/candidate",
        needs=["prepare-astrid", "package-pin031"])
    add("retained-domain-fixtures", [astrid_py, prototype / "retained_checks.py",
                                    "--root", root / "astrid/baseline"],
        needs=["prepare-astrid", "package-pin031"])
    add("retained-domain-fixtures-candidate", [candidate_py, prototype / "retained_checks.py",
                                              "--root", root / "astrid/candidate"],
        needs=["prepare-astrid", "package-candidate"])
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otto-source", type=Path, required=True)
    parser.add_argument("--marketing-source", type=Path, required=True)
    parser.add_argument("--astrid-source", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable),
                        help="absolute interpreter path with local setuptools/wheel; known venue Python 3.11.18")
    parser.add_argument("--list-commands", action="store_true")
    args = parser.parse_args()
    if len(args.head) != 40 or any(ch not in "0123456789abcdef" for ch in args.head):
        raise ValueError("--head must be an exact lowercase 40-character SHA")
    if not args.python.is_absolute():
        raise ValueError("--python must be an absolute interpreter path")
    steps = plan(args)
    if args.list_commands:
        print(json.dumps(steps, indent=2))
        return 0
    root = args.run_dir.resolve()
    if root.exists():
        raise ValueError("run-dir must be new; never overwrite another run")
    if any(root == source.resolve() or root.is_relative_to(source.resolve())
           for source in (args.otto_source, args.marketing_source, args.astrid_source)):
        raise ValueError("run-dir must be outside every source checkout")
    root.mkdir(parents=True)
    result, status = [], {}
    for step in steps:
        unmet = [name for name in step["needs"] if status.get(name) != 0]
        entry = {**step, "started": datetime.now(timezone.utc).isoformat()}
        if unmet:
            entry.update(exit=None, result="NOT_RUN", reason="failed or unrun dependencies: " + ", ".join(unmet))
        else:
            log = root / (step["id"] + ".log")
            try:
                with log.open("w", encoding="utf-8") as stream:
                    completed = subprocess.run(step["argv"], cwd=step["cwd"],
                                               env={**os.environ, **step["env"]},
                                               stdout=stream, stderr=subprocess.STDOUT)
                entry.update(exit=completed.returncode, result="PASS" if completed.returncode == 0 else "FAIL", log=str(log))
            except OSError as exc:
                entry.update(exit=None, result="NOT_RUN", reason=str(exc))
        status[step["id"]] = entry["exit"]
        result.append(entry)
        (root / "report.json").write_text(json.dumps({
            "task_head": args.head, "steps": result,
            "historical_manager_return": MANAGER_RETURN,
            "package_boundaries": {
                "otto_dev": {"source": args.head, "declared_pin": PIN040},
                "marketing": {"baseline": PIN030, "candidate": args.head, "rollback": PIN030},
                "astrid": {"stock_checks": PIN031, "independent_slice": args.head,
                           "retained_fixture_packages": [PIN031, args.head]}},
            "not_claimed": "Full unadopted astrid-dev compatibility with the later task package: the manager observed duplicate leader and inactive delivery guards. Those failures remain in the historical return; DS-1 does not perform that adoption."
        }, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: entry.get(key) for key in ("id", "result", "exit", "reason")}), flush=True)
    return 0 if all(entry["exit"] == 0 for entry in result) else 1


if __name__ == "__main__":
    raise SystemExit(main())
