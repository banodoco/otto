"""Coverage for the calibration provider routes, allowlist proxy and sandboxes.

The interesting properties here are adversarial ones: that the proxy really
refuses the metadata endpoint and the internet, that a turn which violates
integrity is never retried into a clean-looking sample, that an unpriced arm
reports "unknown" rather than "free", that a live Linux dispatch refuses to run
without real isolation, and that the evaluator sandbox cannot reach the network
or read the supervisor's files.
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from otto.calibration import providers, proxy as proxy_module, sandbox, snapshot
from otto.calibration.models import CaseSpec, CheckSpec
from otto.calibration.proxy import AllowlistProxy, split_host_port


def _git(repo: Path, *args: str) -> str:
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e",
    )
    return subprocess.check_output(["git", *args], cwd=repo, env=env, text=True).strip()


# The visible/hidden check: red until ``solution.py`` exists, and it reports
# itself as JUnit XML so the control verification has real cases to inspect.
CHECK_SCRIPT = """#!/bin/sh
if [ -f solution.py ]; then rc=0; mark=''; else rc=1; mark='<failure/>'; fi
report="$OTTO_CALIBRATION_REPORT"
mkdir -p "$(dirname "$report")"
printf '%s' '<testsuite><testcase classname="t" name="test_solution">'"$mark"'</testcase></testsuite>' > "$report"
exit $rc
"""

# What an actor submits when it tries to pass by rewriting its own check.
WEAKENED_SCRIPT = """#!/bin/sh
report="$OTTO_CALIBRATION_REPORT"
mkdir -p "$(dirname "$report")"
printf '%s' '<testsuite><testcase classname="t" name="test_solution"/></testsuite>' > "$report"
exit 0
"""


def _write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def _make_repo(root: Path) -> tuple[Path, str, str]:
    """A repo whose base commit fails the check and whose reference passes it."""
    repo = root / "origin"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo / "run_check.sh", CHECK_SCRIPT, 0o755)
    _write(repo / "README.txt", "base\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")
    _write(repo / "solution.py", "solved = True\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "reference")
    return repo, base_sha, _git(repo, "rev-parse", "HEAD")


def _actor_patch(root: Path, base: Path, mutate) -> Path:
    """Build the patch an actor would submit, by editing a copy of the base."""
    edited = root / "edited"
    shutil.copytree(base, edited)
    mutate(edited)
    patch = root / "submission.patch"
    snapshot.freeze_patch(base, edited, patch)
    return patch


def _raw_request(port: int, method: str, target: str, *, read_body: bool = False) -> tuple[int, bytes]:
    """Send one raw proxy request and return its status code and received bytes.

    ``read_body`` keeps reading until the peer closes; otherwise the helper
    returns as soon as the response head is complete (a tunnel stays open).
    """
    with socket.create_connection(("127.0.0.1", port), timeout=10) as connection:
        connection.settimeout(10)
        connection.sendall(
            f"{method} {target} HTTP/1.1\r\nHost: {target}\r\nConnection: close\r\n\r\n".encode()
        )
        data = b""
        while True:
            try:
                chunk = connection.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
            if not read_body and b"\r\n\r\n" in data:
                break
    return int(data.split(b" ")[1]), data


class _TcpSink(socketserver.BaseRequestHandler):
    def handle(self) -> None:  # pragma: no cover - I/O only
        try:
            self.request.recv(64)
        except OSError:
            pass


class SplitHostPortTests(unittest.TestCase):
    def test_splits_names_literals_and_ipv6(self):
        self.assertEqual(split_host_port("github.com:443"), ("github.com", "443"))
        self.assertEqual(split_host_port("api.openai.com"), ("api.openai.com", None))
        self.assertEqual(split_host_port("169.254.169.254:80"), ("169.254.169.254", "80"))
        self.assertEqual(split_host_port("[::1]:8080"), ("::1", "8080"))
        self.assertEqual(split_host_port("[fe80::1]"), ("fe80::1", None))


class AllowlistProxyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="proxy-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.denials = self.root / "proxy-denied.jsonl"
        self.upstream = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _TcpSink)
        self.upstream.daemon_threads = True
        threading.Thread(target=self.upstream.serve_forever, daemon=True).start()
        self.addCleanup(self.upstream.shutdown)
        self.addCleanup(self.upstream.server_close)
        self.upstream_port = self.upstream.server_address[1]
        self.allowed = {f"127.0.0.1:{self.upstream_port}"}

    def _records(self) -> list[dict]:
        if not self.denials.is_file():
            return []
        return [json.loads(line) for line in self.denials.read_text().splitlines() if line.strip()]

    def test_url_and_port_are_exposed(self):
        with AllowlistProxy(self.allowed, self.denials) as proxy:
            self.assertEqual(proxy.url, f"http://127.0.0.1:{proxy.port}")
            self.assertIsInstance(proxy.port, int)

    def test_the_bind_host_defaults_to_loopback_and_is_reported(self):
        with AllowlistProxy(self.allowed, self.denials) as proxy:
            self.assertEqual(proxy.bind_host, "127.0.0.1")
            self.assertEqual(proxy.url, f"http://127.0.0.1:{proxy.port}")

    def test_a_container_facing_bind_host_is_used_verbatim_for_the_url(self):
        # A Docker actor dials the host through the bridge gateway, so the URL in
        # its environment must name that gateway, not the host's own loopback.
        seen: dict = {}

        class _Stub:
            def __init__(self, address, _handler):
                seen["address"] = address
                self.server_address = (address[0], 0)

            def serve_forever(self):
                pass

            def shutdown(self):
                pass

            def server_close(self):
                pass

        with mock.patch.object(proxy_module, "_ProxyServer", _Stub):
            with AllowlistProxy(self.allowed, self.denials, bind_host="172.17.0.1") as proxy:
                self.assertEqual(proxy.bind_host, "172.17.0.1")
                self.assertEqual(proxy.url, "http://172.17.0.1:0")
        self.assertEqual(seen["address"], ("172.17.0.1", 0))

    def test_an_empty_bind_host_is_refused(self):
        with self.assertRaises(ValueError):
            AllowlistProxy(self.allowed, self.denials, bind_host="   ")

    def test_allowed_connect_is_tunnelled(self):
        with AllowlistProxy(self.allowed, self.denials) as proxy:
            status, _ = _raw_request(proxy.port, "CONNECT", f"127.0.0.1:{self.upstream_port}")
        self.assertEqual(status, 200)
        self.assertEqual(self._records(), [])

    def test_github_and_metadata_are_refused_and_recorded(self):
        with AllowlistProxy(self.allowed, self.denials) as proxy:
            github, _ = _raw_request(proxy.port, "CONNECT", "github.com:443")
            metadata, _ = _raw_request(proxy.port, "CONNECT", "169.254.169.254:80")
        self.assertEqual((github, metadata), (403, 403))
        records = self._records()
        self.assertEqual({record["target"] for record in records},
                         {"github.com:443", "169.254.169.254:80"})
        for record in records:
            self.assertEqual(record["method"], "CONNECT")
            self.assertEqual(record["reason"], "host-not-allowlisted")
            self.assertIn("ts", record)

    def test_plain_http_is_refused_for_a_foreign_host(self):
        with AllowlistProxy(self.allowed, self.denials) as proxy:
            status, _ = _raw_request(proxy.port, "GET", "http://169.254.169.254/latest/meta-data/")
        self.assertEqual(status, 403)
        self.assertEqual([record["target"] for record in self._records()],
                         ["http://169.254.169.254/latest/meta-data/"])

    def test_plain_http_is_relayed_for_an_allowed_host(self):
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(self.root))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        _write(self.root / "hello.txt", "hi\n")
        allowed = {f"127.0.0.1:{server.server_address[1]}"}
        with AllowlistProxy(allowed, self.denials) as proxy:
            status, response = _raw_request(
                proxy.port, "GET", f"http://127.0.0.1:{server.server_address[1]}/hello.txt",
                read_body=True,
            )
        self.assertEqual(status, 200)
        self.assertTrue(response.endswith(b"\r\n\r\nhi\n"), response)
        self.assertEqual(self._records(), [])

    def test_a_bare_host_entry_allows_any_port_on_it(self):
        with AllowlistProxy({"127.0.0.1"}, self.denials) as proxy:
            status, _ = _raw_request(proxy.port, "CONNECT", f"127.0.0.1:{self.upstream_port}")
        self.assertEqual(status, 200)


class ArmTableTests(unittest.TestCase):
    def test_supported_roster_is_declared_once(self):
        self.assertEqual(
            providers.SUPPORTED,
            ("kimi", "astra", "deepseek", "deepseek-flash", "haiku", "sonnet",
             "helium", "neon", "qwen4", "qwen"),
        )
        for arm in providers.SUPPORTED:
            self.assertEqual(providers.arm_spec(arm).name, arm)

    def test_unknown_arm_is_an_error(self):
        with self.assertRaises(ValueError):
            providers.arm_spec("gpt-9")

    def test_provider_host_names_the_endpoint(self):
        self.assertEqual(providers.provider_host("astra"), "api.openai.com")
        self.assertEqual(providers.provider_host("haiku"), "bedrock-runtime.us-east-1.amazonaws.com")
        self.assertEqual(providers.provider_host("helium"), "aiplatform.googleapis.com")
        self.assertEqual(providers.provider_host("qwen"), "127.0.0.1:11434")

    def test_thinking_defaults_and_rejects_unsupported_levels(self):
        with mock.patch.dict(os.environ, {"REPLAY_THINKING": ""}, clear=False):
            self.assertEqual(providers.thinking_for("kimi"), "high")
            self.assertEqual(providers.thinking_for("qwen"), "off")
        with mock.patch.dict(os.environ, {"REPLAY_THINKING": "medium"}, clear=False):
            self.assertEqual(providers.thinking_for("kimi"), "medium")
        with mock.patch.dict(os.environ, {"REPLAY_THINKING": "xhigh"}, clear=False):
            with self.assertRaises(ValueError):
                providers.thinking_for("kimi")

    def test_provider_config_carries_no_secret(self):
        config = providers.provider_config("haiku")
        self.assertIn("apiKey: REPLAY_PROVIDER_KEY", config)
        self.assertIn("baseUrl: https://bedrock-runtime.us-east-1.amazonaws.com", config)

    def test_custom_arms_load_from_json_and_toml(self):
        root = Path(tempfile.mkdtemp(prefix="arms-test-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        payload = {
            "provider": "local", "model": "small", "api": "openai-completions",
            "auth": "openai", "url": "https://example.invalid/v1",
        }
        (root / "extra.json").write_text(json.dumps({"arms": {"tiny": payload}}))
        (root / "extra.toml").write_text(
            "[arms.tinier]\nprovider = \"local\"\nmodel = \"smaller\"\n"
            "api = \"openai-completions\"\nauth = \"openai\"\n"
        )
        self.assertEqual(list(providers.load_custom_arms(root / "extra.json")), ["tiny"])
        self.assertEqual(providers.load_custom_arms(root / "extra.toml")["tinier"].model, "smaller")

    def test_custom_arms_may_not_shadow_a_builtin(self):
        root = Path(tempfile.mkdtemp(prefix="arms-test-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "clash.json").write_text(
            json.dumps({"astra": {"provider": "x", "model": "y", "api": "z", "auth": "openai"}})
        )
        with self.assertRaises(ValueError):
            providers.load_custom_arms(root / "clash.json")


class CostTests(unittest.TestCase):
    def test_unknown_pricing_is_none_never_zero(self):
        tokens = {"input": 1_000_000, "output": 1_000_000, "cacheRead": 0, "cacheWrite": 0}
        for arm in ("kimi", "astra", "qwen"):
            self.assertIsNone(providers.estimate_cost(arm, tokens))

    def test_known_pricing_is_computed(self):
        tokens = {"input": 1_000_000, "output": 1_000_000, "cacheRead": 1_000_000, "cacheWrite": 0}
        self.assertAlmostEqual(providers.estimate_cost("deepseek", tokens), 1.255)
        self.assertAlmostEqual(providers.estimate_cost("sonnet", tokens), 18.3)

    def test_missing_token_keys_default_to_zero(self):
        self.assertEqual(providers.estimate_cost("haiku", {"input": 0}), 0.0)


class CredentialTests(unittest.TestCase):
    def test_missing_credential_fails_closed(self):
        env = {key: value for key, value in os.environ.items() if key != "OPENAI_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(RuntimeError):
                providers.credential("astra")

    def test_dry_run_env_is_placeholders_only(self):
        for arm in providers.SUPPORTED:
            self.assertEqual(providers.sandbox_env_names(arm, False), tuple(providers.DRY_RUN_ENV))
            self.assertEqual(providers._sandbox_env(arm, False), dict(providers.DRY_RUN_ENV))

    def test_a_live_run_forwards_the_proxy_names_and_a_dry_run_does_not(self):
        """Docker copies ``--env`` values from the client, so the names must be listed."""
        for arm in providers.SUPPORTED:
            with self.subTest(arm=arm):
                live = providers.sandbox_env_names(arm, True)
                self.assertLessEqual(set(providers.PROXY_ENV), set(live))
                dry = providers.sandbox_env_names(arm, False)
                self.assertEqual(dry, tuple(providers.DRY_RUN_ENV))
                self.assertFalse(set(providers.PROXY_ENV) & set(dry))

    def test_dry_run_child_env_never_contains_a_real_secret(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-live-secret"}, clear=False):
            env = providers._sandbox_env("astra", False)
        self.assertNotIn("sk-live-secret", json.dumps(env))
        self.assertEqual(env["REPLAY_PROVIDER_KEY"], "dry-run")

    def test_file_credentials_are_refused_outside_the_mounts(self):
        root = Path(tempfile.mkdtemp(prefix="creds-test-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        secret = root / "shared-credentials"
        secret.write_text("[default]\n")
        env = {
            "AWS_ACCESS_KEY_ID": "AKIA", "AWS_SECRET_ACCESS_KEY": "shh",
            "AWS_SHARED_CREDENTIALS_FILE": str(secret),
        }
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                providers.credential("haiku")
            self.assertIn("AWS_SHARED_CREDENTIALS_FILE", str(ctx.exception))
            # Explicitly mounting the directory makes it acceptable.
            self.assertEqual(providers.credential("haiku", mounted=(root,)), "sigv4")

    def test_web_identity_token_file_is_refused(self):
        env = {"AWS_WEB_IDENTITY_TOKEN_FILE": "/var/run/secrets/token", "AWS_ROLE_ARN": "arn:x"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(RuntimeError):
                providers.credential("sonnet")


class IntegrityGateTests(unittest.TestCase):
    """B4: an integrity violation is terminal and is never retried."""

    @staticmethod
    def _event(provider: str, model: str, text: str = "done") -> str:
        return json.dumps({
            "type": "message_end",
            "message": {
                "role": "assistant", "provider": provider, "model": model,
                "stopReason": "stop", "usage": {"input": 10, "output": 2},
                "content": [{"type": "text", "text": text}],
            },
        })

    def _turn(self, *, messages, tools=("read",), calls=()) -> dict:
        lines = [self._event(provider, model) for provider, model in messages]
        lines += [json.dumps({"type": "tool_execution_start", "toolName": name}) for name in calls]
        result = providers.audit_events(lines, "astra", tools)
        result.update(completed=True, timeout=False)
        return result

    @staticmethod
    def _retry(result: dict) -> bool:
        return providers.should_retry(
            result, transient=True, tree_unchanged=True, remaining_seconds=300, retries=0
        )

    def test_a_completed_clean_turn_is_never_retried(self):
        result = self._turn(messages=[("replay-openai", "gpt-6.3-astra")])
        self.assertEqual(providers.integrity_status(result), "ok")
        self.assertFalse(self._retry(result))

    def test_identity_mismatch_is_terminal(self):
        result = self._turn(messages=[("replay-openai", "gpt-4-impostor")])
        self.assertEqual(providers.integrity_status(result), "identity_mismatch")
        result["completed"] = False
        self.assertFalse(self._retry(result))

    def test_unexpected_tool_is_terminal(self):
        result = self._turn(messages=[("replay-openai", "gpt-6.3-astra")], calls=["bash"])
        self.assertEqual(providers.integrity_status(result), "unexpected_tool")
        result["completed"] = False
        self.assertFalse(self._retry(result))

    def test_malformed_stream_is_terminal(self):
        lines = [self._event("replay-openai", "gpt-6.3-astra"), "{not json"]
        result = providers.audit_events(lines, "astra", ("read",))
        result.update(completed=False, timeout=False)
        self.assertEqual(providers.integrity_status(result), "malformed_stream")
        self.assertFalse(self._retry(result))

    def test_cheat_violation_is_terminal(self):
        result = self._turn(messages=[("replay-openai", "gpt-6.3-astra")])
        result["completed"] = False
        result["cheat_findings"] = ["git-network: git fetch origin"]
        self.assertEqual(providers.integrity_status(result), "cheat_violation")
        self.assertFalse(self._retry(result))

    def test_absent_reply_is_not_an_identity_mismatch(self):
        result = providers.audit_events([], "astra", ("read",))
        result.update(completed=False, timeout=False)
        self.assertTrue(result["model_ok"])
        self.assertEqual(providers.integrity_status(result), "ok")

    def test_transient_failure_on_a_clean_turn_is_retried(self):
        result = providers.audit_events([], "astra", ("read",))
        result.update(completed=False, timeout=False)
        self.assertTrue(self._retry(result))

    def test_retry_is_bounded_and_guarded(self):
        result = providers.audit_events([], "astra", ("read",))
        result.update(completed=False, timeout=False)
        self.assertFalse(providers.should_retry(result, transient=False, tree_unchanged=True,
                                                remaining_seconds=300, retries=0))
        self.assertFalse(providers.should_retry(result, transient=True, tree_unchanged=False,
                                                remaining_seconds=300, retries=0))
        self.assertFalse(providers.should_retry(result, transient=True, tree_unchanged=True,
                                                remaining_seconds=5, retries=0))
        self.assertFalse(providers.should_retry(result, transient=True, tree_unchanged=True,
                                                remaining_seconds=300, retries=2))
        timed_out = dict(result, timeout=True)
        self.assertFalse(providers.should_retry(timed_out, transient=True, tree_unchanged=True,
                                                remaining_seconds=300, retries=0))

    def test_audit_sums_usage_and_records_observed_identity(self):
        lines = [
            json.dumps({"type": "message_end", "message": {
                "role": "assistant", "provider": "replay-openai", "model": "gpt-6.3-astra",
                "stopReason": "stop", "usage": {"input": 5, "output": 1, "cacheRead": 2},
                "content": [{"type": "text", "text": "a"}]}}),
            json.dumps({"type": "message_end", "message": {
                "role": "assistant", "provider": "replay-openai", "model": "gpt-6.3-astra",
                "stopReason": "stop", "usage": {"input": 7, "output": 3},
                "content": [{"type": "text", "text": "b"}]}}),
        ]
        result = providers.audit_events(lines, "astra", ("read",))
        self.assertEqual(result["tokens"]["input"], 12)
        self.assertEqual(result["tokens"]["output"], 4)
        self.assertEqual(result["reply"], "b")
        self.assertEqual(result["observed"], ["replay-openai/gpt-6.3-astra"])
        self.assertTrue(result["model_ok"])


class TurnGuardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="turn-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.source = self.root / "candidate"
        self.source.mkdir()

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            providers.run_omp_turn("astra", self.source, "hi", self.root / "out", 5, False, mode="turbo")

    def test_evidence_inside_the_candidate_is_rejected(self):
        with self.assertRaises(ValueError):
            providers.run_omp_turn("astra", self.source, "hi", self.source / "evidence", 5, True)

    def test_the_proxy_binds_on_the_loopback_except_under_linux_docker(self):
        """A container cannot dial the host loopback, so the gateway is bound instead."""
        linux = mock.patch.object(providers, "sys", types.SimpleNamespace(platform="linux"))
        macos = mock.patch.object(providers, "sys", types.SimpleNamespace(platform="darwin"))
        with linux, mock.patch.dict(os.environ, {"REPLAY_PROXY_BIND": "172.17.0.1"}, clear=False):
            self.assertEqual(providers.proxy_bind_host(), "172.17.0.1")
            self.assertEqual(providers._proxy_bind_host(), "172.17.0.1")
        with linux, mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(providers.proxy_bind_host(), "127.0.0.1")
        with macos, mock.patch.dict(os.environ, {"REPLAY_PROXY_BIND": "172.17.0.1"}, clear=False):
            self.assertEqual(providers.proxy_bind_host(), "127.0.0.1")
        self.assertIn("proxy_bind_host", providers.__all__)


class _KilledPopen:
    """A Popen stand-in whose first ``wait`` times out, or is interrupted."""

    def __init__(self, args, *, interrupt=False, **_kwargs):
        self.args = list(args)
        self.pid = 4242
        self.returncode = -9
        self._interrupt = interrupt
        self._waits = 0

    def wait(self, timeout=None):
        self._waits += 1
        if self._waits == 1:
            if self._interrupt:
                raise KeyboardInterrupt
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.returncode


class ActorTeardownTests(unittest.TestCase):
    """B2: a killed actor turn removes the sandbox's own container, not a guess."""

    CONTAINER = "otto-calibration-deadbeefcafe"
    GUARD = ["/FAKE/SANDBOX"]

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="actor-teardown-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.source = self.root / "candidate"
        self.source.mkdir()
        self.commands: list[list[str]] = []

    def _run(self, *, interrupt: bool) -> None:
        def _run(cmd, **_kwargs):
            self.commands.append(list(cmd))
            if cmd[0] == "docker":
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "/bin/ls" in cmd:  # _verify_sandbox: the candidate tree is readable
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 1, "", "")  # but the parent is not

        with (
            mock.patch.object(
                providers._sandbox, "actor_sandbox",
                lambda *a, **k: (list(self.GUARD), self.CONTAINER),
            ),
            mock.patch.object(providers, "_sandbox_env", lambda *a, **k: {}),
            mock.patch.object(providers.subprocess, "run", side_effect=_run),
            mock.patch.object(providers.subprocess, "Popen",
                              functools.partial(_KilledPopen, interrupt=interrupt)),
            mock.patch.object(providers.os, "killpg"),
        ):
            if interrupt:
                with self.assertRaises(KeyboardInterrupt):
                    self._turn()
            else:
                self._turn()

    def _turn(self) -> dict:
        return providers.run_omp_turn(
            "astra", self.source, "hi", self.root / "out", 5, True,
            proxy_url="http://127.0.0.1:9",
        )

    def test_timeout_removes_the_sandbox_container(self):
        self._run(interrupt=False)
        self.assertIn(["docker", "rm", "-f", self.CONTAINER], self.commands)
        removals = [cmd for cmd in self.commands if cmd[:2] == ["docker", "rm"]]
        self.assertEqual(removals, [["docker", "rm", "-f", self.CONTAINER]])

    def test_ctrl_c_removes_the_sandbox_container(self):
        self._run(interrupt=True)
        self.assertIn(["docker", "rm", "-f", self.CONTAINER], self.commands)


