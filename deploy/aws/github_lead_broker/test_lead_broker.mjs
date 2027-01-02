/**
 * Security-invariant proof for the Lead-Only GitHub Broker.
 *
 * `index.mjs` takes every dependency through an injection point, so this suite
 * drives the real handler with an in-memory Secrets Manager, SSM, DynamoDB and
 * S3 and a routed `fetch`. No credential, socket, account or AWS SDK is
 * involved; the RSA key is generated in-process for the JWT signature only.
 *
 * The invariants pinned here, in the order the module enforces them:
 *
 * 1. identity is the AWS-verified caller ARN, and a caller-supplied
 *    `lead_id`/`role`/`lead_role_arn` cannot elevate or replace it;
 * 2. only a registered Lead role is served, and a role may name only its own
 *    repositories and base branches;
 * 3. `expected_head_sha` is mandatory, must be 40 lowercase hex, and must
 *    equal the live head commit, so a push between decision and action is
 *    refused rather than acted on;
 * 4. the SSM kill switch must read exactly `"true"`;
 * 5. the hourly quota is reserved atomically in DynamoDB before any GitHub
 *    call, so concurrent calls cannot both take the last slot and a replay
 *    cannot pass twice;
 * 6. the write-ahead audit object is written before GitHub is touched, and the
 *    completion object records principal, base ref, head SHA, action, quota key
 *    and outcome;
 * 7. an approval is refused for a draft pull request and for the App's own
 *    pull request, so the App can never be author and reviewer;
 * 8. no GitHub token of any kind appears in a response;
 * 9. the installation token carries only the scopes the operation needs, and
 *    the pull request read is authenticated, so a private repository works;
 * 10. a review that lands but whose auto-merge fails is recorded as
 *    `partial_approved_automerge_failed` and its `review_id` is returned, so a
 *    partial success is never reported as "no mutation";
 * 11. the quota row stamps the same `ttl` attribute the table expires on;
 * 12. an approval whose response never arrived (a 5xx or a transport error) is
 *     recorded as `unknown_after_approve_request` with `mutation_applied:
 *     "unknown"`, never as "nothing happened";
 * 13. a pull request GitHub reports as already clean is merged directly at the
 *     pinned commit, and one that merely queues says so;
 * 14. a merged or closed pull request is refused before any mutation;
 * 15. every refusal carries `retryable` and `next_action`;
 * 16. verbs and bases are scoped per role: a role that does not list
 *     `comment_pr` never holds it, and per-repository rules never leak to
 *     another repository or role;
 * 17. on a base GitHub does not gate, a merge needs at least one check and
 *     none failing or pending.
 * 18. an installation that was never granted `checks: read` still merges a
 *     public repository whose checks are green -- the mint is refused 422 and
 *     retried with the write scopes -- while a private repository whose checks
 *     cannot be read with those scopes fails closed, and a 422 that is not the
 *     unpermitted-scopes refusal is never retried.
 */

import test from "node:test";
import assert from "node:assert/strict";
import { createHash, generateKeyPairSync } from "node:crypto";
import { readFileSync } from "node:fs";

import {
  baseAllowed,
  basesFor,
  callerArn,
  canonicalJson,
  createHandler,
  landingPolicySha,
  normalizeRoleArn,
  parseAppSecret,
  parseLeadRoleMap,
  quotaKeyFor,
  readConfig,
  resolveLead,
  roleNameOf,
  slugOf,
  verdictPolicySha,
  OPERATIONS,
  QUOTA_TTL_ATTRIBUTE,
  SHA_PATTERN,
} from "./index.mjs";

/** `opts.x ?? fallback` cannot express "absent"; this can. */
function opt(opts, key, fallback) {
  return key in opts ? opts[key] : fallback;
}

/* ------------------------------------------------------------------ *
 * Fixtures
 * ------------------------------------------------------------------ */

/** Documentation-range account id; never a real one. */
const ACCOUNT = "123456789012";
const ROLE_A = `arn:aws:iam::${ACCOUNT}:role/otto-lead-a`;
/** What a Function URL call from an EC2 instance profile actually carries. */
const ASSUMED_A = `arn:aws:sts::${ACCOUNT}:assumed-role/otto-lead-a/i-0abcde1234567890`;
const ROLE_B = `arn:aws:iam::${ACCOUNT}:role/otto-lead-b`;
const ASSUMED_B = `arn:aws:sts::${ACCOUNT}:assumed-role/otto-lead-b/i-0abcde1234567890`;
const REPO = "example-org/example-repo";
const OTHER_REPO = "example-org/other-repo";
const SHA = "a".repeat(40);
const BASE_SHA = "b".repeat(40);
const MOVED_SHA = "c".repeat(40);
const TOKEN = `ghs_${"0".repeat(36)}`;
/** One board issue the fixture's lead role may comment on. */
const BOARD_NUMBER = 174;
/** What GitHub returns for the comment it just created. */
const COMMENT_ID = 555001;
const NOW = Date.parse("2026-01-02T03:04:05.678Z");
const HOUR = "2026010203";
const API = "https://api.github.example";
const GRAPHQL = "https://api.github.example/graphql";
const APP_SLUG = "otto-lead-broker";
const APP_LOGIN = `${APP_SLUG}[bot]`;
const AUTHOR = "some-human";
/** A release lead: planning repository `main`, product `release/19/*` only. */
const ROLE_C = `arn:aws:iam::${ACCOUNT}:role/release-lead-19`;
const ASSUMED_C = `arn:aws:sts::${ACCOUNT}:assumed-role/release-lead-19/i-0abcde1234567890`;
/** The previous release's lead: flat bases, on the same product repository. */
const ASSUMED_D = `arn:aws:sts::${ACCOUNT}:assumed-role/release-lead-18/i-0abcde1234567890`;
const PLANNING = "example-org/planning";
const PRODUCT = "example-org/product";
const CI_APP = { id: 10, slug: "ci" };
/** A release lead holding the trusted-verdict opt-in on every `release/N/main`. */
const ASSUMED_V = `arn:aws:sts::${ACCOUNT}:assumed-role/verdict-lead/i-0abcde1234567890`;
const ASTRID = "example-org/astrid-dev";
const TREE_SHA = "e".repeat(40);
const MERGE_SHA = "d".repeat(40);
const VERDICT_APP_ID = 6338541;
const VERDICT_NAME = "landing / no-regressions";
const ACTIONS = { id: 15368, slug: "github-actions" };
const suite = (id, app, conclusion = "success") => ({
  id, app, head_sha: SHA, status: "completed", conclusion, latest_check_runs_count: 1,
});
const GREEN_SUITE = suite(10, CI_APP);
const GREEN_RUN = {
  id: 1, app: CI_APP, check_suite: { id: GREEN_SUITE.id }, head_sha: SHA,
  name: "unit", status: "completed", conclusion: "success",
};

const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const PRIVATE_KEY_PEM = privateKey.export({ type: "pkcs1", format: "pem" }).toString();
const SECRET_JSON = JSON.stringify({ app_id: "424242", private_key: PRIVATE_KEY_PEM });

const commands = {
  GetSecretValue: (input) => ({ __op: "GetSecretValue", input }),
  GetParameter: (input) => ({ __op: "GetParameter", input }),
  UpdateItem: (input) => ({ __op: "UpdateItem", input }),
  PutObject: (input) => ({ __op: "PutObject", input }),
};

function baseEnv(extra = {}) {
  return {
    GITHUB_LEAD_APP_SECRET_ID: "lead-broker/app",
    KILL_SWITCH_PARAM: "/example/lead-broker/kill-switch",
    QUOTA_TABLE: "lead-broker-quota",
    AUDIT_BUCKET: "lead-broker-audit",
    AUDIT_PREFIX: "audit",
    GITHUB_API_BASE: API,
    GITHUB_GRAPHQL_URL: GRAPHQL,
    LEAD_ROLE_MAP_JSON: JSON.stringify({
      [ROLE_A]: {
        repositories: [REPO],
        base_branches: ["main"],
        boards: [`${REPO}#${BOARD_NUMBER}`],
        slug: "otto-lead-a",
      },
      [ROLE_B]: { repositories: [OTHER_REPO], base_branches: ["main", "release"], slug: "Otto-Lead/B" },
      [ROLE_C]: {
        repositories: [PLANNING, PRODUCT],
        allowed_actions: ["approve_and_automerge", "close_pr", "ready_pr", "comment_pr"],
        allowed_repo_bases: { [PLANNING]: ["main"], [PRODUCT]: ["release/19/*"] },
        require_green_checks: ["release/19/*"],
        slug: "release-lead-19",
      },
      "release-lead-18": { repositories: [PRODUCT], base_branches: ["release/18/main"] },
    }),
    ...extra,
  };
}

/**
 * One in-memory world: an append-only object store, an atomic quota table, a
 * kill-switch parameter, a secret and a routed GitHub. `opts` forces failures
 * for the fail-closed cases, and `events` records the order of side effects.
 */
function world(opts = {}) {
  const objects = new Map();
  const auditWrites = [];
  const githubCalls = [];
  const quota = new Map();
  const events = [];
  const ids = [];

  const stores = {
    objects,
    auditWrites,
    githubCalls,
    events,
    quota,
    quotaInputs: [],
    namedReads: 0,
    policyReads: 0,
    tipReads: 0,
    secretReads: 0,
    paramReads: 0,
  };

  const s3 = {
    async send(cmd) {
      if (opts.s3Fails) throw new Error("s3 unavailable");
      if (cmd.__op === "PutObject") {
        const phase = String(cmd.input.Key).endsWith(".result.json") ? "result" : "intent";
        if (opts.failResultWrite && phase === "result") {
          throw new Error("s3 rejected the completion record");
        }
        objects.set(cmd.input.Key, JSON.parse(cmd.input.Body));
        auditWrites.push(cmd.input.Key);
        events.push(`audit:${phase}`);
        return {};
      }
      throw new Error(`unexpected s3 op ${cmd.__op}`);
    },
  };

  const ssm = {
    async send(cmd) {
      stores.paramReads += 1;
      events.push("kill-switch");
      if (opts.ssmFails) throw new Error("ssm unavailable");
      if (cmd.__op !== "GetParameter") throw new Error(`unexpected ssm op ${cmd.__op}`);
      if (opts.killSwitchMissing) return {};
      return { Parameter: { Name: cmd.input.Name, Value: opts.killSwitch ?? "true" } };
    },
  };

  // A faithful stand-in for `ADD count :1` with
  // `attribute_not_exists(count) OR count < :max`: the failure mode this
  // suite relies on is the real one.
  const dynamodb = {
    async send(cmd) {
      events.push("quota");
      if (opts.quotaFails) throw new Error("dynamodb unavailable");
      if (cmd.__op !== "UpdateItem") throw new Error(`unexpected dynamodb op ${cmd.__op}`);
      if (cmd.input.TableName !== baseEnv().QUOTA_TABLE) {
        throw new Error(`unexpected quota table ${cmd.input.TableName}`);
      }
      stores.quotaInputs.push(cmd.input);
      const key = cmd.input.Key.pk.S;
      const max = Number(cmd.input.ExpressionAttributeValues[":max"].N);
      const current = quota.get(key) ?? 0;
      if (current >= max) {
        const failure = new Error("The conditional request failed");
        failure.name = "ConditionalCheckFailedException";
        throw failure;
      }
      quota.set(key, current + 1);
      return { Attributes: { count: { N: String(current + 1) } } };
    },
  };

  const secretsManager = {
    async send(cmd) {
      stores.secretReads += 1;
      events.push("secret");
      if (opts.secretFails) throw new Error("secrets unavailable");
      if (cmd.__op !== "GetSecretValue") throw new Error(`unexpected secrets op ${cmd.__op}`);
      if (opts.secretString === undefined) return { SecretString: SECRET_JSON };
      return opts.secretString === null ? {} : { SecretString: opts.secretString };
    },
  };

  // The scopes of the last token GitHub actually minted, so a test can model
  // GitHub's own rule: a read of a private repository's checks needs
  // `checks: read` on the token, while a public repository's checks are
  // readable with the write scopes alone.
  let mintedPermissions = null;
  let pullReads = 0;
  function pullBody() {
    pullReads += 1;
    return {
      number: 7,
      node_id: "PR_kwDOexample",
      state: opt(opts, "state", "open"),
      draft: opt(opts, "draft", false),
      user: { login: opt(opts, "author", AUTHOR) },
      head: { sha: opt(opts, "headSha", SHA), repo: { full_name: pullReads > 1 && opts.rereadHeadRepo ? opts.rereadHeadRepo : opt(opts, "headRepo", PRODUCT) } },
      mergeable_state: pullReads > 1 && opts.rereadMergeableState ? opts.rereadMergeableState : opt(opts, "mergeableState", "unstable"),
      base: {
        ref: pullReads > 1 && opts.rereadBaseRef ? opts.rereadBaseRef : opt(opts, "baseRef", "main"),
        // The base commit is returned too, and can move between the two reads
        // so a test can prove the merge compares commits rather than names.
        sha: pullReads > 1 && opts.rereadBaseSha ? opts.rereadBaseSha : opt(opts, "baseSha", BASE_SHA),
      },
    };
  }

  const routes = {
    app: { status: opts.appStatus ?? 200, body: opts.appStatus ? { message: "Bad credentials" } : { slug: APP_SLUG } },
    installation: {
      status: opts.installationStatus ?? 200,
      body: opts.installationStatus ? { message: "Resource not accessible by integration" } : { id: 4242 },
    },
    token: { status: 200, body: { token: TOKEN, expires_at: "2026-01-02T04:04:05Z" } },
    pull: {
      status: opts.pullStatus ?? 200,
      // Built per read, so a test can move the pull request between two reads.
      get body() {
        return opts.pullStatus ? { message: "Not Found" } : pullBody();
      },
    },
    review: { status: opts.reviewStatus ?? 200, body: opts.reviewStatus ? { message: "Unprocessable" } : { id: 999, state: "APPROVED" } },
    merge: {
      status: opts.mergeStatus ?? 200,
      body:
        opts.mergeBody ??
        (opts.mergeStatus
          ? { message: "Pull Request is not mergeable" }
          : { sha: SHA, merged: true, message: "Pull Request successfully merged" }),
    },
    close: { status: 200, body: { state: "closed" } },
    automerge: {
      status: 200,
      body: {
        data: {
          enablePullRequestAutoMerge: {
            pullRequest: {
              number: 7,
              autoMergeRequest: opt(opts, "automergeEmpty", false)
                ? null
                : { enabledAt: "2026-01-02T03:04:06Z", mergeMethod: "SQUASH" },
            },
          },
        },
      },
    },
    ready: {
      status: 200,
      body: { data: { markPullRequestReadyForReview: { pullRequest: { number: 7, isDraft: false } } } },
    },
    issue: {
      status: opts.issueStatus ?? 200,
      body: opts.issueStatus
        ? { message: "Not Found" }
        : { number: BOARD_NUMBER, state: opt(opts, "issueState", "open"), title: "board" },
    },
    comment: {
      status: opts.commentStatus ?? 201,
      body: opts.commentStatus
        ? { message: "Unprocessable Entity" }
        : {
            id: COMMENT_ID,
            html_url: `https://github.com/${REPO}/issues/${BOARD_NUMBER}#issuecomment-${COMMENT_ID}`,
          },
    },
  };

  /** One page of a `{total_count, [field]: []}` listing, as GitHub paginates it. */
  function listing(url, field, items) {
    const page = Number(new URL(url).searchParams.get("page"));
    return {
      status: opts.checksStatus ?? 200,
      body: opts.checksStatus
        ? { message: "Resource not accessible by integration" }
        : { total_count: items.length, [field]: items.slice((page - 1) * 100, page * 100) },
    };
  }

  const fetch = async (url, init = {}) => {
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? init.body : null;
    githubCalls.push({ url, method, headers: init.headers ?? {}, body });
    events.push(`github:${method} ${url}`);
    let route = null;
    if (url === GRAPHQL) {
      const isAutoMerge = Boolean(body && body.includes("enablePullRequestAutoMerge"));
      // Per-mutation failures, so a failure can be injected *after* the review
      // has already landed on GitHub.
      const errors = isAutoMerge ? opts.automergeErrors : opts.graphqlErrors;
      if (errors) {
        return { ok: true, status: 200, async text() { return JSON.stringify({ errors }); } };
      }
      route = isAutoMerge ? routes.automerge : routes.ready;
    } else if (url.endsWith("/app")) {
      route = routes.app;
    } else if (url.endsWith("/installation")) {
      route = routes.installation;
    } else if (url.endsWith("/access_token")) {
      // GitHub's endpoint is `access_tokens` (plural); the singular spelling is
      // a 404. Fail closed, so a regression to the old path cannot pass.
      throw new Error(`singular /access_token path invoked: ${url}`);
    } else if (url.endsWith("/access_tokens")) {
      if (opts.tokenFails) {
        route = {
          status: opts.tokenFails.status ?? 422,
          body: { message: opts.tokenFails.message ?? "Unprocessable Entity" },
        };
      } else {
        const asked = body ? JSON.parse(body).permissions ?? {} : {};
        const wantsChecks = asked.checks === "read" || asked.statuses === "read";
        if (opts.tokenRejectsChecksScopes && wantsChecks) {
          // What an installation holding only the write scopes answers when a
          // mint asks for `checks: read`/`statuses: read` (live: 422).
          route = {
            status: 422,
            body: { message: "The permissions requested are not granted to this installation." },
          };
        } else {
          mintedPermissions = asked;
          route = routes.token;
        }
      }
    } else if (/\/commits\/[0-9a-f]{40}\/check-(runs|suites)\?/.test(url) || /\/commits\/[0-9a-f]{40}\/status\?/.test(url)) {
      // A private repository refuses a checks read to a token without
      // `checks: read`; a public repository does not (proven live against
      // banodoco/astrid-dev and banodoco/otto on installation 195918172).
      const lacksChecks = opts.checkReadsRequireChecksScope && mintedPermissions?.checks !== "read";
      if (lacksChecks) {
        route = { status: 403, body: { message: "Resource not accessible by integration" } };
      } else if (url.includes("/check-runs?") && new URL(url).searchParams.has("check_name")) {
        // The trusted landing verdict: every run of one exact name, any publisher.
        stores.namedReads += 1;
        const items = stores.namedReads > 1 && opts.rereadVerdictRuns ? opts.rereadVerdictRuns : opt(opts, "checkRuns", [GREEN_RUN]);
        route = listing(url, "check_runs", items);
      } else if (url.includes("/check-runs?")) {
        const all = new URL(url).searchParams.get("filter") === "all";
        route = listing(url, "check_runs", (!all && opts.latestChecks) || opt(opts, "checkRuns", [GREEN_RUN]));
      } else if (url.includes("/check-suites?")) {
        route = listing(url, "check_suites", opt(opts, "checkSuites", [GREEN_SUITE]));
      } else {
        route = listing(url, "statuses", opt(opts, "statuses", []));
      }
    } else if (method === "GET" && url.includes("/contents/")) {
      // The protected landing policy: the one file the broker reads beside the verdict.
      stores.policyReads += 1;
      const document = stores.policyReads > 1 && "rereadPolicy" in opts ? opts.rereadPolicy : opt(opts, "policy", POLICY);
      route = opts.policyStatus
        ? { status: opts.policyStatus, body: { message: "Not Found" } }
        : { status: 200, body: { type: "file", encoding: "base64",
            content: Buffer.from(typeof document === "string" ? document : JSON.stringify(document)).toString("base64") } };
    } else if (method === "GET" && /\/git\/commits\/[0-9a-f]{40}$/.test(url)) {
      const sha = url.slice(-40);
      const commits = {
        [SHA]: { sha, tree: { sha: opt(opts, "headTree", TREE_SHA) }, parents: [{ sha: BASE_SHA }] },
        [MERGE_SHA]: opt(opts, "mergeCommit", { sha, tree: { sha: TREE_SHA }, parents: [{ sha: BASE_SHA }, { sha: SHA }] }),
      };
      route = commits[sha] ? { status: 200, body: commits[sha] } : { status: 404, body: { message: "Not Found" } };
    } else if (method === "GET" && url.includes("/git/ref/heads/")) {
      // The live branch tip, which the broker pins the merge to instead of the
      // cached `pull.base.sha`. `baseSha` configures it, `baseTipSha` moves it
      // on its own (a stale cache under a branch that has moved) and
      // `rereadBaseTipSha` moves it between the two reads. A `baseSha` that is
      // not a commit names no tip at all, so the default stands: only the ref
      // can pin the merge. `refBody`/`refStatus` serve a malformed or failing
      // ref, which must refuse closed.
      stores.tipReads += 1;
      const branch = decodeURIComponent(url.slice(url.indexOf("/git/ref/heads/") + "/git/ref/heads/".length));
      const configured = "baseTipSha" in opts ? opts.baseTipSha : opt(opts, "baseSha", BASE_SHA);
      const tip = stores.tipReads > 1 && "rereadBaseTipSha" in opts ? opts.rereadBaseTipSha : configured;
      route = opts.refStatus
        ? { status: opts.refStatus, body: { message: "Not Found" } }
        : {
            status: 200,
            body: opt(opts, "refBody", {
              ref: `refs/heads/${branch}`,
              object: { type: "commit", sha: typeof tip === "string" ? tip : BASE_SHA },
            }),
          };
    } else if (url === `${API}/repos/${PRODUCT}/actions/runs/42`) {
      route = { status: opts.workflowStatus ?? 200, body: opts.workflow };
    } else if (url.startsWith(`${API}/repos/${PRODUCT}/actions/runs/42/jobs?`)) {
      const filter = new URL(url).searchParams.get("filter");
      route = opts.jobsStatus
        ? { status: opts.jobsStatus, body: { message: "Resource not accessible by integration" } }
        : listing(url, "jobs", filter === "all" ? opts.jobs : opts.latestJobs);
    } else if (url.endsWith("/reviews")) {
      // A transport failure after the review POST left the host: GitHub may
      // still have recorded it, which is the unacknowledged-write case.
      if (opts.reviewTimeout) throw new Error("The operation was aborted due to timeout");
      route = routes.review;
    } else if (method === "POST" && /\/issues\/\d+\/comments$/.test(url)) {
      // A transport failure after the comment POST left the host: GitHub may
      // still have recorded it, which is the unacknowledged-write case.
      if (opts.commentTimeout) throw new Error("The operation was aborted due to timeout");
      route = routes.comment;
    } else if (method === "GET" && /\/issues\/\d+$/.test(url)) {
      route = routes.issue;
    } else if (method === "PUT" && /\/pulls\/\d+\/merge$/.test(url)) {
      route = routes.merge;
    } else if (method === "PATCH" && /\/pulls\/\d+$/.test(url)) {
      route = routes.close;
    } else if (method === "GET" && /\/pulls\/\d+$/.test(url)) {
      route = routes.pull;
    }
    if (!route) throw new Error(`unrouted GitHub call: ${method} ${url}`);
    return {
      ok: route.status < 400,
      status: route.status,
      async text() {
        return JSON.stringify(route.body);
      },
    };
  };

  const env = { ...baseEnv(), ...(opts.envOverrides ?? {}) };
  const handler = createHandler({
    env,
    secretsManager,
    ssm,
    dynamodb,
    s3,
    fetch,
    commands,
    now: () => NOW,
    uuid: () => {
      const id = `id-${ids.length}`;
      ids.push(id);
      return id;
    },
  });

  return { handler, stores, objects, auditWrites, githubCalls, quota, events };
}

