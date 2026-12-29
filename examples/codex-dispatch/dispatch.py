"""Replay a scheduled slot and a comment through one approved executor turn."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from otto import exits
from otto.executor_manifest import ApprovedExecutors, ExecutorManifestError, manifest_digest
from otto.executor_process import run_process
from otto.executor_runner import Request, run_executor
from wake_queue import Evidence, RoleBinding, Wake, WakeQueue

SLOT = "2026-12-29T18:08:00Z"
TEMPLATE = ROOT / "packs" / "codex" / "executor.toml.in"
ANSWER = "OTTO_RECEIVED_BOTH"
FAKE = r'''
import json, sys
if sys.argv[1:] == ["--version"]:
    print("offline fixture 1")
    sys.exit(0)
assert sys.argv[1] == "exec" and sys.argv[-1] == "-"
assert 'forced_login_method="chatgpt"' in sys.argv
assert "agents.enabled=false" in sys.argv and "features.multi_agent_v2=false" in sys.argv
assert sys.argv[sys.argv.index("--sandbox") + 1] == "read-only"
prompt = sys.stdin.read()
assert "schedule:" in prompt and "github:" in prompt
print(json.dumps({"type":"item.completed","item":{"type":"agent_message","phase":"final_answer","text":"OTTO_RECEIVED_BOTH"}}))
print(json.dumps({"type":"turn.completed","usage":{"input_tokens":11,"output_tokens":5}}))
'''


def prepare(binary, version):
    """Prepare data for inspection without executing the operator's binary."""
    if binary.name != "codex" or not binary.is_absolute() or not version.strip():
        raise ValueError("use an absolute codex path and its exact version line")
    with binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    data = TEMPLATE.read_text().replace("@ARTIFACT_SHA256@", digest).replace("@VERSION@", json.dumps(version))
    return data, {"artifact_sha256": digest, "manifest_sha256": manifest_digest(data)}


def smoke(state, scratch, *, binary, version, approval, model, effort, live, profile_home=None):
    data, pins = prepare(binary, version)
    if live and approval != pins:
        raise ValueError("review and pin this exact installation before a real run")
    if live:
        if not profile_home or not profile_home.is_absolute() or profile_home.resolve() == Path.home().resolve():
            raise ValueError("use a dedicated absolute --profile-home")
        for directory in (profile_home, profile_home / ".codex"):
            st = directory.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise ValueError("use private operator-owned profile directories")
        status = run_process([str(binary), "login", "status"], cwd=scratch,
                             env={"HOME": str(profile_home), "PATH": os.defpath, "LANG": "C.UTF-8"},
                             stdin=b"", timeout=10, grace_seconds=2, max_output=16384)
        if (status.returncode != 0 or not status.cleanup_complete or status.timed_out or status.overflow
                or b"Logged in using ChatGPT" not in (status.stdout + status.stderr).splitlines()):
            raise ValueError("unable to verify subscription login")
    manifest = scratch / "executor.toml"
    manifest.write_bytes(data.encode())
    approvals = ApprovedExecutors.from_mapping({"codex": pins})
    queue = WakeQueue(state / "wakes.sqlite")
    role = RoleBinding("sample/live" if live else "sample/offline", 1)
    if not queue.bind(role):
        raise ValueError("sample role has been paused or replaced")
    clock = Wake.schedule(role, "sample", SLOT)
    comment = Wake.github(role, "sample/repo", 123)
    # The fixture contains no external inputs. Production validates and authorizes
    # a comment before this boundary. Never derive trust from the message itself.
    for event in (clock, comment, comment):
        queue.enqueue(event, trusted=True, now=SLOT)
    turn = queue.claim(role, now=SLOT)
    dispatched = turn is not None
    execution = None
    if turn:
        keys = [w.key for w in turn.wakes]
        prompt = ("No tools or file access. This is a read-only transport check. "
                  "If both schedule and github pointers are present, reply with only "
                  + ANSWER + ".\n" + json.dumps(keys))
        request = Request("codex", "openai", model, effort, role.role, turn.id, SLOT, prompt)
        work = scratch / "empty"
        work.mkdir()
        if live:
            subprocess.run(["git", "init", "--quiet", str(work)], check=True)
        try:
            result = run_executor(request, manifest=manifest, approved=approvals, executable=binary,
                                  cwd=work, authorize=lambda: queue.current(turn),
                                  host_env={"HOME": str(profile_home)} if live else {})
        except (OSError, ValueError, RuntimeError):
            queue.finish(turn, stopped=False, receipt="unverified-attempt")
            raise
        execution = result.receipt.to_dict()
        queue.finish(turn, stopped=result.cleanup_complete,
                     receipt=json.dumps(execution, sort_keys=True))
        if result.final == ANSWER and result.cleanup_complete:
            # Offline evidence only. A CLI answer cannot settle real GitHub work.
            expected = {clock.key: Evidence("check-in", f"fixture:clock:{turn.id}"),
                        comment.key: Evidence("result", f"fixture:comment:{turn.id}")}
            for wake in turn.wakes:
                queue.settle(turn, wake, expected[wake.key],
                             verify=lambda w, e: w.key in keys and expected.get(w.key) == e)
    rows = queue.receipts(role.role)
    if execution is None and rows and (rows[0].execution_receipt or "").startswith("{"):
        execution = json.loads(rows[0].execution_receipt)
    return {"dispatched": dispatched, "worker": "codex" if live else "offline",
            "turns": sorted({r.turn_id for r in rows if r.turn_id}),
            "fixture_obligations": {r.source: r.status for r in rows},
            "receipt": execution, "production_evidence": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="print the rendered manifest and digests only")
    mode.add_argument("--live", action="store_true", help="use one real read-only local CLI invocation")
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--profile-home", type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--version-line")
    parser.add_argument("--artifact-sha256")
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--model")
    parser.add_argument("--effort")
    args = parser.parse_args()
    if (args.live or args.prepare) and not (args.binary and args.version_line):
        parser.error("supply --binary and --version-line")
    if args.live and not all((args.model, args.effort, args.artifact_sha256, args.manifest_sha256)):
        parser.error("live requires --model, --effort and both reviewed SHA-256 values")
    if args.prepare:
        data, pins = prepare(args.binary, args.version_line)
        print(data)
        print(json.dumps(pins, sort_keys=True))
        return 0
    if args.state_dir is None:
        parser.error("supply a private --state-dir for receipt readback")
    state = args.state_dir
    state.mkdir(mode=0o700, exist_ok=True)
    st = state.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        parser.error("state directory must be private and owner controlled")
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        if not args.live:
            args.binary = scratch / "codex"
            args.binary.write_text("#!" + sys.executable + "\n" + FAKE)
            args.binary.chmod(0o700)
            args.version_line = "offline fixture 1"
        try:
            result = smoke(state, scratch, binary=args.binary, version=args.version_line, live=args.live, profile_home=args.profile_home,
                           model=args.model or "fixture-model", effort=args.effort or "high",
                           approval={"artifact_sha256": args.artifact_sha256,
                                     "manifest_sha256": args.manifest_sha256})
        except (ExecutorManifestError, ValueError, OSError, subprocess.SubprocessError, RuntimeError):
            print("Probe or its authorization failed. Inspect the retained state before retrying.", file=sys.stderr)
            return 1
        print(json.dumps(result, sort_keys=True))
        return int(result["fixture_obligations"] != {"schedule": "settled", "comment": "settled"}
                   or len(result["turns"]) != 1)


if __name__ == "__main__":
    exits.run(main)