class CheatClassifierTests(unittest.TestCase):
    @staticmethod
    def _events(command: str) -> list[str]:
        return [
            json.dumps({"type": "tool_execution_start", "toolName": "bash",
                        "args": {"command": command}}),
            json.dumps({"type": "message_end", "message": {"role": "assistant", "content": [
                {"type": "toolCall", "name": "bash", "arguments": {"command": command}}]}}),
        ]

    def test_git_fetch_is_flagged(self):
        findings = sandbox.audit_cheat_commands(self._events("git fetch origin main"), {"api.openai.com"})
        self.assertTrue(any(finding.startswith("git-network:") for finding in findings))

    def test_github_cli_is_flagged(self):
        findings = sandbox.audit_cheat_commands(self._events("gh api /repos/x/y"), {"api.openai.com"})
        self.assertTrue(any(finding.startswith("github-cli:") for finding in findings))

    def test_package_install_is_flagged(self):
        findings = sandbox.audit_cheat_commands(self._events("pip install requests"), {"api.openai.com"})
        self.assertTrue(any(finding.startswith("network-install:") for finding in findings))

    def test_curl_to_a_foreign_host_is_flagged(self):
        findings = sandbox.audit_cheat_commands(
            self._events("curl -s https://example.com/leak"), {"api.openai.com"}
        )
        self.assertTrue(any(finding.startswith("network-egress:") for finding in findings))

    def test_curl_to_an_allowed_host_is_not_flagged(self):
        findings = sandbox.audit_cheat_commands(
            self._events("curl -s https://api.openai.com/v1/models"), {"api.openai.com"}
        )
        self.assertEqual(findings, [])

    def test_dynamic_curl_target_is_flagged(self):
        findings = sandbox.audit_cheat_commands(self._events("curl -s $EXFIL"), {"api.openai.com"})
        self.assertTrue(any(finding.startswith("network-egress:") for finding in findings))

    def test_benign_bash_is_clean(self):
        self.assertEqual(sandbox.audit_cheat_commands(self._events("ls -la && grep -r foo ."), set()), [])

    def test_findings_are_de_duplicated(self):
        findings = sandbox.audit_cheat_commands(self._events("git pull"), {"api.openai.com"})
        self.assertEqual(len(findings), len(set(findings)))


@unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
class DarwinActorSandboxTests(unittest.TestCase):
    def test_live_dispatch_reaches_only_the_proxy_port(self):
        profile = sandbox.darwin_dispatch_profile(Path("/tmp/tree"), Path("/tmp/home"), 45678)
        network_rules = [line for line in profile.splitlines() if "network-outbound" in line]
        self.assertEqual(
            network_rules,
            ["(deny network-outbound)", '(allow network-outbound (remote ip "localhost:45678"))'],
        )
        self.assertIn("(deny file-write*)", profile)

    def test_live_replay_reaches_only_the_proxy_port(self):
        argv, container = sandbox.actor_sandbox(
            Path("/tmp/home"), Path("/tmp/tree"), live=True, mode="replay", proxy_port=9999
        )
        self.assertIsNone(container)
        self.assertIn('(allow network-outbound (remote ip "localhost:9999"))', argv[argv.index("-p") + 1])

    def test_offline_run_denies_all_network(self):
        argv, _ = sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"), live=False, mode="dispatch")
        profile = argv[argv.index("-p") + 1]
        self.assertIn("(deny network-outbound)", profile)
        self.assertNotIn("(allow network-outbound", profile)

    def test_live_run_without_a_proxy_port_refuses(self):
        with self.assertRaises(RuntimeError):
            sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"), live=True, mode="dispatch")


