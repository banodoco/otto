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
from otto.calibration.proxy import AllowlistProxy, UnixAllowlistProxy, split_host_port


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


def _hermetic_models_yml(root: Path) -> str:
    """A host catalog that resolves every modal arm to a fixture endpoint.

    A modal arm refuses to run until an endpoint resolves, and the resolution
    order ends at the host's ``~/.omp/agent/models.yml`` -- which a CI runner
    does not have. Pinning a catalog of our own keeps these tests independent of
    the developer's machine instead of silently skipping the modal arms.
    """
    catalog = {
        spec.yml_provider: {"baseUrl": f"https://otto-cal-fixture-{arm}.modal.direct/v1"}
        for arm, spec in providers.ARMS.items() if spec.auth == "modal"
    }
    path = Path(root) / "models.yml"
    path.write_text(json.dumps({"providers": catalog}, indent=2), encoding="utf-8")
    return str(path)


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

# The hidden check the worker-replay corpus declares: it grades the *tree*, and the
# tree only reads as correct once the reference's writable file is applied. It
# reports JUnit XML, so a red run has a failing case point at rather than a crash.
HIDDEN_CHECK = """#!/bin/sh
report="$OTTO_CALIBRATION_REPORT"
mkdir -p "$(dirname "$report")"
if grep -q 'VALUE = 2' app.py; then rc=0; mark=''; else rc=1; mark='<failure/>'; fi
printf '%s' '<testsuite><testcase classname="t" name="test_value">'"$mark"'</testcase></testsuite>' > "$report"
exit $rc
"""

# The case's visible check: green on the pristine base, which is exactly why a
# control built on it can never go red.
VISIBLE_CHECK = """#!/bin/sh
report="$OTTO_CALIBRATION_REPORT"
mkdir -p "$(dirname "$report")"
if grep -q 'VALUE = 1' app.py; then rc=0; mark=''; else rc=1; mark='<failure/>'; fi
printf '%s' '<testsuite><testcase classname="t" name="test_untouched">'"$mark"'</testcase></testsuite>' > "$report"
exit $rc
"""


def _make_hidden_repo(root: Path) -> tuple[Path, str, str]:
    """A repo whose red/green boundary is the reference's overlay, not its visible check.

    On the pristine base the visible check passes. The hidden check fails only once
    the reference's ``tests/`` overlay is dropped on top, and passes once the
    reference's ``app.py`` is there as well -- the worker-replay corpus shape.
    """
    repo = root / "origin"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _write(repo / "app.py", "VALUE = 1\n")
    _write(repo / "run_visible.sh", VISIBLE_CHECK, 0o755)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")
    _write(repo / "app.py", "VALUE = 2\n")
    _write(repo / "tests" / "check_app.sh", HIDDEN_CHECK, 0o755)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "reference")
    return repo, base_sha, _git(repo, "rev-parse", "HEAD")


def _check_sandbox_available() -> bool:
    """Whether this host can run an offline check at all: bwrap, or sandbox-exec."""
    if sys.platform == "darwin":
        return Path("/usr/bin/sandbox-exec").is_file()
    if sys.platform == "linux":
        return bool(shutil.which("bwrap") or os.environ.get("REPLAY_TEST_IMAGE"))
    return False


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
            ("kimi", "astra", "deepseek", "deepseek-flash", "haiku", "sonnet", "opus",
             "helium", "neon", "qwen4", "qwen"),
        )
        for arm in providers.SUPPORTED:
            self.assertEqual(providers.arm_spec(arm).name, arm)

    def test_an_unpriced_arm_is_none_rather_than_free(self):
        """Kimi has no declared price: unknown, never ``$0.00``."""
        self.assertIsNone(providers.arm_spec("kimi").cost)
        self.assertIsNone(providers.estimate_cost("kimi", {"input": 1_000_000}))
        self.assertIsNone(
            providers.estimate_cost_for_selector(
                "modal-kimi/moonshotai/Kimi-K3.1-Pro", {"input": 1}))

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


class SelectorLookupTests(unittest.TestCase):
    """A reviewer names a route; the arm table is what knows how to serve it."""

    def test_a_selector_resolves_to_the_arm_that_serves_it(self):
        self.assertEqual(providers.arm_for_selector("aws/us.anthropic.claude-opus-5-5"), "opus")
        self.assertEqual(providers.arm_for_selector("gcp-native/gemini-helium"), "helium")
        self.assertEqual(
            providers.arm_for_selector("modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"),
            "deepseek")

    def test_neither_a_provider_alone_nor_a_stranger_resolves(self):
        self.assertIsNone(providers.arm_for_selector("aws"))
        self.assertIsNone(providers.arm_for_selector(""))
        self.assertIsNone(providers.arm_for_selector("local/mystery"))

    def test_every_declared_arm_round_trips_through_its_own_selector(self):
        for name, spec in providers.ARMS.items():
            with self.subTest(arm=name):
                self.assertEqual(providers.arm_for_selector(f"{spec.provider}/{spec.model}"), name)
        self.assertIn("arm_for_selector", providers.__all__)


