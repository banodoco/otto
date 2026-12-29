"""Use the source package's catalogue in tests of Otto-dev behavior.

The committed selection belongs to the installed fallback. Its two real CI
checks run unchanged at that pin and rehearse the authenticated upgrade in
scripts/ci_dev_workspace.py. A synthetic source fixture proves neither claim.
Never write a candidate selection into the working checkout.
"""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from otto.config import WorkspaceReader, set_declaration_value
from otto.core.declaration_text import parse_declaration
from otto.templates import organisation_selection, workspace_packs


DEV = Path(__file__).resolve().parents[1] / "dev"


def _candidate_text(root: Path) -> str:
    text = (root / "otto.toml").read_text(encoding="utf-8")
    data, source = parse_declaration(text)
    declared = data["organisation"]
    if declared["name"] != "software":
        raise ValueError("expected Otto-dev's software selection")
    selection = organisation_selection("software", packs=workspace_packs(root))
    for key in ("version", "sha256"):
        text = set_declaration_value(text, source, ("organisation", key),
                                     getattr(selection, key), current=declared[key])
    return text


def load_candidate_dev(*, validate_registrations=True):
    """Keep the original record paths for read-only registry and record tests."""
    data, source = parse_declaration(_candidate_text(DEV))
    return WorkspaceReader(DEV, data, source).validate(
        validate_registrations=validate_registrations)


def prepare_candidate_dev(root: Path) -> None:
    """Bind a disposable fixture before recording its preservation baseline."""
    path = root / "otto.toml"
    if path.is_symlink() or path.samefile(DEV / "otto.toml"):
        raise ValueError("candidate selection requires a separate fixture")
    text = _candidate_text(root)
    if text != path.read_text(encoding="utf-8"):
        path.write_text(text, encoding="utf-8")


def candidate_dev(test) -> Path:
    """Provide an isolated root to readers that reopen the declaration."""
    root = Path(test.enterContext(TemporaryDirectory())).resolve() / "dev"
    shutil.copytree(DEV, root, ignore=shutil.ignore_patterns(".generated", "__pycache__"))
    prepare_candidate_dev(root)
    return root
