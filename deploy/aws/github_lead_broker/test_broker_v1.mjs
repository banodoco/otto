import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { generateKeyPairSync, verify } from "node:crypto";
import { access, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { handler as authorHandler } from "./author_v1.mjs";
import { awsControls } from "./aws_v1.mjs";
import { createBrokerV1, sha256 } from "./broker_v1.mjs";
import { verifyCustody } from "./custody_v1.mjs";
import { gitHubConnector, verifyPaths } from "./github_v1.mjs";
import { handler as mergeHandler } from "./merge_v1.mjs";
import { prepareBundlePublication } from "./publish_v1.mjs";

const now = Date.parse("2026-01-02T03:04:05.000Z");
const head = "a".repeat(40);
const base = "b".repeat(40);
const role = "arn:aws:iam::111111111111:role/ExampleRole";
const session = "arn:aws:sts::111111111111:assumed-role/ExampleRole/example-instance";
const repository = "demo/project";
const defaultRequest = { schema: 1, action: "merge", repository, base: "main", head: "task/change",
  commit: head, lane: "lane", job: "job", generation: 3, pull_number: 4 };
const open = { ...defaultRequest, action: "open-pull-request", draft: true, title: "Change", body: "Details" };
delete open.pull_number;
const boardComment = { ...defaultRequest, action: "post_board_comment", issue_number: 6, body: "Verified role \u2713\n" };
delete boardComment.pull_number;
const policy = { app: { id: 8, slug: "example-merge", owner_id: 9, bot_id: 10, installation_ids: [12], repository_ids: [11] },
  callers: { [role]: { principal: "lead", hourly_limit: 5, quota_key: "team", repositories: {
    [repository]: { repository_id: 11, account_id: 9, installation_id: 12, author_bot_id: 15,
      required_checks: [{ kind: "check_run", name: "test", source_id: 1 }],
      bases: ["main"], head_prefixes: ["task/", "chore/"], merge_method: "squash" },
  } } } };
const controlState = {
  revision: "revision-one", session_arn: session, generation: 3, checked_at: now - 1000, expires_at: now + 30_000,
  enabled: true, writer: "candidate", writer_epoch: 2, repository_id: 11, private_app_id: 8,
  head: "task/change", base: "main", current_epoch: 2, publication_ref_proven: true,
  writer_restriction_proven: true, independent_review_checks_proven: true, retarget_guard_proven: true,
  merge_queue_required: false, review_pull_number: 4,
  review_base_sha: base, stacked_pr: false,
  review: { gate: "met", reviewer: "reviewer", commit: head },
  lease: { repository, base: "main", owner: "lane/job", epoch: 2 },
  lease_expires_at: now + 30_000,
};
const pull = { id: 13, number: 4, state: "open", draft: false, merged: false, auto_merge: null,
  user: { id: 15 }, base: { ref: "main", repo: { id: 11 }, sha: base }, changed_files: 1,
  head: { ref: "task/change", sha: head, repo: { id: 11 } } };

function event(request = defaultRequest, arn = session) {
  return { version: "2.0", requestContext: { http: { method: "POST" }, authorizer: {
    iam: { userArn: arn, accountId: "111111111111" },
  } }, body: JSON.stringify(request) };
}
const body = (result) => JSON.parse(result.body);

function fixture(capability = "merge", principal = "lead") {
  const config = structuredClone(policy);
  config.callers[role].principal = principal;
  const trace = [];
  const records = new Map();
  const audits = new Map();
  const context = {
    env: { enabled: true, writer: "candidate" }, policy: config, state: structuredClone(controlState),
    now: () => now, trace, records, audits,
    control: {
      async read(key) {
        trace.push("read");
        const type = key.split("/")[3];
        return structuredClone({ ...context.state, ...context.independent?.[type] });
      },
      async reserve(effect) {
        trace.push("reserve");
        if ((records.get(effect.key) ?? null) !== (effect.previous ?? null)) return false;
        records.set(effect.key, { state: "reserved", attempt: effect.attempt, input_digest: effect.input_digest });
        return true;
      },
      async effect(key) { return records.get(key); },
      async mark(effect, state, result) {
        trace.push(state);
        records.set(effect.key, { state, attempt: effect.attempt, result, input_digest: effect.input_digest });
      },
    },
    audit: {
      async append(key, data) {
        trace.push(key.split("/").at(-1));
        assert(!audits.has(key));
        audits.set(key, data);
      },
    },
    api: {
      async revoke() { trace.push("revoke"); },
      async pull() { trace.push("pull"); return structuredClone(pull); },
      async checks(sha) { assert.equal(sha, head); trace.push("checks"); return { state: "success", total: 3 }; },
      async verifyPullFiles() { trace.push("verify-files"); },
      async approve(_pull, sha) { assert.equal(sha, head); trace.push("approve"); return 25; },
      async merge(_pull, sha, method) {
        assert.equal(sha, head);
        assert.equal(method, "squash");
        trace.push("merge");
        return { state: "merged", object_id: 13, merge_commit: "c".repeat(40), token: "must-stay-private" };
      },
      async observe() { trace.push("observe"); return true; },
      async verifyAuthorHead() { trace.push("verify-head"); },
      async verifyBoard(number) { assert.equal(number, 6); trace.push("verify-board"); },
      async postBoardComment(number, text) {
        assert.equal(number, 6);
        assert.equal(text, boardComment.body);
        trace.push("post-comment");
        return { state: "commented", comment_id: 17, body: text };
      },
      async openPull(request) {
        trace.push("open");
        return { state: "opened", object_id: 13, pull_number: 4, title: request.title, body: request.body };
      },
      async preparePublication() {
        trace.push("prepare");
        return { dispose: async () => trace.push("dispose"), apply: async () => {
          trace.push("push"); return { state: "published", commit: head };
        } };
      },
    },
    github: {
      async connect() { trace.push("connect"); return context.api; },
    },
  };
  context.call = (input, arn) => createBrokerV1(capability, context)(event(input, arn)).then(body);
  return context;
}

const corpus = JSON.parse(await readFile(new URL("../../../tests/fixtures/github_identity.json", import.meta.url)));
for (const sample of corpus) {
  test(`custody corpus: ${sample.name}`, () => {
    assert.equal(verifyCustody(sample.principal, sample.capability, sample.repository, sample.decision).ok, sample.ok);
  });
}

test("deployed entrypoints default off", async () => {
  const enabled = process.env.BROKER_V1_ENABLED;
  delete process.env.BROKER_V1_ENABLED;
  try {
    assert.equal(body(await authorHandler(event(open))).error, "writer-disabled");
    assert.equal(body(await mergeHandler(event())).error, "writer-disabled");
  } finally {
    if (enabled !== undefined) process.env.BROKER_V1_ENABLED = enabled;
  }
});

test("only the verified role can request actions, and request evidence is rejected", async () => {
  const context = fixture();
  const forged = event();
  delete forged.requestContext.authorizer;
  assert.equal(body(await createBrokerV1("merge", context)(forged)).error, "unverified-caller");
  assert.equal((await context.call({ ...defaultRequest, authority: controlState })).error, "bad-request");
  assert.equal((await context.call({ ...defaultRequest, repository: "demo/elsewhere" })).error, "repository-not-allowed");
  assert.equal((await context.call({ ...defaultRequest, head: "refs/otto/tasks/key" })).error, "bad-request");
  assert.equal((await context.call({ ...defaultRequest, head: "release/branch" })).error, "head-not-allowed");
  assert.deepEqual(context.trace, []);
});

test("worker opens drafts only and can never merge even with green checks", async () => {
  const author = fixture("author", "worker");
  assert.equal((await author.call(defaultRequest)).error, "action-not-allowed");
  assert.equal((await author.call({ ...open, draft: false })).error, "draft-required");
  assert.deepEqual(author.trace, []);
  const result = await author.call(open);
  assert.equal(result.state, "opened");
  assert.deepEqual(result.github, { pull_number: 4 });
  assert.equal(author.audits.get(result.receipt).receipt.content_sha256, sha256(JSON.stringify([open.title, open.body])));
  assert.equal((await fixture("merge", "worker").call(defaultRequest)).error, "role-not-allowed");
});

test("a replaced host with fresh AWS credentials is refused before GitHub", async () => {
  const context = fixture();
  const old = session.replace("example-instance", "old-instance");
  assert.equal((await context.call(defaultRequest, old)).error, "stale-generation");
  assert.equal((await context.call({ ...defaultRequest, generation: 2 })).error, "stale-generation");
  context.state.checked_at = now - 60_001;
  assert.equal((await context.call(defaultRequest)).error, "missing-or-stale-evidence");
  assert.deepEqual(context.trace, Array(12).fill("read"));
});

test("queue writes an intent and never approves or merges", async () => {
  const context = fixture();
  const result = await context.call({ ...defaultRequest, action: "request-merge" });
  assert.equal(result.state, "pending");
  assert.equal(result.receipt, null);
  assert(!context.trace.includes("approve"));
  assert(!context.trace.includes("merge"));
});

test("board comments require explicit role, issue and body authorization and bind the native comment ID", async () => {
  const context = fixture("merge", "chairman");
  assert.equal((await context.call(boardComment)).error, "board-not-allowed");
  context.policy.callers[role].repositories[repository].board_issues = [6];
  assert.equal((await context.call(boardComment)).error, "board-content-not-authorized");
  context.state.board_issue = 6;
  context.state.board_commit = head;
  context.state.board_body_sha256 = sha256(boardComment.body);
  assert.equal((await context.call({ ...boardComment, body: "Different text" })).error, "board-content-not-authorized");
  assert.equal((await context.call({ ...boardComment, commit: base })).error, "board-content-not-authorized");
  assert(!context.trace.includes("connect"));
  const result = await context.call(boardComment);
  assert.equal(result.state, "commented");
  assert.deepEqual(result.github, { comment_id: 17 });
  const receipt = context.audits.get(result.receipt).receipt;
  assert.equal(receipt.principal, session);
  assert.equal(receipt.role, "chairman");
  assert.equal(receipt.target, "issues/6");
  assert.equal(receipt.operation, "post_board_comment");
  assert.equal(receipt.github_object_id, "17");
  assert.equal(receipt.content_sha256, sha256(boardComment.body));
  assert(!JSON.stringify([...context.audits.values()]).includes("Verified role"));
  assert(!context.trace.includes("approve"));
  assert(!context.trace.includes("merge"));
  assert.equal((await fixture("author", "chairman").call(boardComment)).error, "action-not-allowed");
  assert.equal((await fixture("merge", "worker").call(boardComment)).error, "role-not-allowed");
});

test("merge uses exact head twice, audited approval, bound receipt and replay deduplication", async () => {
  const context = fixture();
  const result = await context.call(defaultRequest);
  assert.equal(result.ok, true);
  assert(!JSON.stringify(result).includes("must-stay-private"));
  assert.deepEqual(context.trace.filter((item) => ["verify-files", "approve", "approval.json", "merge"].includes(item)),
    ["verify-files", "approve", "approval.json", "verify-files", "merge"]);
  const receipt = context.audits.get(result.receipt).receipt;
  assert.equal(receipt.principal, session);
  assert.equal(receipt.role, "lead");
  assert.equal(receipt.github_object_id, "13");
  assert.equal(receipt.target, "pulls/4");
  assert.equal(receipt.content_sha256, sha256("c".repeat(40)));
  assert.deepEqual(await context.call(defaultRequest), result);
  assert.equal(context.trace.filter((item) => item === "merge").length, 1);
});

test("concurrent requests reserve one exact effect and issue one mutation", async () => {
  const context = fixture();
  const outcomes = await Promise.all([context.call(), context.call()]);
  assert.equal(outcomes.filter((result) => result.ok).length, 1);
  assert.equal(outcomes.filter((result) => result.error === "reservation-refused").length, 1);
  assert.equal(context.trace.filter((item) => item === "approve").length, 1);
  assert.equal(context.trace.filter((item) => item === "merge").length, 1);
});

test("stale review, lease, pending checks, moved head and missing audit refuse the effect", async () => {
  const cases = [
    ["merge-evidence-stale", (context) => { context.state.review.commit = base; }],
    ["stale-lease-epoch", (context) => { context.state.lease.epoch -= 1; }],
    ["checks-not-green", (context) => { context.api.checks = async () => ({ state: "pending", total: 3 }); }],
    ["pull-request-held", (context) => { context.api.pull = async () => ({ ...pull, head: { ...pull.head, sha: base } }); }],
    ["broker-unavailable", (context) => { context.audit.append = async () => { throw Error("storage"); }; }],
  ];
  for (const [expected, setup] of cases) {
    const context = fixture();
    setup(context);
    assert.equal((await context.call()).error, expected);
    assert(!context.trace.includes("approve"));
    assert(!context.trace.includes("merge"));
  }
});

test("handoff after approval holds the partial effect and reconciles without replay", async () => {
  const context = fixture();
  context.api.approve = async () => {
    context.trace.push("approve");
    context.independent = { generation: { generation: 4, revision: "different-generation" } };
    return 25;
  };
  const result = await context.call();
  assert.equal(result.error, "effect-outcome-unconfirmed");
  assert(!context.trace.includes("merge"));
  assert(context.trace.includes("approval.json"));
  assert(context.trace.includes("unknown.json"));
  context.independent = undefined;
  for (const [result, message] of [["approved", /an approval/], ["dismissed", /dismissed review/], ["merged", /merged pull request/]]) {
    context.api.observe = async () => { context.trace.push("observe"); return result; };
    const replay = await context.call();
    assert.equal(replay.error, "reconciliation-required");
    assert.match(replay.message, message);
  }
  assert(!context.trace.includes("merge"));
  assert.equal(context.trace.filter((item) => item === "approve").length, 1);
  assert(context.trace.includes("observe"));
});

test("writer and branch handoffs are authoritative despite an unchanged job record", async () => {
  for (const independent of [
    { writer: { writer: "replacement", writer_epoch: 3, revision: "moved-writer" } },
    { branch: { current_epoch: 3, lease: { ...controlState.lease, epoch: 3 }, revision: "moved-lease" } },
  ]) {
    const context = fixture();
    context.api.verifyPullFiles = async () => { context.independent = independent; };
    assert.equal((await context.call()).ok, false);
    assert(!context.trace.includes("approve"));
  }
});

test("pin merge requires its exact job session, branch, signed-off diff and registered Author bot", async () => {
  const context = fixture("merge", "pin-merge");
  const input = { ...defaultRequest, lane: "pin-bump", head: "chore/otto-pin-bump" };
  const arn = session.replace("example-instance", "otto-pin-job-3");
  context.state = { ...context.state, head: input.head, session_arn: arn,
    lease: { ...context.state.lease, owner: "pin-bump/job" } };
  assert.equal((await context.call(input)).error, "pin-workflow-mismatch");
  assert.equal((await context.call(input, arn)).error, "pin-changes-unproved");
  context.state.pin_changes_proven = true;
  context.state.pin_changes_commit = head;
  context.state.pin_changes_base_sha = base;
  context.api.pull = async () => ({ ...pull, head: { ...pull.head, ref: input.head }, user: { id: 99 } });
  assert.equal((await context.call(input, arn)).error, "pull-request-held");
  assert(!context.trace.includes("approve"));
});

test("Dynamo reservation atomically checks control, reserves identity, quota and a ref lock", async () => {
  const calls = [];
  const adapter = awsControls({ db: { send: async (value) => { calls.push(value); return {}; } },
    command: (name, value) => ({ name, value }), table: "table" });
  const controls = ["job", "writer", "branch", "generation"].map((key) => ({ key, revision: "revision" }));
  const effect = { key: "effect", controls, lock_key: "ref", input_digest: "digest",
    attempt: 1, attempt_key: "attempts/1", reservation: { attempt: 1, input_digest: "digest" } };
  assert.equal(await adapter.reserve(effect, { key: "quota", limit: 1 }), true);
  const commands = calls[0].value.TransactItems;
  assert.deepEqual(commands.map((entry) => Object.keys(entry)[0]),
    [...Array(4).fill("ConditionCheck"), "Put", "Update", "Update", "Put"]);
  assert.equal(commands[6].Update.ConditionExpression, "attribute_not_exists(held_by)");
  assert.deepEqual(commands[4].Put.Item.reservation, commands[7].Put.Item.record);
  assert.equal(commands[7].Put.ConditionExpression, "attribute_not_exists(pk)");
  assert.equal(commands[7].Put.Item.pk.S, "attempts/1");
  await adapter.mark(effect, "complete", { state: "pending" });
  assert.equal(calls[1].value.TransactItems[1].Update.UpdateExpression, "REMOVE held_by, held_attempt");
  assert.match(calls[1].value.TransactItems[0].Update.ConditionExpression, /#attempt = :attempt/);
  assert.match(calls[1].value.TransactItems[1].Update.ConditionExpression, /held_attempt = :attempt/);
  const previous = { state: "released", attempt: 1, input_digest: "digest", recovery: "operator/1" };
  await adapter.reserve({ ...effect, attempt: 2, previous, recovery_key: previous.recovery,
    attempt_key: "attempts/2", reservation: { attempt: 2 } }, { key: "quota", limit: 3 });
  const retry = calls[2].value.TransactItems;
  assert.equal(retry[4].Put.ExpressionAttributeValues[":old"].N, "1");
  assert.equal(retry[4].Put.ExpressionAttributeValues[":prior"].S, "released");
  assert.equal(retry[8].ConditionCheck.Key.pk.S, "operator/1");
  assert.equal(retry[8].ConditionCheck.ExpressionAttributeValues[":absent"].S, "not-applied");
  const exhausted = awsControls({ db: { send: async () => {
    throw Object.assign(new Error(), { name: "TransactionCanceledException",
      CancellationReasons: Array.from({ length: 7 }, (_, index) => ({
        Code: index === 5 ? "ConditionalCheckFailed" : "None",
      })) });
  } }, command: (name, value) => ({ name, value }), table: "table" });
  await assert.rejects(exhausted.reserve(effect, { key: "quota", limit: 1 }), { status: 429, code: "quota-exhausted" });
});

const token = `ghs_${"s".repeat(32)}`;
const keys = generateKeyPairSync("rsa", { modulusLength: 2048 });
const repo = { id: 11, owner: { id: 9 }, full_name: repository };
const install = { id: 12, app_id: 8, account: { id: 9 }, repository_selection: "selected", suspended_at: null };

function githubFixture({ installations = [install], grant = {}, membership = [repo], files, override, board = false } = {}) {
  const paths = [];
  const fetch = async (target, options) => {
    const url = new URL(target);
    assert.equal(url.origin, "https://api.github.com");
    assert.equal(options.redirect, "error");
    paths.push([url.pathname, options.method]);
    if (["/app", "/app/installations", "/app/installations/12/access_tokens"].includes(url.pathname)) {
      const [alg, claims, signature] = options.headers.authorization.split(" ")[1].split(".");
      assert.equal(JSON.parse(Buffer.from(alg, "base64url")).alg, "RS256");
      assert.equal(JSON.parse(Buffer.from(claims, "base64url")).iss, "8");
      assert(verify("RSA-SHA256", Buffer.from(`${alg}.${claims}`), keys.publicKey, Buffer.from(signature, "base64url")));
    } else {
      assert.equal(options.headers.authorization, `Bearer ${token}`);
    }
    let value;
    switch (url.pathname) {
      case "/app": value = { id: 8, slug: "example-merge", owner: { id: 9 }, public: false }; break;
      case "/app/installations": value = installations; break;
      case "/app/installations/12/access_tokens": {
        const requested = JSON.parse(options.body);
        if (!requested.repository_ids) {
          assert.deepEqual(requested.permissions, { metadata: "read" });
          value = { token, expires_at: new Date(now + 3_600_000).toISOString(), repository_selection: "selected",
            permissions: { metadata: "read" } };
          break;
        }
        assert.deepEqual(requested.repository_ids, [11]);
        assert.deepEqual(requested.permissions, board ? { metadata: "read", issues: "write" }
          : { metadata: "read", contents: "write", pull_requests: "write", checks: "read", statuses: "read" });
        value = { token, expires_at: new Date(now + 3_600_000).toISOString(), repository_selection: "selected",
          permissions: requested.permissions, repositories: [repo], ...grant };
        break;
      }
      case "/repos/demo/project": value = repo; break;
      case "/users/example-merge%5Bbot%5D": value = { id: 10, type: "Bot", login: "example-merge[bot]" }; break;
      case "/installation/repositories": value = { total_count: membership.length, repositories: membership }; break;
      case "/installation/token": return new Response(null, { status: 204 });
      case "/repos/demo/project/pulls/4/files": value = files; break;
      case "/repos/demo/project/issues/6":
        value = { id: 21, number: 6, state: "open", repository_url: "https://api.github.com/repos/demo/project" };
        break;
      case "/repos/demo/project/issues/6/comments":
        assert.equal(options.method, "POST");
        assert.equal(JSON.parse(options.body).body, boardComment.body);
        value = { id: 17, user: { id: 10 }, body: boardComment.body,
          issue_url: "https://api.github.com/repos/demo/project/issues/6" };
        break;
      default: assert.fail(`Unexpected path ${url.pathname}`);
    }
    return Response.json(override?.(url.pathname, value) ?? value);
  };
  return { paths, connector: gitHubConnector({ now: () => now, fetch, readSigningKey: async () =>
    JSON.stringify({ app_id: 8, private_key: keys.privateKey.export({ type: "pkcs1", format: "pem" }) }) }) };
}
const connect = (fixture) => fixture.connector.connect(policy.app, policy.callers[role].repositories[repository],
  defaultRequest, "merge");

test("real RS256 signature, exact selected scope, identity drift and extra installation refusal", async () => {
  const valid = githubFixture();
  const api = await connect(valid);
  assert.equal(Object.hasOwn(api, "token"), false);
  await api.revoke();
  const unexpected = githubFixture({ installations: [install, { ...install, id: 99 }] });
  for (const visibility of [true, undefined, "false"]) {
    const invalid = githubFixture({ override: (path, value) =>
      path === "/app" ? { ...value, public: visibility } : value });
    await assert.rejects(connect(invalid), { code: "github-installation-mismatch" });
    assert(!invalid.paths.some(([path]) => path.endsWith("access_tokens")));
  }
  await assert.rejects(connect(unexpected), { code: "github-installation-mismatch" });
  assert(!unexpected.paths.some(([path]) => path.endsWith("access_tokens")));
  const extraRepo = githubFixture({ membership: [repo, { ...repo, id: 99 }] });
  await assert.rejects(connect(extraRepo), { code: "github-installation-mismatch" });
  assert.equal(extraRepo.paths.filter(([path]) => path.endsWith("access_tokens")).length, 1);
  assert.deepEqual(extraRepo.paths.at(-1), ["/installation/token", "DELETE"]);
  for (const grant of [
    { repositories: [{ ...repo, id: 99 }] }, { permissions: { contents: "write", workflows: "write" } },
    { repository_selection: "all" }, { expires_at: new Date(now - 1).toISOString() },
  ]) {
    const forged = githubFixture({ grant });
    await assert.rejects(connect(forged), (error) => error.code === "github-installation-mismatch"
      && error.message === `Verify the pinned App and select ${repository} at https://github.com/apps/example-merge/installations/new.`);
    assert.deepEqual(forged.paths.at(-1), ["/installation/token", "DELETE"]);
  }
  await assert.rejects(connect(githubFixture({ override: (path, value) => path.startsWith("/users/") ? { ...value, id: 99 } : value })),
    { code: "github-installation-mismatch" });
});

test("ambiguous or partial file lists and both sides of workflow renames are held", async () => {
  for (const files of [
    [{ filename: "ordinary.yml", status: "renamed", previous_filename: ".github/workflows/ci.yml" }],
    [{ filename: ".github/workflows/ci.yml", status: "removed" }],
    [{ filename: "later.yml", status: "renamed" }], [],
  ]) {
    const api = await connect(githubFixture({ files }));
    await assert.rejects(api.verifyPullFiles(pull), (error) => ["human-workflow-review-required", "incomplete-github-evidence"].includes(error.code));
    await api.revoke();
  }
});

test("board comment adapter mints only issues write and refuses closed or pull request targets", async () => {
  const connectBoard = (fixture) => fixture.connector.connect(policy.app,
    policy.callers[role].repositories[repository], boardComment, "merge");
  const api = await connectBoard(githubFixture({ board: true }));
  assert.equal(api.merge, undefined);
  await api.verifyBoard(6);
  assert.deepEqual(await api.postBoardComment(6, boardComment.body), { state: "commented", comment_id: 17, body: boardComment.body });
  await api.revoke();
  for (const patch of [{ state: "closed" }, { pull_request: {} }]) {
    const invalid = githubFixture({ board: true, override: (path, value) => path.endsWith("/issues/6") ? { ...value, ...patch } : value });
    const adapter = await connectBoard(invalid);
    await assert.rejects(adapter.verifyBoard(6), { code: "board-unavailable" });
    assert(!invalid.paths.some(([path]) => path.endsWith("/comments")));
    await adapter.revoke();
  }
});

test("real Git bundle publishes only exact fast-forward refs offline and rejects a transient workflow change", async () => {
  const root = await mkdtemp(join(tmpdir(), "otto-broker-v1-test-"));
  try {
    const repoDir = join(root, "repo");
    const remote = join(root, "remote.git");
    const executable = join(root, "git-test-proxy");
    const git = (...args) => execFileSync("git", args, { cwd: repoDir, stdio: ["ignore", "pipe", "pipe"] });
    await mkdir(repoDir);
    git("init", "-b", "main");
    git("config", "user.name", "Offline fixture");
    git("config", "user.email", "fixture@example.invalid");
    await writeFile(join(repoDir, "ordinary"), "base\n");
    git("add", ".");
    git("commit", "-m", "base");
    const baseSha = git("rev-parse", "HEAD").toString().trim();
    git("clone", "--bare", repoDir, remote);
    const actualGit = (await Promise.all((process.env.PATH ?? "").split(":").map(async (directory) => {
      const path = join(directory, "git");
      try { await access(path); return path; } catch { return undefined; }
    }))).find(Boolean);
    assert(actualGit);
    await writeFile(executable, `#!/bin/bash
set -eu
args=()
network=0
for argument; do
  if [[ "$argument" == https://github.com/demo/project.git ]]; then
    network=1
    argument='${remote}'
  fi
  args+=("$argument")
done
if [[ "$network" == 1 ]]; then
  [[ -n "\${GIT_CONFIG_VALUE_0:-}" ]]
  unset GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 GIT_CONFIG_COUNT
  export GIT_ALLOW_PROTOCOL=file
else
  [[ -z "\${GIT_CONFIG_VALUE_0:-}" ]]
fi
exec '${actualGit}' "\${args[@]}"
`, { mode: 0o700 });
    git("switch", "-c", "task/change");
    await writeFile(join(repoDir, "ordinary"), "change\n");
    git("commit", "-am", "change");
    const commit = git("rev-parse", "HEAD").toString().trim();
    const settings = { gitExecutable: executable, token, verifyPaths, base: baseSha, prior: null };
    const bundled = () => git("bundle", "create", "--version=2", "-", "HEAD", "^main");
    const publication = await prepareBundlePublication({ ...settings,
      intent: { repository, base: "main", head: "task/change", commit, bundle: bundled() } });
    try {
      assert.deepEqual(await publication.apply(), { state: "published", commit });
      assert.equal(git("--git-dir", remote, "rev-parse", "refs/heads/task/change").toString().trim(), commit);
    } finally { await publication.dispose(); }
    await mkdir(join(repoDir, ".github", "workflows"), { recursive: true });
    await writeFile(join(repoDir, ".github", "workflows", "ci.yml"), "name: CI\n");
    git("add", ".github");
    git("commit", "-m", "workflow change");
    git("revert", "--no-edit", "HEAD");
    const unsafe = git("rev-parse", "HEAD").toString().trim();
    await assert.rejects(prepareBundlePublication({ ...settings, prior: commit,
      intent: { repository, base: "main", head: "task/change", commit: unsafe, bundle: bundled() } }),
    { code: "human-workflow-review-required" });
  } finally { await rm(root, { force: true, recursive: true }); }
});

test("pre-write failures retry once authorized and concurrent attempts cannot duplicate a merge", async () => {
  for (const kind of ["checks", "review", "audit", "installation"]) {
    const context = fixture();
    const { api, audit, github, state } = context;
    const saved = [api.checks, audit.append, github.connect, state.review.commit];
    if (kind === "checks") api.checks = async () => ({ state: "pending", total: 3 });
    if (kind === "review") state.review.commit = base;
    if (kind === "audit") audit.append = async () => { throw Error("offline"); };
    if (kind === "installation") github.connect = async () => { throw Error("offline"); };
    assert.equal((await context.call()).ok, false);
    assert.equal([...context.records.values()][0].state, "held");
    assert(!context.trace.includes("approve"));
    [api.checks, audit.append, github.connect, state.review.commit] = saved;
    const results = await Promise.all([context.call(), context.call()]);
    assert.equal(results.filter((item) => item.state === "merged").length, 1);
    assert.equal(context.trace.filter((item) => item === "merge").length, 1);
    assert.equal(context.trace.filter((item) => item === "approve").length, 1);
    assert.equal([...context.records.values()][0].attempt, 2);
    const success = results.find((result) => result.ok);
    assert.equal(context.audits.get(success.receipt).attempt, 2);
    assert([...context.audits.keys()].some((key) => key.endsWith("/attempts/2/intent.json")));
    if (kind !== "audit") assert([...context.audits.keys()].some((key) => key.endsWith("/attempts/1/held.json")));
    assert.deepEqual(await context.call(), success);
  }
});

test("pending intents recover from lost audit and completion acknowledgements with create-only storage", async () => {
  for (const stage of ["audit", "complete"]) {
    const c = fixture();
    const { append } = c.audit;
    const { mark } = c.control;
    const intent = { ...defaultRequest, action: "request-merge" };
    if (stage === "audit") c.audit.append = async (key, data) => {
      await append(key, data);
      if (key.endsWith("/result.json")) throw Error("acknowledgement lost");
    };
    else c.control.mark = (effect, state, result) => {
      if (state === "complete") throw Error("temporarily unavailable");
      return mark(effect, state, result);
    };
    assert.equal((await c.call(intent)).ok, false);
    c.audit.append = append;
    c.control.mark = mark;
    const result = await c.call(intent);
    assert.equal(result.state, "pending");
    assert.equal(result.receipt, null);
    assert.equal([...c.audits.keys()].filter((key) => key.endsWith("/result.json")).length, 2);
    assert.deepEqual(await c.call(intent), result);
    assert(!c.trace.includes("approve") && !c.trace.includes("merge"));
  }
});

test("interrupted reservation is reconstructible without the S3 intent or comment text", async () => {
  const c = fixture("merge", "chairman");
  c.policy.callers[role].repositories[repository].board_issues = [6];
  Object.assign(c.state, { board_issue: 6, board_commit: head, board_body_sha256: sha256(boardComment.body) });
  const reserve = c.control.reserve;
  let durable;
  c.control.reserve = async (effect) => {
    await reserve(effect);
    durable = structuredClone(effect);
    throw Error("lost reservation acknowledgement");
  };
  assert.equal((await c.call(boardComment)).ok, false);
  assert.equal(c.audits.size, 0);
  assert.equal(durable.reservation.board_body_sha256, sha256(boardComment.body));
  assert.equal(durable.reservation.input_digest, durable.input_digest);
  assert.equal(durable.reservation.attempt, 1);
  assert.equal(durable.reservation.capability, "merge");
  assert.equal(durable.reservation.issue_number, 6);
  assert(!JSON.stringify(durable).includes("Verified role"));
  assert.equal((await c.call(boardComment)).error, "effect-already-reserved");
  assert(!c.trace.includes("post-comment"));
});

test("unknown results cannot repeat, only a named operator release can permit a new attempt", async () => {
  for (const stage of ["approve", "merge", "receipt", "complete"]) {
    const c = fixture();
    const append = c.audit.append;
    const mark = c.control.mark;
    if (stage === "approve" || stage === "merge") {
      c.api[stage] = async () => { c.trace.push(stage); throw Error("lost acknowledgement"); };
    }
    if (stage === "receipt") c.audit.append = (key, data) => {
      if (key.endsWith("result.json")) throw Error("receipt unavailable");
      return append(key, data);
    };
    if (stage === "complete") c.control.mark = (effect, state, result) => {
      if (state === "complete") throw Error("commit unavailable");
      return mark(effect, state, result);
    };
    const failure = await c.call();
    assert.equal(failure.error, "effect-outcome-unconfirmed");
    c.api.observe = async () => false;
    assert.equal((await c.call()).error, "effect-already-reserved");
    const [key, record] = [...c.records][0];
    assert.equal(record.state, "unknown");
    c.records.set(key, { ...record, state: "reconciled" });
    assert.equal((await c.call()).error, "effect-already-reserved");
    assert.equal(c.trace.filter((item) => item === "approve").length, 1);
    if (stage === "approve") {
      c.records.set(key, { ...record, state: "released", recovery: "unrelated" });
      assert.equal((await c.call()).error, "effect-already-reserved");
      c.records.set(key, { ...record, state: "released", recovery: "v1/merge/recovery/" + failure.effect_id + "/1" });
      c.api.approve = async () => 99;
      assert.equal((await c.call()).state, "merged");
      assert.equal(c.records.get(key).attempt, 2);
    }
  }
});

test("revocation problems produce sanitized expiry evidence without replaying successful work", async () => {
  for (const stage of ["connect", "revoke"]) {
    const c = fixture();
    const expiry = "2026-01-02T03:59:05.000Z";
    const failed = async () => {
      throw Object.assign(Error("sensitive provider message"), {
        code: "grant-revocation-unconfirmed", grant_expires_at: expiry,
      });
    };
    if (stage === "connect") c.github.connect = failed;
    else c.api.revoke = failed;
    const result = await c.call();
    assert.equal(result.ok, stage === "revoke");
    const warnings = [...c.audits.values()].filter((item) => item.error === "grant-revocation-unconfirmed");
    assert.equal(warnings.length, 1);
    assert.equal(warnings[0].grant_expires_at, expiry);
    assert(!JSON.stringify([...c.audits, result]).includes("sensitive provider"));
    if (result.ok) {
      assert.deepEqual(await c.call(), result);
      assert.equal(c.trace.filter((action) => action === "merge").length, 1);
    }
  }
});
