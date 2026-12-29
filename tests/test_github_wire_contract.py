"""Offline Python-to-Node contract check for GitHub custody wire requests."""
import base64
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from otto.runtime.github_custody import _safe_result, build_request
from otto.runtime.receipt_aws import AwsReceiptStore
from otto.core.trusted_receipts import AttributionContext, validate_trusted_receipt


REPO = Path(__file__).resolve().parents[1]
NODE_RUNNER = r'''
const { createBrokerV1 } = await import(process.argv[2]);
const requests = JSON.parse(await new Promise((resolve) => {
  let data = ""; process.stdin.setEncoding("utf8"); process.stdin.on("data", (part) => data += part);
  process.stdin.on("end", () => resolve(data));
}));
const now = Date.parse("2026-01-02T03:04:05.000Z"), head = "a".repeat(40), baseSha = "b".repeat(40);
const role = "arn:aws:iam::111111111111:role/ExampleRole";
const session = "arn:aws:sts::111111111111:assumed-role/ExampleRole/example-instance";
const repo = "demo/project";
const policy = { app: { id: 8, slug: "example-merge", owner_id: 9, bot_id: 10, installation_ids: [12], repository_ids: [11] },
  callers: { [role]: { principal: "lead", hourly_limit: 20, quota_key: "wire-test", repositories: {
    [repo]: { repository_id: 11, account_id: 9, installation_id: 12, author_bot_id: 15,
      bases: ["main"], head_prefixes: ["task/"], merge_method: "squash", board_issues: [6],
      required_checks: [{ kind: "check_run", name: "test", source_id: 1 }] },
  } } } };
const output = [];
for (const request of requests) {
  const records = new Map(), audits = new Map();
  const state = { revision: "r1", session_arn: session, generation: 3, checked_at: now - 1000, expires_at: now + 30000,
    enabled: true, writer: "candidate", writer_epoch: 2, repository_id: 11, private_app_id: 8,
    head: request.head, base: request.base, current_epoch: 2, publication_ref_proven: true,
    writer_restriction_proven: true, independent_review_checks_proven: true, retarget_guard_proven: true,
    merge_queue_required: false, review_pull_number: 4, review_base_sha: baseSha, stacked_pr: false,
    review: { gate: "met", reviewer: "reviewer", commit: head },
    lease: { repository: repo, base: "main", owner: "lane/job", epoch: 2 }, lease_expires_at: now + 30000,
    board_issue: 6, board_commit: head,
  };
  if (request.action === "post_board_comment") {
    const { createHash } = await import("node:crypto");
    state.board_body_sha256 = createHash("sha256").update(request.body).digest("hex");
  }
  const context = {
    env: { enabled: true, writer: "candidate" }, policy,
    control: {
      async read(key) {
        if (key.includes("/generation/")) return { ...state };
        if (key.includes("/writer/")) return { ...state, repository_id: 11, writer: "candidate", writer_epoch: 2 };
        if (key.includes("/branch/")) return { ...state, repository_id: 11, base: "main", current_epoch: 2 };
        return { ...state };
      },
      async reserve(effect) { if (records.has(effect.key)) return false; records.set(effect.key, { state: "reserved" }); return true; },
      async effect(key) { return records.get(key); },
      async mark(effect, status, result) { records.set(effect.key, { state: status, result }); },
    },
    audit: { async append(key, data) { audits.set(key, data); } },
    github: { async connect() { return api; } },
  };
  const pull = { id: 13, number: 4, state: "open", draft: false, merged: false, auto_merge: null,
    user: { id: 15 }, base: { ref: "main", repo: { id: 11 }, sha: baseSha }, changed_files: 1,
    head: { ref: request.head, sha: head, repo: { id: 11 } } };
  const api = {
    async revoke() {}, async pull() { return structuredClone(pull); },
    async checks() { return { state: "success", total: 1 }; }, async verifyPullFiles() {},
    async approve() { return 25; }, async merge() { return { state: "merged", object_id: 13, merge_commit: "c".repeat(40) }; },
    async verifyAuthorHead() {}, async openPull(r) { return { state: "opened", object_id: 13, pull_number: 4, title: r.title, body: r.body }; },
    async verifyBoard() {}, async postBoardComment(_n, body) { return { state: "commented", comment_id: 17, body }; },
    async preparePublication() { return { dispose: async () => {}, apply: async () => ({ state: "published", commit: head }) }; },
  };
  const capability = ["push", "open-pull-request"].includes(request.action) ? "author" : "merge";
  const event = { version: "2.0", requestContext: { http: { method: "POST" }, authorizer: { iam: { userArn: session, accountId: "111111111111" } } }, body: JSON.stringify(request) };
  const response = await createBrokerV1(capability, { ...context, now: () => now })(event);
  const parsed = JSON.parse(response.body);
  const record = parsed.receipt ? audits.get(parsed.receipt)
    : [...audits.entries()].find(([key]) => key.endsWith("/result.json"))?.[1];
  output.push({ status: response.statusCode, response: parsed, audit: record ?? null });
}
process.stdout.write(JSON.stringify(output));
'''


class GithubWireContractTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
    def test_host_requests_round_trip_through_real_broker_and_receipts(self):
        common = dict(repository="demo/project", base="main", head="task/change", commit="a" * 40,
                      lane="lane", job="job", generation=3)
        requests = [
            build_request("push", **common, bundle=base64.b64encode(b"# v2 git bundle\n").decode()),
            build_request("open-pull-request", **common, draft=True, title="Wire test", body="Café ✓"),
            build_request("request-merge", **common, pull_number=4),
            build_request("merge", **common, pull_number=4),
            build_request("post_board_comment", **common, issue_number=6, body="Board note ✓\n"),
        ]
        with tempfile.TemporaryDirectory() as td:
            runner = Path(td) / "runner.mjs"
            runner.write_text(NODE_RUNNER, encoding="utf-8")
            broker = REPO / "deploy/aws/github_lead_broker/broker_v1.mjs"
            result = subprocess.run([shutil.which("node"), str(runner), broker.as_uri()], cwd=REPO,
                                    input=json.dumps(requests), text=True, capture_output=True, check=True)
        broker_results = json.loads(result.stdout)
        self.assertEqual(len(broker_results), len(requests))
        now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        for request, item in zip(requests, broker_results):
            with self.subTest(action=request["action"]):
                parsed = _safe_result(item["status"], item["response"])
                expected_state = {"push": "published", "open-pull-request": "opened",
                                  "request-merge": "pending", "merge": "merged",
                                  "post_board_comment": "commented"}[request["action"]]
                self.assertEqual(parsed["state"], expected_state)
                if expected_state == "pending":
                    self.assertIsNotNone(item["audit"])
                    self.assertNotIn("receipt", item["audit"])
                    continue
                self.assertIsNotNone(item["audit"])
                receipt_id = parsed["receipt"]
                encoded = json.dumps(item["audit"], separators=(",", ":")).encode()

                class S3:
                    def get_object(self, **kwargs):
                        return {"Body": io.BytesIO(encoded)}

                class DynamoDB:
                    def put_item(self, **kwargs):
                        return {}

                store = AwsReceiptStore(s3=S3(), dynamodb=DynamoDB(), bucket="test", prefix="v1/", table="test")
                content_value = {
                    "published": lambda: request["commit"],
                    "opened": lambda: json.dumps([request["title"], request["body"]], ensure_ascii=False, separators=(",", ":")),
                    "merged": lambda: "c" * 40,
                    "commented": lambda: request["body"],
                }[expected_state]()
                content = content_value.encode("utf-8")
                # Resolve expected identity from the test controller and provider,
                # independently of the fields supplied in the receipt.
                target, object_id = {
                    "published": ("refs/heads/task/change", common["commit"]),
                    "opened": ("pulls/4", "13"), "merged": ("pulls/4", "13"),
                    "commented": ("issues/6", "17"),
                }[expected_state]
                expected = AttributionContext(
                    principal="arn:aws:sts::111111111111:assumed-role/ExampleRole/example-instance",
                    role="lead", job_id=common["job"], generation=common["generation"],
                    operation=request["action"], repository_id=11, target=target, github_object_id=object_id)
                verified = validate_trusted_receipt(store, receipt_id, expected=expected, content=content,
                                                    now=now, max_age=timedelta(minutes=5))
                self.assertEqual(verified.receipt_id, receipt_id)


if __name__ == "__main__":
    unittest.main()
