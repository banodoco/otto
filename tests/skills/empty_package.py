"""Explicit empty package-resource fixture for legacy local-only test claims.

No production default or fixture workspace declaration changes. The path is
outside the workspace, and the same canonical resource locator still runs
against an actual (empty) guidance directory.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def empty_package(test):
    temporary = TemporaryDirectory(prefix="otto-empty-package-")
    test.addCleanup(temporary.cleanup)
    root = Path(temporary.name).resolve()
    (root / "guidance").mkdir()
    locator = patch("otto.skills.documents.package_resource_root", return_value=root)
    locator.start()
    test.addCleanup(locator.stop)
    return root


def isolated_child(script, root):
    """Carry the fixture explicitly into a fresh interpreter, not production env."""
    return ("from pathlib import Path as _FixturePath\n"
            "from unittest.mock import patch as _fixture_patch\n"
            "_fixture_patch('otto.skills.documents.package_resource_root', "
            f"return_value=_FixturePath({str(root)!r})).start()\n" + script)