/** The `event` a Function URL with `AuthType: AWS_IAM` delivers. */
function iamEvent(roleArn, body, extra = {}) {
  return {
    version: "2.0",
    routeKey: "$default",
    rawPath: "/",
    rawQueryString: "",
    headers: { "content-type": "application/json" },
    requestContext: {
      accountId: ACCOUNT,
      authorizer: { iam: { accessKey: "ASIAEXAMPLE", accountId: ACCOUNT, userArn: roleArn } },
    },
    body: typeof body === "string" ? body : JSON.stringify(body),
    isBase64Encoded: false,
    ...extra,
  };
}

function request(overrides = {}) {
  return {
    operation: "approve_and_automerge",
    repo: REPO,
    pull_number: 7,
    expected_head_sha: SHA,
    ...overrides,
  };
}

/** One board-comment request, pinned to the fixture's allow-listed board. */
function boardRequest(overrides = {}) {
  return {
    operation: "post_board_comment",
    repo: REPO,
    issue_number: BOARD_NUMBER,
    comment: "RS1 passed; carry WR-2 to R.",
    ...overrides,
  };
}

/** The write-ahead prefix for one Lead in the fixture's frozen hour. */
function hourPrefix(slug) {
  return `audit/${slug}/${new Date(NOW).toISOString().slice(0, 13)}/`;
}

function seedQuota(quota, roleArn, count) {
  quota.set(`${roleArn}#${HOUR}`, count);
}

const QUOTA_KEY = `${ROLE_A}#${HOUR}`;

/* ------------------------------------------------------------------ *
 * 1. Unforgeable identity
 * ------------------------------------------------------------------ */

test("caller ARN is read only from the AWS-written request context", () => {
  assert.equal(callerArn(iamEvent(ASSUMED_A, {})), ASSUMED_A);
  assert.equal(callerArn({ requestContext: { authorizer: { iam: { userArn: "  " } } } }), null);
  assert.equal(callerArn({ requestContext: { identity: { userArn: ASSUMED_A } } }), ASSUMED_A);
  assert.equal(callerArn({}), null);
  assert.equal(callerArn(undefined), null);
  // A header, a body field or an authorizer-shaped query payload is inert.
  assert.equal(
    callerArn({ headers: { "x-lead-role": ASSUMED_A }, requestContext: { authorizer: { iam: { userArn: 42 } } } }),
    null,
  );
});

test("normalizeRoleArn canonicalises assumed-role and pathed role ARNs", () => {
  assert.equal(normalizeRoleArn(`arn:aws:sts::${ACCOUNT}:assumed-role/otto-lead-a/i-0abc`), ROLE_A);
  assert.equal(normalizeRoleArn(`arn:aws:iam::${ACCOUNT}:role/otto-lead-a`), ROLE_A);
  assert.equal(normalizeRoleArn(`arn:aws:iam::${ACCOUNT}:role/team/otto-lead-a`), ROLE_A);
  assert.equal(
    normalizeRoleArn(`arn:aws-us-gov:iam::${ACCOUNT}:role/otto-lead-a`),
    `arn:aws-us-gov:iam::${ACCOUNT}:role/otto-lead-a`,
  );
  assert.equal(normalizeRoleArn(`arn:aws:iam::${ACCOUNT}:user/someone`), null);
  assert.equal(normalizeRoleArn(`arn:aws:sts::${ACCOUNT}:assumed-role/`), null);
  assert.equal(normalizeRoleArn(`arn:aws:sts::${ACCOUNT}:assumed-role/otto-lead-a`), null);
  assert.equal(normalizeRoleArn(""), null);
  assert.equal(normalizeRoleArn(null), null);
  assert.equal(roleNameOf(ROLE_A), "otto-lead-a");
  assert.equal(roleNameOf("not-an-arn"), null);
  assert.equal(slugOf("Otto-Lead/A"), "otto-lead-a");
});

test("the quota key is the role ARN and the hour, never the session", () => {
  assert.equal(quotaKeyFor(ROLE_A, NOW), QUOTA_KEY);
  assert.equal(
    quotaKeyFor(ROLE_A, NOW),
    quotaKeyFor(ROLE_A, NOW + 60_000),
    "a session cannot move the key inside the hour",
  );
  assert.notEqual(quotaKeyFor(ROLE_A, NOW), quotaKeyFor(ROLE_A, NOW + 3_600_000));
});

test("a caller-supplied lead_id, role or role ARN cannot elevate", async () => {
  const { handler, stores } = world();
  // The event claims Lead B, but the signature says Lead A.
  const event = iamEvent(ASSUMED_A, {
    ...request({ repo: OTHER_REPO }),
    lead_id: "otto-lead-b",
    role: "otto-lead-b",
    lead_role_arn: ROLE_B,
    authorizer: { iam: { userArn: ROLE_B } },
  });
  const response = await handler(event);
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "repo_not_allowed");
  assert.equal(stores.githubCalls.length, 0);
  assert.equal(stores.quota.size, 0, "a forbidden repository spends no quota");
});

test("an unregistered role is refused before anything is written", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(`arn:aws:iam::${ACCOUNT}:role/some-other-role`, request()));
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "forbidden_role");
  assert.equal(stores.auditWrites.length, 0);
  assert.equal(stores.secretReads, 0);
  assert.equal(stores.paramReads, 0);
  assert.equal(stores.quota.size, 0);
});

test("an invocation with no service-written identity is refused", async () => {
  const { handler } = world();
  const response = await handler({ body: JSON.stringify(request()), requestContext: { authorizer: {} } });
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "unauthenticated");
});

test("a pinned trusted account rejects an ARN from another account", async () => {
  const { handler } = world({ envOverrides: { LEAD_TRUSTED_ACCOUNT_ID: "999988887777" } });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "forbidden_role");
});

test("the trusted account accepts its own caller", async () => {
  const { handler } = world({ envOverrides: { LEAD_TRUSTED_ACCOUNT_ID: ACCOUNT } });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
});

/* ------------------------------------------------------------------ *
 * 2. Allow-list
 * ------------------------------------------------------------------ */

test("parseLeadRoleMap drops half-written entries and unknown keys", () => {
  const map = parseLeadRoleMap(
    JSON.stringify({
      [ROLE_A]: { repositories: [REPO], base_branches: ["main"] },
      "otto-lead-b": { repositories: [], base_branches: ["main"] },
      "otto-lead-c": { repositories: [REPO], base_branches: [] },
      "otto-lead-d": { repositories: ["not a repo"], base_branches: ["main"] },
      __proto__: { repositories: [REPO], base_branches: ["main"] },
    }),
  );
  assert.ok(map[ROLE_A]);
  assert.equal(map[ROLE_A].slug, "otto-lead-a");
  assert.equal(map["otto-lead-b"], undefined);
  assert.equal(map["otto-lead-c"], undefined);
  assert.equal(map["otto-lead-d"], undefined);
  assert.equal(Object.getPrototypeOf(map), null);
  assert.equal(resolveLead(map, ROLE_A).repositories[0], REPO);
  assert.equal(resolveLead(map, `arn:aws:iam::${ACCOUNT}:role/nope`), null);
  assert.throws(() => parseLeadRoleMap("{"), /LEAD_ROLE_MAP_JSON is not valid JSON/);
  assert.throws(() => parseLeadRoleMap("[]"), /must be a JSON object/);
});

test("a lead role cannot act on another lead's repository", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, request({ repo: OTHER_REPO })));
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "repo_not_allowed");
  assert.equal(stores.githubCalls.length, 0);
  // The refusal is still recorded, so a probe leaves a trace.
  assert.equal(stores.auditWrites.length, 1);
  assert.match(stores.auditWrites[0], /\.result\.json$/);
});

test("a lead role cannot target a base branch outside its allow-list", async () => {
  const { handler, stores } = world({ baseRef: "release" });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "base_branch_not_allowed");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

test("the bare-role-name spelling of the map is honoured", async () => {
  const { handler } = world({
    envOverrides: {
      LEAD_ROLE_MAP_JSON: JSON.stringify({
        "otto-lead-b": { repositories: [OTHER_REPO], base_branches: ["main"], slug: "Otto-Lead/B" },
      }),
    },
  });
  const response = await handler(iamEvent(ASSUMED_B, request({ repo: OTHER_REPO })));
  assert.equal(response.statusCode, 200);
  assert.equal(JSON.parse(response.body).lead.slug, "otto-lead-b");
});

/* ------------------------------------------------------------------ *
 * 3. Request shape and the commit pin
 * ------------------------------------------------------------------ */

test("the operation set is exactly the five broker verbs", () => {
  assert.deepEqual([...OPERATIONS], [
    "approve_and_automerge",
    "close_pr",
    "ready_pr",
    "post_board_comment",
    "comment_pr",
  ]);
});

test("a malformed body is a 400 and touches nothing", async () => {
  const { handler, stores } = world();
  for (const body of ["", "{", "[]", "null", "42"]) {
    const response = await handler(iamEvent(ASSUMED_A, body));
    assert.equal(response.statusCode, 400, `body ${JSON.stringify(body)}`);
  }
  assert.equal(stores.auditWrites.length, 0);
  assert.equal(stores.githubCalls.length, 0);
  assert.equal(stores.quota.size, 0);
});

test("a base64-encoded Function URL body is decoded", async () => {
  const { handler } = world();
  const event = iamEvent(ASSUMED_A, "");
  event.body = Buffer.from(JSON.stringify(request()), "utf8").toString("base64");
  event.isBase64Encoded = true;
  assert.equal((await handler(event)).statusCode, 200);
});

test("an unknown operation is a 400", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, request({ operation: "merge_now" })));
  assert.equal(response.statusCode, 400);
  assert.match(JSON.parse(response.body).message, /operation must be one of/);
  assert.equal(stores.auditWrites.length, 0);
});

test("repo, pull number and commit pin are validated before anything happens", async () => {
  const { handler, stores } = world();
  const bad = [
    request({ repo: "no-slash" }),
    request({ repo: "owner/" }),
    request({ repo: "owner/na me" }),
    request({ pull_number: 0 }),
    request({ pull_number: "7" }),
    request({ pull_number: 1.5 }),
    request({ expected_head_sha: undefined }),
    request({ expected_head_sha: "" }),
    request({ expected_head_sha: SHA.toUpperCase() }),
    request({ expected_head_sha: SHA.slice(0, 39) }),
    request({ expected_head_sha: `${SHA}0` }),
    request({ expected_head_sha: "z".repeat(40) }),
    request({ expected_head_sha: 12345 }),
  ];
  for (const body of bad) {
    const response = await handler(iamEvent(ASSUMED_A, body));
    assert.equal(response.statusCode, 400, JSON.stringify(body));
    assert.equal(JSON.parse(response.body).error, "bad_request");
  }
  assert.equal(stores.auditWrites.length, 0);
  assert.equal(stores.githubCalls.length, 0);
  assert.ok(SHA_PATTERN.test(SHA));
});