class ModelsCatalogTests(unittest.TestCase):
    """OMP 17.4.0 writes ``models.yml`` as JSON; the 2-space YAML still resolves."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="catalog-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def _catalog(self, text: str):
        path = self.root / "models.yml"
        path.write_text(text, encoding="utf-8")
        return mock.patch.dict(os.environ, {"REPLAY_MODELS_YML": str(path)}, clear=True)

    def test_the_json_catalog_omp_writes_resolves_a_modal_endpoint(self):
        url = "https://peteromallet--ep-deepseek-v4-1-flash-server.us-west.modal.direct/v1"
        catalog = json.dumps({"providers": {
            "modal-deepseek-nf": {"baseUrl": url, "api": "openai-completions"}}})
        with self._catalog(catalog):
            self.assertEqual(providers._yml_base_url("modal-deepseek-nf"), url)
            self.assertEqual(providers._base_url("deepseek"), url)
            self.assertEqual(providers.provider_host("deepseek"),
                             "peteromallet--ep-deepseek-v4-1-flash-server.us-west.modal.direct")

    def test_the_yaml_catalog_of_earlier_releases_still_resolves(self):
        url = "https://peteromallet--ep-kimi-k3-1-pro-server.us-west.modal.direct/v1"
        catalog = f"providers:\n  modal-kimi:\n    baseUrl: {url}\n    api: openai-completions\n"
        with self._catalog(catalog):
            self.assertEqual(providers._yml_base_url("modal-kimi"), url)
            self.assertEqual(providers._base_url("kimi"), url)

    def test_a_catalog_that_names_another_provider_yields_nothing_for_this_one(self):
        catalog = json.dumps({"providers": {
            "aws": {"baseUrl": "https://bedrock-runtime.us-east-1.amazonaws.com"}}})
        with self._catalog(catalog):
            self.assertEqual(providers._yml_base_url("modal-deepseek-nf"), "")
            self.assertEqual(providers._yml_block("modal-deepseek-nf"), "")

    def test_a_catalog_that_is_not_there_is_empty_rather_than_an_error(self):
        missing = {"REPLAY_MODELS_YML": str(self.root / "absent.yml")}
        with mock.patch.dict(os.environ, missing, clear=True):
            self.assertEqual(providers._yml_base_url("modal-deepseek-nf"), "")

    def test_a_modal_arm_with_no_resolvable_endpoint_still_fails_closed(self):
        with self._catalog(json.dumps({"providers": {}})):
            with self.assertRaises(ValueError) as ctx:
                providers._base_url("deepseek")
        self.assertIn("REPLAY_DEEPSEEK_URL", str(ctx.exception))


class CostTests(unittest.TestCase):
    def test_unknown_pricing_is_none_never_zero(self):
        tokens = {"input": 1_000_000, "output": 1_000_000, "cacheRead": 0, "cacheWrite": 0}
        for arm in ("kimi", "astra", "qwen"):
            self.assertIsNone(providers.estimate_cost(arm, tokens))

    def test_known_pricing_is_computed(self):
        tokens = {"input": 1_000_000, "output": 1_000_000, "cacheRead": 1_000_000, "cacheWrite": 0}
        self.assertAlmostEqual(providers.estimate_cost("deepseek", tokens), 1.255)
        self.assertAlmostEqual(providers.estimate_cost("sonnet", tokens), 12.2)
        self.assertAlmostEqual(providers.estimate_cost("haiku", tokens), 0.61)
        self.assertAlmostEqual(providers.estimate_cost("opus", tokens), 24.4)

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

    def _host_dir(self) -> Path:
        root = Path(tempfile.mkdtemp(prefix="host-creds-test-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        return root

    def test_a_modal_arm_reads_the_hosts_omp_secret_helper(self):
        root = self._host_dir()
        helper = root / "omp-secret"
        _write(helper, "#!/bin/sh\nprintf '%s' host-modal-key\n", 0o755)
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", helper), \
                mock.patch.object(providers, "MODAL_KEY", root / "modal-key.py"):
            self.assertEqual(providers.credential("deepseek"), "host-modal-key")

    def test_a_modal_arm_reads_the_local_modal_key_helper_when_there_is_no_omp_secret(self):
        root = self._host_dir()
        key = root / "modal-key.py"
        _write(key, "print('local-modal-key')\n")
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", root / "omp-secret"), \
                mock.patch.object(providers, "MODAL_KEY", key):
            self.assertEqual(providers.credential("kimi"), "local-modal-key")

    def test_an_exported_modal_key_wins_over_the_host_helper(self):
        root = self._host_dir()
        helper = root / "omp-secret"
        _write(helper, "#!/bin/sh\nprintf '%s' host-modal-key\n", 0o755)
        with mock.patch.dict(os.environ, {"REPLAY_MODAL_API_KEY": "exported-key"}, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", helper):
            self.assertEqual(providers.credential("deepseek"), "exported-key")

    def test_no_exported_key_and_no_helper_fails_closed(self):
        root = self._host_dir()
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", root / "omp-secret"), \
                mock.patch.object(providers, "MODAL_KEY", root / "modal-key.py"):
            with self.assertRaises(RuntimeError) as ctx:
                providers.credential("qwen4")
            self.assertIn("REPLAY_MODAL_API_KEY", str(ctx.exception))

    def test_an_ec2_host_with_a_secret_helper_signs_bedrock_with_its_instance_role(self):
        root = self._host_dir()
        helper = root / "omp-secret"
        _write(helper, "#!/bin/sh\nprintf '%s' unused\n", 0o755)
        env = {"AWS_REGION": "us-east-1"}
        creds = {"AWS_ACCESS_KEY_ID": "ASIA1", "AWS_SECRET_ACCESS_KEY": "shh",
                 "AWS_SESSION_TOKEN": "session"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", helper), \
                mock.patch.object(providers, "_fetch_imds_credentials",
                                  return_value=dict(creds)):
            self.assertEqual(providers.credential("haiku"), "sigv4")
            forwarded = providers._aws_forward()
        # The instance role is fetched in this supervisor and handed over as an
        # ordinary credential, so the sandbox never dials the metadata endpoint.
        self.assertEqual(forwarded["AWS_EC2_METADATA_DISABLED"], "true")
        self.assertEqual(forwarded["AWS_ACCESS_KEY_ID"], "ASIA1")
        self.assertEqual(forwarded["AWS_SESSION_TOKEN"], "session")

    def test_static_keys_disable_the_metadata_service(self):
        env = {"AWS_ACCESS_KEY_ID": "AKIA", "AWS_SECRET_ACCESS_KEY": "shh", "AWS_REGION": "us-east-1"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(providers, "OMP_SECRET", Path("/nonexistent/omp-secret")):
            self.assertEqual(providers.credential("haiku"), "sigv4")
            self.assertEqual(providers._aws_forward()["AWS_EC2_METADATA_DISABLED"], "true")

    def test_a_bearer_token_disables_the_metadata_service(self):
        env = {"REPLAY_AWS_API_KEY": "ABSK-fixture", "AWS_REGION": "us-east-1"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(providers.credential("haiku"), "ABSK-fixture")
            self.assertEqual(providers._aws_forward()["AWS_EC2_METADATA_DISABLED"], "true")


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

    def _bwrap_available(self):
        env = {k: v for k, v in os.environ.items() if k != "REPLAY_OMP_IMAGE"}
        return mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(sandbox.sys, "platform", "linux"), \
            mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/bwrap")

    def test_live_dispatch_with_bwrap_and_a_proxy_socket_bridges_the_namespace(self):
        sock = Path(tempfile.mkdtemp(prefix="bridge-sock-")) / "proxy.sock"
        self.addCleanup(shutil.rmtree, sock.parent, ignore_errors=True)
        env_patch, linux_patch, which_patch = self._bwrap_available()
        with env_patch, linux_patch, which_patch:
            argv, container = sandbox.actor_sandbox(
                Path("/tmp/home"), Path("/tmp/tree"), live=True, mode="dispatch",
                proxy_socket=sock, extra_pythonpath=(Path("/tmp/pinned"),))
        self.assertEqual(argv[0], "/usr/bin/bwrap")
        self.assertIn("--unshare-all", argv)
        self.assertNotIn("--share-net", argv, "the namespace must have no direct network")
        self.assertIsNone(container)
        bridge = str(Path(sandbox.__file__).with_name("_ns_proxy_bridge.py"))
        # The bridge is ro-bound in and then run by absolute path with ``-B``.
        self.assertIn(str(sys.executable), argv)
        self.assertEqual(argv[-5:], [sys.executable, "-B", bridge, str(sock), "--"])
        # Both the socket and the directory it lives in are mounted so the bridge
        # can dial the supervisor's proxy.
        self.assertIn(str(sock), argv)
        self.assertIn(str(sock.parent), argv)

    def test_live_dispatch_with_bwrap_but_no_proxy_socket_fails_closed(self):
        env_patch, linux_patch, which_patch = self._bwrap_available()
        with env_patch, linux_patch, which_patch:
            with self.assertRaises(RuntimeError) as ctx:
                sandbox.actor_sandbox(Path("/tmp/home"), Path("/tmp/tree"),
                                      live=True, mode="dispatch")
        self.assertIn("refusing unsandboxed --share-net", str(ctx.exception))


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


class CheckEnvironmentTests(unittest.TestCase):
    """The environment an offline check runs in, without needing a live sandbox."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="check-env-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.tree = self.root / "tree"
        self.tree.mkdir()
        self.scratch = self.root / ".sandbox"

    def test_pythonpath_names_the_tree_before_the_extra_import_roots(self):
        extra = self.root / "pinned"
        env = sandbox._check_env(self.tree, self.scratch, None, (extra,))
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep),
                         [str(self.tree), str(extra.resolve())])
        # PYTHONSAFEPATH would drop the candidate from sys.path and kill a
        # ``python3 -m unittest scripts.x`` check before it ran a test.
        self.assertNotIn("PYTHONSAFEPATH", env)

    def test_the_runner_interpreter_is_the_active_one_and_never_a_second_python(self):
        self.assertEqual(sandbox._resolve_python(["python3", "-m", "unittest", "x"], container=None),
                         [sys.executable, "-m", "unittest", "x"])
        self.assertEqual(sandbox._resolve_python(["/usr/bin/python3", "-m", "pytest"], container=None),
                         [sys.executable, "-m", "pytest"])
        self.assertEqual(sandbox._resolve_python(["/bin/sh", "-c", "python3"], container=None),
                         ["/bin/sh", "-c", "python3"])
        self.assertEqual(sandbox._resolve_python(["python3", "-m", "pytest"], container="check-1"),
                         ["python3", "-m", "pytest"])
        self.assertEqual(sandbox._resolve_python([], container=None), [])

    def test_the_interpreter_prefixes_are_deduplicated_with_the_extra_roots(self):
        roots = sandbox._interpreter_roots((Path(sys.prefix), self.tree, self.tree))
        self.assertEqual(roots[0], Path(sys.prefix).resolve())
        self.assertIn(self.tree.resolve(), roots)
        self.assertEqual(len(roots), len(set(roots)))