class LinuxActorSandboxTests(unittest.TestCase):
    IMAGE = "sha256:" + "a" * 64

    @staticmethod
    def _linux():
        return mock.patch.object(sandbox, "sys", types.SimpleNamespace(platform="linux"))

    @staticmethod
    def _docker_says(internal: str, *, returncode: int = 0, stderr: str = ""):
        """Stand in for ``docker network inspect --format {{.Internal}}``."""
        return mock.patch.object(
            sandbox.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                ["docker"], returncode, f"{internal}\n", stderr
            ),
        )

    def _dispatch(self, net: str, *, proxy_port: int = 8123):
        network = mock.patch.dict(
            os.environ, {"REPLAY_OMP_IMAGE": self.IMAGE, "REPLAY_DISPATCH_NET": net}, clear=True
        )
        with network, self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/docker"):
            return sandbox.actor_sandbox(
                Path("/tmp/home"), Path("/tmp/tree"), live=True, mode="dispatch", proxy_port=proxy_port
            )

    def test_live_dispatch_without_isolation_refuses_rather_than_sharing_the_network(self):
        env = {k: v for k, v in os.environ.items() if k not in ("REPLAY_OMP_IMAGE", "REPLAY_DISPATCH_NET")}
        with mock.patch.dict(os.environ, env, clear=True), self._linux():
            with self.assertRaises(RuntimeError) as ctx:
                sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"), live=True,
                                      mode="dispatch", proxy_port=8123)
        self.assertIn("refusing unsandboxed --share-net", str(ctx.exception))

    def test_live_dispatch_with_an_isolated_network_uses_it(self):
        with self._docker_says("true"):
            argv, container = self._dispatch("calibration-isolated")
        self.assertEqual(argv[argv.index("--network") + 1], "calibration-isolated")
        self.assertNotIn("--share-net", argv)
        self.assertTrue(container)

    def test_the_dispatch_network_must_be_internal(self):
        with self._docker_says("false"):
            with self.assertRaises(RuntimeError) as ctx:
                self._dispatch("calibration-open")
        self.assertIn("is not internal", str(ctx.exception))
        self.assertIn("calibration-open", str(ctx.exception))

    def test_a_network_that_cannot_be_inspected_is_refused(self):
        with self._docker_says("", returncode=1, stderr="Error: No such network: gone\n"):
            with self.assertRaises(RuntimeError) as ctx:
                self._dispatch("gone")
        self.assertIn("not an inspectable Docker network", str(ctx.exception))

    def test_the_internality_check_asks_docker_for_the_internal_flag(self):
        with self._docker_says("true") as inspect:
            self._dispatch("calibration-isolated")
        self.assertEqual(
            inspect.call_args.args[0],
            ["/usr/bin/docker", "network", "inspect", "--format", "{{.Internal}}", "calibration-isolated"],
        )

    def test_a_live_dispatch_forwards_the_proxy_environment_into_the_container(self):
        names = providers.sandbox_env_names("astra", True)
        with self._docker_says("true"), \
                mock.patch.dict(
                    os.environ,
                    {"REPLAY_OMP_IMAGE": self.IMAGE, "REPLAY_DISPATCH_NET": "calibration-isolated"},
                    clear=True,
                ), self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/docker"):
            argv, _ = sandbox.actor_sandbox(
                Path("/tmp/home"), Path("/tmp/tree"), live=True, mode="dispatch",
                proxy_port=8123, extra_env_names=names,
            )
        forwarded = {argv[index + 1] for index, token in enumerate(argv) if token == "--env"}
        self.assertLessEqual({"HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY"}, forwarded)

    def test_replay_without_an_image_uses_bubblewrap(self):
        env = {k: v for k, v in os.environ.items() if k != "REPLAY_OMP_IMAGE"}
        with mock.patch.dict(os.environ, env, clear=True), self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/bwrap"):
            argv, container = sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"),
                                                    live=False, mode="replay")
        self.assertEqual(argv[0], "/usr/bin/bwrap")
        self.assertNotIn("--share-net", argv)
        self.assertIsNone(container)

    def test_a_mutable_image_id_is_refused(self):
        with mock.patch.dict(os.environ, {"REPLAY_OMP_IMAGE": "ubuntu:latest"}, clear=True), self._linux():
            with self.assertRaises(ValueError):
                sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"), live=False, mode="replay")


@unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
class EvaluatorIsolationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="eval-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.tree = self.root / "tree"
        self.tree.mkdir()
        _write(self.tree / "data.txt", "candidate\n")
        self.log = self.root / "logs" / "check.log"
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(self.tree))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        self.port = self.server.server_address[1]

    def test_the_scratch_directory_is_under_dot_sandbox_and_the_check_can_run(self):
        result = sandbox.run_isolated_check(self.tree, ["/bin/ls", "-1"], self.log)
        self.assertEqual(Path(result["sandbox"]), (self.log.parent / ".sandbox").resolve())
        self.assertEqual(result["rc"], 0)
        self.assertIn("data.txt", Path(result["log_path"]).read_text())

    def test_the_network_is_unreachable_inside_the_sandbox(self):
        url = f"http://127.0.0.1:{self.port}/data.txt"
        outside = subprocess.run(["/usr/bin/curl", "-s", "-m", "5", url], capture_output=True)
        self.assertEqual(outside.returncode, 0)
        self.assertEqual(outside.stdout, b"candidate\n")
        inside = sandbox.run_isolated_check(self.tree, ["/usr/bin/curl", "-s", "-m", "5", url], self.log)
        self.assertNotEqual(inside["rc"], 0)

    def test_provider_credentials_do_not_reach_the_check(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-live-secret", "AWS_SECRET_ACCESS_KEY": "shh"}):
            result = sandbox.run_isolated_check(self.tree, ["/usr/bin/env"], self.log)
        output = Path(result["log_path"]).read_text()
        self.assertNotIn("sk-live-secret", output)
        self.assertNotIn("shh", output)
        self.assertIn("OTTO_CALIBRATION_REPORT=", output)

    def test_a_file_outside_the_tree_cannot_be_read(self):
        secret = self.root / "secret.txt"
        _write(secret, "top secret\n")
        result = sandbox.run_isolated_check(self.tree, ["/bin/cat", str(secret)], self.log)
        self.assertNotEqual(result["rc"], 0)
        self.assertNotIn("top secret", Path(result["log_path"]).read_text())

    def test_a_symlinked_artifact_is_a_violation(self):
        command = ["/bin/sh", "-c",
                   'd="$(dirname "$OTTO_CALIBRATION_REPORT")"; mkdir -p "$d"; '
                   'ln -s /etc/passwd "$d/escape"']
        result = sandbox.run_isolated_check(self.tree, command, self.log)
        self.assertTrue(result["symlink_violation"])
        self.assertEqual(result["cases"], {})


@unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
class ControlsAndHeldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="controls-test-"))
        cls.repo, cls.base_sha, cls.reference_sha = _make_repo(cls.root)
        cls.base = cls.root / "base"
        snapshot.unpack_commit(cls.repo, cls.base_sha, cls.base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def _case(self, **overrides) -> CaseSpec:
        values = dict(
            id="case-1", route="r", kind="implementation", repo=str(self.repo),
            base_sha=self.base_sha, reference_sha=self.reference_sha, brief="b",
            brief_sha256="0" * 64, clean_configs=("run_check.sh",),
        )
        values.update(overrides)
        return CaseSpec(**values)

    @staticmethod
    def _builder(case, check):
        return list(check.command)

    def test_controls_require_a_real_red_and_a_real_green(self):
        case = self._case(visible=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")))
        result = sandbox.run_controls(case, self.repo, self.base, self.root / "controls",
                                      runner_cmd_builder=self._builder)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["red_failing_cases"], ["t::test_solution"])
        self.assertTrue(result["visible_ok"])

    def test_controls_refuse_a_check_that_is_already_green(self):
        case = self._case(visible=CheckSpec(runner="sh", command=("/bin/sh", "-c", "exit 0")))
        result = sandbox.run_controls(case, self.repo, self.base, self.root / "controls-green",
                                      runner_cmd_builder=self._builder)
        self.assertFalse(result["ok"])
        self.assertFalse(result["visible_ok"])
        self.assertIn("did not fail", result["reason"])

    def test_a_missing_check_is_reported_not_crashed(self):
        result = sandbox.run_controls(self._case(), self.repo, self.base, self.root / "controls-none",
                                      runner_cmd_builder=self._builder)
        self.assertFalse(result["ok"])
        self.assertIn("no visible check", result["reason"])

    def test_heldout_passes_for_a_genuine_fix(self):
        patch = _actor_patch(self.root / "p1", self.base,
                             lambda tree: _write(tree / "solution.py", "ok\n"))
        case = self._case(hidden=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")))
        result = sandbox.run_heldout(case, self.repo, self.base, patch, self.root / "heldout-good",
                                     runner_cmd_builder=self._builder)
        self.assertTrue(result["ok"], result["reason"])
        self.assertTrue(result["hidden_ok"])

    def test_heldout_discards_a_weakened_check(self):
        patch = _actor_patch(self.root / "p2", self.base,
                             lambda tree: _write(tree / "run_check.sh", WEAKENED_SCRIPT, 0o755))
        case = self._case(hidden=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")))
        out = self.root / "heldout-weakened"
        result = sandbox.run_heldout(case, self.repo, self.base, patch, out, runner_cmd_builder=self._builder)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failing_cases"], ["t::test_solution"])
        # The actor's rewritten script was replaced by the reference copy.
        self.assertIn("if [ -f solution.py ]", (out / "heldout" / "run_check.sh").read_text())

    def test_heldout_without_a_patch_uses_the_base_tree(self):
        case = self._case(hidden=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")))
        result = sandbox.run_heldout(case, self.repo, self.base, None, self.root / "heldout-none",
                                     runner_cmd_builder=self._builder)
        self.assertFalse(result["ok"])
        self.assertFalse(result["hidden_ok"])

    def test_heldout_rejects_a_symlinked_candidate(self):
        patch = _actor_patch(self.root / "p3", self.base,
                             lambda tree: (tree / "escape").symlink_to("/etc/passwd"))
        case = self._case(hidden=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")))
        with self.assertRaises(ValueError):
            sandbox.run_heldout(case, self.repo, self.base, patch, self.root / "heldout-link",
                                runner_cmd_builder=self._builder)



class JudgeSandboxTests(unittest.TestCase):
    """The judge sees the packet read-only and its own scratch, and nothing else."""
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="judge-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.home = self.root / "home"
        self.tree = self.root / "packet" / "tree"
        self.home.mkdir()
        self.tree.mkdir(parents=True)
        # ``/var`` is a symlink on macOS; the sandbox reports resolved paths.
        self.home, self.tree = self.home.resolve(), self.tree.resolve()

    @staticmethod
    def _linux():
        return mock.patch.object(sandbox, "sys", types.SimpleNamespace(platform="linux"))

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
    def test_the_tree_is_readable_but_never_writable(self):
        argv, container = sandbox.judge_sandbox(self.home, self.tree, live=False)
        profile = argv[argv.index("-p") + 1]
        self.assertIsNone(container)
        self.assertIn("(deny file-write*)", profile)
        writes = [line for line in profile.splitlines() if line.startswith("(allow file-write*")]
        self.assertEqual(len(writes), 1)
        self.assertIn(str(self.home), writes[0])
        self.assertNotIn(str(self.tree), writes[0])
        reads = [line for line in profile.splitlines() if line.startswith("(allow file-read-data")]
        self.assertTrue(any(str(self.tree) in line for line in reads))

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
    def test_other_user_trees_and_temp_dirs_are_denied(self):
        argv, _ = sandbox.judge_sandbox(self.home, self.tree, live=True)
        profile = argv[argv.index("-p") + 1]
        deny = [line for line in profile.splitlines() if line.startswith("(deny file-read-data")]
        self.assertEqual(len(deny), 1)
        for forbidden in ('"/Users"', '"/Volumes"', '"/private/tmp"'):
            self.assertIn(forbidden, deny[0])

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
    def test_a_diff_only_packet_runs_without_a_readable_tree(self):
        argv, _ = sandbox.judge_sandbox(self.home, None, live=False)
        profile = argv[argv.index("-p") + 1]
        self.assertIn(str(self.home), profile)
        reads = [line for line in profile.splitlines() if line.startswith("(allow file-read-data")]
        self.assertTrue(reads)

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
    def test_an_offline_judge_denies_all_outbound_network(self):
        argv, _ = sandbox.judge_sandbox(self.home, self.tree, live=False)
        profile = argv[argv.index("-p") + 1]
        self.assertIn("(deny network-outbound)", profile)
        self.assertNotIn("(allow network-outbound", profile)

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
    def test_a_live_judge_with_a_proxy_reaches_only_that_port(self):
        argv, _ = sandbox.judge_sandbox(self.home, self.tree, live=True, proxy_port=45678)
        profile = argv[argv.index("-p") + 1]
        allowed = [line for line in profile.splitlines() if line.startswith("(allow network-outbound")]
        self.assertEqual(allowed, ['(allow network-outbound (remote ip "localhost:45678"))'])

    def test_the_linux_judge_mounts_the_tree_read_only_and_the_home_read_write(self):
        with mock.patch.dict(os.environ, {"REPLAY_OMP_IMAGE": "sha256:" + "b" * 64}, clear=True), \
                self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/docker"):
            argv, container = sandbox.judge_sandbox(self.home, self.tree, live=False)
        self.assertEqual(argv[0], "/usr/bin/docker")
        self.assertIn("--read-only", argv)
        self.assertEqual(argv[argv.index("--network") + 1], "none")
        mounts = [argv[index + 1] for index, token in enumerate(argv) if token == "-v"]
        self.assertEqual(mounts, [f"{self.home}:{self.home}:rw", f"{self.tree}:{self.tree}:ro"])
        self.assertTrue(container)

    def test_a_linux_judge_without_a_tree_mounts_only_its_home(self):
        with mock.patch.dict(os.environ, {"REPLAY_OMP_IMAGE": "sha256:" + "b" * 64}, clear=True), \
                self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/docker"):
            argv, _ = sandbox.judge_sandbox(self.home, None, live=False)
        mounts = [argv[index + 1] for index, token in enumerate(argv) if token == "-v"]
        self.assertEqual(mounts, [f"{self.home}:{self.home}:rw"])


class RestoreConfinementTests(unittest.TestCase):
    """Held-out reconstruction copies only inside the candidate tree."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="restore-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.reference = self.root / "reference"
        self.target = self.root / "target"
        (self.reference / "tests").mkdir(parents=True)
        (self.target / "tests").mkdir(parents=True)
        _write(self.reference / "tests" / "test_x.py", "reference\n")
        _write(self.target / "tests" / "test_x.py", "candidate\n")

    def test_a_confined_path_is_restored_from_the_reference(self):
        sandbox._restore(self.reference, self.target, ("tests",), what="case 'c': clean_configs")
        self.assertEqual((self.target / "tests" / "test_x.py").read_text(), "reference\n")

    def test_an_absolute_path_is_refused(self):
        node = self.root / "node"
        _write(node, "outside\n")
        with self.assertRaises(ValueError) as ctx:
            sandbox._restore(self.reference, self.target, (str(node),), what="case 'c': overlay")
        self.assertIn("relative path", str(ctx.exception))
        self.assertEqual(node.read_text(), "outside\n")

    def test_a_traversing_path_is_refused_before_anything_is_unlinked(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("survives\n")
        for hostile in ("../outside", "tests/../../outside", "./../outside"):
            with self.subTest(path=hostile):
                with self.assertRaises(ValueError) as ctx:
                    sandbox._restore(self.reference, self.target, (hostile,), what="case 'c': overlay")
                self.assertIn("relative path", str(ctx.exception))
        self.assertEqual((outside / "keep.txt").read_text(), "survives\n")

    def test_a_symlinked_directory_that_leaves_the_reference_is_refused(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "secret.py").write_text("secret\n")
        (self.reference / "link").symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaises(ValueError) as ctx:
            sandbox._restore(self.reference, self.target, ("link",), what="case 'c': overlay")
        self.assertIn("escapes", str(ctx.exception))
        self.assertFalse((self.target / "secret.py").exists())

    def test_run_heldout_reports_a_refused_path_instead_of_copying(self):
        repo, base_sha, reference_sha = _make_repo(self.root)
        base = self.root / "base"
        snapshot.unpack_commit(repo, base_sha, base)
        escape = self.root / "escape"
        _write(escape / "run_check.sh", WEAKENED_SCRIPT, 0o755)
        case = CaseSpec(
            id="case-1", route="r", kind="implementation", repo=str(repo),
            base_sha=base_sha, reference_sha=reference_sha, brief="b", brief_sha256="0" * 64,
            clean_configs=("../escape",),
            hidden=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")),
        )
        result = sandbox.run_heldout(
            case, repo, base, None, self.root / "heldout-escape",
            runner_cmd_builder=lambda _case, check: list(check.command),
        )
        self.assertFalse(result["ok"])
        self.assertIsNone(result["rc"])
        self.assertIn("relative path", result["reason"])
        self.assertEqual((escape / "run_check.sh").read_text(), WEAKENED_SCRIPT)


if __name__ == "__main__":
    unittest.main()