test("a PR whose head moved is refused and never approved", async () => {
  const { handler, stores } = world({ headSha: MOVED_SHA });
  const response = await handler(iamEvent(ASSUMED_A, request({ expected_head_sha: SHA })));
  assert.equal(response.statusCode, 409);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "head_sha_mismatch");
  assert.equal(payload.live_head_sha, MOVED_SHA);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
  assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
});

test("the token that mints the review is scoped to the one repository", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
  // The plural path, and only the plural path: `access_token` would 404.
  const tokenCall = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens"));
  assert.match(tokenCall.url, /\/app\/installations\/4242\/access_tokens$/);
  assert.deepEqual(JSON.parse(tokenCall.body), {
    repositories: [REPO.split("/")[1]],
    // The merge-capable verb reads the commit's checks, so its token carries
    // the read scopes that a private repository refuses to do without.
    permissions: { contents: "write", pull_requests: "write", checks: "read", statuses: "read" },
  });
  const review = stores.githubCalls.find((call) => call.url.endsWith("/reviews"));
  assert.equal(JSON.parse(review.body).commit_id, SHA);
  const graph = stores.githubCalls.find((call) => call.url === GRAPHQL);
  assert.match(graph.body, new RegExp(`"expectedHeadOid":"${SHA}"`));
  assert.match(graph.body, /"mergeMethod":"SQUASH"/);
});

test("the pull request read is authenticated, so a private repository works", async () => {
  for (const operation of ["approve_and_automerge", "close_pr", "ready_pr"]) {
    const { handler, stores } = world({ draft: false });
    const response = await handler(iamEvent(ASSUMED_A, request({ operation })));
    assert.equal(response.statusCode, 200, operation);
    const reads = stores.githubCalls.filter((call) => call.method === "GET" && /\/pulls\/\d+$/.test(call.url));
    assert.ok(reads.length >= 1, operation);
    for (const read of reads) {
      assert.equal(read.method, "GET", operation);
      assert.equal(read.headers.authorization, `Bearer ${TOKEN}`, operation);
    }
  }
});

test("no call is ever made to the singular /access_token path", async () => {
  const { handler, stores } = world();
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 200);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/access_token")), false);
});

test("closing requests only pull_requests:write", async () => {
  const { handler, stores } = world({ draft: true });
  assert.equal((await handler(iamEvent(ASSUMED_A, request({ operation: "close_pr" })))).statusCode, 200);
  const tokenCall = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens"));
  assert.deepEqual(JSON.parse(tokenCall.body).permissions, { pull_requests: "write" });
});

test("readying requests contents:write and pull_requests:write", async () => {
  // GitHub gates the GraphQL `markPullRequestReadyForReview` mutation behind
  // Contents write, so a `pull_requests: write`-only token is refused with
  // "Resource not accessible by integration" (#175/7952315586). The scope is
  // not widened anywhere else: close_pr stays pull_requests:write alone.
  const { handler, stores } = world({ draft: true });
  assert.equal((await handler(iamEvent(ASSUMED_A, request({ operation: "ready_pr" })))).statusCode, 200);
  const tokenCall = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens"));
  assert.deepEqual(JSON.parse(tokenCall.body).permissions, {
    contents: "write",
    pull_requests: "write",
  });
});

test("an installation without checks:read falls back to the write scopes and still merges", async () => {
  // Live #1114: the App installation (banodoco-otto-lead, 195918172) holds only
  // `contents`, `pull_requests` and `issues` write, so asking for `checks:
  // read`/`statuses: read` is a 422 ("The permissions requested are not granted
  // to this installation") and *every* merge failed terminally. The mint must
  // retry once with the reduced write set, which still reads a public
  // repository's checks, and the merge must complete.
  const { response, payload, stores } = await send(
    { baseRef: "release/19/main", tokenRejectsChecksScopes: true, checkRuns: [GREEN_RUN] },
    ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.github.state, "merged");
  assert.equal(payload.github.green_checks_merge, true);
  const mints = stores.githubCalls.filter((call) => call.url.endsWith("/access_tokens"));
  assert.equal(mints.length, 2, "the mint is refused once and retried once");
  assert.deepEqual(JSON.parse(mints[0].body).permissions, {
    contents: "write",
    pull_requests: "write",
    checks: "read",
    statuses: "read",
  });
  assert.deepEqual(JSON.parse(mints[1].body).permissions, {
    contents: "write",
    pull_requests: "write",
  });
  // The checks are read with the token that was actually minted, and the merge
  // is pinned to the reviewed commit.
  const reads = stores.githubCalls.filter((call) => call.url.includes("/check-runs?"));
  assert.equal(reads.length, 1);
  assert.equal(reads[0].headers.authorization, `Bearer ${TOKEN}`);
  const merge = stores.githubCalls.find((call) => call.method === "PUT");
  assert.equal(JSON.parse(merge.body).sha, SHA);
});

test("a private repository's unreadable checks fail closed when the scopes are absent", async () => {
  // The reduced write set only reads a *public* repository's checks. On a
  // private one GitHub answers 403, and nothing may be written: the merge is
  // refused rather than approved unseen.
  const { response, payload, stores } = await send(
    { baseRef: "release/19/main", tokenRejectsChecksScopes: true, checkReadsRequireChecksScope: true },
    ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 502, response.body);
  assert.equal(payload.error, "github_error");
  assert.equal(mutated(stores), false);
});

test("a 422 that is not the unpermitted-scopes refusal is never retried", async () => {
  const { response, payload, stores } = await send(
    { baseRef: "release/19/main", tokenFails: { status: 422, message: "Validation Failed" } },
    ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 502, response.body);
  assert.equal(payload.error, "github_error");
  assert.equal(
    stores.githubCalls.filter((call) => call.url.endsWith("/access_tokens")).length,
    1,
    "only the unpermitted-scopes 422 is retried",
  );
  assert.equal(mutated(stores), false);
});

/* ------------------------------------------------------------------ *
 * 4. Kill switch
 * ------------------------------------------------------------------ */

test("the kill switch blocks the call unless it reads exactly true", async () => {
  for (const [opts, label] of [
    [{ killSwitchMissing: true }, "missing parameter"],
    [{ killSwitch: "false" }, "explicit false"],
    [{ killSwitch: "FALSE" }, "wrong case"],
    [{ killSwitch: "1" }, "truthy string"],
    [{ killSwitch: "true " }, "padded"],
  ]) {
    const { handler, stores } = world(opts);
    const response = await handler(iamEvent(ASSUMED_A, request()));
    assert.equal(response.statusCode, 503, label);
    assert.equal(JSON.parse(response.body).error, "kill_switch_closed", label);
    assert.equal(stores.githubCalls.length, 0, label);
    assert.equal(stores.quota.size, 0, `${label}: a closed switch spends no quota`);
  }
});

test("an SSM failure closes the kill switch rather than opening it", async () => {
  const { handler, stores } = world({ ssmFails: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 503);
  assert.equal(JSON.parse(response.body).error, "kill_switch_closed");
  assert.equal(stores.githubCalls.length, 0);
});

test("the kill switch is read for every call, before any GitHub traffic", async () => {
  const { handler, stores } = world();
  await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(stores.paramReads, 1);
  assert.equal(stores.secretReads, 1);
  assert.ok(stores.githubCalls.length > 0);
});

/* ------------------------------------------------------------------ *
 * 5. Atomic quota
 * ------------------------------------------------------------------ */

test("quota is reserved atomically before any GitHub call", async () => {
  const { handler, stores, events, quota } = world();
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
  const firstGithub = events.findIndex((event) => event.startsWith("github:"));
  assert.ok(firstGithub > -1);
  assert.ok(events.indexOf("quota") < firstGithub, events.join(" -> "));
  assert.ok(events.indexOf("audit:intent") < firstGithub, events.join(" -> "));
  assert.deepEqual([...quota.keys()], [QUOTA_KEY]);
  assert.equal(quota.get(QUOTA_KEY), 1);
});

test("concurrent calls cannot both take the last slot", async () => {
  const { handler, stores } = world({ envOverrides: { MAX_APPROVALS_PER_HOUR: "3" } });
  const responses = await Promise.all(
    Array.from({ length: 8 }, () => handler(iamEvent(ASSUMED_A, request()))),
  );
  const statuses = responses.map((response) => response.statusCode);
  assert.equal(statuses.filter((status) => status === 200).length, 3, statuses.join(","));
  assert.equal(statuses.filter((status) => status === 429).length, 5, statuses.join(","));
  assert.equal(stores.quota.get(QUOTA_KEY), 3, "the counter never exceeds the cap");
  assert.equal(stores.githubCalls.filter((call) => call.url.endsWith("/reviews")).length, 3);
});

test("a replayed request cannot pass the cap twice", async () => {
  const { handler } = world({ envOverrides: { MAX_APPROVALS_PER_HOUR: "1" } });
  const event = iamEvent(ASSUMED_A, request());
  assert.equal((await handler(event)).statusCode, 200);
  const replay = await handler(event);
  assert.equal(replay.statusCode, 429);
  assert.equal(JSON.parse(replay.body).error, "rate_limited");
  assert.equal(JSON.parse(replay.body).quota_cap, 1);
});

test("quota is counted per Lead role and per hour", async () => {
  const { handler, quota } = world({ envOverrides: { MAX_APPROVALS_PER_HOUR: "1" } });
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 200);
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 429);
  // Lead B has its own budget, and its own repository.
  assert.equal((await handler(iamEvent(ASSUMED_B, request({ repo: OTHER_REPO })))).statusCode, 200);
  assert.equal(quota.get(`${ROLE_A}#${HOUR}`), 1);
  assert.equal(quota.get(`${ROLE_B}#${HOUR}`), 1);
  assert.equal(quota.size, 2);
});

test("an unreachable quota table refuses the call", async () => {
  const { handler, stores } = world({ quotaFails: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 503);
  assert.equal(JSON.parse(response.body).error, "quota_unavailable");
  assert.equal(stores.githubCalls.length, 0);
  assert.equal(stores.secretReads, 0, "nothing is read once quota cannot be reserved");
});

test("MAX_APPROVALS_PER_HOUR is honoured and defaults to 20", async () => {
  assert.equal(readConfig(baseEnv()).maxApprovalsPerHour, 20);
  assert.equal(readConfig(baseEnv({ MAX_APPROVALS_PER_HOUR: "3" })).maxApprovalsPerHour, 3);
  assert.throws(() => readConfig(baseEnv({ MAX_APPROVALS_PER_HOUR: "0" })), /positive integer/);
  assert.throws(() => readConfig(baseEnv({ MAX_APPROVALS_PER_HOUR: "many" })), /positive integer/);
});

/* ------------------------------------------------------------------ *
 * 6. Append-only audit
 * ------------------------------------------------------------------ */

test("write-ahead intent plus completion record carry every audited field", async () => {
  const { handler, stores, objects } = world();
  const response = await handler(iamEvent(ASSUMED_A, request({ reason: "RS1 passed" })));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.audit.result_written, true);
  assert.equal(stores.auditWrites.length, 2);
  assert.equal(stores.auditWrites[0], payload.audit.intent_key);
  assert.equal(stores.auditWrites[1], payload.audit.result_key);
  assert.match(payload.audit.intent_key, /\.intent\.json$/);
  assert.match(payload.audit.result_key, /\.result\.json$/);
  assert.ok(payload.audit.intent_key.startsWith(hourPrefix("otto-lead-a")));

  const intent = objects.get(payload.audit.intent_key);
  assert.equal(intent.phase, "intent");
  assert.equal(intent.principal_arn, ASSUMED_A);
  assert.equal(intent.lead_role_arn, ROLE_A);
  assert.equal(intent.lead_slug, "otto-lead-a");
  assert.equal(intent.action, "approve_and_automerge");
  assert.equal(intent.repo, REPO);
  assert.equal(intent.pull_number, 7);
  assert.equal(intent.pinned_head_sha, SHA);
  assert.equal(intent.quota_key, QUOTA_KEY);
  assert.equal(intent.quota_used, 1);
  assert.equal(intent.reason, "RS1 passed");

  const result = objects.get(payload.audit.result_key);
  assert.equal(result.phase, "result");
  assert.equal(result.outcome, "ok");
  assert.equal(result.principal_arn, ASSUMED_A);
  assert.equal(result.action, "approve_and_automerge");
  assert.equal(result.base_ref, "main");
  assert.equal(result.head_sha, SHA);
  assert.equal(result.quota_key, QUOTA_KEY);
  assert.equal(result.quota_used, 1);
  assert.equal(result.quota_cap, 20);
  assert.equal(result.mutation_applied, true);
  assert.equal(result.request_id, intent.request_id);
});

test("a refused call still leaves both audit records behind", async () => {
  const { handler, objects } = world({ killSwitch: "false" });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 503);
  const records = [...objects.values()];
  assert.equal(records.length, 1, "the switch is refused before the write-ahead record");
  assert.equal(records[0].outcome, "denied");
  assert.equal(records[0].error, "kill_switch_closed");
  assert.equal(records[0].mutation_applied, false);
});

test("a failure after the write-ahead record leaves both", async () => {
  const { handler, objects } = world({ reviewStatus: 422 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const phases = [...objects.values()].map((record) => record.phase).sort();
  assert.deepEqual(phases, ["intent", "result"]);
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "denied");
  assert.equal(result.error, "github_error");
});

test("the audit log is written before GitHub is touched, and cannot be skipped", async () => {
  const { handler, stores } = world({ s3Fails: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 503);
  assert.equal(JSON.parse(response.body).error, "audit_unavailable");
  assert.equal(stores.githubCalls.length, 0);
  assert.equal(stores.secretReads, 0, "the secret is not read when the audit log is unavailable");
});

test("a failed completion write does not fail a call GitHub already accepted", async () => {
  const { handler, stores, objects } = world({ failResultWrite: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, true);
  assert.equal(payload.audit.result_written, false);
  assert.equal(payload.audit.result_key, null);
  assert.match(payload.audit.intent_key, /\.intent\.json$/);
  assert.equal(objects.size, 1);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), true);
});

/* ------------------------------------------------------------------ *
 * 7. No self-approval, no drafts
 * ------------------------------------------------------------------ */

test("the App can never approve its own pull request", async () => {
  const { handler, stores } = world({ author: APP_LOGIN });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 403);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "self_approval");
  assert.equal(payload.author, APP_LOGIN);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
  assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
  // The App's own login came from GitHub, not from configuration.
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/app")), true);
});

test("self-approval is refused case-insensitively", async () => {
  const { handler } = world({ author: `${APP_SLUG.toUpperCase()}[BOT]` });
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 403);
});

test("closing or readying the App's own pull request stays possible", async () => {
  for (const operation of ["close_pr", "ready_pr"]) {
    const { handler } = world({ author: APP_LOGIN, draft: true });
    const response = await handler(iamEvent(ASSUMED_A, request({ operation })));
    assert.equal(response.statusCode, 200, operation);
  }
});

test("LEAD_APP_LOGIN pins the reviewer identity without asking GitHub", async () => {
  const { handler, stores } = world({
    author: "my-lead-app[bot]",
    envOverrides: { LEAD_APP_LOGIN: "my-lead-app" },
  });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "self_approval");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/app")), false);
});

