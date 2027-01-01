import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import test from "node:test";
import { gitHubConnector } from "./github_v1.mjs";

const now = Date.parse("2026-01-02T03:04:05Z");
const head = "a".repeat(40);
const token = `ghs_${"s".repeat(32)}`;
const expires = new Date(now + 3_600_000).toISOString();
const keys = generateKeyPairSync("rsa", { modulusLength: 2048 });
const repo = { id: 11, owner: { id: 9 }, full_name: "demo/project" };
const pin = { repository_id: 11, account_id: 9, installation_id: 12 };
const app = { id: 8, slug: "example-merge", owner_id: 9, bot_id: 10, installation_ids: [12], repository_ids: [11] };
const request = { action: "merge", repository: "demo/project", pull_number: 4, commit: head };
const required = [{ kind: "check_run", name: "build", source_id: 42 }, { kind: "status", name: "lint", source_id: 43 }];

function fixture(patch = {}) {
  const run = { id: 1, name: "build", app: { id: 42 }, status: "completed", conclusion: "success", head_sha: head };
  const status = { id: 2, context: "lint", creator: { id: 43 }, state: "success" };
  let revokes = 0;
  const fetch = async (target, options) => {
    const path = new URL(target).pathname;
    let value;
    switch (path) {
      case "/app": value = { id: 8, slug: app.slug, owner: { id: 9 }, public: false }; break;
      case "/app/installations": value = [{ id: 12, app_id: 8, account: { id: 9 }, repository_selection: "selected", suspended_at: null }]; break;
      case "/app/installations/12/access_tokens": {
        const body = JSON.parse(options.body);
        value = { token, expires_at: expires, repository_selection: "selected", permissions: body.permissions,
          ...(body.repository_ids ? { repositories: [repo] } : {}) }; break;
      }
      case "/installation/repositories": value = { total_count: 1, repositories: [repo] }; break;
      case "/installation/token":
        revokes++;
        return (patch.revokeFails && revokes === 2 || patch.revokeFailAt === revokes) ? new Response(null, { status: 500 }) : new Response(null, { status: 204 });
      case "/repos/demo/project": value = patch.badRepo ? { ...repo, id: 99 } : repo; break;
      case "/users/example-merge%5Bbot%5D": value = { id: 10, type: "Bot", login: "example-merge[bot]" }; break;
      case `/repos/demo/project/commits/${head}/check-runs`: value = { total_count: (patch.runs ?? [run]).length, check_runs: patch.runs ?? [run] }; break;
      case `/repos/demo/project/commits/${head}/check-suites`: value = { total_count: 0, check_suites: [] }; break;
      case `/repos/demo/project/commits/${head}/status`: value = { sha: patch.statusSha ?? head, total_count: (patch.statuses ?? [status]).length, statuses: patch.statuses ?? [status] }; break;
      case "/repos/demo/project/pulls/4": value = { number: 4, merged: patch.merged ?? false, base: { repo: { id: 11 } }, head: { sha: head } }; break;
      case "/repos/demo/project/pulls/4/reviews": value = patch.reviews ?? []; break;
      default: throw new Error(`unexpected path ${path}`);
    }
    return Response.json(value);
  };
  return gitHubConnector({ now: () => now, fetch, readSigningKey: async () =>
    JSON.stringify({ app_id: 8, private_key: keys.privateKey.export({ type: "pkcs1", format: "pem" }) }) });
}
const connect = (patch) => fixture(patch).connect(app, pin, request, "merge");

test("adapter independently checks every required name, source, and combined status SHA", async () => {
  const good = await connect();
  assert.deepEqual(await good.checks(head, required), { state: "success", total: 2 });
  await good.revoke();
  for (const patch of [
    { runs: [] },
    { runs: [{ id: 1, name: "build", app: { id: 99 }, status: "completed", conclusion: "success", head_sha: head }] },
    { statuses: [{ id: 2, context: "lint", creator: { id: 99 }, state: "success" }] },
  ]) {
    const api = await connect(patch);
    assert.equal((await api.checks(head, required)).state, "pending");
    await api.revoke();
  }
  const wrongSha = await connect({ statusSha: "b".repeat(40) });
  await assert.rejects(wrongSha.checks(head, required), { code: "incomplete-github-evidence" });
  await assert.rejects(wrongSha.checks(head, []), { code: "checks-policy-unavailable" });
  await wrongSha.revoke();
});

test("an approval is observed independently of merge acknowledgement", async () => {
  for (const [merged, state, expected] of [[false, "APPROVED", "approved"], [false, "DISMISSED", "dismissed"],
    [true, "APPROVED", "merged"], [false, "PENDING", false]]) {
    const api = await connect({ merged, reviews: [{ id: 7, user: { id: 10 }, commit_id: head, state }] });
    assert.equal(await api.observe(request), expected);
    await api.revoke();
  }
  const noApproval = await connect({ reviews: [{ id: 7, user: { id: 99 }, commit_id: head, state: "APPROVED" }] });
  assert.equal(await noApproval.observe(request), false);
  await noApproval.revoke();
});

test("revocation failure carries only expiry and a sanitized error", async () => {
  const api = await connect({ revokeFails: true });
  assert.equal(api.grant_expires_at, expires);
  await assert.rejects(api.revoke(), (error) => error.code === "grant-revocation-unconfirmed"
    && error.grant_expires_at === expires && !String(error.stack).includes(token));
});

