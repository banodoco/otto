"""Verify a v-prefixed Git release tag against the literal package version."""
import argparse
import ast
from pathlib import Path
import sys


def package_version(path):
    """Read the declaration without importing or executing candidate code."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    values = [node.value for node in tree.body if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "__version__"
                      for target in node.targets)]
    stores = [node for node in ast.walk(tree)
              if isinstance(node, ast.Name) and node.id == "__version__"
              and isinstance(node.ctx, (ast.Store, ast.Del))]
    if (len(stores) != 1 or len(values) != 1 or not isinstance(values[0], ast.Constant)
            or not isinstance(values[0].value, str) or not values[0].value
            or any(c.isspace() for c in values[0].value)):
        raise ValueError("expected one nonempty literal __version__ assignment")
    return values[0].value


def check_release_version(tag, path):
    version = package_version(path)
    expected = "v" + version
    if tag != expected:
        raise ValueError(f"release tag {tag!r} does not match __version__ {version!r}; expected {expected!r}")
    return version


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", help="exact tag name, e.g. v0.3.0")
    parser.add_argument("--version-file", type=Path,
                        default=Path(__file__).resolve().parents[1] / "otto" / "__init__.py")
    args = parser.parse_args(argv)
    try:
        version = check_release_version(args.tag, args.version_file)
    except (OSError, UnicodeError, SyntaxError, ValueError) as exc:
        print(f"release version check failed: {exc}", file=sys.stderr)
        return 1
    print(f"release tag {args.tag} matches package version {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