test("a draft pull request is never approved", async () => {
  const { handler, stores } = world({ draft: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 409);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "draft_pull_request");
  assert.equal(payload.draft, true);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

test("an unreadable draft flag is treated as a draft", async () => {
  const { handler, stores } = world({ draft: undefined });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 409);
  assert.equal(JSON.parse(response.body).error, "draft_pull_request");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

test("ready_pr on an already-ready pull request is an honest no-op", async () => {
  const { handler, stores } = world({ draft: false });
  const response = await handler(iamEvent(ASSUMED_A, request({ operation: "ready_pr" })));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.github.already_ready, true);
  assert.equal(payload.github.was_draft, false);
  assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
});

test("an App without a slug is refused rather than trusted", async () => {
  const { handler, stores } = world({ appStatus: 401 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  assert.equal(JSON.parse(response.body).error, "github_error");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

/* ------------------------------------------------------------------ *
 * 8. No token ever leaves
 * ------------------------------------------------------------------ */

test("no GitHub token can appear in a response", async () => {
  const { handler, stores } = world();
  for (const body of [request(), request({ operation: "close_pr" }), request({ operation: "ready_pr" })]) {
    const response = await handler(iamEvent(ASSUMED_A, body));
    assert.equal(response.statusCode, 200);
    assert.equal(response.body.includes(TOKEN), false);
    assert.equal(response.body.includes("ghs_"), false);
    assert.equal(response.body.includes("PRIVATE KEY"), false);
    assert.equal(response.body.includes("Bearer"), false);
    assert.equal(JSON.parse(response.body).token, undefined);
  }
  assert.ok(stores.githubCalls.length >= 3, "the calls actually reached GitHub");
});

test("a token-shaped string echoed back through reason is redacted", async () => {
  const { handler } = world();
  const response = await handler(iamEvent(ASSUMED_A, request({ reason: `leaked ${TOKEN} here` })));
  assert.equal(response.statusCode, 200);
  assert.equal(response.body.includes(TOKEN), false);
});

/* ------------------------------------------------------------------ *
 * The three operations
 * ------------------------------------------------------------------ */

test("approve_and_automerge approves at the pinned commit and enables auto-merge", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, true);
  assert.equal(payload.operation, "approve_and_automerge");
  assert.equal(payload.head_sha, SHA);
  assert.equal(payload.base_branch, "main");
  assert.equal(payload.author, AUTHOR);
  assert.equal(payload.github.review_id, 999);
  assert.equal(payload.github.auto_merge, true);
  assert.equal(payload.github.merge_method, "SQUASH");
  assert.deepEqual(payload.lead, { role_arn: ROLE_A, slug: "otto-lead-a" });
  assert.deepEqual(payload.quota, { key: QUOTA_KEY, used: 1, cap: 20 });
  const review = stores.githubCalls.find((call) => call.url.endsWith("/reviews"));
  assert.equal(review.method, "POST");
  assert.equal(review.headers.authorization, `Bearer ${TOKEN}`);
});

test("close_pr closes the pinned pull request", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, request({ operation: "close_pr" })));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.operation, "close_pr");
  assert.equal(payload.github.state, "closed");
  const patch = stores.githubCalls.find((call) => call.method === "PATCH");
  assert.equal(JSON.parse(patch.body).state, "closed");
  assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
});

test("ready_pr marks a draft pull request ready for review", async () => {
  const { handler, stores } = world({ draft: true });
  const response = await handler(iamEvent(ASSUMED_A, request({ operation: "ready_pr" })));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.operation, "ready_pr");
  assert.equal(payload.github.was_draft, true);
  assert.equal(payload.github.is_draft, false);
  assert.equal(payload.github.already_ready, false);
  const graph = stores.githubCalls.find((call) => call.url === GRAPHQL);
  assert.match(graph.body, /markPullRequestReadyForReview/);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

test("close_pr and ready_pr still require the commit pin", async () => {
  for (const operation of ["close_pr", "ready_pr"]) {
    for (const sha of [undefined, SHA.toUpperCase(), SHA.slice(0, 8)]) {
      const { handler, stores } = world();
      const response = await handler(iamEvent(ASSUMED_A, request({ operation, expected_head_sha: sha })));
      assert.equal(response.statusCode, 400, `${operation} ${sha}`);
      assert.equal(stores.githubCalls.length, 0);
      assert.equal(stores.quota.size, 0);
    }
  }
});

/* ------------------------------------------------------------------ *
 * The board comment (post_board_comment)
 * ------------------------------------------------------------------ */

test("post_board_comment posts one comment to the allow-listed board", async () => {
  const { handler, stores } = world();
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 200, response.body);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, true);
  assert.equal(payload.operation, "post_board_comment");
  assert.equal(payload.repo, REPO);
  assert.equal(payload.issue_number, BOARD_NUMBER);
  assert.equal(payload.comment_id, COMMENT_ID);
  assert.equal(payload.github.state, "commented");
  assert.deepEqual(payload.lead, { role_arn: ROLE_A, slug: "otto-lead-a" });
  assert.equal(payload.quota.key, QUOTA_KEY);
  // The comment text is never reflected back in the response.
  assert.equal(payload.comment, undefined);

  // The token is scoped to exactly the one operation: issues: write.
  const tokenCall = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens"));
  assert.deepEqual(JSON.parse(tokenCall.body), {
    repositories: [REPO.split("/")[1]],
    permissions: { issues: "write" },
  });
  // The board is read authenticated, then the comment is posted with the body.
  const read = stores.githubCalls.find((call) => call.method === "GET" && /\/issues\/\d+$/.test(call.url));
  assert.equal(read.headers.authorization, `Bearer ${TOKEN}`);
  const post = stores.githubCalls.find(
    (call) => call.method === "POST" && /\/issues\/\d+\/comments$/.test(call.url),
  );
  assert.equal(post.headers.authorization, `Bearer ${TOKEN}`);
  assert.deepEqual(JSON.parse(post.body), { body: "RS1 passed; carry WR-2 to R." });
});

test("a board comment never reaches the pull request or GraphQL endpoints", async () => {
  const { handler, stores } = world();
  assert.equal((await handler(iamEvent(ASSUMED_A, boardRequest()))).statusCode, 200);
  const paths = stores.githubCalls.map((call) => call.url);
  assert.equal(paths.some((url) => /\/pulls\//.test(url)), false);
  assert.equal(paths.some((url) => url.endsWith("/reviews")), false);
  assert.equal(paths.some((url) => url === GRAPHQL), false);
});

test("the audit records the comment digest and never the comment text", async () => {
  const { handler, objects } = world();
  const body = "line one\nline two";
  const response = await handler(iamEvent(ASSUMED_A, boardRequest({ comment: body })));
  const payload = JSON.parse(response.body);
  const intent = objects.get(payload.audit.intent_key);
  assert.equal(intent.action, "post_board_comment");
  assert.equal(intent.issue_number, BOARD_NUMBER);
  assert.equal(intent.pull_number, null);
  assert.equal(intent.comment_sha256, createHash("sha256").update(body, "utf8").digest("hex"));
  assert.equal(intent.comment, undefined);
  const result = objects.get(payload.audit.result_key);
  assert.equal(result.outcome, "ok");
  assert.equal(result.mutation_applied, true);
  assert.equal(result.comment_id, COMMENT_ID);
});

test("a board outside the role's allow-list is refused before anything happens", async () => {
  for (const body of [
    boardRequest({ issue_number: 999 }),
    boardRequest({ repo: OTHER_REPO, issue_number: BOARD_NUMBER }),
  ]) {
    const { handler, stores } = world();
    const response = await handler(iamEvent(ASSUMED_A, body));
    assert.equal(response.statusCode, 403, JSON.stringify(body));
    assert.equal(JSON.parse(response.body).error, "board_not_allowed");
    assert.equal(stores.githubCalls.length, 0);
    assert.equal(stores.quota.size, 0);
    assert.equal(stores.auditWrites.length, 1);
    assert.match(stores.auditWrites[0], /\.result\.json$/);
  }
});

test("a role with no boards can post no comment", async () => {
  const { handler, stores } = world();
  const response = await handler(
    iamEvent(ASSUMED_B, boardRequest({ repo: OTHER_REPO, issue_number: 590 })),
  );
  assert.equal(response.statusCode, 403);
  assert.equal(JSON.parse(response.body).error, "board_not_allowed");
  assert.equal(stores.githubCalls.length, 0);
});

test("a board comment needs a positive issue number and a non-empty body", async () => {
  const { handler, stores } = world();
  for (const body of [
    boardRequest({ issue_number: 0 }),
    boardRequest({ issue_number: -1 }),
    boardRequest({ issue_number: "174" }),
    boardRequest({ issue_number: 1.5 }),
    boardRequest({ issue_number: undefined }),
    boardRequest({ comment: undefined }),
    boardRequest({ comment: "" }),
    boardRequest({ comment: "   " }),
    boardRequest({ comment: 42 }),
    boardRequest({ comment: "x".repeat(65537) }),
  ]) {
    const response = await handler(iamEvent(ASSUMED_A, body));
    assert.equal(response.statusCode, 400, JSON.stringify(body).slice(0, 60));
    assert.equal(JSON.parse(response.body).error, "bad_request");
  }
  assert.equal(stores.auditWrites.length, 0);
  assert.equal(stores.githubCalls.length, 0);
});

test("the kill switch blocks a board comment like any other call", async () => {
  const { handler, stores } = world({ killSwitch: "false" });
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 503);
  assert.equal(JSON.parse(response.body).error, "kill_switch_closed");
  assert.equal(stores.githubCalls.length, 0);
});

test("a closed board is refused before any comment is posted", async () => {
  const { handler, stores } = world({ issueState: "closed" });
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 409);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "issue_not_open");
  assert.equal(payload.state, "closed");
  assert.equal(payload.retryable, false);
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/comments")), false);
});

test("a board GitHub cannot describe is refused, not silently passed", async () => {
  const { handler, stores } = world({ issueStatus: 404 });
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 404);
  assert.equal(JSON.parse(response.body).error, "github_error");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/comments")), false);
});

test("a comment whose response never arrived is recorded as an unknown outcome", async () => {
  const { handler, objects } = world({ commentTimeout: true });
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, false);
  assert.equal(payload.error, "comment_outcome_unknown");
  assert.equal(payload.retryable, false);
  assert.equal(payload.next_action, "inspect the issue comments on GitHub before retrying");
  assert.equal(payload.comment_id, null);
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "unknown_after_comment_request");
  assert.equal(result.mutation_applied, "unknown");
});

test("a comment GitHub rejects with a 4xx is a plain refusal, not an unknown write", async () => {
  const { handler, objects } = world({ commentStatus: 422 });
  const response = await handler(iamEvent(ASSUMED_A, boardRequest()));
  assert.equal(response.statusCode, 502);
  assert.equal(JSON.parse(response.body).error, "github_error");
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "denied");
  assert.equal(result.mutation_applied, false);
});

/* ------------------------------------------------------------------ *
 * Configuration and failure handling
 * ------------------------------------------------------------------ */

test("readConfig requires the kill switch, quota table, audit bucket, secret and role map", () => {
  for (const missing of ["GITHUB_LEAD_APP_SECRET_ID", "KILL_SWITCH_PARAM", "QUOTA_TABLE",
                         "AUDIT_BUCKET", "LEAD_ROLE_MAP_JSON"]) {
    const env = baseEnv();
    delete env[missing];
    assert.throws(() => readConfig(env), new RegExp(`${missing} is required`), missing);
  }
  assert.equal(readConfig(baseEnv({ AUDIT_PREFIX: "/audit/" })).auditPrefix, "audit");
  assert.equal(readConfig(baseEnv()).apiBase, API);
  assert.equal(readConfig(baseEnv()).appLoginOverride, "");
  assert.equal(readConfig(baseEnv({ LEAD_APP_LOGIN: "My-App[bot]" })).appLoginOverride, "my-app");
});

test("parseAppSecret accepts JSON, a bare PEM with an app id, and refuses the rest", () => {
  assert.equal(parseAppSecret(SECRET_JSON, "").appId, "424242");
  assert.equal(parseAppSecret(PRIVATE_KEY_PEM, "777").appId, "777");
  assert.equal(parseAppSecret(PRIVATE_KEY_PEM, "777").privateKey, PRIVATE_KEY_PEM);
  assert.throws(() => parseAppSecret(PRIVATE_KEY_PEM, ""), /app_id/);
  assert.throws(() => parseAppSecret("nothing useful", "777"), /private key/);
  assert.throws(() => parseAppSecret(null, "777"), /private key/);
});

test("an unreadable secret or an empty one refuses the call", async () => {
  for (const opts of [{ secretFails: true }, { secretString: null }, { secretString: "{}" }]) {
    const { handler, stores } = world(opts);
    const response = await handler(iamEvent(ASSUMED_A, request()));
    assert.equal(response.statusCode, 503, JSON.stringify(opts));
    assert.equal(JSON.parse(response.body).error, "secret_unavailable");
    assert.equal(stores.githubCalls.length, 0);
  }
});

test("a GitHub failure is reported without echoing credentials", async () => {
  const { handler, stores } = world({ installationStatus: 403 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "github_error");
  assert.match(payload.message, /Resource not accessible by integration/);
  assert.equal(response.body.includes(TOKEN), false);
  assert.equal(response.body.includes("PRIVATE KEY"), false);
  // The minted token was never used, because the installation lookup failed first.
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/access_tokens")), false);
  // The attempt is still on the record, and the quota was still spent.
  assert.equal(stores.auditWrites.length, 2);
  assert.equal(stores.quota.get(QUOTA_KEY), 1);
});

test("a GraphQL error is surfaced without echoing the query or credentials", async () => {
  const { handler } = world({ draft: true, graphqlErrors: [{ message: "Pull request is not mergeable" }] });
  const response = await handler(iamEvent(ASSUMED_A, request({ operation: "ready_pr" })));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "github_error");
  assert.match(payload.message, /Pull request is not mergeable/);
  assert.equal(response.body.includes(TOKEN), false);
});

test("a pull request GitHub declines to describe is refused, not silently passed", async () => {
  const { handler } = world({ pullStatus: 404 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 404);
  assert.equal(JSON.parse(response.body).error, "github_error");
});

test("a pull request with no author is refused rather than assumed safe", async () => {
  const { handler, stores } = world({ author: null });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  assert.equal(JSON.parse(response.body).error, "github_error");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
});

/* ------------------------------------------------------------------ *
 * Partial success, and the TTL attribute
 * ------------------------------------------------------------------ */

test("a failed auto-merge after a successful approval is recorded, not hidden", async () => {
  const { handler, stores, objects } = world({
    automergeErrors: [{ message: "Pull request is not mergeable" }],
  });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, false);
  assert.equal(payload.error, "automerge_failed");
  assert.equal(payload.approved, true);
  assert.equal(payload.auto_merge, false);
  assert.equal(payload.review_id, 999);

  // The review really was submitted before auto-merge failed.
  const review = stores.githubCalls.find((call) => call.url.endsWith("/reviews"));
  assert.ok(review, "the approval reached GitHub");
  assert.equal(JSON.parse(review.body).event, "APPROVE");
  assert.equal(JSON.parse(review.body).commit_id, SHA);

  // The completion object says exactly what happened, and cannot be mistaken
  // for "nothing was mutated".
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "partial_approved_automerge_failed");
  assert.equal(result.error, "automerge_failed");
  assert.equal(result.mutation_applied, true);
  assert.equal(result.review_id, 999);
  assert.equal(result.head_sha, SHA);
  assert.equal(stores.auditWrites.length, 2);
});

test("an auto-merge that silently enables nothing is reported the same way", async () => {
  const { handler, objects } = world({ automergeEmpty: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "automerge_failed");
  assert.equal(payload.approved, true);
  assert.equal(payload.review_id, 999);
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "partial_approved_automerge_failed");
  assert.equal(result.mutation_applied, true);
});

test("a refused approval that never reached GitHub records no partial success", async () => {
  const { handler, objects } = world({ reviewStatus: 422 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "denied");
  assert.equal(result.mutation_applied, false);
  assert.equal(result.review_id, null);
});

test("the quota row stamps the ttl attribute the table is configured to expire", async () => {
  const { handler, stores } = world();
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 200);
  const input = stores.quotaInputs[0];
  assert.ok(Object.values(input.ExpressionAttributeNames).includes(QUOTA_TTL_ATTRIBUTE));

  // The table's TimeToLiveSpecification must name the same attribute, or the
  // rows would accumulate forever.
  const template = readFileSync(new URL("./template.yaml", import.meta.url), "utf8");
  const declared = /TimeToLiveSpecification:\s*\n\s*AttributeName:\s*(\S+)/.exec(template)?.[1];
  assert.equal(declared, QUOTA_TTL_ATTRIBUTE);
});

/* ------------------------------------------------------------------ *
 * Already-clean PRs: auto-merge refused, direct merge completed
 * ------------------------------------------------------------------ */

test("a PR that queues auto-merge reports the queued state", async () => {
  const { handler } = world();
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200);
  const payload = JSON.parse(response.body);
  assert.equal(payload.github.auto_merge, true);
  assert.equal(payload.github.state, "queued_waiting_on_required_reviews_or_checks");
  assert.equal(payload.github.merge_sha, undefined);
});

test("an already-clean PR is merged directly when GitHub refuses auto-merge", async () => {
  const { handler, stores, objects } = world({
    automergeErrors: [{ message: "Pull request is in clean status" }],
  });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 200, response.body);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, true);
  assert.equal(payload.github.state, "merged");
  assert.equal(payload.github.merge_sha, SHA);
  assert.equal(payload.github.merged, true);
  assert.equal(payload.github.auto_merge, false);
  assert.equal(payload.github.review_id, 999);

  // The direct merge is pinned to the exact commit and still uses the role's
  // merge method; GitHub enforces the Ruleset and CODEOWNERS on this call too.
  const merge = stores.githubCalls.find(
    (call) => call.method === "PUT" && call.url.endsWith(`/pulls/7/merge`),
  );
  assert.ok(merge, "the direct merge reached GitHub");
  assert.deepEqual(JSON.parse(merge.body), { sha: SHA, merge_method: "squash" });

  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "ok");
  assert.equal(result.mutation_applied, true);
});

test("a clean-status merge that GitHub rejects is recorded, not hidden", async () => {
  const { handler, objects } = world({
    automergeErrors: [{ message: "Pull request is in clean status" }],
    mergeStatus: 405,
  });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "automerge_failed");
  assert.equal(payload.approved, true);
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "partial_approved_automerge_failed");
  assert.equal(result.mutation_applied, true);
});