class LinuxCheckPrefixTests(unittest.TestCase):
    """The bwrap prefix: what a check can see, under the host's own interpreter."""

    @staticmethod
    def _linux():
        return mock.patch.object(sandbox, "sys", types.SimpleNamespace(
            platform="linux", prefix=sys.prefix, base_prefix=sys.base_prefix,
            executable=sys.executable))

    def _prefix(self, tree: Path, scratch: Path, extra: tuple[Path, ...] = ()):
        env = {k: v for k, v in os.environ.items() if k != "REPLAY_TEST_IMAGE"}
        with mock.patch.dict(os.environ, env, clear=True), self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/bwrap"):
            return sandbox._check_prefix(tree, scratch, pin=None, extra_pythonpath=extra)

    def test_the_interpreter_and_the_extra_roots_are_bound_read_only(self):
        tree, scratch = Path("/tmp/tree"), Path("/tmp/scratch")
        extra = Path("/tmp/pinned")
        prefix, container = self._prefix(tree, scratch, (extra,))
        self.assertIsNone(container)
        readonly = [(prefix[index + 1], prefix[index + 2])
                    for index, token in enumerate(prefix) if token == "--ro-bind"]
        for root in (Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(), extra.resolve()):
            self.assertIn((str(root), str(root)), readonly)
        self.assertEqual(len(readonly), len(set(readonly)))
        writable = [(prefix[index + 1], prefix[index + 2])
                    for index, token in enumerate(prefix) if token == "--bind"]
        self.assertIn((str(tree), str(tree)), writable)
        self.assertIn((str(scratch), str(scratch)), writable)
        self.assertEqual(prefix[prefix.index("--chdir") + 1], str(tree))

    def test_a_pinned_image_keeps_its_own_interpreter_and_mounts(self):
        image = "sha256:" + "b" * 64
        with mock.patch.dict(os.environ, {"REPLAY_TEST_IMAGE": image}, clear=True), \
                self._linux(), \
                mock.patch.object(sandbox.shutil, "which", return_value="/usr/bin/docker"):
            argv, name = sandbox._check_prefix(Path("/tmp/tree"), Path("/tmp/scratch"), pin=image,
                                               extra_pythonpath=(Path("/tmp/pinned"),))
        self.assertTrue(name)
        self.assertNotIn("--ro-bind", argv)
        self.assertEqual(argv[argv.index("--entrypoint=") + 1], image)


