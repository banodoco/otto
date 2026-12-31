"""Create, rehearse and render a data-only local CLI executor pack.

Run with python3 -m otto.executor_conformance. No operation runs a vendor
binary, grants a credential, modifies a host profile or publishes a wake.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from . import exits
from .core.resources import PACKAGE_ROOT
from .executor_host import load_profile
from .executor_manifest import parse_executor_manifest
from .executor_runner import Request, run_executor

FILES = ("executor.toml.in", "conformance.json")
VERSION = "offline-fixture 1"
# Only this constant program is executed. No template or fixture bytes are code.
_FIXTURE = r'''
import json
from pathlib import Path
import sys

case = json.loads((Path(__file__).parent.parent / "case.json").read_bytes())
args = sys.argv[1:]
if args == case["probe"]:
    print("offline-fixture 1")
else:
    index = case["file_index"]
    if index is None:
        prompt = sys.stdin.read()
    else:
        prompt = Path(args[index]).read_text()
        args[index] = "{prompt_file}"
    if args != case["argv"] or prompt != case["prompt"] or prompt in repr(args):
        (Path(__file__).parent.parent / "mismatch").touch()
        sys.exit(3)
    sys.stdout.write(case["output"])
    sys.exit(case["exit"])
'''


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 256 * 1024:
        raise ValueError(f"{path.name} must be a regular file up to 256 KiB")
    return path.read_bytes().decode("utf-8")


def _bare(name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", name):
        raise ValueError("binary must be a bare executable name")
    return name


def _render(template, version, digest):
    if template.count("@VERSION@") != 1 or template.count("@ARTIFACT_SHA256@") != 1:
        raise ValueError("install needs one @VERSION@ and one @ARTIFACT_SHA256@")
    text = template.replace("@ARTIFACT_SHA256@", digest).replace("@VERSION@", json.dumps(version))
    pack = parse_executor_manifest(text)
    if pack.install_version != version or pack.artifact_sha256 != digest:
        raise ValueError("install markers must bind the version and artifact digest")
    _bare(pack.binary)
    return pack, text


def _source(example):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", example):
        raise ValueError("example must be a bundled pack id")
    return PACKAGE_ROOT / "packs" / example


def init(folder, example, binary):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", folder.name):
        raise ValueError("use a new folder named with the lowercase pack id")
    source = _source(example)
    recipe, fixture = (_read(source / name) for name in FILES)
    old, _ = _render(recipe, VERSION, "0" * 64)
    command = _bare(binary or (folder.name if example == "cli-starter" else old.binary))
    recipe = recipe.replace(f'id = "{old.id}"', f'id = "{folder.name}"', 1)
    recipe = recipe.replace(f'binary = "{old.binary}"', f'binary = "{command}"', 1)
    pack, _ = _render(recipe, VERSION, "0" * 64)
    if (pack.id, pack.binary) != (folder.name, command):
        raise ValueError("example needs literal id and binary lines")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in zip(FILES, (recipe, fixture)):
        (folder / name).write_bytes(data.encode())
    print(f"Created {folder}. Edit both files, then run python3 -m otto.executor_conformance check {folder}")
    print("For instructions run python3 -m otto.executor_conformance guide")


def _output(fmt, data):
    if fmt == "jsonl":
        if not isinstance(data, list):
            raise ValueError("jsonl fixtures need an array of events")
        return "".join(json.dumps(row) + "\n" for row in data)
    if fmt == "json":
        return json.dumps(data)
    if not isinstance(data, str):
        raise ValueError("text fixtures need a string")
    return data


def check(folder):
    if sys.platform != "linux":
        raise ValueError("offline subprocess checks require Linux")
    template = _read(folder / FILES[0])
    fixture = json.loads(_read(folder / FILES[1]))
    if not isinstance(fixture, dict) or not isinstance(fixture.get("reject"), list) or not fixture["reject"]:
        raise ValueError("fixture needs a success and at least one reject case")
    if len(fixture["reject"]) > 24:
        raise ValueError("limit each fixture to 24 reject cases")
    program = ("#!" + sys.executable + " -I\n" + _FIXTURE).encode()
    digest = hashlib.sha256(program).hexdigest()
    pack, rendered = _render(template, VERSION, digest)
    if pack.requested_key_env or pack.delivery_resume_argv or pack.metered:
        raise ValueError("this local profile requires a cold, non-metered, keyless recipe")
    if list(pack.version_argv) != fixture["version_argv"]:
        raise ValueError("version_argv differs from the fixture")
    file_index = None
    if pack.prompt == "file":
        if pack.argv.count("{prompt_file}") != 1:
            raise ValueError("fixture requires one standalone {prompt_file} argument")
        file_index = pack.argv.index("{prompt_file}")
    with tempfile.TemporaryDirectory(prefix="otto-check-") as private:
        root = Path(private)
        binary = root / "bin" / pack.binary
        binary.parent.mkdir()
        binary.write_bytes(program)
        binary.chmod(0o700)
        manifest = root / "executor.toml"
        manifest.write_bytes(rendered.encode())
        home = root / "home"
        home.mkdir(mode=0o700)
        _, approved = load_profile(pack.id, dict(
            manifest=str(manifest), binary=str(binary), home=str(home), scope="read-only",
            artifact_sha256=digest, manifest_sha256=pack.manifest_sha256))

        def run(name, output, exit_code, *, success=False):
            prompt = f"synthetic {name} transport check"
            case = dict(argv=fixture["argv"], probe=fixture["version_argv"] or None,
                        file_index=file_index, prompt=prompt, output=output, exit=exit_code)
            (root / "case.json").write_text(json.dumps(case), encoding="utf-8")
            request = Request(pack.id, fixture["provider"], fixture["model"], fixture["effort"],
                              "conformance", name, "2026-01-01T00:00:00Z", prompt, timeout=5)
            result = run_executor(request, manifest=manifest, approved=approved, executable=binary,
                                  cwd=root, authorize=lambda: True, host_env={"HOME": str(home)})
            if (root / "mismatch").exists():
                raise ValueError("argv or prompt transport differs from the fixture")
            if not result.cleanup_complete or result.receipt.exit_code != exit_code:
                raise ValueError(f"{name} process did not complete as expected")
            if success:
                if result.receipt.classification != "success" or result.final != fixture["final"]:
                    raise ValueError("success must yield the expected final text")
                for key, count in fixture.get("usage", {}).items():
                    if result.receipt.usage.get(key) != count:
                        raise ValueError(f"usage mapping failed for {key}")
            elif result.final is not None or result.receipt.classification == "success":
                raise ValueError(f"{name} was incorrectly accepted as a final answer")

        good = _output(pack.output_format, fixture["success"])
        for event in ("peer-message", "check-in-reminder"):
            run(event, good, 0, success=True)
        run("nonzero-exit", good, 1)
        run("empty-output", "", 0)
        for i, bad in enumerate(fixture["reject"]):
            run(f"reject-{i}", _output(pack.output_format, bad), 0)
    print(f"PASS {pack.id} offline | two cold prompts | {2 + len(fixture['reject'])} refusals | disabled")


def render(folder, binary, version, output):
    if not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("use the absolute path of a reviewed executable")
    with binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    pack, text = _render(_read(folder / FILES[0]), version, digest)
    if binary.name != pack.binary:
        raise ValueError("selected executable does not match the manifest binary")
    if "example.invalid" in pack.install_source:
        raise ValueError("replace the example install source before rendering")
    with output.open("xb") as stream:
        stream.write(text.encode())
    print(json.dumps(dict(id=pack.id, manifest_sha256=pack.manifest_sha256,
                          artifact_sha256=digest, enabled=False), sort_keys=True))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    guide = commands.add_parser("guide", help="read the contributor guide from this installation")
    guide.add_argument("--host", action="store_true", help="show operator setup and routing instead")
    create = commands.add_parser("init", help="copy a bundled example into a new directory")
    create.add_argument("folder", type=Path)
    create.add_argument("--from", dest="example", default="cli-starter",
                        help="bundled pack, e.g. cli-starter (default), codex or claude-code")
    create.add_argument("--binary")
    test = commands.add_parser("check", help="exercise the recipe offline with a temporary executable")
    test.add_argument("folder", type=Path)
    prepare = commands.add_parser("render", help="pin an installation for separate review without executing it")
    prepare.add_argument("folder", type=Path)
    prepare.add_argument("--binary", type=Path, required=True)
    prepare.add_argument("--version-line", required=True)
    prepare.add_argument("--out", type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        if args.action == "guide":
            article = "docs/local-cli-executors.md" if args.host else "packs/cli-starter/README.md"
            print(_read(PACKAGE_ROOT / article), end="")
        elif args.action == "init":
            init(args.folder, args.example, args.binary)
        elif args.action == "check":
            check(args.folder)
        else:
            render(args.folder, args.binary, args.version_line, args.out)
    except FileExistsError:
        print("FAIL destination already exists. Choose a new path.", file=sys.stderr)
        return exits.FAILURE
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        print("FAIL " + " ".join(str(exc).split())[:280], file=sys.stderr)
        return exits.FAILURE
    return exits.OK


if __name__ == "__main__":
    exits.run(main)