/* ------------------------------------------------------------------ *
 * Unacknowledged writes: the approval whose response never arrived
 * ------------------------------------------------------------------ */

test("an approval whose response never arrived is recorded as an unknown outcome", async () => {
  const { handler, objects } = world({ reviewTimeout: true });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  const payload = JSON.parse(response.body);
  assert.equal(payload.ok, false);
  assert.equal(payload.error, "approval_outcome_unknown");
  assert.equal(payload.retryable, false);
  assert.equal(payload.next_action, "inspect PR reviews on GitHub before retrying");
  assert.equal(payload.approved, "unknown");
  assert.equal(payload.review_id, null);

  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.outcome, "unknown_after_approve_request");
  assert.equal(result.mutation_applied, "unknown");
});

test("an approval that GitHub answers with a 5xx is treated as an unknown outcome", async () => {
  const { handler, objects } = world({ reviewStatus: 503 });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 502);
  assert.equal(JSON.parse(response.body).error, "approval_outcome_unknown");
  const result = [...objects.values()].find((record) => record.phase === "result");
  assert.equal(result.mutation_applied, "unknown");
});

/* ------------------------------------------------------------------ *
 * Machine-actionable refusals
 * ------------------------------------------------------------------ */

test("a merged or closed pull request is refused before any mutation", async () => {
  for (const state of ["closed", "merged"]) {
    const { handler, stores } = world({ state });
    const response = await handler(iamEvent(ASSUMED_A, request()));
    assert.equal(response.statusCode, 409, state);
    const payload = JSON.parse(response.body);
    assert.equal(payload.error, "pull_request_not_open");
    assert.equal(payload.state, state);
    assert.equal(payload.retryable, false);
    assert.equal(payload.next_action, "do not retry; PR is already merged or closed");
    assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false);
    assert.equal(stores.githubCalls.some((call) => call.method === "PUT"), false);
  }
});

test("a moved head is a terminal STOP, not something to retry blindly", async () => {
  const { handler } = world({ headSha: MOVED_SHA });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 409);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "head_sha_mismatch");
  assert.equal(
    payload.message,
    "STOP: PR head moved after verification; re-review new commits before approving",
  );
  assert.equal(payload.retryable, false);
  assert.equal(payload.next_action, "re-review PR head before re-running");
});

test("a rate-limited call is retryable and names the window reset", async () => {
  const { handler } = world({ envOverrides: { MAX_APPROVALS_PER_HOUR: "1" } });
  assert.equal((await handler(iamEvent(ASSUMED_A, request()))).statusCode, 200);
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 429);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "rate_limited");
  assert.equal(payload.retryable, true);
  assert.match(payload.reset_at_utc, /^\d{4}-\d{2}-\d{2}T\d{2}:00:00\.000Z$/);
});

test("a closed kill switch is terminal and says so", async () => {
  const { handler } = world({ killSwitch: "false" });
  const response = await handler(iamEvent(ASSUMED_A, request()));
  assert.equal(response.statusCode, 503);
  const payload = JSON.parse(response.body);
  assert.equal(payload.error, "kill_switch_closed");
  assert.equal(payload.retryable, false);
  assert.equal(payload.next_action, "stop and wait for operator to open kill switch");
});

/* ------------------------------------------------------------------ *
 * Per-role verbs, per-repository bases and the green-checks guard
 * ------------------------------------------------------------------ */

/** Whether any call changed something on GitHub (the token mint does not). */
function mutated(stores) {
  return stores.githubCalls.some((call) => call.method !== "GET" && !call.url.endsWith("/access_tokens"));
}

async function send(opts, caller, body) {
  const world_ = world(opts);
  const response = await world_.handler(iamEvent(caller, body));
  return { ...world_, response, payload: JSON.parse(response.body) };
}

const prComment = (repo) => ({ operation: "comment_pr", repo, pull_number: 7, comment: "superseded" });

test("a role that lists no allowed_actions never holds comment_pr", async () => {
  const { response, payload, stores, quota } = await send({}, ASSUMED_A, prComment(REPO));
  assert.equal(response.statusCode, 403);
  assert.equal(payload.error, "operation_not_allowed");
  assert.equal(stores.githubCalls.length, 0);
  assert.equal(quota.size, 0);
});

test("a flat role's close_pr is still held to its base list", async () => {
  const { response, payload, stores } = await send(
    { baseRef: "release/19/plan-75" }, ASSUMED_A, request({ operation: "close_pr" }));
  assert.equal(response.statusCode, 403);
  assert.equal(payload.error, "base_branch_not_allowed");
  assert.equal(mutated(stores), false);
});

test("a per-repository role merges the planning repository's main by auto-merge", async () => {
  const { response, payload, stores } = await send({}, ASSUMED_C, request({ repo: PLANNING }));
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.github.state, "queued_waiting_on_required_reviews_or_checks");
  assert.equal(stores.githubCalls.some((call) => call.url.includes("/check-runs")), false);
});

test("a green release/19/* product pull request is merged directly at the pinned commit", async () => {
  for (const baseRef of ["release/19/main", "release/19/plan-91"]) {
    const checkRuns = [GREEN_RUN, { ...GREEN_RUN, id: 2, name: "skipped", conclusion: "skipped" }];
    const { response, payload, stores, events } = await send(
      {
        baseRef,
        checkRuns,
        statuses: [{ context: "ci/legacy", state: "success" }],
        // A dormant app (Claude Code) leaves a queued, run-less suite behind
        // forever; only an app on the dormant list is ignored this way.
        checkSuites: [GREEN_SUITE, { app: { slug: "claude" }, status: "queued", conclusion: null, latest_check_runs_count: 0 }],
      },
      ASSUMED_C, request({ repo: PRODUCT }));
    assert.equal(response.statusCode, 200, response.body);
    assert.equal(payload.github.state, "merged");
    assert.equal(payload.github.green_checks_merge, true);
    assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
    const merge = stores.githubCalls.find((call) => call.method === "PUT" && call.url.endsWith("/pulls/7/merge"));
    assert.equal(JSON.parse(merge.body).sha, SHA);
    // The checks are read before anything is written.
    const firstCheck = events.findIndex((event) => event.includes("/check-runs"));
    const review = events.findIndex((event) => event.endsWith("/reviews"));
    assert.ok(firstCheck !== -1 && firstCheck < review, events.join("\n"));
  }
});

test("a release/19/* merge is refused unless every check is finished and green", async () => {
  const pending = { name: "slow", status: "in_progress", conclusion: null };
  const late = Array.from({ length: 100 }, (_, i) => ({ ...GREEN_RUN, id: i + 1, name: `ok-${i}` }));
  const cases = [
    { checkRuns: [GREEN_RUN, { name: "unit", status: "completed", conclusion: "failure" }], retryable: false },
    { checkRuns: [GREEN_RUN, { name: "t", status: "completed", conclusion: "timed_out" }], retryable: false },
    { checkRuns: [GREEN_RUN, pending], retryable: true },
    { statuses: [{ context: "deploy", state: "error" }], retryable: false },
    { statuses: [{ context: "deploy", state: "pending" }], retryable: true },
    { checkRuns: [], retryable: true },
    // A workflow still running, whose next job has no check run yet.
    { checkSuites: [GREEN_SUITE, { app: { slug: "actions" }, status: "in_progress", latest_check_runs_count: 1 }], retryable: true },
    // A workflow that never started has a red suite and no check run.
    { checkSuites: [{ app: { slug: "actions" }, status: "completed", conclusion: "startup_failure", latest_check_runs_count: 0 }], retryable: false },
    // A failure past the first page still counts.
    { checkRuns: [...late, { name: "last", status: "completed", conclusion: "failure" }], retryable: false },
  ];
  for (const { retryable, ...opts } of cases) {
    const { response, payload, stores } = await send(
      { baseRef: "release/19/main", ...opts }, ASSUMED_C, request({ repo: PRODUCT }));
    assert.equal(response.statusCode, 409, response.body);
    assert.equal(payload.error, "checks_not_green");
    assert.equal(payload.retryable, retryable, response.body);
    assert.equal(mutated(stores), false);
  }
});

test("an unfinished github-actions suite is never ignored, even with no runs", async () => {
  // Astra P0 #3: a suite that is not `completed` blocks the merge. A run-less
  // suite is only ignorable for an explicitly dormant, non-CI app, so an
  // `in_progress` or `queued` `github-actions` suite with zero (or a missing)
  // run count must be refused, and so must an app nobody has vetted.
  const cases = [
    // green run + in_progress github-actions suite with zero runs
    { checkSuites: [{ app: { slug: "github-actions" }, status: "in_progress", latest_check_runs_count: 0 }] },
    // green run + queued github-actions suite with the count missing entirely
    { checkSuites: [{ app: { slug: "github-actions" }, status: "queued" }] },
    // green run + queued suite from an app that is not on the dormant list
    { checkSuites: [{ app: { slug: "some-unvetted-app" }, status: "queued", latest_check_runs_count: 0 }] },
    // a running github-actions suite that does carry pending runs
    { checkSuites: [{ app: { slug: "github-actions" }, status: "in_progress", latest_check_runs_count: 2 }] },
    // the dormant app is only exempt while `queued`: once it is running, stop
    { checkSuites: [{ app: { slug: "claude" }, status: "in_progress", latest_check_runs_count: 0 }] },
  ];
  for (const opts of cases) {
    const { response, payload, stores } = await send(
      { baseRef: "release/19/main", checkSuites: [GREEN_SUITE, ...opts.checkSuites] }, ASSUMED_C, request({ repo: PRODUCT }));
    assert.equal(response.statusCode, 409, JSON.stringify(opts) + response.body);
    assert.equal(payload.error, "checks_not_green", JSON.stringify(opts));
    assert.equal(payload.retryable, true, JSON.stringify(opts));
    assert.equal(mutated(stores), false, JSON.stringify(opts));
  }
});

test("only a dormant app's run-less queued suite is ignored", async () => {
  const { response, payload } = await send(
    {
      baseRef: "release/19/main",
      checkRuns: [GREEN_RUN],
      checkSuites: [
        { app: { slug: "claude" }, status: "queued", conclusion: null, latest_check_runs_count: 0 },
        GREEN_SUITE,
      ],
    },
    ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.github.state, "merged");
  assert.equal(payload.github.green_checks_merge, true);
});

/** The App the broker itself runs as; `id` is the one `SECRET_JSON` carries. */
const OWN_APP = { id: 424242, slug: "banodoco-otto-lead" };
/** The run-less suite the App's own `checks: write` opens for itself. */
const ownSuite = (extra = {}) => ({
  id: 77, app: OWN_APP, head_sha: SHA, status: "queued", conclusion: null,
  latest_check_runs_count: 0, ...extra,
});

test("the broker's own run-less queued suite never blocks a guarded merge", async () => {
  // RM#22/8275264080: the App's org-wide `checks: write` makes GitHub open a
  // permanently `queued`, run-less suite of its own on every repository the
  // installation covers -- including the bases `commitChecks` reads because
  // they carry no trusted-verdict rule, where no publisher can outrank it. On
  // banodoco/Steerable-Motion#137 (b025d9b773b3, suite 143634906130) that suite
  // alone refused a `mergeStateStatus: CLEAN` pull request on an otherwise
  // green commit.
  assert.equal(JSON.parse(SECRET_JSON).app_id, String(OWN_APP.id));
  const { response, payload, stores } = await guarded({
    checkRuns: [GREEN_RUN],
    checkSuites: [GREEN_SUITE, ownSuite()],
  });
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.github.state, "merged");
  assert.equal(payload.github.green_checks_merge, true);
  assert.equal(mutated(stores), true);

  // The identity is read from the secret already in hand: even with the
  // reviewer login pinned to the App's own slug -- so a secret naming some
  // other id still recognises the suite -- no `/app` request is spent on it.
  const pinned = await guarded({
    envOverrides: { LEAD_APP_LOGIN: "Banodoco-Otto-Lead[bot]" },
    secretString: JSON.stringify({ app_id: "999999", private_key: PRIVATE_KEY_PEM }),
    checkRuns: [GREEN_RUN],
    checkSuites: [GREEN_SUITE, ownSuite()],
  });
  assert.equal(pinned.response.statusCode, 200, pinned.response.body);
  assert.equal(pinned.payload.github.state, "merged");
  assert.equal(pinned.stores.githubCalls.some(({ url }) => url === `${API}/app`), false);
});

test("the own-App exemption never widens past a run-less queued suite", async () => {
  // A check run GitHub has already attached to the App's own suite id.
  const attached = { ...GREEN_RUN, id: 2, app: OWN_APP, check_suite: { id: 77 } };
  const cases = [
    // Running is never ignorable: the App's next job may still report.
    { suite: ownSuite({ status: "in_progress" }), retryable: true },
    // Queued, but GitHub already counts a run inside it.
    { suite: ownSuite({ latest_check_runs_count: 1 }), retryable: true },
    // Queued with a zero count, yet a run is attached to that very suite.
    { suite: ownSuite(), runs: [GREEN_RUN, attached], retryable: true },
    // Finished red.
    { suite: ownSuite({ status: "completed", conclusion: "failure" }), retryable: false },
    // An app nobody has vetted, whatever it is called.
    { suite: { ...ownSuite(), app: { id: 601234, slug: "some-unvetted-app" } }, retryable: true },
    // `github-actions` is never ignorable, even with the reviewer login pinned.
    { suite: { ...ownSuite(), app: ACTIONS }, env: { LEAD_APP_LOGIN: "banodoco-otto-lead" }, retryable: true },
  ];
  for (const { suite, runs = [GREEN_RUN], env, retryable } of cases) {
    const { response, payload, stores } = await guarded({
      ...(env ? { envOverrides: env } : {}),
      checkRuns: runs,
      checkSuites: [GREEN_SUITE, suite],
    });
    const context = JSON.stringify(suite) + response.body;
    assert.equal(response.statusCode, 409, context);
    assert.equal(payload.error, "checks_not_green", context);
    assert.equal(payload.retryable, retryable, context);
    assert.equal(mutated(stores), false, context);
  }
});

// GitHub's Checks response does not carry run_attempt; the separate Actions
// job and workflow records must corroborate it on the pinned commit.
function actionCheck(id, conclusion, runId = 42, suiteId = 20) {
  return {
    id, app: ACTIONS, head_sha: SHA, check_suite: { id: suiteId },
    name: "unit", status: "completed", conclusion,
    url: `${API}/repos/${PRODUCT}/check-runs/${id}`,
    details_url: `https://github.com/${PRODUCT}/actions/runs/${runId}/job/${id}`,
  };
}

function job(check, attempt) {
  return {
    id: check.id, run_id: 42, run_attempt: attempt, head_sha: SHA, check_run_url: check.url,
    name: check.name, status: check.status, conclusion: check.conclusion,
  };
}

function rerun() {
  const first = actionCheck(1, "failure");
  const second = actionCheck(2, "success");
  const jobs = [job(first, 1), job(second, 2)];
  return {
    checkRuns: [first, second],
    checkSuites: [suite(20, ACTIONS)],
    workflow: {
      id: 42, workflow_id: 8, run_attempt: 2, check_suite_id: 20,
      head_sha: SHA, status: "completed", conclusion: "success",
    },
    jobs, latestJobs: [jobs[1]],
  };
}

function guarded(opts) {
  return send({ baseRef: "release/19/main", ...opts }, ASSUMED_C, request({ repo: PRODUCT }));
}

async function refusedChecks(opts, reason) {
  const { response, payload, stores } = await guarded(opts);
  assert.equal(response.statusCode, 409, response.body);
  assert.equal(payload.error, "checks_not_green");
  assert.ok(payload.checks.includes(reason), response.body);
  assert.equal(mutated(stores), false);
}

test("a verified newer attempt of the same Actions run supersedes a failure in either order", async () => {
  for (const reverse of [false, true]) {
    const opts = rerun();
    if (reverse) {
      opts.checkRuns.reverse();
      opts.jobs.reverse();
    }
    const { response, payload, stores } = await guarded(opts);
    assert.equal(response.statusCode, 200, response.body);
    assert.equal(payload.github.state, "merged");
    assert.equal(payload.github.green_checks_merge, true);
    const reads = stores.githubCalls.filter(({ url }) => url.includes("/actions/runs/"));
    assert.ok(reads.every(({ method, headers }) => method === "GET" && headers.authorization === `Bearer ${TOKEN}`));
  }
});

test("identical observations of one verified job and attempt count once, conflicting ones never do", async () => {
  const opts = rerun();
  const check = opts.checkRuns[1];
  opts.checkRuns = [check, { ...check }];
  opts.jobs = opts.latestJobs;
  const { response, payload } = await guarded({ ...opts, statuses: [{ context: "deploy", state: "error" }] });
  assert.equal(response.statusCode, 409, response.body);
  assert.match(payload.message, /^1 of 2 checks are not green/);
  opts.checkRuns[0] = { ...check, conclusion: "failure" };
  await refusedChecks(opts, "unit: failure");
});