@unittest.skipUnless(_check_sandbox_available(), "no offline-check sandbox on this host")
class CheckInterpreterTests(unittest.TestCase):
    """A python check must run under this interpreter, with the tree importable."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="check-python-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.tree = self.root / "tree"
        _write(self.tree / "local_pkg.py", "WHERE = 'tree'\n")
        _write(self.tree / "scripts" / "test_local.py",
               "import unittest\n\n\nclass Local(unittest.TestCase):\n"
               "    def test_it_runs(self):\n        self.assertTrue(True)\n")
        # ``scripts`` is a real package: a bare directory would resolve as a
        # namespace portion, and a same-named package installed in the
        # interpreter's own site-packages would then shadow the tree.
        _write(self.tree / "scripts" / "__init__.py", "")
        self.pinned = self.root / "pinned"
        _write(self.pinned / "pinned_dep.py", "WHERE = 'pinned'\n")
        self.log = self.root / "logs" / "check.log"

    def test_a_python_check_runs_under_the_active_interpreter(self):
        result = sandbox.run_isolated_check(
            self.tree, ["python3", "-c", "import sys; print(sys.executable)"], self.log)
        output = Path(result["log_path"]).read_text()
        self.assertEqual(result["rc"], 0, output)
        self.assertEqual(result["command"][0], sys.executable)
        # The log is redacted of the home directory, so compare on the same terms.
        printed = output.strip().splitlines()[-1]
        self.assertEqual(printed.replace("<" + Path.home().name + ">", str(Path.home())),
                         sys.executable)

    def test_a_module_style_runner_imports_the_candidate_tree(self):
        """The exact failure PYTHONSAFEPATH caused: ``python3 -m unittest scripts.…``."""
        result = sandbox.run_isolated_check(
            self.tree, ["python3", "-m", "unittest", "scripts.test_local"], self.log)
        output = Path(result["log_path"]).read_text()
        self.assertEqual(result["rc"], 0, output)
        self.assertIn("OK", output)

    def test_the_extra_import_roots_reach_pythonpath_and_are_readable(self):
        command = ["python3", "-c",
                   "import local_pkg, pinned_dep; print(local_pkg.WHERE, pinned_dep.WHERE)"]
        pinned = sandbox.run_isolated_check(self.tree, command, self.log,
                                            extra_pythonpath=(self.pinned,))
        self.assertEqual(pinned["rc"], 0, Path(pinned["log_path"]).read_text())
        self.assertIn("tree pinned", Path(pinned["log_path"]).read_text())
        bare = sandbox.run_isolated_check(self.tree, command, self.log)
        self.assertNotEqual(bare["rc"], 0)


@unittest.skipUnless(_check_sandbox_available(), "no offline-check sandbox on this host")
class HiddenOverlayControlsTests(unittest.TestCase):
    """A case whose red/green boundary is ``hidden`` plus the reference's overlay."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="hidden-controls-"))
        cls.repo, cls.base_sha, cls.reference_sha = _make_hidden_repo(cls.root)
        cls.base = cls.root / "base"
        snapshot.unpack_commit(cls.repo, cls.base_sha, cls.base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def _case(self, **overrides) -> CaseSpec:
        values = dict(
            id="117-R1.8", route="X", kind="implementation", repo=str(self.repo),
            base_sha=self.base_sha, reference_sha=self.reference_sha, brief="b",
            brief_sha256="0" * 64, overlay=("tests",), writable=("app.py",),
            visible=CheckSpec(runner="sh", command=("/bin/sh", "run_visible.sh")),
            hidden=CheckSpec(runner="sh", command=("/bin/sh", "tests/check_app.sh")),
        )
        values.update(overrides)
        return CaseSpec(**values)

    @staticmethod
    def _builder(case, check):
        return list(check.command)

    def _run(self, case: CaseSpec, name: str) -> dict:
        return sandbox.run_controls(case, self.repo, self.base, self.root / name,
                                    runner_cmd_builder=self._builder)

    def test_the_hidden_check_is_proved_red_on_the_overlay_and_green_on_the_writable(self):
        result = self._run(self._case(), "run")
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["mode"], "hidden")
        self.assertTrue(result["visible_ok"])
        self.assertEqual(result["red_rc"], 1)
        self.assertEqual(result["red_failing_cases"], ["t::test_value"])
        self.assertEqual(result["green_rc"], 0)
        self.assertEqual(result["green_failing_cases"], [])
        # One tree carried both halves: the reference's overlay, then its writable
        # file, which is what changed the hidden check's verdict.
        tree = self.root / "run" / "controls"
        self.assertTrue((tree / "tests" / "check_app.sh").is_file())
        self.assertIn("VALUE = 2", (tree / "app.py").read_text())

    def test_a_base_that_is_already_unhealthy_fails_before_any_hidden_run(self):
        case = self._case(visible=CheckSpec(runner="sh", command=("/bin/sh", "-c", "exit 7")))
        result = self._run(case, "controls-sick-base")
        self.assertFalse(result["ok"])
        self.assertFalse(result["visible_ok"])
        self.assertIsNone(result["red_rc"])
        self.assertEqual(result["reason"], "the visible check does not pass on the pristine base")

    def test_a_hidden_check_that_never_fails_is_refused(self):
        case = self._case(hidden=CheckSpec(runner="sh", command=("/bin/sh", "-c", "exit 0")))
        result = self._run(case, "controls-always-green")
        self.assertFalse(result["ok"])
        self.assertIsNone(result["green_rc"])
        self.assertIn("did not fail on the base plus the reference overlay", result["reason"])

    def test_a_hidden_check_that_never_passes_is_refused(self):
        """Without the reference's writable files the case has no green side."""
        result = self._run(self._case(writable=()), "controls-no-writable")
        self.assertFalse(result["ok"])
        self.assertEqual(result["red_failing_cases"], ["t::test_value"])
        self.assertEqual(result["green_rc"], 1)
        self.assertIn("writable", result["reason"])

    def test_a_case_without_an_overlay_keeps_the_visible_flow(self):
        result = self._run(self._case(overlay=()), "controls-visible-flow")
        self.assertEqual(result["mode"], "visible")
        # The visible check is green on the pristine base, so the control refuses it.
        self.assertFalse(result["ok"])
        self.assertIn("the visible check did not fail on the pristine base", result["reason"])

    def test_a_case_without_an_overlay_still_gets_a_real_red_green_control(self):
        (self.root / "plain").mkdir()
        repo, base_sha, reference_sha = _make_repo(self.root / "plain")
        base = self.root / "plain" / "base"
        snapshot.unpack_commit(repo, base_sha, base)
        case = CaseSpec(
            id="plain", route="N", kind="implementation", repo=str(repo), base_sha=base_sha,
            reference_sha=reference_sha, brief="b", brief_sha256="0" * 64,
            clean_configs=("run_check.sh",),
            visible=CheckSpec(runner="sh", command=("/bin/sh", "run_check.sh")),
        )
        result = sandbox.run_controls(case, repo, base, self.root / "plain" / "controls",
                                      runner_cmd_builder=self._builder)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["mode"], "visible")
        self.assertEqual(result["red_failing_cases"], ["t::test_solution"])
        self.assertTrue(result["visible_ok"])

    def test_heldout_passes_the_extra_import_roots_into_the_check(self):
        pinned = self.root / "pinned"
        _write(pinned / "pinned_dep.py", "WHERE = 'pinned'\n")
        case = self._case(overlay=(), hidden=CheckSpec(
            runner="python", command=("python3", "-c", "import pinned_dep")))
        bare = sandbox.run_heldout(case, self.repo, self.base, None,
                                   self.root / "heldout-bare", runner_cmd_builder=self._builder)
        self.assertNotEqual(bare["rc"], 0)
        pinned_run = sandbox.run_heldout(
            case, self.repo, self.base, None, self.root / "heldout-pinned",
            runner_cmd_builder=self._builder, extra_pythonpath=(pinned,))
        self.assertEqual(pinned_run["rc"], 0, Path(pinned_run["log_path"]).read_text())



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



def _assistant_line(provider: str, model: str, usage: dict, *, kind: str = "message") -> str:
    """One transcript line a child session reports its own usage on."""
    return json.dumps({
        "type": kind,
        "message": {"role": "assistant", "provider": provider, "model": model,
                    "usage": usage, "content": [{"type": "text", "text": "ok"}]},
    })


