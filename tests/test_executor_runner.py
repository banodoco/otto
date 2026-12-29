"""Black-box pack conformance. All executables here are disposable local fixtures."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto.executor_manifest import (
    ApprovedExecutors, ExecutorManifestError, load_executor_manifest, manifest_digest,
)
from otto.executor_runner import Request, run_executor, classify_executor_output

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "packs" / "codex" / "executor.toml.in"
WORKER = r'''
import json, os, sys
if sys.argv[1:] == ["--version"]:
    print("sample-cli 1.0")
    sys.exit(0)
assert not os.getenv("FAKE_PRIVATE_HOST_KEY")
assert os.environ["OTTO_INVOCATION_ID"] and os.environ["OTTO_EXECUTOR_DIGEST"]
assert "hello" not in repr(sys.argv)
if sys.argv[1] == "exec":
    assert 'forced_login_method="chatgpt"' in sys.argv
    assert "agents.enabled=false" in sys.argv and "features.multi_agent_v2=false" in sys.argv
    assert sys.argv[sys.argv.index("--sandbox") + 1] == "read-only"
    assert sys.argv[sys.argv.index("--model") + 1] == "demo-1"
    assert sys.argv[-1] == "-"
    assert sys.stdin.read() == "hello"
    print(json.dumps({"type":"thread.started", "thread_id":"private-thread"}))
    print(json.dumps({"type":"item.completed", "item":{"type":"agent_message","phase":"final_answer", "text":"reply"}}))
    print(json.dumps({"type":"item.completed", "item":{"type":"command_execution", "text":"not a reply"}}))
    print(json.dumps({"type":"turn.completed", "usage":{"input_tokens":11,"output_tokens":5,"other":"private"}}))
else:
    index = int(sys.argv[1])
    prompt = open(sys.argv[2]).read() if index % 2 else sys.stdin.read()
    assert prompt == "hello" and sys.argv[-1] == "demo-1"
    answer = "reply-" + str(index)
    if index % 3 == 0:
        print(answer)
    else:
        if index % 3 == 2:
            print(json.dumps({"progress":"hello"}))
        print(json.dumps({"payload":[{"answer":answer}]}))
'''


@unittest.skipUnless(sys.platform == "linux", "requires Linux child supervision")
class ExecutorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.request = Request("codex", "openai", "demo-1", "high", "role", "turn-1",
                               "2026-12-29T18:08:00Z", "hello", timeout=10)
        self.manifest = self.root / "executor.toml"
        self.install("codex", TEMPLATE.read_text())

    def install(self, name, template, body=WORKER):
        self.binary = self.root / name
        self.binary.write_text("#!" + sys.executable + "\n" + body)
        self.binary.chmod(0o700)
        digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        text = template.replace("@VERSION@", '"sample-cli 1.0"').replace("@ARTIFACT_SHA256@", digest)
        self.manifest.write_bytes(text.encode())
        self.approved = ApprovedExecutors.from_mapping({
            name: dict(manifest_sha256=manifest_digest(text), artifact_sha256=digest)
        })

    def invoke(self, **kw):
        return run_executor(self.request, **dict(dict(
            manifest=self.manifest, approved=self.approved, executable=self.binary,
            cwd=self.root, authorize=lambda: True), **kw))

    def test_codex_shape_real_process_and_redacted_receipt(self):
        with patch.dict(os.environ, {"FAKE_PRIVATE_HOST_KEY": "private"}):
            result = self.invoke()
        self.assertEqual(result.final, "reply")
        self.assertTrue(result.cleanup_complete)
        row = result.receipt.to_dict()
        self.assertEqual(row["classification"], "success")
        self.assertEqual(row["usage"]["input"], 11)
        self.assertEqual(row["usage"]["output"], 5)
        self.assertEqual(row["usage"]["cache_read"], "unknown")
        self.assertEqual(row["observed_model"], "unknown")
        self.assertEqual(row["coverage"], "partial")
        for value in ("hello", "reply", "private"):
            self.assertNotIn(value, json.dumps(row))

    def test_ten_data_only_packs_use_one_runner(self):
        for i in range(10):
            name = f"sample-{i}"
            with self.subTest(pack=name):
                prompt = "file" if i % 2 else "stdin"
                argv = [str(i)] + (["{prompt_file}"] if i % 2 else []) + ["{model}"]
                fmt = ("text", "json", "jsonl")[i % 3]
                spec = f'''schema = "otto-cli-executor/1"
id = "{name}"
binary = "{name}"
prompt = "{prompt}"
argv = {json.dumps(argv)}
models.openai = "openai"
process.exit."0" = "success"
output.format = "{fmt}"
output.pointers.final = "/payload/0/answer"
install.source = "offline"
install.version = @VERSION@
install.artifact_sha256 = "@ARTIFACT_SHA256@"
'''
                self.install(name, spec)
                self.request = replace(self.request, pack_id=name, entry_id=name)
                result = self.invoke()
                self.assertEqual(result.final, f"reply-{i}")
                self.assertEqual(result.receipt.pack_id, name)
                self.assertEqual(result.receipt.classification, "success")

    def test_never_take_a_disabled_or_changed_pack(self):
        with self.assertRaises(ExecutorManifestError):
            self.invoke(approved=ApprovedExecutors.none())
        with self.assertRaises(ExecutorManifestError):
            self.invoke(host_env={"GH_TOKEN": "fixture"})
        with self.assertRaises(ExecutorManifestError):
            self.invoke(authorize=lambda: False)
        with self.assertRaises(ExecutorManifestError):
            self.invoke(executable=Path("codex"))
        self.binary.write_bytes(self.binary.read_bytes() + b"\n")
        with self.assertRaises(ExecutorManifestError):
            self.invoke()
        self.manifest.write_bytes(self.manifest.read_bytes().replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(ExecutorManifestError, "manifest digest"):
            self.invoke()

    def test_revocation_at_each_boundary(self):
        with self.assertRaises(ExecutorManifestError):
            self.invoke(authorize=iter([True, False]).__next__)
        result = self.invoke(authorize=iter([True, True, False]).__next__)
        self.assertIsNone(result.final)
        self.assertEqual(result.receipt.classification, "uncertain")

    def test_bad_output_and_incomplete_cleanup_never_settle(self):
        pack = load_executor_manifest(self.manifest, approved=self.approved)
        final = b'{"type":"item.completed","item":{"type":"agent_message","phase":"final_answer","text":"ok"}}\n'
        end = b'{"type":"turn.completed"}\n'
        good = final + end

        def classify(data=good, **changes):
            fields = dict(returncode=0, stdin_complete=True, timed_out=False, overflow=False, cleanup_complete=True, stdout=data)
            return classify_executor_output(pack, SimpleNamespace(**{**fields, **changes}), "demo-1")[:2]

        for data in (final + final.replace(b'"text":"ok"', b'"text":null') + end,
                     final + final.replace(b',"text":"ok"', b'') + end,
                     good.replace(b"final_answer", b"commentary"), b"", end, final, b"quota exceeded", good + end, end + final,
                     b'{"model":"other"}\n' + good, good + b"bad", b'{"a":1,"a":2}\n' + good,
                     final.replace(b"agent_message", b"command_execution") + end):
            self.assertEqual(classify(data), ("uncertain", None))
        for kw in (dict(stdin_complete=False), dict(overflow=True), dict(cleanup_complete=False), dict(returncode=75),
                   dict(returncode=1), dict(returncode=None)):
            self.assertEqual(classify(**kw), ("uncertain", None))
        self.assertEqual(classify(timed_out=True), ("interrupted", None))
        self.assertEqual(classify(returncode=-15), ("interrupted", None))
        self.assertEqual(classify_executor_output(replace(pack, exit_codes={8:"quota"}),
                         SimpleNamespace(returncode=8, timed_out=False, overflow=False,
                                         cleanup_complete=True), "demo-1")[:2], ("quota", None))

    def test_output_rules_are_data(self):
        for bad in ('[output.final_when]\n"type" = "bad"\n',
                    '[output.complete_when]\n"/type" = true\n',
                    '[output.usage_keys]\nwrong = "in"\n'):
            self.manifest.write_text('schema="otto-cli-executor/1"\nid="test"\nbinary="test"\n'
                                     'argv=["go"]\nprompt="stdin"\noutput.format="jsonl"\n'
                                     'install.source="test"\ninstall.version="1"\n'
                                     'install.artifact_sha256="' + "0" * 64 + '"\n' + bad)
            with self.assertRaises(ExecutorManifestError):
                load_executor_manifest(self.manifest)