test("two workflows with a unit job on one SHA never collapse a red check or suite", async () => {
  for (const reverse of [false, true]) {
    const first = actionCheck(1, "failure");
    const second = actionCheck(2, "success", 43, 21);
    const opts = { checkRuns: [first, second], checkSuites: [suite(20, ACTIONS), suite(21, ACTIONS)] };
    if (reverse) {
      opts.checkRuns.reverse();
      opts.checkSuites.reverse();
    }
    await refusedChecks(opts, "unit: failure");
    first.conclusion = "success";
    const both = await guarded(opts);
    assert.equal(both.response.statusCode, 200, both.response.body);
    opts.checkSuites.find(({ id }) => id === 20).conclusion = "failure";
    await refusedChecks(opts, "github-actions suite: failure");
  }
});

test("a red job inherited into the latest attempt is retained even beside a green unit", async () => {
  const opts = rerun();
  opts.latestChecks = [opts.checkRuns[1]];
  opts.latestJobs = opts.jobs;
  await refusedChecks(opts, "unit: failure");
});

test("a red from the newer attempt, or two different unit jobs in one attempt, still blocks", async () => {
  const opts = rerun();
  opts.jobs[0].run_attempt = 2;
  opts.jobs[1].run_attempt = 1;
  opts.latestJobs = [opts.jobs[0]];
  await refusedChecks(opts, "unit: failure");
  opts.jobs[1].run_attempt = 2;
  opts.latestJobs = [opts.jobs[1]];
  await refusedChecks(opts, "unit: failure");
});

test("unproven lineage cannot clear a red, including a different run, suite, SHA or job", async () => {
  for (const mutate of [
    (o) => { delete o.checkRuns[0].details_url; },
    (o) => { o.checkRuns[1] = actionCheck(2, "success", 43); },
    (o) => { o.workflow.check_suite_id = 21; },
    (o) => { o.workflow.head_sha = MOVED_SHA; },
    (o) => { delete o.workflow.workflow_id; },
    (o) => { o.jobs[1].run_id = 43; },
    (o) => { delete o.jobs[0].run_attempt; },
    (o) => { o.jobs[1].check_run_url = o.jobs[0].check_run_url; },
    (o) => { delete o.checkRuns[0].url; delete o.jobs[0].check_run_url; },
    (o) => { o.jobs.shift(); },
    (o) => { o.latestJobs = []; },
    (o) => { o.latestJobs = [{ ...o.jobs[1], run_attempt: 1 }]; },
  ]) {
    const opts = rerun();
    mutate(opts);
    await refusedChecks(opts, "unit: failure");
  }
});

test("missing or ambiguous evidence is red even when an observation claims success", async () => {
  for (const check of [
    { name: "unit", status: "completed", conclusion: "success" },
    { ...GREEN_RUN, check_suite: null },
    { ...GREEN_RUN, head_sha: MOVED_SHA },
    { ...GREEN_RUN, app: { id: 99, slug: "ci" } },
    { ...GREEN_RUN, id: null },
  ]) {
    await refusedChecks({ checkRuns: [check] }, "unit: unverified");
  }
  const opts = rerun();
  opts.jobs[0].conclusion = opts.checkRuns[0].conclusion = "success";
  delete opts.jobs[1].run_attempt;
  await refusedChecks(opts, "unit: unverified");
});

test("unreadable Actions lineage retains the failure without widening the merge token", async () => {
  for (const status of [403, 422]) {
    await refusedChecks({ ...rerun(), workflowStatus: status }, "unit: failure");
    await refusedChecks({ ...rerun(), jobsStatus: status, tokenRejectsChecksScopes: true }, "unit: failure");
  }
});

test("same-named third-party checks never supersede a failure by time, app or job name", async () => {
  const first = { ...GREEN_RUN, conclusion: "failure", started_at: "2026-01-02T03:00:00Z" };
  const later = { ...GREEN_RUN, id: 2, started_at: "2026-01-02T03:05:00Z" };
  await refusedChecks({ checkRuns: [first, later] }, "unit: failure");
  const other = suite(12, { id: 11, slug: "another-ci" });
  await refusedChecks({
    checkRuns: [first, { ...later, app: other.app, check_suite: { id: other.id } }],
    checkSuites: [GREEN_SUITE, other],
  }, "unit: failure");
});

test("a run-less failing suite is never hidden behind another workflow's success", async () => {
  await refusedChecks({
    checkRuns: [actionCheck(9, "success")],
    checkSuites: [suite(20, ACTIONS), { ...suite(30, ACTIONS, "startup_failure"), latest_check_runs_count: 0 }],
  }, "github-actions suite: startup_failure");
});

test("a base that moved or is unreadable after the checks were read stops the merge", async () => {
  // Astra P2 #29: the base commit is re-read and compared, not just its name.
  for (const opts of [{ rereadBaseSha: MOVED_SHA }, { baseSha: null }]) {
    const { response, payload, stores } = await send(
      { baseRef: "release/19/main", ...opts }, ASSUMED_C, request({ repo: PRODUCT }));
    assert.equal(response.statusCode, 502, JSON.stringify(opts) + response.body);
    assert.equal(payload.error, "automerge_failed", JSON.stringify(opts));
    assert.equal(stores.githubCalls.some((call) => call.method === "PUT"), false, JSON.stringify(opts));
  }
});

test("a merge GitHub does not confirm is never reported as merged", async () => {
  // Astra P2 #29: `merged: true` and the resulting commit sha are both
  // required. A 200 without them fails closed, and the pull request head sha is
  // never substituted for a merge commit GitHub did not return.
  for (const mergeBody of [
    { merged: false, message: "Pull Request is not mergeable" },
    { merged: true, message: "GitHub did not name a commit" },
    { sha: MOVED_SHA, message: "GitHub did not say it merged" },
  ]) {
    const { handler } = world({
      automergeErrors: [{ message: "Pull request is in clean status" }],
      mergeBody,
    });
    const response = await handler(iamEvent(ASSUMED_A, request()));
    assert.equal(response.statusCode, 502, JSON.stringify(mergeBody) + response.body);
    const payload = JSON.parse(response.body);
    assert.equal(payload.error, "automerge_failed", JSON.stringify(mergeBody));
    // The falsy/unconfirmed response never produces a merge outcome at all.
    assert.equal(payload.github, undefined, JSON.stringify(mergeBody));
    assert.equal(payload.merge_sha, undefined, JSON.stringify(mergeBody));
  }
});

test("unreadable checks refuse a release/19/* merge", async () => {
  const { response, payload, stores } = await send(
    { baseRef: "release/19/main", checksStatus: 403 }, ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 502);
  assert.equal(payload.error, "github_error");
  assert.equal(mutated(stores), false);
});

test("a pull request retargeted after its checks were read is not merged", async () => {
  const { response, payload, stores } = await send(
    { baseRef: "release/19/main", rereadBaseRef: "main" }, ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 502);
  assert.equal(payload.error, "automerge_failed");
  assert.equal(stores.githubCalls.some((call) => call.method === "PUT"), false);
});

test("product main and other release lines are refused for every pull request verb", async () => {
  const sha = { expected_head_sha: SHA, pull_number: 7, repo: PRODUCT };
  for (const baseRef of ["main", "release/18/main", "release/20/main", "release/19/a/b"]) {
    for (const body of [
      request({ repo: PRODUCT }),
      { operation: "ready_pr", ...sha },
      { operation: "close_pr", ...sha },
      prComment(PRODUCT),
    ]) {
      const { response, payload, stores } = await send({ baseRef, draft: true }, ASSUMED_C, body);
      assert.equal(response.statusCode, 403, `${body.operation} ${baseRef}`);
      assert.equal(payload.error, "base_branch_not_allowed", `${body.operation} ${baseRef}`);
      assert.equal(mutated(stores), false);
    }
  }
});

test("a stale release/19 plan pull request is closed only by the release/19 lead", async () => {
  const body = request({ operation: "close_pr", repo: PRODUCT });
  const own = await send({ baseRef: "release/19/plan-75" }, ASSUMED_C, body);
  assert.equal(own.response.statusCode, 200, own.response.body);
  const other = await send({ baseRef: "release/19/plan-75" }, ASSUMED_D, body);
  assert.equal(other.response.statusCode, 403);
  assert.equal(mutated(other.stores), false);
});

test("comment_pr comments on a pull request with pull request scope only", async () => {
  const { response, payload, stores } = await send(
    { baseRef: "release/19/plan-75" }, ASSUMED_C, prComment(PRODUCT));
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.pull_number, 7);
  const mint = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens"));
  assert.deepEqual(JSON.parse(mint.body).permissions, { pull_requests: "write" });
  const post = stores.githubCalls.find((call) => call.url.endsWith("/issues/7/comments"));
  assert.equal(JSON.parse(post.body).body, "superseded");
});

test("comment_pr refuses a number that is not a pull request", async () => {
  const { response, stores } = await send({ pullStatus: 404 }, ASSUMED_C, prComment(PRODUCT));
  assert.equal(response.statusCode, 404);
  assert.equal(mutated(stores), false);
});

test("base rules are exact names or a one-segment prefix wildcard, and fail closed", () => {
  const map = parseLeadRoleMap(JSON.stringify({
    wild: { repositories: [REPO], allowed_repo_bases: { [REPO]: ["*", "/*", "release*", "*/main", "release/*/*", "release/*/main/*", "re*lease/19/main"] } },
    flat: { repositories: [REPO], base_branches: ["release/*", "main"] },
    unreadableGuard: { repositories: [REPO], base_branches: ["main"], require_green_checks: "release/19/*" },
    unreadableActions: { repositories: [REPO], base_branches: ["main"], allowed_actions: "close_pr" },
    unlisted: { repositories: [REPO], allowed_repo_bases: { [OTHER_REPO]: ["main"] } },
    perRepo: { repositories: [REPO, OTHER_REPO], base_branches: ["main"], allowed_repo_bases: { [REPO]: ["x"] } },
  }));
  assert.equal(map.wild, undefined);
  assert.equal(map.unreadableGuard, undefined);
  assert.equal(map.unlisted, undefined);
  assert.deepEqual(map.flat.base_branches, ["main"]);
  assert.deepEqual(map.unreadableActions.actions, []);
  assert.equal(map.flat.actions.includes("comment_pr"), false);
  // Once per-repository bases are stated, the flat list grants nothing.
  assert.deepEqual(basesFor(map.perRepo, "approve_and_automerge", OTHER_REPO), []);
});

/* ------------------------------------------------------------------ *
 * Trusted landing verdict (release/<N>/main) and the middle-segment base rule
 * ------------------------------------------------------------------ */

test("a middle `*` matches exactly one segment and never main, a path or a nested branch", () => {
  const rules = ["release/*/main"];
  // The release line names the ids the landing policy evaluates (`^release/[0-9]+/main$`): digits alone.
  for (const branch of ["release/19/main", "release/20/main", "release/21/main", "release/0/main", "release/007/main"]) {
    assert.equal(baseAllowed(rules, branch), true, branch);
  }
  for (const branch of ["main", "release/main/main", "release/19/plan-80", "release/19/a/main", "release//main",
    "release/19/main/extra", "release/main", "hotfix/19/main", "release/19 /main", "release/1\\9/main",
    "release/foo/main", "release/19.1/main", "release/r_2-x/main", "release/1e2/main", "release/19a/main", null, ""]) {
    assert.equal(baseAllowed(rules, branch), false, String(branch));
  }
  // A middle `*` that is not the release line keeps the wider segment alphabet.
  for (const branch of ["hotfix/19/main", "hotfix/19-1/main", "hotfix/r_2-x/main"]) {
    assert.equal(baseAllowed(["hotfix/*/main"], branch), true, branch);
  }
  assert.equal(baseAllowed(["hotfix/*/main"], "hotfix/main/main"), false);
  // The same form is available in the flat list; the trailing form is not widened there.
  const map = parseLeadRoleMap(JSON.stringify({
    flat: { repositories: [REPO], base_branches: ["main", "release/*/main", "release/19/*"] },
  }));
  assert.deepEqual(map.flat.base_branches, ["main", "release/*/main"]);
});

const VERDICT_BINDING = (over = {}) => {
  const f = { repo: PRODUCT, pr: 7, base_ref: "release/19/main", base: BASE_SHA, head: SHA, tree: TREE_SHA, ...over };
  return `landing-verdict/v1|repo=${f.repo}|pr=${f.pr}|base_ref=${f.base_ref}|base=${f.base}|head=${f.head}|tree=${f.tree}`;
};

/**
 * The protected landing policy fixture: a version 2 document whose digest for PRODUCT
 * (`POLICY_SHA`) was computed by the publisher's own `landing_verdict.policy_sha`
 * (canonical JSON, sorted keys, non-ASCII escaped), so the Node digest is checked against Python's.
 */
const POLICY = {
  version: 2,
  landing: { branches: ["^release/\\d+/main$"], reasons: ["ok", "é☃😀"], zeta: null, alpha: true },
  repositories: {
    [PRODUCT]: { jobs: [{ job: "unit", required: true }, { job: "lint", required: false }], coverage: 3, b: { y: 1, x: 2 } },
    "example-org/other": {},
  },
};
const POLICY_SHA = "0fd7a2dc7ab1793d6714e6eb49c55cf717884cac876f93b757eafe72576447aa";
/** The same policy with this repository's inventory tightened: what a withdrawn grant looks like. */
const REVISED_POLICY = { ...POLICY, repositories: { ...POLICY.repositories, [PRODUCT]: { ...POLICY.repositories[PRODUCT], coverage: 4 } } };
/** The publisher's summary: the machine header, a blank line, then the prose. */
const verdictSummary = (policySha = POLICY_SHA) =>
  `verdict_reason=ok\nconclusion=success\npolicy_sha=${policySha}\nevidence_sha256=${"a".repeat(64)}\n\nno new failures`;

/** The publisher's check run for the fixture candidate; `over` makes it wrong in one way. */
const verdictRun = (over = {}) => ({
  id: 9001, name: VERDICT_NAME, head_sha: SHA, app: { id: VERDICT_APP_ID, slug: "banodoco-otto-lead" },
  status: "completed", conclusion: "success", external_id: VERDICT_BINDING(),
  html_url: "https://github.com/example-org/product/runs/9001",
  output: { title: "landing", summary: verdictSummary() },
  ...over,
});

function verdictEnv(rule = {}) {
  return {
    envOverrides: {
      LEAD_ROLE_MAP_JSON: JSON.stringify({
        "verdict-lead": {
          repositories: [PRODUCT, ASTRID],
          allowed_actions: ["approve_and_automerge", "ready_pr"],
          allowed_repo_bases: { [PRODUCT]: ["release/*/main", "release/19/plan-80"], [ASTRID]: ["main"] },
          require_green_checks: ["release/19/plan-80"],
          trusted_verdict_checks: {
            [PRODUCT]: [{ base: "release/*/main", check_name: VERDICT_NAME, app_id: VERDICT_APP_ID, merge_method: "MERGE", policy_repo: ASTRID, policy_ref: "main", policy_path: "ci/required-checks.json", ...rule }],
          },
        },
      }),
    },
  };
}

const landing = (opts, over = {}) => send(
  { baseRef: "release/19/main", mergeBody: { sha: MERGE_SHA, merged: true }, ...verdictEnv(), checkRuns: [verdictRun()], ...opts },
  ASSUMED_V, request({ repo: PRODUCT, ...over }));

/**
 * The same role, with `trusted_verdict_checks` set to a raw value: the whole
 * key (`whole`), or the single `PRODUCT` rule list.
 */
function verdictEnvRaw(value, { whole = false } = {}) {
  const env = verdictEnv();
  const map = JSON.parse(env.envOverrides.LEAD_ROLE_MAP_JSON);
  map["verdict-lead"].trusted_verdict_checks = whole ? value : { [PRODUCT]: value };
  env.envOverrides.LEAD_ROLE_MAP_JSON = JSON.stringify(map);
  return env;
}

test("a success is read as a pass only with a `verdict_reason=ok` header on the first line", async () => {
  const cases = [
    // the publisher's own shape: the machine header first, prose after it
    [`verdict_reason=ok\npolicy_sha=${POLICY_SHA}`, true],
    [`verdict_reason=ok\npolicy_sha=${POLICY_SHA}\n\nseventeen files changed, no new failures`, true],
    [`  verdict_reason=ok  \npolicy_sha=${POLICY_SHA}`, true],
    // the reason alone is a success the broker cannot tie to a policy
    ["verdict_reason=ok", false],
    ["verdict_reason=ok\nseventeen files changed, no new failures", false],
    [undefined, false],
    ["", false],
    ["no new failures", false],
    ["no new failures\nverdict_reason=ok", false],
    ["verdict_reason=ok now", false],
    ["verdict_reason=OK", false],
    ["verdict_reason=waive_everything", false],
    ["verdict_reason=new_failure", false],
    ["verdict_reason=waiting_for_evidence", false],
    ["verdict-reason=ok", false],
    [null, false],
  ];
  for (const [summary, passes] of cases) {
    const { response, payload, stores } = await landing({ checkRuns: [verdictRun({ output: { title: "landing", summary } })] });
    if (passes) {
      assert.equal(response.statusCode, 200, `${summary}: ${response.body}`);
      assert.equal(payload.github.landing_verdict_merge, true);
      continue;
    }
    assert.equal(response.statusCode, 409, `${summary}: ${response.body}`);
    assert.equal(payload.error, "verdict_binding_mismatch", String(summary));
    assert.equal(payload.owner, "landing verdict publisher");
    assert.equal(payload.verdict.reason, "verdict_binding_mismatch");
    assert.equal(mutated(stores), false, `${summary}: nothing is written on a refusal`);
  }
  // a summary object that carries no header at all is the same refusal
  for (const output of [undefined, null, {}, { summary: 7 }]) {
    const { response, payload } = await landing({ checkRuns: [verdictRun({ output })] });
    assert.equal(response.statusCode, 409, JSON.stringify(output));
    assert.equal(payload.error, "verdict_binding_mismatch");
  }
});