// Exercise the broker boundary as well as the concrete adapter. Trusted controls
// and the API are separate inputs so stale or incomplete evidence is refused.
const { createBrokerV1 } = await import("./broker_v1.mjs");
const base = "b".repeat(40);
const role = "arn:aws:iam::111111111111:role/ExampleRole";
const session = "arn:aws:sts::111111111111:assumed-role/ExampleRole/otto-pin-job-3";
const pinRequest = { schema: 1, action: "merge", repository: "demo/project", base: "main", head: "chore/otto-pin-bump",
  commit: head, lane: "pin-bump", job: "job", generation: 3, pull_number: 4 };
function brokerFixture() {
  const row = { revision: "one", checked_at: now - 1000, expires_at: now + 30_000,
    session_arn: session, generation: 3, enabled: true, writer: "candidate", writer_epoch: 2,
    repository_id: 11, private_app_id: 8, head: pinRequest.head, base: "main", current_epoch: 2,
    publication_ref_proven: true, writer_restriction_proven: true, independent_review_checks_proven: true,
    retarget_guard_proven: true, merge_queue_required: false, review_pull_number: 4, review_base_sha: base, stacked_pr: false,
    pin_changes_proven: true, pin_changes_commit: head, pin_changes_base_sha: base,
    review: { gate: "met", reviewer: "reviewer", commit: head },
    lease: { repository: "demo/project", base: "main", owner: "pin-bump/job", epoch: 2 }, lease_expires_at: now + 30_000 };
  const policy = { app, callers: { [role]: { principal: "pin-merge", hourly_limit: 5, quota_key: "team", repositories: {
    "demo/project": { ...pin, author_bot_id: 15, bases: ["main"], head_prefixes: ["chore/"], merge_method: "squash", required_checks: required },
  } } } };
  const pull = { id: 13, number: 4, state: "open", draft: false, merged: false, auto_merge: null,
    user: { id: 15 }, base: { ref: "main", repo: { id: 11 }, sha: base }, changed_files: 1,
    head: { ref: pinRequest.head, sha: head, repo: { id: 11 } } };
  const actions = [];
  const api = { async pull() { return structuredClone(pull); }, async verifyPullFiles() {},
    async checks(commit, policyChecks) { assert.equal(commit, head); assert.deepEqual(policyChecks, required); return { state: "success", total: 2 }; },
    async approve() { actions.push("approve"); return 25; }, async merge() { actions.push("merge"); return { state: "merged", object_id: 13, merge_commit: "c".repeat(40) }; },
    async revoke() {}, async observe() { return false; } };
  const records = new Map();
  const control = { async read() { return structuredClone(row); }, async effect(key) { return records.get(key); },
    async reserve(effect) { records.set(effect.key, { input_digest: effect.input_digest }); return true; },
    async mark(effect, state, result) { records.set(effect.key, { input_digest: effect.input_digest, state, result }); } };
  const run = async (request = pinRequest) => {
    const handler = createBrokerV1("merge", { env: { enabled: true, writer: "candidate" }, policy, control,
      audit: { async append() {} }, github: { async connect() { return api; } }, now: () => now });
    return JSON.parse((await handler({ version: "2.0", requestContext: { http: { method: "POST" },
      authorizer: { iam: { userArn: session, accountId: "111111111111" } } }, body: JSON.stringify(request) })).body);
  };
  return { row, policy, pull, actions, api, run };
}

test("merge refuses missing or changed base, unsupported stacks, and stale pin proof", async () => {
  for (const change of [
    ({ row }) => { delete row.review_base_sha; },
    ({ pull }) => { delete pull.base.sha; },
    ({ pull }) => { pull.base.sha = "d".repeat(40); },
    ({ row }) => { row.stacked_pr = true; },
    ({ row }) => { row.pin_changes_base_sha = "d".repeat(40); },
    ({ policy }) => { delete policy.callers[role].repositories["demo/project"].required_checks; },
  ]) {
    const ctx = brokerFixture(); change(ctx);
    assert.equal((await ctx.run()).ok, false);
    assert.deepEqual(ctx.actions, []);
  }
  const valid = brokerFixture();
  assert.equal((await valid.run()).state, "merged");
  assert.deepEqual(valid.actions, ["approve", "merge"]);
});

test("request-merge remains a pending intent without approval or merge", async () => {
  const ctx = brokerFixture();
  const result = await ctx.run({ ...pinRequest, action: "request-merge" });
  assert.equal(result.state, "pending");
  assert.equal(result.receipt, null);
  assert.deepEqual(ctx.actions, []);
});


test("base movement during preflight fences the write", async () => {
  const ctx = brokerFixture();
  let reads = 0;
  ctx.api.pull = async () => {
    const result = structuredClone(ctx.pull);
    if (++reads === 2) result.base.sha = "d".repeat(40);
    return result;
  };
  const result = await ctx.run();
  assert.equal(result.error, "pull-request-moved");
  assert.deepEqual(ctx.actions, []);
});


test("connect cleanup surfaces sanitized revocation failures with expiry", async () => {
  for (const patch of [{ revokeFailAt: 1 }, { badRepo: true, revokeFailAt: 2 }]) {
    await assert.rejects(connect(patch), (error) => error.code === "grant-revocation-unconfirmed"
      && error.grant_expires_at === expires && !String(error.stack).includes(token));
  }
});