class SelectorPricingTests(unittest.TestCase):
    """The observed selector, never the requested arm, is what gets priced."""

    def test_a_priced_selector_is_priced_and_everything_else_is_none(self):
        tokens = {"input": 1_000_000, "output": 1_000_000, "cacheRead": 1_000_000,
                  "cacheWrite": 0}
        self.assertAlmostEqual(
            providers.estimate_cost_for_selector(
                "modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216", tokens), 1.255)
        self.assertIsNone(providers.estimate_cost_for_selector("local/mystery", tokens))
        self.assertIsNone(providers.estimate_cost_for_selector("modal-kimi/moonshotai/Kimi-K3.1-Pro",
                                                              tokens))
        self.assertEqual(providers.estimate_cost_for_selector(
            "aws/us.anthropic.claude-haiku-5-5", {"input": 0}), 0.0)

    def test_the_selector_roster_is_the_arms_roster(self):
        for spec in providers.ARMS.values():
            selector = f"{spec.provider}/{spec.model}"
            self.assertEqual(
                providers.estimate_cost_for_selector(selector, {"input": 1_000_000}),
                providers.estimate_cost(spec.name, {"input": 1_000_000}), selector)


class SubagentUsageTests(unittest.TestCase):
    """Child spend is read out of the disposable home, never off the actor's bill."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="usage-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.home = self.root / "home"
        self.home.mkdir()

    def _child(self, name: str, *lines: str) -> Path:
        path = self.home / ".omp" / "sessions" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_no_transcript_at_all_is_a_known_zero(self):
        usage = providers.collect_subagent_usage(self.root / "absent")
        self.assertEqual(usage["sessions"], 0)
        self.assertEqual(usage["assistant_messages"], 0)
        self.assertEqual(usage["cost_usd"], 0.0)
        self.assertIs(usage["cost_known"], True)
        self.assertEqual(usage["unexpected_models"], [])
        self.assertEqual(usage["tokens"], dict.fromkeys(
            ("input", "output", "cacheRead", "cacheWrite", "reasoningTokens"), 0))

    def test_children_are_grouped_by_their_own_reported_selector_and_priced(self):
        self._child(
            "a.jsonl",
            _assistant_line("modal-deepseek-nf", "deepseek-ai/DeepSeek-V4.1-1216",
                            {"input": 1_000_000, "output": 1_000_000, "cacheRead": 0}),
            _assistant_line("modal-deepseek-nf", "deepseek-ai/DeepSeek-V4.1-1216",
                            {"input": 0, "output": 0, "reasoningTokens": 7}),
        )
        self._child("b.jsonl", _assistant_line(
            "aws", "us.anthropic.claude-haiku-5-5", {"input": 1_000_000}))
        usage = providers.collect_subagent_usage(
            self.home,
            allowed_selectors={"modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216",
                               "aws/us.anthropic.claude-haiku-5-5"})
        self.assertEqual(usage["sessions"], 2)
        self.assertEqual(usage["assistant_messages"], 3)
        self.assertEqual(usage["tokens"]["reasoningTokens"], 7)
        self.assertAlmostEqual(usage["cost_usd"], 1.25 + 0.10, places=6)
        self.assertIs(usage["cost_known"], True)
        self.assertEqual(usage["unexpected_models"], [])
        self.assertEqual(
            sorted(usage["by_model"]), ["aws/us.anthropic.claude-haiku-5-5",
                                        "modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"])

    def test_one_unpriced_child_makes_the_whole_total_unknown(self):
        self._child("a.jsonl", _assistant_line(
            "modal-deepseek-nf", "deepseek-ai/DeepSeek-V4.1-1216", {"input": 1_000_000}))
        self._child("b.jsonl", _assistant_line("local", "mystery", {"input": 1_000_000}))
        usage = providers.collect_subagent_usage(self.home)
        self.assertIsNone(usage["cost_usd"], "an unpriced child is unknown, never free")
        self.assertIs(usage["cost_known"], False)
        self.assertIs(usage["by_model"]["local/mystery"]["cost_usd"], None)

    def test_a_child_outside_the_allowed_routes_is_reported(self):
        self._child("a.jsonl", _assistant_line("local", "mystery", {"input": 1}))
        usage = providers.collect_subagent_usage(
            self.home, allowed_selectors={"modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"})
        self.assertEqual(usage["unexpected_models"], ["local/mystery"])

    def test_the_parent_stream_is_never_counted_as_a_child(self):
        parent = self._child(
            "parent.jsonl",
            _assistant_line("replay-openai", "gpt-6.3-astra", {"input": 1_000_000}))
        self._child("child.jsonl", _assistant_line(
            "modal-deepseek-nf", "deepseek-ai/DeepSeek-V4.1-1216", {"input": 1_000_000}))
        usage = providers.collect_subagent_usage(self.home, parent_events_path=parent)
        self.assertEqual(usage["sessions"], 1)
        self.assertEqual(list(usage["by_model"]),
                         ["modal-deepseek-nf/deepseek-ai/DeepSeek-V4.1-1216"])

    def test_torn_and_non_assistant_lines_are_skipped_not_guessed(self):
        self._child(
            "a.jsonl",
            '{"type": "message", "message": {"role": "user"}}',
            '{"type": "message_end", "message": {"role": "assistant", "provider": "x", '
            '"model": "y"}}',
            '{"type": "message_end", "message": {"role": "assistant", "provider": "p", "model": '
            '"q", "usage": {"input": 3, "output": null}}}',
            '{"truncated": ',
            "",
        )
        usage = providers.collect_subagent_usage(self.home)
        self.assertEqual(usage["assistant_messages"], 2)
        self.assertEqual(usage["tokens"]["input"], 3)


class DelegationWiringTests(unittest.TestCase):
    """The configuration a delegating actor is handed, without running a model."""

    def test_provider_configs_merge_two_arms_of_one_provider(self):
        merged = providers.provider_configs("sonnet", "opus")
        self.assertEqual(merged.count("providers:"), 1)
        self.assertEqual(merged.count("  aws:"), 1)
        self.assertIn("us.anthropic.claude-sonnet-5-5", merged)
        self.assertIn("us.anthropic.claude-opus-5-5", merged)

    def test_a_second_provider_gets_its_own_block(self):
        with mock.patch.dict(os.environ, {"REPLAY_DEEPSEEK_URL": "https://x.modal.direct/v1"}):
            merged = providers.provider_configs("astra", "deepseek")
        self.assertEqual(merged.count("providers:"), 1)
        self.assertIn("  replay-openai:", merged)
        self.assertIn("  modal-deepseek-nf:", merged)
        self.assertIn("apiKey: REPLAY_PROVIDER_KEY", merged)

    def test_a_clashing_credential_fails_closed(self):
        with self.assertRaises(ValueError) as caught:
            providers._combine_env({"REPLAY_PROVIDER_KEY": "one"},
                                   {"REPLAY_PROVIDER_KEY": "two"})
        self.assertIn("REPLAY_PROVIDER_KEY", str(caught.exception))
        self.assertEqual(providers._combine_env({"A": "1"}, {"A": "1", "B": "2"}),
                         {"A": "1", "B": "2"})

    def test_delegation_grants_exactly_task_and_hub(self):
        tools = providers._tool_names("dispatch", False, delegating=True)
        self.assertEqual(tools, providers.DISPATCH_TOOLS + ("task", "hub"))
        self.assertEqual(providers._tool_names("dispatch", False), providers.DISPATCH_TOOLS)
        self.assertEqual(providers._tool_names("replay", False, delegating=True),
                         providers.REPLAY_TOOLS)
        self.assertEqual(providers._tool_names("dispatch", True, delegating=True),
                         providers.READONLY_TOOLS)
        self.assertEqual(providers.DELEGATION_TOOLS, ("task", "hub"))

    def test_the_subagent_brings_its_host_into_the_allowlist(self):
        self.assertEqual(providers.provider_hosts("astra"), {"api.openai.com"})
        self.assertEqual(providers.provider_hosts("astra", "haiku"),
                         {"api.openai.com", "bedrock-runtime.us-east-1.amazonaws.com"})
        self.assertEqual(providers.provider_hosts("haiku", "sonnet"),
                         {"bedrock-runtime.us-east-1.amazonaws.com"})

    def test_an_unexpected_child_route_is_terminal(self):
        clean = {"assistant_messages": 1, "model_ok": True}
        self.assertEqual(providers.integrity_status(clean), "ok")
        self.assertEqual(
            providers.integrity_status({**clean, "subagent_usage": {
                "unexpected_models": ["local/mystery"]}}),
            "identity_mismatch")
        self.assertFalse(providers.should_retry(
            {**clean, "subagent_usage": {"unexpected_models": ["local/mystery"]}},
            transient=True, tree_unchanged=True, remaining_seconds=600, retries=0))


class _ScriptedPopen:
    """A Popen stand-in that writes an OMP event stream and its children's transcripts."""
    def __init__(self, args, *, stdout=None, env=None, children=(), **_kwargs):
        self.args = list(args)
        self.pid = 4242
        self.returncode = 0
        # The stream must answer under the route the argv actually asked for.
        provider, model = self.args[self.args.index("--model") + 1].split("/", 1)
        home = Path(env["HOME"])
        _ScriptedPopen.seen.append(dict(
            args=self.args,
            env=dict(env),
            config=(home / ".omp/agent/config.yml").read_text(encoding="utf-8"),
            models=(home / ".omp/agent/models.yml").read_text(encoding="utf-8"),
        ))
        for name, lines in children:
            path = home / ".omp" / "sessions" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        stdout.write(json.dumps({
            "type": "message_end",
            "message": {"role": "assistant", "provider": provider, "model": model,
                        "stopReason": "stop", "content": [{"type": "text", "text": "done"}],
                        "usage": {"input": 1_000_000, "output": 0}},
        }) + "\n")
        stdout.flush()

    seen: list[dict] = []

    def wait(self, timeout=None):
        return self.returncode