test("a trusted success on release/19/main and a future release/20/main merges as a two-parent MERGE at the pinned head", async () => {
  for (const release of ["release/19/main", "release/20/main"]) {
    const base_ref = release;
    const { response, payload, stores, events, objects } = await landing(
      { baseRef: release, checkRuns: [verdictRun({ external_id: VERDICT_BINDING({ base_ref }) })] });
    assert.equal(response.statusCode, 200, response.body);
    assert.equal(payload.github.state, "merged");
    assert.equal(payload.github.merge_method, "MERGE");
    assert.equal(payload.github.landing_verdict_merge, true);
    assert.deepEqual(payload.github.landing_verdict.merge_parents, [BASE_SHA, SHA]);
    assert.equal(payload.github.landing_verdict.run_id, 9001);
    assert.equal(payload.github.landing_verdict.evidence_url, "https://github.com/example-org/product/runs/9001");
    assert.equal(payload.github.green_checks_merge, undefined);
    // A synchronous, head-pinned REST merge: never the deferred GraphQL auto-merge.
    assert.equal(stores.githubCalls.some((call) => call.url === GRAPHQL), false);
    const merge = stores.githubCalls.find((call) => call.method === "PUT" && call.url.endsWith("/pulls/7/merge"));
    assert.deepEqual(JSON.parse(merge.body), { sha: SHA, merge_method: "merge" });
    // The raw all-checks read is replaced by the verdict, and the verdict is read before any write.
    assert.equal(stores.githubCalls.some((call) => call.url.includes("/check-suites")), false);
    const read = events.findIndex((event) => event.includes("check_name="));
    assert.ok(read !== -1 && read < events.findIndex((event) => event.endsWith("/reviews")), events.join("\n"));
    const result = [...objects.entries()].find(([key]) => key.endsWith(".result.json"))[1];
    assert.equal(result.landing_verdict.app_id, VERDICT_APP_ID);
    assert.equal(result.merge_sha, MERGE_SHA);
  }
});

test("raw red checks do not block a trusted verdict, and no other base inherits the opt-in", async () => {
  // red product jobs beside the verdict are diagnostic only
  const red = { id: 5, name: "unit", head_sha: SHA, app: ACTIONS, status: "completed", conclusion: "failure" };
  const ok = await landing({ checkRuns: [red, verdictRun()] });
  assert.equal(ok.response.statusCode, 200, ok.response.body);
  // product main is not a base the role holds at all
  const main = await landing({ baseRef: "main" });
  assert.equal(main.response.statusCode, 403);
  assert.equal(main.payload.error, "base_branch_not_allowed");
  assert.equal(mutated(main.stores), false);
  // a base the role holds but did not opt in keeps the strict all-checks-green guard
  const strict = await landing({ baseRef: "release/19/plan-80", checkRuns: [red, GREEN_RUN] });
  assert.equal(strict.response.statusCode, 409);
  assert.equal(strict.payload.error, "checks_not_green");
  assert.equal(mutated(strict.stores), false);
  const green = await landing({ baseRef: "release/19/plan-80", checkRuns: [GREEN_RUN], mergeBody: undefined });
  assert.equal(green.response.statusCode, 200, green.response.body);
  assert.equal(green.payload.github.green_checks_merge, true);
  assert.equal(green.payload.github.merge_method, "SQUASH");
  assert.equal(green.payload.github.landing_verdict_merge, undefined);
  // another repository on its own main still queues a SQUASH auto-merge
  const astrid = await send({ ...verdictEnv() }, ASSUMED_V, request({ repo: ASTRID }));
  assert.equal(astrid.response.statusCode, 200, astrid.response.body);
  assert.equal(astrid.payload.github.state, "queued_waiting_on_required_reviews_or_checks");
  const queued = astrid.stores.githubCalls.find((call) => call.url === GRAPHQL && String(call.body).includes("enablePullRequestAutoMerge"));
  assert.equal(JSON.parse(queued.body).variables.mergeMethod, "SQUASH");
});

test("a role that was never opted in keeps the default behaviour on release branches", async () => {
  const { response, payload, stores } = await send({ baseRef: "release/19/main", checkRuns: [verdictRun()] }, ASSUMED_C, request({ repo: PRODUCT }));
  assert.equal(response.statusCode, 409, response.body);
  assert.equal(payload.error, "checks_not_green");
  assert.equal(stores.githubCalls.some((call) => call.url.includes("check_name=")), false);
  assert.equal(mutated(stores), false);
});

test("a forged same-named verdict from any other publisher is never evidence", async () => {
  for (const app of [ACTIONS, { id: 10, slug: "ci" }, { id: VERDICT_APP_ID + 1, slug: "banodoco-otto-lead" }, null]) {
    const { response, payload, stores } = await landing({ checkRuns: [verdictRun({ app, id: 9002 })] });
    assert.equal(response.statusCode, 403, response.body);
    assert.equal(payload.error, "authority");
    assert.equal(mutated(stores), false);
  }
  // beside a genuine failure it still cannot lift it
  const both = await landing({ checkRuns: [verdictRun({ conclusion: "failure", output: { summary: "verdict_reason=new_failure" } }), verdictRun({ app: ACTIONS, id: 9999 })] });
  assert.equal(both.payload.error, "new_failure");
  assert.equal(mutated(both.stores), false);
});

test("an unfinished, neutral, skipped or failed verdict is refused with its structured reason", async () => {
  const fail = (reason, extra = {}) => verdictRun({ conclusion: "failure", output: { summary: `${reason}\nthree new failures` }, ...extra });
  const cases = [
    [[], "waiting_for_evidence", true],
    [[verdictRun({ status: "in_progress", conclusion: null })], "waiting_for_evidence", true],
    [[verdictRun({ status: "queued", conclusion: null })], "waiting_for_evidence", true],
    [[verdictRun({ conclusion: "neutral" })], "waiting_for_evidence", true],
    [[verdictRun({ conclusion: "skipped" })], "waiting_for_evidence", true],
    [[verdictRun({ conclusion: "neutral", output: { summary: "verdict_reason=missing_coverage" } })], "missing_coverage", false],
    [[fail("verdict_reason=new_failure")], "new_failure", false],
    [[fail("verdict_reason=missing_coverage")], "missing_coverage", false],
    [[fail("verdict_reason=hard_gate")], "hard_gate", false],
    [[fail("verdict_reason=stale_base")], "stale_base", false],
    [[fail("verdict_reason=authority")], "authority", false],
    [[fail("verdict_reason=waiting_for_evidence")], "waiting_for_evidence", true],
    [[fail("no reason here")], "new_failure", false],
    [[fail("verdict_reason=waive_everything")], "new_failure", false],
    [[verdictRun({ conclusion: "timed_out" })], "new_failure", false],
    [[verdictRun({ conclusion: "cancelled", output: null })], "new_failure", false],
    [[verdictRun({ conclusion: "action_required" })], "new_failure", false],
    // the newest trusted run is the verdict: a later red rerun withdraws an earlier green
    [[verdictRun(), fail("verdict_reason=new_failure", { id: 9100 })], "new_failure", false],
  ];
  for (const [checkRuns, error, retryable] of cases) {
    const { response, payload, stores } = await landing({ checkRuns });
    assert.equal(response.statusCode, 409, `${error}: ${response.body}`);
    assert.equal(payload.error, error);
    assert.equal(payload.retryable, retryable);
    assert.equal(payload.verdict.check_name, VERDICT_NAME);
    assert.equal(payload.verdict.app_id, VERDICT_APP_ID);
    assert.equal(mutated(stores), false, `${error}: nothing is written on a refusal`);
  }
  const evidence = await landing({ checkRuns: [verdictRun({ conclusion: "failure", output: { summary: "verdict_reason=hard_gate" } })] });
  assert.equal(evidence.payload.evidence_url, "https://github.com/example-org/product/runs/9001");
  assert.equal(evidence.payload.owner, "pull request author");
  // a newer green rerun supersedes an older red one
  const rerun = await landing({ checkRuns: [fail("verdict_reason=new_failure"), verdictRun({ id: 9100 })] });
  assert.equal(rerun.response.statusCode, 200, rerun.response.body);
});

test("a verdict bound to another base, head, tree, pull request or repository is refused", async () => {
  const OLD = "f".repeat(40);
  const cases = [
    [{ base: OLD }, {}, "stale_base"],
    [{}, { baseSha: OLD }, "stale_base"],                                  // the base raced the verdict
    [{ head: OLD }, {}, "verdict_binding_mismatch"],
    [{ tree: OLD }, {}, "verdict_binding_mismatch"],
    [{}, { headTree: OLD }, "verdict_binding_mismatch"],
    [{ pr: 8 }, {}, "verdict_binding_mismatch"],
    [{ repo: ASTRID }, {}, "verdict_binding_mismatch"],
    [{ base_ref: "release/20/main" }, {}, "verdict_binding_mismatch"],
    [{ base: OLD, tree: OLD }, {}, "verdict_binding_mismatch"],
  ];
  for (const [binding, world_, error] of cases) {
    const { response, payload, stores } = await landing({ checkRuns: [verdictRun({ external_id: VERDICT_BINDING(binding) })], ...world_ });
    assert.equal(response.statusCode, 409, `${error}: ${response.body}`);
    assert.equal(payload.error, error, JSON.stringify([binding, world_]));
    assert.equal(mutated(stores), false);
  }
  for (const external_id of [undefined, "", "landing-verdict/v2|x=y", "garbage", `${VERDICT_BINDING()}|extra=1`, VERDICT_BINDING().replace("|tree=", "|tree= ")]) {
    const { payload, stores } = await landing({ checkRuns: [verdictRun({ external_id })] });
    assert.equal(payload.error, "verdict_binding_mismatch", String(external_id));
    assert.equal(mutated(stores), false);
  }
  // a stale head is refused by the existing pin before any verdict is read
  const stale = await landing({ headSha: MOVED_SHA });
  assert.equal(stale.payload.error, "head_sha_mismatch");
  assert.equal(mutated(stale.stores), false);
});

test("a draft, behind or conflicting pull request is refused even with a passing verdict", async () => {
  for (const [opts, error] of [[{ draft: true }, "draft_pull_request"], [{ mergeableState: "behind" }, "stale_base"], [{ mergeableState: "dirty" }, "stale_base"],
    [{ headRepo: null }, "github_error"]]) {
    const { payload, stores } = await landing(opts);
    assert.equal(payload.error, error, JSON.stringify(opts));
    assert.equal(mutated(stores), false);
  }
});

test("a verdict withdrawn or a base moved after the approval stops the merge", async () => {
  const moved = await landing({ rereadBaseSha: MOVED_SHA });
  assert.equal(moved.response.statusCode, 502);
  assert.equal(moved.payload.error, "automerge_failed");
  assert.equal(moved.stores.githubCalls.some((call) => call.method === "PUT" && call.url.endsWith("/merge")), false);
  const withdrawn = await landing({
    rereadVerdictRuns: [verdictRun(), verdictRun({ id: 9100, conclusion: "failure", output: { summary: "verdict_reason=new_failure" } })],
  });
  assert.equal(withdrawn.payload.error, "automerge_failed");
  assert.match(withdrawn.payload.message, /new_failure/);
  assert.equal(withdrawn.stores.githubCalls.some((call) => call.method === "PUT" && call.url.endsWith("/merge")), false);
  const forked = await landing({ rereadHeadRepo: "someone/fork" });
  assert.equal(forked.payload.error, "automerge_failed");
  assert.equal(forked.stores.githubCalls.some((call) => call.method === "PUT" && call.url.endsWith("/merge")), false);
});

const merged = (stores) => stores.githubCalls.some((call) => call.method === "PUT" && call.url.endsWith("/merge"));

test("the broker computes the publisher's policy digest byte for byte", () => {
  // Expected strings and digests come from `landing_verdict.canonical` / `policy_sha` in Python.
  const bound = { landing: POLICY.landing, repository: POLICY.repositories[PRODUCT] };
  assert.equal(
    canonicalJson(bound),
    '{"landing":{"alpha":true,"branches":["^release/\\\\d+/main$"],"reasons":["ok","\\u00e9\\u2603\\ud83d\\ude00"],"zeta":null},' +
      '"repository":{"b":{"x":2,"y":1},"coverage":3,"jobs":[{"job":"unit","required":true},{"job":"lint","required":false}]}}',
  );
  assert.equal(landingPolicySha(POLICY, PRODUCT), POLICY_SHA);
  // A repository the policy does not list is bound as `null`, as `policy["repositories"].get(repo)` does.
  assert.equal(landingPolicySha(POLICY, "example-org/unlisted"), "a3219f8892df021b6fd2493869b7f849eafc039e3f139143a0b4f3abb1bfd526");
  assert.notEqual(landingPolicySha(REVISED_POLICY, PRODUCT), POLICY_SHA);
  // Not a policy, or a number with no byte-identical spelling: refuse rather than guess.
  for (const bad of [null, [], {}, { version: 1, landing: {}, repositories: {} }, { version: 2, repositories: {} },
    { version: 2, landing: {}, repositories: [] }, { version: 2, landing: { rate: 0.5 }, repositories: {} }]) {
    assert.throws(() => landingPolicySha(bad, PRODUCT), undefined, JSON.stringify(bad));
  }
});

test("only one well-formed policy_sha in the machine header counts", () => {
  const at = (summary) => verdictPolicySha({ output: { summary } });
  assert.equal(at(`verdict_reason=ok\npolicy_sha=${POLICY_SHA}\nevidence_sha256=x`), POLICY_SHA);
  assert.equal(at(`verdict_reason=ok\r\npolicy_sha=${POLICY_SHA}\r\n`), POLICY_SHA);
  for (const summary of [undefined, null, "", "verdict_reason=ok",
    `verdict_reason=ok\npolicy_sha=${POLICY_SHA.toUpperCase()}`, `verdict_reason=ok\npolicy_sha=${POLICY_SHA.slice(1)}`,
    `verdict_reason=ok\npolicy_sha=${POLICY_SHA}0`, `verdict_reason=ok\npolicy_sha=${POLICY_SHA}\npolicy_sha=${POLICY_SHA}`,
    // prose below the header is never the machine header
    `verdict_reason=ok\n\npolicy_sha=${POLICY_SHA}`, `verdict_reason=ok\npolicy_sha = ${POLICY_SHA}`]) {
    assert.equal(at(summary), null, String(summary));
  }
});

test("a newer valid verdict that arrives during the approval is the one receipt, naming its own run and evidence", async () => {
  const A = verdictRun();
  const B = verdictRun({ id: 9100, html_url: "https://github.com/example-org/product/runs/9100" });
  const refreshed = await landing({ checkRuns: [A], rereadVerdictRuns: [A, B] });
  assert.equal(refreshed.response.statusCode, 200, refreshed.response.body);
  assert.equal(merged(refreshed.stores), true);
  const results = [...refreshed.objects.entries()].filter(([key]) => key.endsWith(".result.json"));
  assert.equal(results.length, 1, "one receipt");
  const receipt = results[0][1].landing_verdict;
  assert.equal(receipt.run_id, 9100);
  assert.equal(receipt.evidence_url, "https://github.com/example-org/product/runs/9100");
  assert.equal(receipt.tree_sha, TREE_SHA);
  // Nothing newer: the first run is still the receipt.
  const steady = await landing({ checkRuns: [A], rereadVerdictRuns: [A] });
  const first = [...steady.objects.entries()].find(([key]) => key.endsWith(".result.json"))[1].landing_verdict;
  assert.equal(first.run_id, 9001);
  assert.equal(first.evidence_url, "https://github.com/example-org/product/runs/9001");
  // A newer run that is red, or one judged under a policy withdrawn meanwhile, refuses the merge.
  const red = await landing({ checkRuns: [A], rereadVerdictRuns: [A, verdictRun({ id: 9100, conclusion: "failure", output: { summary: "verdict_reason=new_failure" } })] });
  assert.equal(red.payload.error, "automerge_failed");
  assert.equal(merged(red.stores), false);
  const revoked = await landing({ checkRuns: [A], rereadVerdictRuns: [A, B], rereadPolicy: REVISED_POLICY });
  assert.equal(revoked.payload.error, "automerge_failed");
  assert.equal(merged(revoked.stores), false);
});

