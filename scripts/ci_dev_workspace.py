"""Rehearse the installed source wheel against a disposable copy of HEAD.

Run with python -I and the verified pin's clean source checkout as argument.
The old package supplies data only. Never change dev/ or relax its exact pin.
"""
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

from otto.bootstrap.workspace_setup import upgrade_workspace
from otto.templates import ALLOCATION_EXAMPLE, organisation_bundle, workspace_packs


def rehearse(root: Path, previous: Path) -> None:
    """Preview and apply only the candidate selection in the scratch workspace."""
    if root.resolve() == Path(__file__).resolve().parents[1] / "dev":
        raise ValueError("the source rehearsal needs a disposable checkout")
    declaration = root / "otto.toml"
    before = tomllib.loads(declaration.read_text(encoding="utf-8"))
    pinned = before["organisation"]
    if pinned["name"] != "software":
        raise ValueError("dev must select software")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=previous, text=True)
    if commit.strip() != before["otto"]["commit"]:
        raise ValueError("previous package is not the dev pin")
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"],
                               cwd=previous):
        raise ValueError("previous package checkout is dirty")
    # Check even when the declaration happens to match the *candidate*: the
    # ordinary no-op upgrade need not consult --previous-package in that case.
    old = organisation_bundle("software", version=pinned["version"],
                              package_root=previous, starter_root=previous / "otto/starter",
                              packs=workspace_packs(root))
    if any(pinned[key] != value for key, value in asdict(old.selection).items()):
        raise ValueError("dev selection does not match the pinned catalogue")

    def upgrade(preview_id=None):
        outcome = upgrade_workspace(
            root=root, repo_root=root.parent, protect_paths=(), template_version=None,
            previous_package=previous / "otto", pin_commit=None, pin_tag=None,
            owner="projects/software-development-template/plan.md",
            intake="projects/software-development-template/inputs.md",
            authority="CI disposable source check only", apply_id=preview_id)
        if outcome.refused:
            raise ValueError(outcome.payload)
        return outcome.payload

    preview = upgrade()
    context = preview["context"]
    proposed = context["after"]["organisation"]
    print(json.dumps({"before": asdict(old.selection), "after": proposed,
                      "changes": context["changes"]}, indent=2), flush=True)
    if proposed == asdict(old.selection):
        return
    # Otto may also seed the inert example on first upgrade. No live routing,
    # author records, dispatch bindings or pipeline copies are upgradable here.
    paths = {effect["path"] for effect in preview["effects"]}
    if not {"dev/otto.toml"} <= paths <= {"dev/otto.toml", f"dev/{ALLOCATION_EXAMPLE}"}:
        raise ValueError(f"unexpected source upgrade effects: {paths}")
    upgrade(preview["preview_id"])
    before["organisation"].update(proposed)
    if tomllib.loads(declaration.read_text(encoding="utf-8")) != before:
        raise ValueError("source upgrade changed more than the organisation selection")


def main(previous: Path) -> None:
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="otto-dev-source-") as directory:
        subprocess.run(["git", "clone", "--quiet", "--local", "--no-hardlinks", str(repo), directory],
                       check=True)
        root = Path(directory) / "dev"
        rehearse(root, previous.resolve())
        for args in (["skills", "build"], ["check"]):
            subprocess.run([sys.executable, "-I", "-m", "otto.cli", *args], cwd=root, check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