class DelegatedTurnTests(unittest.TestCase):
    """One delegating dispatch turn, scripted: what it grants, and what it bills."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="delegated-turn-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.source = self.root / "candidate"
        self.source.mkdir()
        self.out = self.root / "out"
        _ScriptedPopen.seen = []
        catalog = mock.patch.dict(
            os.environ, {"REPLAY_MODELS_YML": _hermetic_models_yml(self.root)})
        catalog.start()
        self.addCleanup(catalog.stop)

    def _run(self, *, arm="sonnet", subagent_arm="deepseek-flash", children=(), mode="dispatch"):
        def _run(cmd, **_kwargs):
            # _verify_sandbox: the candidate tree is readable, the parent is not.
            return subprocess.CompletedProcess(cmd, 0 if "/bin/ls" in cmd else 1, "", "")

        deepseek = {"REPLAY_DEEPSEEK_FLASH_URL": "https://flash.modal.direct/v1"}
        with (
            mock.patch.object(providers._sandbox, "actor_sandbox",
                              lambda *a, **k: (["/FAKE/SANDBOX"], None)),
            mock.patch.object(providers._sandbox, "audit_cheat_commands", lambda *a, **k: []),
            mock.patch.object(providers.subprocess, "run", side_effect=_run),
            mock.patch.object(providers.subprocess, "Popen",
                              functools.partial(_ScriptedPopen, children=children)),
            mock.patch.object(providers, "credential", lambda *a, **k: "test-key"),
            mock.patch.dict(os.environ, deepseek),
        ):
            return providers.run_omp_turn(
                arm, self.source, "hi", self.out, 60, True, mode=mode,
                proxy_url="http://127.0.0.1:9", subagent_arm=subagent_arm)

    def test_a_delegated_turn_grants_task_and_hub_and_both_routes(self):
        children = (("child.jsonl", [_assistant_line(
            "modal-deepseek", "deepseek-ai/DeepSeek-V4.1-Flash-1214",
            {"input": 1_000_000, "output": 1_000_000})]),)
        audit = self._run(children=children)
        seen = _ScriptedPopen.seen[-1]
        self.assertEqual(audit["tools"], list(providers.DISPATCH_TOOLS + ("task", "hub")))
        self.assertIn("  task: modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash-1214",
                      seen["config"])
        self.assertIn("  smol: modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash-1214",
                      seen["config"])
        self.assertIn("  slow: aws/us.anthropic.claude-sonnet-5-5", seen["config"])
        self.assertIn("  aws:", seen["models"])
        self.assertIn("  modal-deepseek:", seen["models"])
        self.assertEqual(seen["args"][seen["args"].index("--smol") + 1],
                         "modal-deepseek/deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual(seen["args"][seen["args"].index("--model") + 1],
                         "aws/us.anthropic.claude-sonnet-5-5")
        self.assertEqual(sorted(audit["allowed_hosts"]),
                         ["bedrock-runtime.us-east-1.amazonaws.com", "flash.modal.direct"])

    def test_actor_and_child_spend_are_accounted_separately_and_summed(self):
        children = (("child.jsonl", [_assistant_line(
            "modal-deepseek", "deepseek-ai/DeepSeek-V4.1-Flash-1214",
            {"input": 1_000_000, "output": 1_000_000})]),)
        audit = self._run(children=children)
        self.assertAlmostEqual(audit["actor_cost_usd"], 2.0)          # sonnet: 1M in
        self.assertAlmostEqual(audit["subagent_cost_usd"], 1.25)      # flash: 1M in + 1M out
        self.assertAlmostEqual(audit["total_cost_usd"], 3.25)
        self.assertAlmostEqual(audit["estimated_cost_usd"], 3.25)
        self.assertIs(audit["cost_known"], True)
        self.assertEqual(audit["subagent_usage"]["sessions"], 1)
        self.assertEqual(audit["integrity_status"], "ok")
        self.assertIs(audit["completed"], True)
        self.assertEqual(audit["attempts"][0]["subagent_cost_usd"], 1.25)

    def test_an_unpriced_child_leaves_the_all_in_total_unknown(self):
        children = (("child.jsonl", [_assistant_line(
            "modal-kimi", "moonshotai/Kimi-K3.1-Pro", {"input": 1_000_000})]),)
        audit = self._run(arm="sonnet", subagent_arm="kimi", children=children)
        self.assertAlmostEqual(audit["actor_cost_usd"], 2.0)
        self.assertIsNone(audit["subagent_cost_usd"])
        self.assertIsNone(audit["total_cost_usd"])
        self.assertIsNone(audit["estimated_cost_usd"])
        self.assertIs(audit["cost_known"], False)

    def test_a_child_on_an_unasked_route_is_a_terminal_mismatch(self):
        children = (("child.jsonl", [_assistant_line("local", "mystery", {"input": 1})]),)
        audit = self._run(children=children)
        self.assertEqual(audit["integrity_status"], "identity_mismatch")
        self.assertEqual(audit["subagent_usage"]["unexpected_models"], ["local/mystery"])
        self.assertIs(audit["completed"], False)
        self.assertIs(audit["attempts"][0]["transient_retry"], False)

    def test_a_solo_turn_keeps_a_known_zero_child_bill(self):
        audit = self._run(subagent_arm=None)
        self.assertEqual(audit["subagent_usage"]["sessions"], 0)
        self.assertEqual(audit["subagent_cost_usd"], 0.0)
        self.assertAlmostEqual(audit["total_cost_usd"], audit["actor_cost_usd"])
        self.assertNotIn("task", audit["tools"])
        self.assertIsNone(audit["subagent_arm"])

    def test_recorded_child_files_are_the_ones_priced(self):
        """A child transcript written outside the tool grant is still evidence."""
        children = (("child.jsonl", [
            _assistant_line("modal-deepseek", "deepseek-ai/DeepSeek-V4.1-Flash-1214",
                            {"input": 2_000_000, "output": 0}),
            _assistant_line("modal-deepseek", "deepseek-ai/DeepSeek-V4.1-Flash-1214",
                            {"input": 0, "output": 1_000_000}),
        ]),)
        audit = self._run(children=children)
        self.assertEqual(audit["subagent_usage"]["assistant_messages"], 2)
        self.assertAlmostEqual(audit["subagent_cost_usd"], 0.5 + 1.0)

    def test_delegation_is_dispatch_only_and_its_arm_must_exist(self):
        with self.assertRaises(ValueError):
            providers.run_omp_turn("sonnet", self.source, "hi", self.out, 5, False,
                                   mode="replay", subagent_arm="deepseek-flash")
        with self.assertRaises(ValueError):
            providers.run_omp_turn("sonnet", self.source, "hi", self.out, 5, False,
                                   subagent_arm="gpt-9")

    def test_two_routes_needing_one_variable_with_different_values_fail_closed(self):
        with (
            mock.patch.object(providers._sandbox, "actor_sandbox",
                              lambda *a, **k: (["/FAKE/SANDBOX"], None)),
            mock.patch.object(providers.subprocess, "run",
                              side_effect=lambda cmd, **k: subprocess.CompletedProcess(
                                  cmd, 0 if "/bin/ls" in cmd else 1, "", "")),
            mock.patch.object(providers, "credential", lambda arm, **kwargs: f"key-{arm}"),
            mock.patch.dict(os.environ, {"REPLAY_DEEPSEEK_URL": "https://x.modal.direct/v1"}),
        ):
            with self.assertRaises(ValueError) as caught:
                providers.run_omp_turn("astra", self.source, "hi", self.out, 5, True,
                                       proxy_url="http://127.0.0.1:9",
                                       subagent_arm="deepseek")
        self.assertIn("REPLAY_PROVIDER_KEY", str(caught.exception))


class _ImdsResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body


class ImdsCredentialTests(unittest.TestCase):
    """The supervisor fetches the instance role so the sandbox never dials IMDS."""

    @staticmethod
    def _connection(*, token: bytes = b"IMDS-TOKEN", role: bytes = b"my-role",
                    creds: bytes = b"") -> tuple[type, list]:
        calls: list[tuple] = []

        class _Conn:
            def __init__(self, host, port, timeout=None):
                self.host, self.port, self.timeout = host, port, timeout
                self._path = ""

            def request(self, method, path, headers=None):
                self._path = path
                calls.append((method, path, dict(headers or {})))

            def getresponse(self):
                if self._path == "/latest/api/token":
                    return _ImdsResponse(token)
                if self._path == "/latest/meta-data/iam/security-credentials/":
                    return _ImdsResponse(role)
                if self._path.startswith("/latest/meta-data/iam/security-credentials/"):
                    return _ImdsResponse(creds)
                return _ImdsResponse(b"")

            def close(self):
                pass

        return _Conn, calls

    def test_imdsv2_put_token_then_the_roles_credentials(self):
        creds = json.dumps({"AccessKeyId": "ASIA1", "SecretAccessKey": "shh",
                            "Token": "session"}).encode()
        conn, calls = self._connection(creds=creds)
        with mock.patch.object(providers.http.client, "HTTPConnection", conn):
            result = providers._fetch_imds_credentials()
        self.assertEqual(result, {"AWS_ACCESS_KEY_ID": "ASIA1",
                                  "AWS_SECRET_ACCESS_KEY": "shh",
                                  "AWS_SESSION_TOKEN": "session"})
        self.assertEqual(calls[0][:2], ("PUT", "/latest/api/token"))
        self.assertEqual(calls[0][2]["X-aws-ec2-metadata-token-ttl-seconds"], "21600")
        self.assertEqual(calls[1][2]["X-aws-ec2-metadata-token"], "IMDS-TOKEN")
        self.assertTrue(calls[2][1].endswith("/my-role"))

    def test_a_host_without_imds_yields_no_credentials(self):
        def _boom(*args, **kwargs):
            raise OSError("no route to host")

        with mock.patch.object(providers.http.client, "HTTPConnection", _boom):
            self.assertEqual(providers._fetch_imds_credentials(), {})

    def test_an_empty_role_listing_is_empty(self):
        conn, _ = self._connection(role=b"")
        with mock.patch.object(providers.http.client, "HTTPConnection", conn):
            self.assertEqual(providers._fetch_imds_credentials(), {})

    def test_a_credential_document_without_keys_is_empty(self):
        conn, _ = self._connection(creds=json.dumps({"Code": "Failure"}).encode())
        with mock.patch.object(providers.http.client, "HTTPConnection", conn):
            self.assertEqual(providers._fetch_imds_credentials(), {})

    def test_a_non_json_credential_document_is_empty(self):
        conn, _ = self._connection(creds=b"not json")
        with mock.patch.object(providers.http.client, "HTTPConnection", conn):
            self.assertEqual(providers._fetch_imds_credentials(), {})


#: A minimal client: it reads the bridge's ``HTTP_PROXY`` and dials it directly,
#: ignoring ``NO_PROXY`` so the bridge itself is always the path under test.
_BRIDGE_CLIENT = (
    "import os, socket, sys\n"
    "host, port = os.environ['HTTP_PROXY'].split('//', 1)[1].split(':')\n"
    "conn = socket.create_connection((host, int(port)), timeout=10)\n"
    "conn.sendall(('GET ' + sys.argv[1] + ' HTTP/1.1\\r\\nHost: x\\r\\nConnection: close\\r\\n\\r\\n').encode())\n"
    "data = b''\n"
    "while True:\n"
    "    chunk = conn.recv(65536)\n"
    "    if not chunk:\n"
    "        break\n"
    "    data += chunk\n"
    "print(data.decode('latin-1').split('\\r\\n', 1)[0])\n"
)


class UnixAllowlistProxyBridgeTests(unittest.TestCase):
    """The bwrap egress: a Unix-socket allowlist reached through the netns bridge."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="unix-proxy-test-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "hello.txt").write_text("hello-from-server\n", encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                    directory=str(self.root))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        self.port = self.server.server_address[1]
        self.bridge = Path(proxy_module.__file__).with_name("_ns_proxy_bridge.py")
        self.client = self.root / "client.py"
        self.client.write_text(_BRIDGE_CLIENT, encoding="utf-8")
        self.sock = self.root / "sock" / "proxy.sock"
        self.denials = self.root / "proxy-denied.jsonl"

    def _request(self, target: str) -> str:
        proc = subprocess.run(
            [sys.executable, "-B", str(self.bridge), str(self.sock), "--",
             sys.executable, str(self.client), target],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout.strip()

    def _denial_records(self) -> list[dict]:
        return [json.loads(line) for line in
                self.denials.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_an_allowed_host_is_relayed_and_a_stranger_is_refused_and_logged(self):
        with UnixAllowlistProxy({f"127.0.0.1:{self.port}"}, self.denials, self.sock):
            allowed = self._request(f"http://127.0.0.1:{self.port}/hello.txt")
            refused = self._request("http://github.com/")
        self.assertEqual(allowed.split(" ")[1], "200")
        self.assertEqual(refused.split(" ")[1], "403")
        self.assertEqual([record["target"] for record in self._denial_records()],
                         ["http://github.com/"])

    def test_the_metadata_endpoint_is_refused_and_logged(self):
        with UnixAllowlistProxy({f"127.0.0.1:{self.port}"}, self.denials, self.sock):
            refused = self._request("http://169.254.169.254/latest/meta-data/")
        self.assertEqual(refused.split(" ")[1], "403")
        self.assertEqual([record["target"] for record in self._denial_records()],
                         ["http://169.254.169.254/latest/meta-data/"])

    def test_the_socket_is_created_on_enter_and_removed_on_exit(self):
        with UnixAllowlistProxy({f"127.0.0.1:{self.port}"}, self.denials, self.sock):
            self.assertTrue(self.sock.exists())
        self.assertFalse(self.sock.exists())


class ActorTurnEnvironmentTests(unittest.TestCase):
    """The environment the actor's ``bash`` inherits, without running a model."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="actor-env-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.source = self.root / "candidate"
        self.source.mkdir()
        self.pinned = self.root / "pin"
        self.pinned.mkdir()
        self.out = self.root / "out"
        _ScriptedPopen.seen = []

    def _run(self, *, extra_pythonpath=()):
        def _run(cmd, **_kwargs):
            return subprocess.CompletedProcess(cmd, 0 if "/bin/ls" in cmd else 1, "", "")

        with (
            mock.patch.object(providers._sandbox, "actor_sandbox",
                              lambda *a, **k: (["/FAKE/SANDBOX"], None)),
            mock.patch.object(providers.subprocess, "run", side_effect=_run),
            mock.patch.object(providers.subprocess, "Popen",
                              functools.partial(_ScriptedPopen, children=())),
            mock.patch.object(providers, "credential", lambda *a, **k: "test-key"),
        ):
            return providers.run_omp_turn(
                "astra", self.source, "hi", self.out, 60, True,
                proxy_url="http://127.0.0.1:9", extra_pythonpath=extra_pythonpath)

    def test_the_active_interpreter_leads_path_and_the_pin_is_on_pythonpath(self):
        self._run(extra_pythonpath=(self.pinned,))
        env = _ScriptedPopen.seen[-1]["env"]
        self.assertEqual(env["PATH"].split(os.pathsep)[0], str(Path(sys.executable).parent))
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep),
                         [str(self.source.resolve()), str(self.pinned)])

    def test_no_pin_leaves_pythonpath_pointing_at_the_candidate_alone(self):
        self._run()
        env = _ScriptedPopen.seen[-1]["env"]
        self.assertEqual(env["PYTHONPATH"].split(os.pathsep), [str(self.source.resolve())])


class LinuxBwrapDispatchTests(unittest.TestCase):
    """A live Linux dispatch gets its proxy over a Unix socket, not host loopback."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="bwrap-dispatch-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.source = self.root / "candidate"
        self.source.mkdir()
        self.out = self.root / "out"
        _ScriptedPopen.seen = []

    def _run(self) -> dict:
        captured: dict = {}

        def _sandbox(home, source, **kwargs):
            captured.update(kwargs)
            captured["sock_path"] = Path(kwargs["proxy_socket"])
            captured["sock_existed"] = Path(kwargs["proxy_socket"]).exists()
            return ["/FAKE/BWRAP"], None

        with (
            mock.patch.object(providers.sys, "platform", "linux"),
            mock.patch.dict(os.environ, {}, clear=True),
            mock.patch.object(providers._sandbox, "actor_sandbox", _sandbox),
            mock.patch.object(providers.subprocess, "run",
                              side_effect=lambda cmd, **k: subprocess.CompletedProcess(
                                  cmd, 0 if "/bin/ls" in cmd else 1, "", "")),
            mock.patch.object(providers.subprocess, "Popen",
                              functools.partial(_ScriptedPopen, children=())),
            mock.patch.object(providers, "credential", lambda *a, **k: "test-key"),
        ):
            providers.run_omp_turn("astra", self.source, "hi", self.out, 60, True)
        return captured

    def test_the_actor_is_handed_a_unix_socket_and_no_loopback_proxy_env(self):
        captured = self._run()
        self.assertIsInstance(captured["proxy_socket"], Path)
        self.assertEqual(captured["proxy_socket"].name, "proxy.sock")
        self.assertTrue(captured["sock_existed"], "the supervisor binds before the actor runs")
        env = _ScriptedPopen.seen[-1]["env"]
        self.assertNotIn("HTTP_PROXY", env, "the in-namespace bridge sets the proxy, not the supervisor")
        self.assertIsNone(captured["proxy_port"])

    def test_the_unix_proxy_is_torn_down_when_the_turn_ends(self):
        captured = self._run()
        self.assertFalse(captured["sock_path"].exists())

    def test_the_denial_log_is_written_inside_the_turn_directory(self):
        self._run()
        self.assertEqual(self.out.parent.name, self.root.name)  # sanity: out under root
        self.assertTrue((self.out / "proxy-denied.jsonl").parent.is_dir())


if __name__ == "__main__":
    unittest.main()