test("a verdict that evaluated the live protected policy merges, and the policy is read at both boundaries", async () => {
  const { response, payload, stores } = await landing({});
  assert.equal(response.statusCode, 200, response.body);
  assert.equal(payload.github.landing_verdict_merge, true);
  const reads = stores.githubCalls.filter((call) => call.url.includes("/contents/"));
  // once before anything is written, and again right before the pinned merge
  assert.equal(reads.length, 2);
  for (const read of reads) {
    assert.equal(read.url, `${API}/repos/${ASTRID}/contents/ci/required-checks.json?ref=main`);
  }
  const events = stores.events;
  const first = events.findIndex((event) => event.includes("/contents/"));
  const last = events.findLastIndex((event) => event.includes("/contents/"));
  assert.ok(first < events.findIndex((event) => event.endsWith("/reviews")), events.join("\n"));
  assert.ok(last > events.findIndex((event) => event.endsWith("/reviews")) &&
    last < events.findIndex((event) => event.includes("/merge")), events.join("\n"));
  // The policy is read with a token of its own: that repository only, contents read only.
  const mint = stores.githubCalls.find((call) => call.url.endsWith("/access_tokens") && JSON.parse(call.body).repositories[0] === ASTRID.split("/")[1]);
  assert.deepEqual(JSON.parse(mint.body), { repositories: [ASTRID.split("/")[1]], permissions: { contents: "read" } });
});

test("a rule names its own protected policy, and an unreadable source refuses closed", async () => {
  const named = await landing({ ...verdictEnv({ policy_repo: "example-org/policy", policy_ref: "protected", policy_path: "gates/landing.json" }) });
  assert.equal(named.response.statusCode, 200, named.response.body);
  assert.ok(named.stores.githubCalls.some((call) =>
    call.url === `${API}/repos/example-org/policy/contents/gates/landing.json?ref=protected`));
  // Nothing is assumed: a rule must name the repository, ref and file itself.
  for (const rule of [{ policy_repo: undefined }, { policy_ref: undefined }, { policy_path: undefined }, { policy_repo: "policy" }, { policy_repo: ["example-org/policy"] }, { policy_ref: "a..b" }, { policy_ref: "" },
    { policy_path: "../ci/x.json" }, { policy_path: "/ci/x.json" }, { policy_path: "ci/x.json?ref=other" }, { policy_path: 7 }]) {
    const refused = await landing({ ...verdictEnv(rule) });
    assert.equal(refused.response.statusCode, 403, JSON.stringify(rule));
    assert.equal(refused.payload.error, "invalid_verdict_config", JSON.stringify(rule));
    assert.equal(mutated(refused.stores), false);
  }
});

test("a verdict judged under a policy that has since changed or been withdrawn cannot authorize a merge", async () => {
  // The same B, H and tree throughout: only the protected policy moved after the verdict was published.
  const changed = await landing({ policy: REVISED_POLICY });
  assert.equal(changed.response.statusCode, 403, changed.response.body);
  assert.equal(changed.payload.error, "authority");
  assert.equal(changed.payload.owner, "gate owner");
  assert.match(changed.payload.message, /no longer the one this verdict evaluated/);
  assert.equal(mutated(changed.stores), false);
  // The repository's grant withdrawn outright is also a different policy.
  const withdrawn = await landing({ policy: { ...POLICY, repositories: { "example-org/other": {} } } });
  assert.equal(withdrawn.payload.error, "authority");
  assert.equal(mutated(withdrawn.stores), false);
  // Interleaved: an old sweep's green is still newest-but-one beside a newer refusal; the newer refusal wins ...
  const refused = await landing({
    policy: REVISED_POLICY,
    checkRuns: [verdictRun(), verdictRun({ id: 9100, conclusion: "failure", output: { summary: "verdict_reason=authority" } })],
  });
  assert.equal(refused.payload.error, "authority");
  assert.equal(refused.response.statusCode, 409);
  assert.equal(mutated(refused.stores), false);
  // ... and when the old green is the newest run, the changed policy is what stops it.
  const stale = await landing({
    policy: REVISED_POLICY,
    checkRuns: [verdictRun({ id: 9100 }), verdictRun({ id: 9001, conclusion: "failure", output: { summary: "verdict_reason=authority" } })],
  });
  assert.equal(stale.response.statusCode, 403);
  assert.equal(stale.payload.error, "authority");
  assert.equal(mutated(stale.stores), false);
  // A verdict republished under the new policy is the evidence again.
  const republished = await landing({
    policy: REVISED_POLICY,
    checkRuns: [verdictRun(), verdictRun({ id: 9200, output: { summary: verdictSummary(landingPolicySha(REVISED_POLICY, PRODUCT)) } })],
  });
  assert.equal(republished.response.statusCode, 200, republished.response.body);
});

test("a policy that moves between the first read and the pinned merge stops the merge", async () => {
  const moved = await landing({ rereadPolicy: REVISED_POLICY });
  assert.equal(moved.payload.error, "automerge_failed");
  assert.match(moved.payload.message, /authority/);
  assert.equal(merged(moved.stores), false);
  const lost = await landing({ rereadPolicy: "not json" });
  assert.equal(lost.payload.error, "automerge_failed");
  assert.equal(merged(lost.stores), false);
});

test("a verdict with no readable policy_sha is refused, and so is a policy that cannot be read", async () => {
  for (const summary of ["verdict_reason=ok", `verdict_reason=ok\npolicy_sha=${"0".repeat(63)}`, `verdict_reason=ok\npolicy_sha=${POLICY_SHA.toUpperCase()}`,
    `verdict_reason=ok\n\npolicy_sha=${POLICY_SHA}`]) {
    const { response, payload, stores } = await landing({ checkRuns: [verdictRun({ output: { title: "landing", summary } })] });
    assert.equal(response.statusCode, 409, summary);
    assert.equal(payload.error, "verdict_binding_mismatch", summary);
    assert.equal(mutated(stores), false, summary);
    assert.equal(stores.policyReads, 0, "an unreadable header refuses before any policy is read");
  }
  const unreadable = [
    { policyStatus: 404 }, { policyStatus: 403 }, { policyStatus: 500 },
    { policy: "{ not json" }, { policy: "[]" }, { policy: "null" },
    { policy: { ...POLICY, version: 1 } }, { policy: { version: 2, repositories: POLICY.repositories } },
    { policy: { ...POLICY, landing: { ...POLICY.landing, rate: 0.5 } } },
  ];
  for (const opts of unreadable) {
    const { response, payload, stores } = await landing(opts);
    assert.equal(response.statusCode, 403, `${JSON.stringify(opts)}: ${response.body}`);
    assert.equal(payload.error, "authority", JSON.stringify(opts));
    assert.match(payload.message, /cannot be read|no longer/);
    assert.equal(mutated(stores), false, JSON.stringify(opts));
    assert.equal(merged(stores), false);
  }
});

test("a merge that is not the verified two-parent candidate is reported, never trusted", async () => {
  const OTHER = "9".repeat(40);
  const wrong = [
    [{ sha: MERGE_SHA, tree: { sha: TREE_SHA }, parents: [{ sha: SHA }] }, /parents/],                           // squashed, not merged
    [{ sha: MERGE_SHA, tree: { sha: TREE_SHA }, parents: [{ sha: SHA }, { sha: BASE_SHA }] }, /parents/],       // wrong order
    [{ sha: MERGE_SHA, tree: { sha: OTHER }, parents: [{ sha: BASE_SHA }, { sha: SHA }] }, /tree/],
  ];
  for (const [mergeCommit, pattern] of wrong) {
    const { response, payload } = await landing({ mergeCommit });
    assert.equal(response.statusCode, 502);
    assert.equal(payload.error, "merge_verification_failed");
    assert.equal(payload.merged, true);
    assert.equal(payload.merge_sha, MERGE_SHA);
    assert.match(payload.message, pattern);
  }
  const unconfirmed = await landing({ mergeBody: { sha: MERGE_SHA, merged: false } });
  assert.equal(unconfirmed.payload.error, "automerge_failed");
});

/* ------------------------------------------------------------------ *
 * The base a merge is pinned to is the branch's live tip
 * ------------------------------------------------------------------ */

/** A base commit that is not `BASE_SHA`: a release branch that has moved. */
const NEW_BASE_SHA = "7".repeat(40);

test("a verdict issued for GitHub's cached base is refused once the live branch tip has moved", async () => {
  // The incident: `pull.base.sha` still named BASE_SHA minutes after
  // release/19/main moved to NEW_BASE_SHA, and the verdict named BASE_SHA too.
  // Only the ref shows the race, and it is refused before anything is written.
  const { response, payload, stores } = await landing({ baseTipSha: NEW_BASE_SHA });
  assert.equal(response.statusCode, 409, response.body);
  assert.equal(payload.error, "stale_base");
  assert.equal(mutated(stores), false, "nothing is written on a stale base");
  assert.equal(merged(stores), false);
  assert.equal(stores.tipReads, 1, "the ref is read once, before the verdict");
  assert.equal(stores.githubCalls.some((call) => call.url.endsWith("/reviews")), false,
    "the verdict is refused before the approval is requested");
});

test("a branch tip that advances after the approval aborts the merge before it is requested", async () => {
  // The tip moves between the verdict read and the pre-merge re-read, while
  // GitHub's cached `pull.base.sha` still lags at BASE_SHA: only the ref knows.
  const { response, payload, stores } = await landing({ rereadBaseTipSha: NEW_BASE_SHA });
  assert.equal(response.statusCode, 502, response.body);
  assert.equal(payload.error, "automerge_failed");
  assert.match(payload.message, /changed after its checks were read/);
  assert.equal(stores.tipReads, 2, "the ref is re-read right before the merge");
  assert.equal(merged(stores), false, "no PUT /merge is ever sent");
});

test("a ref that is not this branch's commit tip is refused, and nothing is written", async () => {
  for (const refBody of [
    { ref: "refs/heads/release/19/other", object: { type: "commit", sha: BASE_SHA } },
    { ref: "refs/heads/release/19/main", object: { type: "tag", sha: BASE_SHA } },
    { ref: "refs/heads/release/19/main", object: { type: "commit", sha: "not-a-commit" } },
    { ref: "refs/heads/release/19/main", object: null },
    {},
  ]) {
    const { response, payload, stores } = await landing({ refBody });
    assert.equal(response.statusCode, 502, `${JSON.stringify(refBody)}: ${response.body}`);
    assert.equal(payload.error, "github_error", JSON.stringify(refBody));
    assert.equal(payload.message, "GitHub did not return the base branch tip commit");
    assert.equal(mutated(stores), false, JSON.stringify(refBody));
    assert.equal(merged(stores), false, JSON.stringify(refBody));
  }
  // An unreadable ref is the same refusal, still before any approval.
  const upstream = await landing({ refStatus: 500 });
  assert.equal(upstream.response.statusCode, 502);
  assert.equal(upstream.payload.error, "github_error");
  assert.equal(mutated(upstream.stores), false);
});

test("the merge commit is verified against the live tip, never against GitHub's cached base", async () => {
  // The verdict is genuine for NEW_BASE_SHA, while the merge GitHub reports
  // commits BASE_SHA as its first parent: the parent the broker demands is the
  // tip the verdict was bound to, so the receipt refuses to call it verified.
  const { response, payload, stores } = await landing({
    baseSha: NEW_BASE_SHA,
    checkRuns: [verdictRun({ external_id: VERDICT_BINDING({ base: NEW_BASE_SHA }) })],
  });
  assert.equal(response.statusCode, 502, response.body);
  assert.equal(payload.error, "merge_verification_failed");
  assert.equal(payload.merged, true);
  assert.equal(payload.merge_sha, MERGE_SHA);
  assert.match(payload.message, /parents/);
  assert.ok(payload.message.includes(NEW_BASE_SHA), payload.message);
  assert.equal(merged(stores), true, "GitHub did merge; the broker refuses to call it verified");
});

test("a per-rule SQUASH is honoured", async () => {
  const squash = await landing({ mergeCommit: { sha: MERGE_SHA, tree: { sha: TREE_SHA }, parents: [{ sha: BASE_SHA }] },
    ...verdictEnv({ merge_method: "SQUASH" }) });
  assert.equal(squash.response.statusCode, 200, squash.response.body);
  assert.equal(JSON.parse(squash.stores.githubCalls.find((call) => call.method === "PUT" && call.url.endsWith("/merge")).body).merge_method, "squash");
});

test("an unreadable trusted_verdict_checks rule refuses closed, never back to an ungated queue", async () => {
  // Before, every one of these was dropped, leaving the base it was written to
  // guard with an auto-merge queue and no gate at all.
  for (const bad of [{ app_id: "6338541" }, { app_id: 0 }, { app_id: 1.5 }, { app_id: undefined },
    { check_name: "" }, { check_name: undefined }, { check_name: " landing / no-regressions" },
    { base: "*" }, { base: "release*" }, { base: "*/main" }, { base: "release/*/*" }, { base: 7 },
    { base: undefined }, { merge_method: "FORCE" }]) {
    const { response, payload, stores } = await landing({ checkRuns: [verdictRun()], ...verdictEnv(bad) });
    assert.equal(response.statusCode, 403, `${JSON.stringify(bad)}: ${response.body}`);
    assert.equal(payload.error, "invalid_verdict_config");
    assert.equal(payload.retryable, false);
    assert.ok(payload.next_action.length > 0, JSON.stringify(bad));
    // the trusted verdict is never even read, and nothing is written
    assert.equal(stores.githubCalls.some((call) => call.url.includes("check_name=")), false, JSON.stringify(bad));
    assert.equal(mutated(stores), false, JSON.stringify(bad));
  }
  // a rule list that is not a list, or holds something that is not a rule
  for (const value of ["nope", {}, 7, true, [null], ["nope"], [[]], [{ base: "release/*/main" }, "nope"]]) {
    const { response, payload } = await landing({ checkRuns: [verdictRun()], ...verdictEnvRaw(value) });
    assert.equal(response.statusCode, 403, `${JSON.stringify(value)}: ${response.body}`);
    assert.equal(payload.error, "invalid_verdict_config");
  }
  // a key that is not a map refuses every repository the role holds
  for (const whole of ["nope", [], 7, true]) {
    for (const [repo, baseRef] of [[PRODUCT, "release/19/main"], [ASTRID, "main"]]) {
      const { response, payload, stores } = await send(
        { baseRef, ...verdictEnvRaw(whole, { whole: true }) }, ASSUMED_V, request({ repo }));
      assert.equal(response.statusCode, 403, `${JSON.stringify(whole)} ${repo}: ${response.body}`);
      assert.equal(payload.error, "invalid_verdict_config");
      assert.equal(mutated(stores), false);
    }
  }
  // the refusal is scoped to the repository with the unreadable entry: another
  // repository the same role holds keeps exactly the guard it was configured with
  const scoped = await send({ ...verdictEnvRaw([{ base: "release/*/main" }]) }, ASSUMED_V, request({ repo: ASTRID }));
  assert.equal(scoped.response.statusCode, 200, scoped.response.body);
  assert.equal(scoped.payload.github.state, "queued_waiting_on_required_reviews_or_checks");
  // and a readable map is untouched
  const good = await landing({ checkRuns: [verdictRun()] });
  assert.equal(good.response.statusCode, 200, good.response.body);
  assert.equal(good.payload.github.landing_verdict_merge, true);
  const map = parseLeadRoleMap(JSON.stringify({
    asked: { repositories: [PRODUCT], base_branches: ["main"], trusted_verdict_checks: { [PRODUCT]: [{ base: "release/*/main" }] } },
    silent: { repositories: [PRODUCT], base_branches: ["main"] },
    // opting a repository the role does not hold is ignored, and never refuses this role
    unheld: { repositories: [PRODUCT], base_branches: ["main"],
      trusted_verdict_checks: { [ASTRID]: [{ base: "main" }] } },
  }));
  assert.deepEqual(map.asked.invalid_verdict_repos, [PRODUCT]);
  assert.deepEqual(Object.keys(map.asked.trusted_verdicts), []);
  assert.deepEqual(map.silent.invalid_verdict_repos, []);
  // a readable rule beside an unreadable one is kept, and the repository still refuses closed
  const kept = parseLeadRoleMap(JSON.stringify({
    r: { repositories: [PRODUCT], allowed_repo_bases: { [PRODUCT]: ["release/*/main"] },
      trusted_verdict_checks: { [PRODUCT]: [
        { base: "release/*/main", check_name: "landing / no-regressions", app_id: 1,
          policy_repo: ASTRID, policy_ref: "main", policy_path: "ci/required-checks.json" },
        { base: "release/19/plan-80" },
      ] } },
  }));
  assert.deepEqual(kept.r.invalid_verdict_repos, [PRODUCT]);
  assert.deepEqual(kept.r.trusted_verdicts[PRODUCT].map((rule) => rule.base), ["release/*/main"]);
  assert.deepEqual(map.unheld.invalid_verdict_repos, []);
});
