/**
 * Lead-Only GitHub Broker.
 *
 * A single AWS Lambda behind an **IAM-authenticated** Lambda Function URL
 * (`AuthType: AWS_IAM`), reachable by nothing but the named per-Lead IAM roles.
 * GitHub itself stays the only place a merge gate can be enforced: the function
 * holds a dedicated Lead GitHub App private key and does the five privileged
 * things a Lead host would otherwise need a raw token for -- approve (and queue
 * auto-merge), close, mark ready, comment on a pull request, and post one
 * comment on an allow-listed board issue.
 *
 * ## Why a Function URL with `AWS_IAM`
 *
 * `lambda:InvokeFunction` does **not** put the caller's ARN anywhere in the
 * event, so an invoked function cannot tell which role called it. A Function
 * URL with `AuthType: AWS_IAM` makes AWS SigV4-verify the request and inject
 * `event.requestContext.authorizer.iam.userArn`; the field is written by the
 * service from the signature it just validated, so the caller cannot forge,
 * omit or override it. That is the whole identity story here:
 *
 * - the caller ARN is read **only** from `requestContext.authorizer.iam`, with
 *   `requestContext.identity.userArn` accepted as the API Gateway IAM spelling
 *   of the same service-written field;
 * - nothing in the body, the query string or the headers can name a Lead -- a
 *   `lead_id`, `role`, `lead_role_arn` or `x-lead-role` sent by a caller is
 *   inert data, and the tests pin that;
 * - an `assumed-role/<Role>/<session>` ARN is normalised to its IAM role and
 *   looked up in `LEAD_ROLE_MAP_JSON`, so an instance profile can only ever
 *   act as the one role that maps to its own repositories and base branches.
 *   A role states its merge/ready bases either as one flat `base_branches` list
 *   for every repository, or as `allowed_repo_bases` per repository, where a
 *   rule is an exact branch or a one-segment `prefix/*` wildcard;
 *   `allowed_close_repo_bases` may state where it may close or comment on pull
 *   requests, and `allowed_actions` which operations it holds. `comment_pr`
 *   is held only by a role that lists it. `require_green_checks` names the
 *   bases GitHub does not gate, where the broker reads the checks itself;
 * - the deployment grants the URL invoke action only to those same role ARNs
 *   (never a wildcard principal), and conditions every `lambda:InvokeFunction`
 *   grant on `lambda:InvokedViaFunctionUrl: "true"`, so the SigV4-verified
 *   Function URL -- and the caller ARN AWS writes from it -- is the only
 *   reachable path and a bare `InvokeFunction` API call can never reach here.
 *
 * ## Fail-closed order of decisions
 *
 * 1. verified IAM caller ARN (missing/unrecognised -> `403`);
 * 2. registered Lead role, inside the pinned account (unknown -> `403`);
 * 3. well-formed JSON body and operation (`400`);
 * 4. repository allow-listed for **this** role (`403`);
 * 5. SSM kill switch reads exactly `"true"` (`503` otherwise);
 * 6. hourly quota reserved atomically in DynamoDB -- **before any GitHub call**
 *    (`429` at the cap, `503` if the table cannot be reached);
 * 7. write-ahead audit object in S3 (`503` if it cannot be written);
 * 8. review eligibility: pull request still open (`409`), base branch
 *    allow-listed for that operation (`403`), head commit still the pinned one
 *    (`409`), pull request not a draft (`409`), its author is not this App
 *    (`403`), and, on a `require_green_checks` base, the pinned commit has at
 *    least one check and none failing or pending (`409`);
 * 9. the GitHub call pins `expected_head_sha` again, so a push between 8 and 9
 *    is rejected by GitHub rather than merged;
 * 10. completion object appended to the same immutable prefix.
 *
 * The two comment verbs carry no commit pin -- neither can merge.
 * `post_board_comment` is pinned instead to a board the role lists
 * (`owner/name#issue`): a board outside that allow-list is refused before the
 * quota is touched and the board must still be open (`409`). `comment_pr` is
 * pinned to a pull request in an allow-listed repository whose base the role
 * may close into (a plain issue number is refused). A comment whose response
 * never arrives is recorded as an unknown write.
 *
 * Every branch is closed on error: an unreachable Secrets Manager, SSM,
 * DynamoDB or S3 denies the call instead of allowing it.
 *
 * ## What GitHub still enforces
 *
 * The broker is not the merge gate and does not try to be one. Two properties
 * neither it nor any caller can fully guarantee by pinning are delegated to
 * the repository's Rulesets:
 *
 * - **base-branch retargeting**: the broker refuses a pull request whose live
 *   `base.ref` is outside the role's allow-list, and the Ruleset is what stops
 *   a branch from being retargeted into a protected base at all;
 * - **post-approval pushes**: the review is pinned with `commit_id` and
 *   auto-merge with `expectedHeadOid`, and the Ruleset's
 *   `dismiss_stale_reviews: true` and `require_last_push_approval: true`
 *   (together with `CODEOWNERS`) are what invalidate an approval once a new
 *   commit lands. Neither half is a substitute for the other.
 *
 * `close_pr` and `ready_pr` are **preflight**-SHA-checked, not atomic: the
 * head commit is compared once, immediately before the call, and the mutation
 * itself carries no commit pin because GitHub offers none on those endpoints.
 * That is acceptable because neither can merge -- `close_pr` only closes and
 * `ready_pr` only lifts the draft flag. The one merge-capable act,
 * `approve_and_automerge`, is pinned at GitHub itself three times over.
 *
 * ## Partial success is recorded, never hidden
 *
 * `approve_and_automerge` makes up to three GitHub calls. If the review is
 * submitted and auto-merge then fails, the review is already on the record at
 * GitHub, so the completion object is written with
 * `outcome: "partial_approved_automerge_failed"`, `mutation_applied: true` and
 * the captured `review_id`, and the response reports that `review_id` with
 * `approved: true, auto_merge: false` rather than pretending nothing happened.
 *
 * GitHub refuses `enablePullRequestAutoMerge` with "Pull request is in clean
 * status" when the pull request already satisfies every rule. That is not a
 * failure: the broker completes the merge directly, pinned to the same commit,
 * and reports `state: "merged"` with the resulting `merge_sha`. A pull request
 * that merely queues reports `state: "queued_waiting_on_required_reviews_or_checks"`.
 *
 * A `require_green_checks` base has no required check for auto-merge to wait
 * on, so the broker is the gate there: it reads every check run and commit
 * status of the pinned commit before approving, then reads the pull request
 * again (same head, same base) and merges directly.
 *
 * If the approval request itself fails with a 5xx or a transport error, GitHub
 * may have recorded the review without ever returning a response. The write is
 * then unacknowledged, so the completion object records
 * `outcome: "unknown_after_approve_request"` with `mutation_applied: "unknown"`
 * and the response is a `502` that says to inspect the reviews before retrying.
 * It never claims `mutation_applied: false` after a write that may have landed.
 *
 * ## Every error is machine-actionable
 *
 * Every error response carries `retryable` and `next_action` alongside its
 * stable `error` code, so a caller can tell a transient failure it may repeat
 * from a decision that will never succeed on its own; `429 rate_limited` also
 * carries `reset_at_utc`. `gh_lead_overlay.sh` maps them to distinct exit
 * codes (2 usage, 3 terminal refusal, 4 retryable).
 *
 * ## Quota, not counting
 *
 * The cap is enforced by a conditional `UpdateItem` (`ADD count :1` with
 * `attribute_not_exists(count) OR count < :max`) against a key of
 * `<LEAD role arn>#<YYYYMMDDHH>`. Two concurrent calls cannot both pass the
 * last slot, a replayed request cannot pass twice, and the table is the
 * broker's alone -- a worker host has no permission on it, so it cannot widen
 * its own budget.
 *
 * ## No token ever leaves
 *
 * The installation token is minted per call, scoped to the single repository,
 * used server-side and discarded. The scope is the smallest one the operation
 * needs: `pull_requests: write` alone for `close_pr` and `comment_pr`,
 * `contents: write, pull_requests: write` for `ready_pr`, `issues: write` alone
 * for `post_board_comment`, and `contents: write, pull_requests: write, checks:
 * read, statuses: read` for `approve_and_automerge` -- whose green-checks guard
 * reads the commit's checks and, on a private repository, is refused 403
 * without those read scopes. An installation GitHub never granted them answers
 * the mint with 422, and the merge then falls back to `contents: write,
 * pull_requests: write`, which still reads a **public** repository's checks; a
 * private repository's checks then fail closed. Responses are a whitelist of
 * fields and every string is scrubbed for token-shaped content, so a leak would
 * require defeating both.
 *
 * ## Offline proof
 *
 * Every dependency (Secrets Manager, SSM, DynamoDB, S3, `fetch`, clock, id) is
 * injected through {@link createHandler}, so `test_lead_broker.mjs` runs the
 * whole matrix with no credentials, no socket and no AWS SDK installed.
 */

import { createHash, createSign, randomUUID } from "node:crypto";

/** Operations the broker will perform. Anything else is a `400`. */
export const OPERATIONS = Object.freeze([
  "approve_and_automerge",
  "close_pr",
  "ready_pr",
  "post_board_comment",
  "comment_pr",
]);

/**
 * What a role holds when it lists no `allowed_actions`. A verb added after a
 * role was written is never granted to it by default.
 */
const DEFAULT_ACTIONS = Object.freeze([
  "approve_and_automerge",
  "close_pr",
  "ready_pr",
  "post_board_comment",
]);

/** GraphQL enum for `enablePullRequestAutoMerge`. */
const MERGE_METHODS = Object.freeze(["MERGE", "SQUASH", "REBASE"]);

/** Check-run conclusions that count as green; anything else blocks a guarded merge. */
const GREEN_CONCLUSIONS = new Set(["success", "neutral", "skipped"]);

/**
 * Check-suite apps that open a suite and never report a run, so their suite
 * sits in `queued` with `latest_check_runs_count: 0` forever. Only a `queued`,
 * run-less suite from one of these is ignored when reading a commit's checks;
 * every other unfinished suite blocks a guarded merge, including a suite owned
 * by `github-actions`. Anything not named here (an unknown app, a suite that is
 * `in_progress`, or a queued suite that does carry runs) is never ignored.
 *
 * This App is not on the list and must not be: an app is on it when *no* suite
 * it opens is ever evidence of anything, which is a property of the app, not
 * of a deployment. The broker's own App is ignored by identity instead (see
 * {@link isOwnApp}), because one suite it opens -- the run-less `queued` suite
 * GitHub creates for the `checks: write` it was granted -- is its own bookkeeping
 * rather than a workflow that has yet to report.
 */
const DORMANT_CHECK_APPS = new Set(["claude"]);

function positiveId(value) {
  return Number.isSafeInteger(value) && value > 0;
}

/**
 * Whether a check suite belongs to this broker's own GitHub App.
 *
 * Granting the App `checks: write` makes GitHub open a check suite of its own
 * on every repository the installation covers -- permanently `queued`, with
 * `latest_check_runs_count: 0` and nothing to report. On a base with no
 * trusted-verdict rule there is no publisher for such a suite to outrank, so
 * `commitChecks` reads it directly and it would otherwise block every guarded
 * merge on every product repository. The App's id is the one its own secret
 * already carries, so identity needs no `/app` round trip; the slug is
 * consulted only when the operator pinned one in `LEAD_APP_LOGIN` (the login
 * the broker reviews under), and an empty slug matches nothing.
 *
 * Identity alone never makes a suite ignorable: the caller still requires
 * `queued`, no run count and no check run attached to it.
 *
 * @param {{id?: unknown, slug?: unknown}|null|undefined} app
 * @param {number|null} ownAppId
 * @param {string} ownAppSlug
 */
function isOwnApp(app, ownAppId, ownAppSlug) {
  if (positiveId(ownAppId) && app?.id === ownAppId) return true;
  return typeof ownAppSlug === "string" && ownAppSlug !== "" &&
    typeof app?.slug === "string" && app.slug.toLowerCase() === ownAppSlug;
}

/**
 * The Checks API has no run_attempt. An Actions job link is a locator, not
 * evidence of supersession: only its numeric run id goes into our API path.
 */
function actionsRunId(repository, check) {
  const match = /^https:\/\/github\.com\/([^/]+\/[^/]+)\/actions\/runs\/([1-9]\d*)\/job\/([1-9]\d*)$/.exec(check.details_url);
  if (!match || match[1].toLowerCase() !== repository.toLowerCase() || match[3] !== String(check.id)) return null;
  const id = Number(match[2]);
  return positiveId(id) ? id : null;
}

function checkVerdict(check, verified) {
  const done = check?.status === "completed";
  const state = String((done ? check.conclusion : check?.status) ?? "unknown");
  const success = done && GREEN_CONCLUSIONS.has(state);
  return {
    name: String(check?.name),
    state: success && !verified ? "unverified" : state,
    green: success && verified,
    pending: !done,
  };
}

/**
 * Match the complete Checks history to Actions by job id, not display name.
 * GitHub's latest listing can include jobs inherited from older attempts.
 * Keep those exact jobs (even red ones); discard a different id only for a
 * unique, strictly newer execution of that job in the same workflow run.
 */
function verifiedJobs(workflow, checks, all, latest) {
  const byId = new Map();
  const attempts = new Set();
  for (const job of all) {
    if (!positiveId(job?.id) || byId.has(job.id) || job.run_id !== workflow.id ||
        job.head_sha !== workflow.head_sha || !positiveId(job.run_attempt) ||
        job.run_attempt > workflow.run_attempt || job.status !== "completed") return null;
    const key = `${job.run_attempt}:${job.name}`;
    if (attempts.has(key)) return null; // Two jobs with the same label in one attempt.
    attempts.add(key);
    byId.set(job.id, job);
  }
  const observed = new Set();
  for (const check of checks) {
    const job = byId.get(check.id);
    if (!job || job.check_run_url !== check.url || job.name !== check.name ||
        job.status !== check.status || job.conclusion !== check.conclusion) return null;
    observed.add(check.id);
  }
  if (observed.size !== all.length) return null;

  const current = new Map();
  for (const job of latest) {
    const original = byId.get(job?.id);
    if (!original || current.has(job.name) || job.run_id !== original.run_id ||
        job.run_attempt !== original.run_attempt || job.head_sha !== original.head_sha ||
        job.check_run_url !== original.check_run_url || job.name !== original.name ||
        job.status !== original.status || job.conclusion !== original.conclusion) return null;
    current.set(job.name, job);
  }
  for (const job of all) {
    const replacement = current.get(job.name);
    if (!replacement || (replacement.id !== job.id &&
        (replacement.run_attempt !== workflow.run_attempt || replacement.run_attempt <= job.run_attempt))) return null;
  }
  return latest;
}

/** An exact commit pin: 40 lowercase hex characters, nothing else. */
export const SHA_PATTERN = /^[0-9a-f]{40}$/;

/** `owner/name`, both segments non-empty and path-free. */
const REPO_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9][A-Za-z0-9._-]*$/;

/**
 * One board: `owner/name#issue`, where the issue number is a positive integer
 * with no leading zero. A role may comment only on the boards it lists.
 */
const BOARD_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]*\/[A-Za-z0-9][A-Za-z0-9._-]*#[1-9][0-9]*$/;

/** GitHub's own limit on a comment body; anything longer is refused up front. */
export const MAX_COMMENT_LENGTH = 65536;

/** DynamoDB attribute names, so no reserved word has to be spelled out. */
const QUOTA_COUNT = "#count";
const QUOTA_EXPIRY = "#expires";

/**
 * The DynamoDB TTL attribute every counter row stamps. It MUST equal the quota
 * table's `TimeToLiveSpecification.AttributeName` in `template.yaml`, or the
 * rows would never expire; the Node suite asserts the two spellings agree.
 */
export const QUOTA_TTL_ATTRIBUTE = "ttl";

/**
 * Content that must never appear in a response: GitHub App/installation/user
 * tokens, a serialised JWT and any PEM private key body.
 */
const SECRET_PATTERN =
  /(gh[uopsr]_[A-Za-z0-9]{16,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)/;

/** Default hourly quota when `MAX_APPROVALS_PER_HOUR` is unset. */
export const DEFAULT_MAX_APPROVALS_PER_HOUR = 20;

/** The largest cap the quota key's `:max` may carry. */
const MAX_RATE_CAP = 1000;

/** Default merge method when neither the role entry nor the environment names one. */
export const DEFAULT_MERGE_METHOD = "SQUASH";

/** Quota rows expire after two days, long enough to audit and short enough to forget. */
const QUOTA_TTL_SECONDS = 2 * 24 * 60 * 60;

/**
 * Replace any token-shaped run in a string with `[redacted]`.
 *
 * @param {unknown} value
 * @returns {string}
 */
function redact(value) {
  return String(value).replace(new RegExp(SECRET_PATTERN.source, "g"), "[redacted]");
}

/**
 * Deep-copy `value`, redacting every string. Applied to the whole response so
 * a future field can never leak a credential by accident.
 *
 * @param {unknown} value
 * @returns {unknown}
 */
function scrub(value) {
  if (typeof value === "string") return redact(value);
  if (Array.isArray(value)) return value.map(scrub);
  if (value && typeof value === "object") {
    const out = {};
    for (const [key, inner] of Object.entries(value)) out[key] = scrub(inner);
    return out;
  }
  return value;
}

/**
 * Build an API response with a scrubbed JSON body.
 *
 * @param {number} statusCode
 * @param {Record<string, unknown>} payload
 */
function respond(statusCode, payload) {
  return {
    statusCode,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(scrub(payload)),
  };
}

/**
 * What a caller should do after each refusal.
 *
 * Every error response carries a `retryable` flag and a `next_action` string,
 * so an agent can tell a transient failure it may simply repeat from a
 * decision that will never succeed on its own. This table is the single source
 * of truth; a code that is missing from it falls back to "retry a 5xx, stop
 * otherwise".
 */
const REFUSAL_HINTS = Object.freeze({
  unauthenticated: { retryable: false, next_action: "stop; the request carried no verified IAM caller" },
  forbidden_role: { retryable: false, next_action: "stop and wait for an operator to register this role" },
  bad_request: { retryable: false, next_action: "fix the request fields and send a well-formed body" },
  operation_not_allowed: { retryable: false, next_action: "stop; this lead role does not hold that operation" },
  repo_not_allowed: { retryable: false, next_action: "stop; this lead role may not act on that repository" },
  board_not_allowed: { retryable: false, next_action: "stop; this lead role may not comment on that board" },
  base_branch_not_allowed: { retryable: false, next_action: "stop; this lead role may not do that on that base branch" },
  pull_request_not_open: { retryable: false, next_action: "do not retry; PR is already merged or closed" },
  issue_not_open: { retryable: false, next_action: "do not retry; the board issue is already closed" },
  head_sha_mismatch: { retryable: false, next_action: "re-review PR head before re-running" },
  draft_pull_request: { retryable: false, next_action: "run ready_pr at the same commit, then approve" },
  checks_not_green: { retryable: false, next_action: "fix the failing checks, then merge the new commit" },
  invalid_verdict_config: { retryable: false, next_action: "stop; repair this role's trusted_verdict_checks entry for the repository, then redeploy the role map" },
  waiting_for_evidence: { retryable: true, next_action: "wait for the trusted landing verdict to complete on this head, then retry once" },
  stale_base: { retryable: false, next_action: "refresh the branch onto the current base through its authorized writer, rerun the landing verdict, then retry" },
  new_failure: { retryable: false, next_action: "repair the new failure the landing verdict names, then merge the new commit" },
  missing_coverage: { retryable: false, next_action: "supply the coverage the landing verdict names as missing, then merge the new commit" },
  hard_gate: { retryable: false, next_action: "pass the hard gate the landing verdict names on its own, then merge the new commit" },
  authority: { retryable: false, next_action: "stop; the landing verdict is not one the gate owner's trusted publisher issued" },
  verdict_binding_mismatch: { retryable: false, next_action: "rerun the landing verdict on the current head, base and tree, then retry" },
  merge_verification_failed: { retryable: false, next_action: "stop; inspect the merge commit on GitHub: it was created but does not match the verified candidate" },
  self_approval: { retryable: false, next_action: "stop; the Lead App may not approve its own pull request" },
  kill_switch_closed: { retryable: false, next_action: "stop and wait for operator to open kill switch" },
  rate_limited: { retryable: true, next_action: "wait for the hourly window to reset, then retry once" },
  quota_unavailable: { retryable: true, next_action: "retry shortly; the quota table is unreachable" },
  secret_unavailable: { retryable: true, next_action: "retry shortly; the Lead App secret is unreadable" },
  audit_unavailable: { retryable: true, next_action: "retry shortly; the audit bucket is unreachable" },
  approval_outcome_unknown: { retryable: false, next_action: "inspect PR reviews on GitHub before retrying" },
  comment_outcome_unknown: { retryable: false, next_action: "inspect the issue comments on GitHub before retrying" },
  automerge_failed: { retryable: false, next_action: "inspect the review and auto-merge state on GitHub before retrying" },
  github_error: { retryable: false, next_action: "stop; GitHub did not answer as expected" },
  internal_error: { retryable: false, next_action: "stop; the broker hit an unexpected failure" },
});

/**
 * A refusal. Carries a stable machine code, the HTTP status and (optionally)
 * extra response fields.
 */
class Refusal extends Error {
  /**
   * @param {number} statusCode
   * @param {string} code
   * @param {string} message
   * @param {Record<string, unknown>} [extra]
   */
  constructor(statusCode, code, message, extra = {}) {
    super(message);
    this.name = "Refusal";
    this.statusCode = statusCode;
    this.code = code;
    const hint = REFUSAL_HINTS[code] ?? {
      retryable: statusCode >= 500,
      next_action: "stop; an unexpected refusal code was returned",
    };
    this.retryable = typeof extra.retryable === "boolean" ? extra.retryable : hint.retryable;
    this.nextAction = typeof extra.next_action === "string" ? extra.next_action : hint.next_action;
    /** The status GitHub itself returned, when this refusal came from a call. */
    this.upstreamStatus = Number.isInteger(extra.upstream_status) ? extra.upstream_status : null;
    this.extra = { ...extra };
    delete this.extra.retryable;
    delete this.extra.next_action;
  }

  /** The response body for this refusal. */
  toPayload() {
    return {
      ok: false,
      error: this.code,
      message: this.message,
      retryable: this.retryable,
      next_action: this.nextAction,
      ...this.extra,
    };
  }
}

/** Structured one-line log, so every decision is visible in CloudWatch. */
function log(fields) {
  process.stdout.write(`${JSON.stringify(scrub({ ts: new Date().toISOString(), ...fields }))}\n`);
}

/* ------------------------------------------------------------------ *
 * Identity
 * ------------------------------------------------------------------ */

/**
 * The AWS-verified caller ARN for this invocation.
 *
 * Only the two service-written locations are read. A Lambda Function URL with
 * `AuthType: AWS_IAM` fills `requestContext.authorizer.iam.userArn`; an API
 * Gateway IAM-authorized integration fills `requestContext.identity.userArn`.
 * Nothing supplied by the caller is consulted.
 *
 * @param {any} event
 * @returns {string|null}
 */
export function callerArn(event) {
  const fromAuthorizer = event?.requestContext?.authorizer?.iam?.userArn;
  if (typeof fromAuthorizer === "string" && fromAuthorizer.trim() !== "") {
    return fromAuthorizer.trim();
  }
  const fromIdentity = event?.requestContext?.identity?.userArn;
  if (typeof fromIdentity === "string" && fromIdentity.trim() !== "") {
    return fromIdentity.trim();
  }
  return null;
}

/** The AWS account id recorded next to the verified caller ARN, when present. */
function callerAccount(event) {
  const iam = event?.requestContext?.authorizer?.iam?.accountId;
  if (typeof iam === "string" && iam.trim() !== "") return iam.trim();
  const identity = event?.requestContext?.identity?.accountId;
  if (typeof identity === "string" && identity.trim() !== "") return identity.trim();
  return null;
}

/** The final `/`-separated segment of a role name (IAM roles may be pathed). */
function lastSegment(value) {
  const parts = String(value).split("/").filter((part) => part !== "");
  return parts.length > 0 ? parts[parts.length - 1] : "";
}

/**
 * Normalise any caller ARN to the canonical IAM role ARN that identifies the
 * Lead, or `null` when the ARN is not a role/assumed-role identity.
 *
 * - `arn:aws:sts::A:assumed-role/Role/session` -> `arn:aws:iam::A:role/Role`
 * - `arn:aws:iam::A:role/path/Role`           -> `arn:aws:iam::A:role/Role`
 *
 * @param {unknown} arn
 * @returns {string|null}
 */
export function normalizeRoleArn(arn) {
  if (typeof arn !== "string" || arn.trim() === "") return null;
  const value = arn.trim();
  // `arn:aws:sts::<account>:assumed-role/<Role>/<session>`: the role name is the
  // first segment, the session the rest, and a role path never appears here.
  const assumed = /^arn:([a-z0-9-]+):sts::(\d{12}):assumed-role\/([^/]+)\/.+$/.exec(value);
  if (assumed) {
    return `arn:${assumed[1]}:iam::${assumed[2]}:role/${assumed[3]}`;
  }
  const role = /^arn:([a-z0-9-]+):iam::(\d{12}):role\/(.+)$/.exec(value);
  if (role) {
    const name = lastSegment(role[3]);
    if (name === "") return null;
    return `arn:${role[1]}:iam::${role[2]}:role/${name}`;
  }
  return null;
}

/** The bare role name of a canonical role ARN, or `null`. */
export function roleNameOf(roleArn) {
  const match = /^arn:[a-z0-9-]+:iam::\d{12}:role\/(.+)$/.exec(String(roleArn ?? ""));
  return match ? lastSegment(match[1]) : null;
}

/** A URL-safe slug for an IAM role name. */
export function slugOf(roleName) {
  return String(roleName).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "lead";
}

/**
 * Whether one base rule is well formed: an exact branch name, or `prefix/*`
 * with a non-empty prefix. No other wildcard is accepted, so a bare `*` can
 * never open every branch.
 */
function isBaseRule(rule) {
  if (typeof rule !== "string" || rule.trim() === "") return false;
  const star = rule.indexOf("*");
  return star === -1 || (star === rule.length - 1 && star >= 2 && rule[star - 1] === "/") || isMiddleWildcardRule(rule);
}

/** One segment a middle `*` may stand for; never a `/`, and never `main`. */
const WILDCARD_SEGMENT = /^[A-Za-z0-9._-]+$/;

/**
 * The one rule that names a release line. Its middle `*` stands for a numeric
 * release id alone -- exactly the branch the landing policy
 * (`ci/required-checks.json`, `^release/[0-9]+/main$`) evaluates and the wire
 * the publisher binds a verdict to, so the gate the broker reads and the branch
 * the publisher judged can never disagree.
 */
const RELEASE_LINE_RULE = "release/*/main";

/** The release id a middle `*` in {@link RELEASE_LINE_RULE} stands for. */
const RELEASE_SEGMENT = /^[0-9]+$/;

/**
 * A rule with exactly one whole-segment `*` strictly between literal segments
 * (`release/*` + `/main`): it names a family of branches that differ in one
 * segment, so a future release needs no redeploy; the release line
 * (`release/*` + `/main`) narrows its `*` to a numeric release id alone (see
 * `baseAllowed`). A `*` that is first, last, inside a segment or repeated is
 * not this form.
 *
 * @param {unknown} rule
 */
function isMiddleWildcardRule(rule) {
  if (typeof rule !== "string" || rule !== rule.trim()) return false;
  const segments = rule.split("/");
  if (segments.length < 3 || segments.some((segment) => segment === "")) return false;
  const stars = segments.map((segment, index) => (segment === "*" ? index : -1)).filter((index) => index !== -1);
  return stars.length === 1 && stars[0] > 0 && stars[0] < segments.length - 1 &&
    segments.every((segment) => segment === "*" || !segment.includes("*"));
}

/**
 * Whether `branch` satisfies one of `rules`. `prefix/*` matches exactly one
 * further path segment, as GitHub's own `fnmatch` rulesets do; a middle `*`
 * (`release/*` + `/main`) matches exactly one segment that is not `main`, so
 * neither `main` nor `release/19/a/main` nor a path with an extra `/` can
 * match. In the release line (`release/*` + `/main`) that segment is a numeric
 * release id alone (`/^[0-9]+$/`): `release/19/main` and a future
 * `release/20/main` match, while `release/foo/main`, `release/main/main` and
 * `release/19.1/main` never do, because the landing policy the publisher binds
 * to names no other branch. Every other middle-`*` rule keeps the wider
 * `[A-Za-z0-9._-]+` alphabet.
 *
 * @param {string[]} rules
 * @param {string|null} branch
 */
export function baseAllowed(rules, branch) {
  if (typeof branch !== "string" || branch === "") return false;
  return rules.some((rule) => {
    if (isMiddleWildcardRule(rule)) {
      const want = rule.split("/");
      const have = branch.split("/");
      const segment = rule === RELEASE_LINE_RULE ? RELEASE_SEGMENT : WILDCARD_SEGMENT;
      return want.length === have.length &&
        want.every((part, index) => part === "*"
          ? segment.test(have[index]) && have[index] !== "main"
          : part === have[index]);
    }
    if (!rule.endsWith("/*")) return rule === branch;
    const prefix = rule.slice(0, -1);
    return branch.length > prefix.length && branch.startsWith(prefix) && !branch.includes("/", prefix.length);
  });
}

/**
 * The base rules this Lead holds for one operation on one repository; empty
 * means none. Closing and commenting use `allowed_close_repo_bases` when the
 * role states it, and the merge bases otherwise.
 *
 * @param {{base_branches: string[], repo_bases: Record<string, string[]>|null, close_repo_bases: Record<string, string[]>|null}} lead
 * @param {string} operation
 * @param {string} repository
 */
export function basesFor(lead, operation, repository) {
  const closing = operation === "close_pr" || operation === "comment_pr";
  const byRepo = (closing && lead.close_repo_bases) || lead.repo_bases;
  if (!byRepo) return lead.base_branches;
  return Object.hasOwn(byRepo, repository) ? byRepo[repository] : [];
}

/** A `{"owner/name": [rule, ...]}` map, keeping only listed repositories and well-formed rules. */
function parseRepoBases(value, repositories) {
  const out = Object.create(null);
  for (const [repo, rules] of Object.entries(Object(value))) {
    const valid = repositories.includes(repo) && Array.isArray(rules) ? rules.filter(isBaseRule) : [];
    if (valid.length > 0) out[repo] = valid;
  }
  return out;
}

/**
 * The explicit opt-in to a trusted landing verdict:
 * `{"owner/name": [{"base": "release/<star>/main", "check_name": "landing / no-regressions", "app_id": 123, "merge_method": "MERGE"}]}`.
 * Only a listed repository, a well-formed base rule, a non-empty check name and a
 * positive numeric App id survive, and so does a `policy_repo`, `policy_ref` and
 * `policy_path` naming the protected landing policy the verdict must have
 * evaluated. None has a default: no repository, ref or file is assumed.
 * A rule that cannot be read is never dropped:
 * dropping it would put the base it was written to guard back on an auto-merge
 * queue with no gate left, so the repository is reported as holding an
 * unreadable opt-in and every merge there refuses closed (`403
 * invalid_verdict_config`). The same principle as an unreadable
 * `require_green_checks` applies when the key itself is not a map: the whole
 * role refuses.
 *
 * @param {unknown} value
 * @param {string[]} repositories
 * @returns {{rules: Record<string, {base: string, check_name: string, app_id: number, merge_method: string|null, policy_repo: string, policy_ref: string, policy_path: string}[]>, invalid: string[]}}
 */
function parseTrustedVerdicts(value, repositories) {
  const rules = Object.create(null);
  if (value === undefined || value === null) return { rules, invalid: [] };
  if (typeof value !== "object" || Array.isArray(value)) return { rules, invalid: [...repositories] };
  const invalid = [];
  for (const [repo, entries] of Object.entries(value)) {
    // A repository this role does not hold can merge nothing there anyway.
    if (!repositories.includes(repo)) continue;
    if (!Array.isArray(entries)) {
      invalid.push(repo);
      continue;
    }
    const kept = [];
    let broken = false;
    for (const rule of entries) {
      const readable = Boolean(rule) && typeof rule === "object" && !Array.isArray(rule) &&
        isBaseRule(rule.base) &&
        typeof rule.check_name === "string" && rule.check_name.trim() !== "" && rule.check_name === rule.check_name.trim() &&
        positiveId(rule.app_id) &&
        (rule.merge_method === undefined || MERGE_METHODS.includes(rule.merge_method)) &&
        (typeof rule.policy_repo === "string" && POLICY_REPO_PATTERN.test(rule.policy_repo)) &&
        (typeof rule.policy_ref === "string" && POLICY_REF_PATTERN.test(rule.policy_ref)) &&
        (typeof rule.policy_path === "string" && POLICY_PATH_PATTERN.test(rule.policy_path));
      if (!readable) {
        broken = true;
        continue;
      }
      kept.push({
        base: rule.base,
        check_name: rule.check_name,
        app_id: rule.app_id,
        merge_method: rule.merge_method ?? null,
        policy_repo: rule.policy_repo,
        policy_ref: rule.policy_ref,
        policy_path: rule.policy_path,
      });
    }
    if (broken) invalid.push(repo);
    if (kept.length > 0) rules[repo] = kept;
  }
  return { rules, invalid };
}

const POLICY_REPO_PATTERN = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const POLICY_REF_PATTERN = /^(?!.*\.\.)[A-Za-z0-9_.\/-]+$/;
const POLICY_PATH_PATTERN = /^(?!.*(^|\/)\.{1,2}(\/|$))[A-Za-z0-9_.-]+(\/[A-Za-z0-9_.-]+)*$/;

/**
 * The trusted-verdict rule that governs one repository and base, or `null`
 * (the strict all-checks-green default). An exact base rule wins over a pattern.
 */
export function trustedVerdictFor(lead, repository, branch) {
  const rules = lead?.trusted_verdicts && Object.hasOwn(lead.trusted_verdicts, repository)
    ? lead.trusted_verdicts[repository]
    : [];
  const matching = rules.filter((rule) => baseAllowed([rule.base], branch));
  return matching.find((rule) => !rule.base.includes("*")) ?? matching[0] ?? null;
}

/** The structured reasons a trusted landing verdict may fail with (shared wire contract with the publisher). */
export const VERDICT_REASONS = Object.freeze([
  "waiting_for_evidence", "stale_base", "new_failure", "missing_coverage", "hard_gate", "authority",
]);
/** The one reason under which the publisher may publish `success` (`landing.reasons[0]` of the landing policy). */
export const VERDICT_OK = "ok";
const VERDICT_OWNERS = Object.freeze({
  waiting_for_evidence: "landing verdict publisher",
  stale_base: "branch writer",
  new_failure: "pull request author",
  missing_coverage: "pull request author",
  hard_gate: "pull request author",
  authority: "gate owner",
  verdict_binding_mismatch: "landing verdict publisher",
});

/**
 * The exact string the trusted publisher binds a verdict to:
 * `landing-verdict/v1|repo=..|pr=..|base_ref=..|base=<B>|head=<H>|tree=<T>`.
 */
const BINDING_VERSION = ["landing-verdict", "v1"].join("/");

export function landingVerdictBinding({ repo, pullNumber, baseRef, baseSha, headSha, treeSha }) {
  return `${BINDING_VERSION}|repo=${repo}|pr=${pullNumber}|base_ref=${baseRef}|base=${baseSha}|head=${headSha}|tree=${treeSha}`;
}

/** The binding as `{field: value}`, or `null` if it is not a v1 binding. */
function parseBinding(text) {
  if (typeof text !== "string") return null;
  const [version, ...parts] = text.split("|");
  if (version !== BINDING_VERSION) return null;
  const fields = {};
  for (const part of parts) {
    const at = part.indexOf("=");
    if (at < 1) return null;
    const key = part.slice(0, at);
    if (Object.hasOwn(fields, key)) return null;
    fields[key] = part.slice(at + 1);
  }
  return fields;
}

/**
 * The `verdict_reason=<code>` the publisher wrote on the first line of a check's
 * summary, or `null` when that line is missing, is not the machine header, or
 * names no reason the publisher is allowed to write.
 */
function verdictReason(run) {
  const first = String(run?.output?.summary ?? "").split("\n", 1)[0].trim();
  const match = /^verdict_reason=([a-z_]+)$/.exec(first);
  return match && (match[1] === VERDICT_OK || VERDICT_REASONS.includes(match[1])) ? match[1] : null;
}

const compareCodePoints = (a, b) => {
  const left = [...a];
  const right = [...b];
  for (let i = 0; i < Math.min(left.length, right.length); i += 1) {
    const difference = left[i].codePointAt(0) - right[i].codePointAt(0);
    if (difference !== 0) return difference;
  }
  return left.length - right.length;
};

/**
 * `json.dumps(value, sort_keys=True, separators=(",", ":"))`, the publisher's
 * canonical form (`landing_verdict.canonical`): keys in code point order,
 * non-ASCII escaped as `\uXXXX`. A number that is not a safe integer has no
 * byte-identical spelling here, so it throws and the caller refuses closed.
 */
export function canonicalJson(value) {
  if (value === null) return "null";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") {
    if (!Number.isSafeInteger(value)) throw new RangeError("a non-integer number has no canonical spelling");
    return String(value);
  }
  if (typeof value === "string") {
    return JSON.stringify(value).replace(/[^\x00-\x7f]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
  }
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(",")}]`;
  if (typeof value === "object") {
    return `{${Object.keys(value).sort(compareCodePoints).map((key) => `${canonicalJson(key)}:${canonicalJson(value[key])}`).join(",")}}`;
  }
  throw new TypeError("a value of this type has no canonical spelling");
}

/**
 * The revision a verdict is bound to, exactly as the publisher computes it
 * (`landing_verdict.policy_sha`): the SHA-256 of the canonical landing rules and
 * this repository's inventory, and nothing else. Throws when the document is not
 * a version 2 landing policy.
 */
export function landingPolicySha(policy, repository) {
  const repositories = policy?.repositories;
  if (policy?.version !== 2 || policy.landing === undefined || repositories === null ||
      typeof repositories !== "object" || Array.isArray(repositories)) {
    throw new TypeError("not a version 2 landing policy");
  }
  const inventory = Object.hasOwn(repositories, repository) ? repositories[repository] : null;
  return createHash("sha256").update(canonicalJson({ landing: policy.landing, repository: inventory }), "utf8").digest("hex");
}

/**
 * The `policy_sha=<64 hex>` the publisher wrote in the machine header of a
 * check's summary (the lines before the first blank one), or `null` when it is
 * missing, repeated or not a SHA-256.
 */
export function verdictPolicySha(run) {
  const header = [];
  for (const line of String(run?.output?.summary ?? "").split(/\r?\n/)) {
    if (line.trim() === "") break;
    header.push(line.trim());
  }
  const named = header.filter((line) => line.startsWith("policy_sha="));
  const match = named.length === 1 ? /^policy_sha=([0-9a-f]{64})$/.exec(named[0]) : null;
  return match ? match[1] : null;
}

/**
 * A passing verdict is evidence only for the policy it evaluated. Compare the
 * `policy_sha` it carries with the digest of the protected policy as it stands
 * now, so an old success cannot authorize a merge once the policy it was judged
 * under has changed or been withdrawn. Refuses closed when the digest is
 * missing or malformed, the policy cannot be read or parsed, or they differ.
 *
 * @param {{check_name: string, app_id: number, policy_repo: string, policy_ref: string, policy_path: string}} rule
 * @param {any} run the verdict run that passed
 * @param {string} repository the repository the verdict is for
 * @param {() => Promise<unknown>} readPolicy the protected policy document, as parsed JSON
 */
export async function requireCurrentPolicy(rule, run, repository, readPolicy) {
  const source = `${rule.policy_repo}@${rule.policy_ref}:${rule.policy_path}`;
  const refuse = (status, code, message, extra = {}) => {
    throw new Refusal(status, code, message, {
      evidence_url: evidenceUrl(run),
      owner: VERDICT_OWNERS[code] ?? null,
      verdict: {
        check_name: rule.check_name, app_id: rule.app_id, run_id: run?.id ?? null,
        status: run?.status ?? null, conclusion: run?.conclusion ?? null, reason: code,
      },
      policy: source,
      ...extra,
    });
  };
  const evaluated = verdictPolicySha(run);
  if (evaluated === null) {
    refuse(409, "verdict_binding_mismatch",
      `the '${rule.check_name}' verdict carries no readable 'policy_sha=<sha256>' header, so the policy it was judged under is unknown`);
  }
  let current;
  try {
    current = landingPolicySha(await readPolicy(), repository);
  } catch (error) {
    refuse(403, "authority",
      `the protected landing policy ${source} cannot be read (${redact(error?.message ?? error)}), so no verdict is evidence`);
  }
  if (current !== evaluated) {
    refuse(403, "authority",
      `the protected landing policy ${source} is no longer the one this verdict evaluated ` +
      `(now ${current.slice(0, 12)}, evaluated ${evaluated.slice(0, 12)}); a verdict published under the current policy is needed`);
  }
}

function evidenceUrl(run) {
  for (const candidate of [run?.html_url, run?.details_url]) {
    if (typeof candidate === "string" && /^https:\/\/[^\s]+$/.test(candidate) && !SECRET_PATTERN.test(candidate)) return candidate;
  }
  return null;
}

/**
 * Decide, from check runs alone, whether the trusted publisher has issued a
 * passing landing verdict for exactly this candidate. Throws a structured
 * `Refusal` otherwise; returns the run on a pass. Nothing is parsed from test
 * output and nothing is waived: a same-named check from any other publisher is
 * never evidence, and only literal `completed`/`success` from the pinned App id,
 * whose summary's first line reads `verdict_reason=ok`, on the exact
 * `(repo, pr, base_ref, base, head, tree)` tuple passes.
 *
 * @param {{check_name: string, app_id: number}} rule
 * @param {any[]} runs every same-named check run on the head commit
 * @param {{repo: string, pullNumber: number, baseRef: string, baseSha: string, headSha: string, treeSha: string}} tuple
 */
export function requireTrustedVerdict(rule, runs, tuple) {
  const trusted = runs.filter((run) => run?.app?.id === rule.app_id && positiveId(run.id));
  const forged = runs.length - trusted.length;
  const refuse = (status, code, message, run = null, extra = {}) => {
    const url = run ? evidenceUrl(run) : null;
    throw new Refusal(status, code, message, {
      evidence_url: url,
      owner: VERDICT_OWNERS[code] ?? null,
      verdict: {
        check_name: rule.check_name,
        app_id: rule.app_id,
        run_id: run?.id ?? null,
        status: run?.status ?? null,
        conclusion: run?.conclusion ?? null,
        reason: code,
        ignored_untrusted_runs: forged,
      },
      ...extra,
    });
  };
  if (trusted.length === 0) {
    if (forged > 0) {
      refuse(403, "authority",
        `'${rule.check_name}' exists on this commit only from a publisher other than App ${rule.app_id}; it is not evidence`);
    }
    refuse(409, "waiting_for_evidence", `no '${rule.check_name}' verdict from App ${rule.app_id} has been published on this commit`);
  }
  const run = trusted.reduce((newest, candidate) => (candidate.id > newest.id ? candidate : newest));
  const reason = verdictReason(run);
  if (run.status !== "completed") {
    refuse(409, "waiting_for_evidence", `the '${rule.check_name}' verdict is ${run.status ?? "unreadable"}, not completed`, run);
  }
  if (run.conclusion !== "success") {
    const softMiss = run.conclusion === "neutral" || run.conclusion === "skipped";
    const code = (reason === VERDICT_OK ? null : reason) ?? (softMiss ? "waiting_for_evidence" : "new_failure");
    refuse(409, code, `the '${rule.check_name}' verdict concluded ${run.conclusion ?? "with no conclusion"}: ${code}`, run);
  }
  // The publisher writes `success` for one reason alone: `verdict_reason=ok`
  // with no blocker left. A success whose machine header is missing, unreadable
  // or names any other reason is a publication the broker cannot read, and is
  // never accepted as a pass.
  if (reason !== VERDICT_OK) {
    refuse(409, "verdict_binding_mismatch",
      reason === null
        ? `the '${rule.check_name}' verdict concluded success with no readable 'verdict_reason=ok' header on its summary`
        : `the '${rule.check_name}' verdict concluded success while its header reads verdict_reason=${reason}, which the publisher never publishes as success`,
      run);
  }
  const expected = landingVerdictBinding(tuple);
  if (run.external_id !== expected) {
    const found = parseBinding(run.external_id);
    const wanted = parseBinding(expected);
    const differs = found ? Object.keys(wanted).filter((key) => found[key] !== wanted[key]) : null;
    if (differs && differs.length > 0 && differs.every((key) => key === "base") && Object.keys(found).length === Object.keys(wanted).length) {
      refuse(409, "stale_base", "the base moved after this verdict was issued; it was issued for a different base commit", run);
    }
    refuse(409, "verdict_binding_mismatch",
      differs
        ? `the verdict is bound to a different ${differs.join(", ")}`
        : "the verdict carries no readable binding to this pull request", run);
  }
  return run;
}

/**
 * Parse and validate `LEAD_ROLE_MAP_JSON`.
 *
 * The map is keyed by role ARN (`arn:aws:iam::<account>:role/<Role>`) or, so a
 * deployer never has to know the account, by bare role name. Merge bases are
 * stated one way: `allowed_repo_bases` (`{"owner/name": [rule, ...]}`) when
 * present, and then it alone decides -- a repository it does not name can
 * merge nothing -- otherwise the flat `base_branches`, matched exactly.
 * `allowed_close_repo_bases`, when present, alone decides closing and pull
 * request comments. `allowed_actions`, when present, is the whole set of
 * operations held. Entries that do not describe at least one repository and
 * one base are dropped: a half-written entry refuses rather than allows.
 *
 * @param {string} text
 * @returns {Record<string, {repositories: string[], actions: string[], base_branches: string[], repo_bases: Record<string, string[]>|null, close_repo_bases: Record<string, string[]>|null, green_check_bases: string[], trusted_verdicts: Record<string, {base: string, check_name: string, app_id: number, merge_method: string|null, policy_repo: string, policy_ref: string, policy_path: string}[]>, invalid_verdict_repos: string[], boards: string[], slug: string, merge_method: string}>}
 */
export function parseLeadRoleMap(text) {
  let raw;
  try {
    raw = JSON.parse(text);
  } catch (error) {
    throw new Error(`LEAD_ROLE_MAP_JSON is not valid JSON: ${redact(error.message)}`);
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("LEAD_ROLE_MAP_JSON must be a JSON object");
  }
  const map = Object.create(null);
  for (const [key, entry] of Object.entries(raw)) {
    if (key === "__proto__" || key === "constructor" || key === "prototype") continue;
    if (!entry || typeof entry !== "object") continue;
    const repositories = (Array.isArray(entry.repositories) ? entry.repositories : [])
      .filter((repo) => typeof repo === "string" && REPO_PATTERN.test(repo));
    const repoBases =
      entry.allowed_repo_bases === undefined ? null : parseRepoBases(entry.allowed_repo_bases, repositories);
    const closeRepoBases =
      entry.allowed_close_repo_bases === undefined
        ? null
        : parseRepoBases(entry.allowed_close_repo_bases, repositories);
    const baseBranches = repoBases === null && Array.isArray(entry.base_branches)
      ? entry.base_branches.filter((branch) => typeof branch === "string" && branch.trim() !== "" &&
        (!branch.includes("*") || isMiddleWildcardRule(branch)))
      : [];
    if (repositories.length === 0) continue;
    if (
      baseBranches.length === 0 &&
      Object.keys(repoBases ?? {}).length === 0 &&
      Object.keys(closeRepoBases ?? {}).length === 0
    ) continue;
    // A guard that cannot be read refuses the whole role rather than vanishing.
    const green = entry.require_green_checks ?? [];
    if (!Array.isArray(green) || !green.every(isBaseRule)) continue;
    const actions =
      entry.allowed_actions === undefined
        ? [...DEFAULT_ACTIONS]
        : OPERATIONS.filter((operation) => Array.isArray(entry.allowed_actions) && entry.allowed_actions.includes(operation));
    // A board allow-list is optional, and a role that lists none may post no
    // comment: the absent list refuses rather than allows.
    const boards = (Array.isArray(entry.boards) ? entry.boards : [])
      .filter((board) => typeof board === "string" && BOARD_PATTERN.test(board));
    const roleName = /:role\//.test(key) ? roleNameOf(key) ?? lastSegment(key) : lastSegment(key);
    const slug =
      typeof entry.slug === "string" && entry.slug.trim() !== ""
        ? slugOf(entry.slug)
        : slugOf(roleName);
    const mergeMethod = MERGE_METHODS.includes(entry.merge_method)
      ? entry.merge_method
      : DEFAULT_MERGE_METHOD;
    // An opt-in that cannot be read refuses its repository closed rather than
    // reverting it to an unguarded queue (`parseTrustedVerdicts`).
    const verdicts = parseTrustedVerdicts(entry.trusted_verdict_checks, repositories);
    map[key] = {
      repositories,
      actions,
      base_branches: baseBranches,
      repo_bases: repoBases,
      close_repo_bases: closeRepoBases,
      green_check_bases: green,
      trusted_verdicts: verdicts.rules,
      invalid_verdict_repos: verdicts.invalid,
      boards,
      slug,
      merge_method: mergeMethod,
    };
    if (!(roleName in map)) {
      map[roleName] = map[key];
    }
  }
  return map;
}

/**
 * The quota partition key for one Lead in one hour.
 *
 * The key is the normalised role ARN -- not the session -- so rotating an
 * instance cannot reset a budget.
 *
 * @param {string} roleArn
 * @param {number} at epoch milliseconds
 */
export function quotaKeyFor(roleArn, at) {
  const iso = new Date(at).toISOString();
  return `${roleArn}#${iso.slice(0, 10).replace(/-/g, "")}${iso.slice(11, 13)}`;
}

/**
 * Resolve the registered Lead for a canonical role ARN.
 *
 * The canonical ARN is tried first, then the bare role name.

 * @param {Record<string, any>} map
 * @param {string|null} roleArn
 * @returns {{roleArn: string, roleName: string, slug: string, repositories: string[], actions: string[], base_branches: string[], repo_bases: Record<string, string[]>|null, close_repo_bases: Record<string, string[]>|null, merge_method: string, key: string}|null}
 */
export function resolveLead(map, roleArn) {
  if (!roleArn) return null;
  const roleName = roleNameOf(roleArn);
  if (!roleName) return null;
  for (const key of [roleArn, roleName]) {
    const entry = map[key];
    if (entry) return { roleArn, roleName, key, ...entry };
  }
  return null;
}


/* ------------------------------------------------------------------ *
 * Configuration and dependencies
 * ------------------------------------------------------------------ */

/**
 * Read the function's configuration from the environment.
 *
 * @param {Record<string, string|undefined>} env
 */
export function readConfig(env) {
  const required = (name) => {
    const value = env[name];
    if (typeof value !== "string" || value.trim() === "") {
      throw new Error(`${name} is required`);
    }
    return value.trim();
  };
  const capText = (env.MAX_APPROVALS_PER_HOUR ?? "").trim();
  const parsedCap = capText === "" ? DEFAULT_MAX_APPROVALS_PER_HOUR : Number(capText);
  if (!Number.isInteger(parsedCap) || parsedCap < 1) {
    throw new Error("MAX_APPROVALS_PER_HOUR must be a positive integer");
  }
  const mergeMethod = (env.MERGE_METHOD ?? "").trim().toUpperCase();
  return {
    secretId: required("GITHUB_LEAD_APP_SECRET_ID"),
    appIdOverride: (env.GITHUB_LEAD_APP_ID ?? "").trim(),
    appLoginOverride: (env.LEAD_APP_LOGIN ?? "").trim().toLowerCase().replace(/\[bot\]$/, ""),
    apiBase: (env.GITHUB_API_BASE ?? "https://api.github.com").replace(/\/+$/, ""),
    graphqlUrl: (env.GITHUB_GRAPHQL_URL ?? "https://api.github.com/graphql").trim(),
    killSwitchParam: required("KILL_SWITCH_PARAM"),
    quotaTable: required("QUOTA_TABLE"),
    auditBucket: required("AUDIT_BUCKET"),
    auditPrefix: (env.AUDIT_PREFIX ?? "github-lead-broker/audit")
      .trim()
      .replace(/^\/+|\/+$/g, ""),
    trustedAccountId: (env.LEAD_TRUSTED_ACCOUNT_ID ?? "").trim(),
    maxApprovalsPerHour: Math.min(parsedCap, MAX_RATE_CAP),
    mergeMethod: MERGE_METHODS.includes(mergeMethod) ? mergeMethod : DEFAULT_MERGE_METHOD,
    roleMap: parseLeadRoleMap(required("LEAD_ROLE_MAP_JSON")),
  };
}

/**
 * Parse the Secrets Manager payload.
 *
 * A JSON `{"app_id": ..., "private_key": ...}` object is expected; a bare PEM
 * body is accepted when `GITHUB_LEAD_APP_ID` supplies the app id.
 *
 * @param {string} secretString
 * @param {string} appIdOverride
 */
export function parseAppSecret(secretString, appIdOverride) {
  let appId = appIdOverride;
  let privateKey = null;
  const text = String(secretString ?? "");
  try {
    const parsed = JSON.parse(text);
    if (parsed && typeof parsed === "object") {
      if (parsed.app_id !== undefined && parsed.app_id !== null) appId = String(parsed.app_id);
      if (typeof parsed.private_key === "string") privateKey = parsed.private_key;
    }
  } catch {
    // Not JSON: fall through to the bare-PEM form.
  }
  if (!privateKey && text.includes("PRIVATE KEY-----")) privateKey = text;
  if (!privateKey) throw new Error("secret does not contain a GitHub App private key");
  if (!appId) throw new Error("secret does not contain an app_id and GITHUB_LEAD_APP_ID is unset");
  return { appId, privateKey };
}

/* ------------------------------------------------------------------ *
 * GitHub client
 * ------------------------------------------------------------------ */

/** base64url without padding, for JWT segments. */
function base64url(input) {
  return Buffer.from(input)
    .toString("base64")
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/g, "");
}

/**
 * Mint the short-lived App JWT (RS256) used to ask GitHub for an installation
 * token and for the App's own identity. Never returned to the caller.
 *
 * @param {{appId: string, privateKey: string, now: number}} params
 */
export function appJwt({ appId, privateKey, now }) {
  const issuedAt = Math.floor(now / 1000) - 60;
  const header = base64url(JSON.stringify({ alg: "RS256", typ: "JWT" }));
  const payload = base64url(JSON.stringify({ iat: issuedAt, exp: issuedAt + 540, iss: String(appId) }));
  const signer = createSign("RSA-SHA256");
  signer.update(`${header}.${payload}`);
  signer.end();
  return `${header}.${payload}.${base64url(signer.sign(privateKey))}`;
}

/**
 * True when GitHub refused a token mint because the App installation was never
 * granted one of the scopes that were asked for: HTTP **422** "The permissions
 * requested are not granted to this installation". It is the operator's scope
 * choice, not a transient failure, so the caller retries with a smaller set
 * rather than failing an operation that the smaller set can still complete.
 *
 * @param {unknown} error
 */
function isUnpermittedScopes(error) {
  return (
    error instanceof Refusal &&
    error.upstreamStatus === 422 &&
    /permissions requested are not granted to this installation/i.test(error.message)
  );
}

/**
 * A minimal GitHub client. One installation token is minted per call, scoped
 * to the one repository named in the request, and never leaves this object.
 */
class GitHub {
  /**
   * @param {{fetch: Function, apiBase: string, graphqlUrl: string,
   *   ownAppId?: number|null, ownAppSlug?: string}} options
   */
  constructor({ fetch, apiBase, graphqlUrl, ownAppId = null, ownAppSlug = "" }) {
    this.fetch = fetch;
    this.apiBase = apiBase;
    this.graphqlUrl = graphqlUrl;
    // This App's own identity, so the run-less suite it opens for itself can be
    // told apart from a workflow that has not reported yet. The id is the one
    // the App secret already carries; no `/app` round trip is spent on it.
    this.ownAppId = ownAppId;
    this.ownAppSlug = ownAppSlug;
    this.token = null;
  }

  /**
   * @param {string} method
   * @param {string} path
   * @param {{token?: string, body?: unknown}} [options]
   */
  async rest(method, path, options = {}) {
    const headers = {
      accept: "application/vnd.github+json",
      "user-agent": "otto-lead-broker",
      "x-github-api-version": "2022-11-28",
    };
    if (options.token) headers.authorization = `Bearer ${options.token}`;
    let payload;
    if (options.body !== undefined) {
      headers["content-type"] = "application/json";
      payload = JSON.stringify(options.body);
    }
    const response = await this.fetch(`${this.apiBase}${path}`, { method, headers, body: payload });
    const text = await response.text();
    let parsed = null;
    if (text !== "") {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = null;
      }
    }
    if (!response.ok) {
      const detail = parsed && typeof parsed === "object" ? parsed.message : text;
      // The status GitHub answered with is preserved, so a caller can tell a
      // 5xx (which may hide a write that did land) from a 4xx (which cannot
      // have written anything).
      throw new Refusal(
        response.status === 404 ? 404 : 502,
        "github_error",
        `GitHub ${method} ${path} failed with ${response.status}: ${redact(detail ?? "no body")}`,
        { upstream_status: response.status, retryable: response.status >= 500 },
      );
    }
    return parsed;
  }

  /**
   * The App's own login (without the `[bot]` suffix), as GitHub will attribute
   * the review it submits.
   *
   * @param {string} jwt
   * @returns {Promise<string>}
   */
  async appLogin(jwt) {
    const app = await this.rest("GET", "/app", { token: jwt });
    const slug = app?.slug;
    if (typeof slug !== "string" || slug === "") {
      throw new Refusal(502, "github_error", "GitHub did not return an App slug");
    }
    return slug.toLowerCase();
  }

  /**
   * Mint an installation token limited to one repository and to exactly the
   * write scopes the caller's operation needs.
   *
   * GitHub's endpoint is `/app/installations/<id>/access_tokens` (plural); the
   * singular spelling is a 404, and the Node suite fails closed on it.
   *
   * An installation holds a fixed, operator-chosen scope set, so asking for a
   * scope it was never granted is a 422 ({@link isUnpermittedScopes}), not a
   * failure of the operation. When the caller supplies `fallbackPermissions`,
   * that refusal is retried once with the reduced set: `approve_and_automerge`
   * asks for `checks: read`/`statuses: read` so a private repository's checks
   * are readable, but a public repository's checks are readable with
   * `contents`/`pull_requests` alone, so an installation holding only the write
   * scopes still merges. Any other refusal, and a 422 with no fallback, is
   * re-thrown so it still fails closed.
   *
   * @param {{jwt: string, repository: string, permissions: Record<string, string>, fallbackPermissions?: Record<string, string>|null}} params
   */
  async installationToken({ jwt, repository, permissions, fallbackPermissions = null }) {
    const installation = await this.rest("GET", `/repos/${repository}/installation`, { token: jwt });
    if (!installation || installation.id === undefined) {
      throw new Refusal(502, "github_error", "GitHub did not return an installation for this repository");
    }
    const name = repository.split("/")[1];
    const mint = (scopes) =>
      this.rest("POST", `/app/installations/${installation.id}/access_tokens`, {
        token: jwt,
        body: {
          repositories: [name],
          permissions: scopes,
        },
      });
    let granted;
    try {
      granted = await mint(permissions);
    } catch (error) {
      if (!fallbackPermissions || !isUnpermittedScopes(error)) throw error;
      log({ event: "installation_token_reduced_scopes", repository });
      granted = await mint(fallbackPermissions);
    }
    if (!granted || typeof granted.token !== "string" || granted.token === "") {
      throw new Refusal(502, "github_error", "GitHub did not return an installation token");
    }
    log({ event: "installation_token", repository });
    this.token = granted.token;
    return granted.token;
  }

  /**
   * @param {string} query
   * @param {Record<string, unknown>} variables
   */
  async graphql(query, variables) {
    const response = await this.fetch(this.graphqlUrl, {
      method: "POST",
      headers: {
        authorization: `Bearer ${this.token}`,
        "content-type": "application/json",
        "user-agent": "otto-lead-broker",
      },
      body: JSON.stringify({ query, variables }),
    });
    const text = await response.text();
    let parsed = null;
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
    if (!response.ok || !parsed) {
      throw new Refusal(502, "github_error", `GitHub GraphQL failed with ${response.status}`, {
        upstream_status: response.status,
        retryable: response.status >= 500,
      });
    }
    if (Array.isArray(parsed.errors) && parsed.errors.length > 0) {
      const first = parsed.errors[0]?.message ?? "unknown error";
      throw new Refusal(502, "github_error", `GitHub GraphQL error: ${redact(first)}`);
    }
    return parsed.data;
  }

  /**
   * Read one pull request (base ref, head commit, author, draft flag, node id).
   *
   * The installation token is sent on this read as well: the repository may be
   * private, and an unauthenticated GET would report 404 instead of the fields
   * the eligibility checks below depend on.
   *
   * @param {string} repository
   * @param {number} pullNumber
   */
  pull(repository, pullNumber) {
    return this.rest("GET", `/repos/${repository}/pulls/${pullNumber}`, { token: this.token });
  }

  /**
   * One git commit object: its parents and its tree. The sha GitHub echoes must
   * be the one asked for, so a substituted object is refused.
   *
   * @param {string} repository
   * @param {string} sha
   * @returns {Promise<{parents: string[], tree: string}>}
   */
  async gitCommit(repository, sha) {
    const body = await this.rest("GET", `/repos/${repository}/git/commits/${sha}`, { token: this.token });
    const parents = Array.isArray(body?.parents) ? body.parents.map((parent) => parent?.sha) : null;
    if (body?.sha !== sha || !SHA_PATTERN.test(body?.tree?.sha ?? "") || !parents || !parents.every((parent) => SHA_PATTERN.test(parent ?? ""))) {
      throw new Refusal(502, "github_error", "GitHub did not describe the git commit");
    }
    return { parents, tree: body.tree.sha };
  }

  /**
   * The commit at the tip of one branch, read from the ref itself.
   *
   * `pull.base.sha` is GitHub's cached copy of this value and can still name
   * the commit the branch held minutes ago, so the base a merge is pinned to is
   * read here instead. The ref GitHub echoes and the object type must be the
   * ones asked for, so a substituted or non-commit ref is refused rather than
   * read as a tip.
   *
   * @param {string} repository
   * @param {string} branch
   * @returns {Promise<string>}
   */
  async branchTip(repository, branch) {
    const path = `/repos/${repository}/git/ref/heads/${branch.split("/").map(encodeURIComponent).join("/")}`;
    const body = await this.rest("GET", path, { token: this.token });
    if (body?.ref !== `refs/heads/${branch}` || body?.object?.type !== "commit" || !SHA_PATTERN.test(body?.object?.sha ?? "")) {
      throw new Refusal(502, "github_error", "GitHub did not return the base branch tip commit");
    }
    return body.object.sha;
  }

  /**
   * Every check run named exactly `name` on one commit, all attempts, from any
   * publisher. The caller decides which publisher it trusts.
   *
   * @param {string} repository
   * @param {string} sha
   * @param {string} name
   */
  async namedCheckRuns(repository, sha, name) {
    const runs = await this.listAll(
      `/repos/${repository}/commits/${sha}/check-runs?filter=all&check_name=${encodeURIComponent(name)}`,
      "check_runs",
    );
    return runs.filter((run) => run?.name === name && run.head_sha === sha);
  }

  /**
   * The protected landing policy as it stands now, parsed. It is read with a
   * token of its own, limited to that repository and to `contents: read`, and
   * never with the merge token, which is minted for the product repository
   * alone. A repository the App cannot mint for is read as a public one; a
   * private one then answers 404 and the caller refuses closed.
   *
   * @param {{jwt: string, repository: string, ref: string, path: string}} params
   */
  async protectedPolicy({ jwt, repository, ref, path }) {
    let token = null;
    try {
      const installation = await this.rest("GET", `/repos/${repository}/installation`, { token: jwt });
      const minted = await this.rest("POST", `/app/installations/${installation.id}/access_tokens`, {
        token: jwt,
        body: { repositories: [repository.split("/")[1]], permissions: { contents: "read" } },
      });
      if (typeof minted?.token === "string" && minted.token !== "") token = minted.token;
    } catch (error) {
      if (!(error instanceof Refusal)) throw error;
    }
    const file = await this.rest(
      "GET",
      `/repos/${repository}/contents/${path.split("/").map(encodeURIComponent).join("/")}?ref=${encodeURIComponent(ref)}`,
      { token },
    );
    if (file?.type !== "file" || file.encoding !== "base64" || typeof file.content !== "string") {
      throw new Refusal(502, "github_error", "GitHub did not return the policy file's content");
    }
    return JSON.parse(Buffer.from(file.content, "base64").toString("utf8"));
  }

  /**
   * @param {{repository: string, pullNumber: number, commitId: string, body: string}} params
   */
  approve({ repository, pullNumber, commitId, body }) {
    return this.rest("POST", `/repos/${repository}/pulls/${pullNumber}/reviews`, {
      token: this.token,
      body: { event: "APPROVE", commit_id: commitId, body },
    });
  }

  /**
   * @param {{repository: string, pullNumber: number}} params
   */
  close({ repository, pullNumber }) {
    return this.rest("PATCH", `/repos/${repository}/pulls/${pullNumber}`, {
      token: this.token,
      body: { state: "closed" },
    });
  }

  /**
   * @param {{nodeId: string, headSha: string, mergeMethod: string}} params
   */
  enableAutoMerge({ nodeId, headSha, mergeMethod }) {
    return this.graphql(
      `mutation ($pullRequestId: ID!, $expectedHeadOid: GitObjectID!, $mergeMethod: PullRequestMergeMethod!) {
         enablePullRequestAutoMerge(input: {pullRequestId: $pullRequestId, expectedHeadOid: $expectedHeadOid, mergeMethod: $mergeMethod}) {
           pullRequest { number autoMergeRequest { enabledAt mergeMethod } }
         }
       }`,
      { pullRequestId: nodeId, expectedHeadOid: headSha, mergeMethod },
    );
  }

  /**
   * Complete a merge the repository has already cleared.
   *
   * GitHub refuses `enablePullRequestAutoMerge` with "Pull request is in clean
   * status" when the pull request already satisfies every rule; the merge can
   * then be completed directly. It is pinned to the exact commit (`sha`), so
   * GitHub rejects it if the head moved, and GitHub still enforces every
   * Ruleset, required check and CODEOWNERS rule before merging.
   *
   * @param {{repository: string, pullNumber: number, sha: string, mergeMethod: string}} params
   */
  merge({ repository, pullNumber, sha, mergeMethod }) {
    return this.rest("PUT", `/repos/${repository}/pulls/${pullNumber}/merge`, {
      token: this.token,
      body: { sha, merge_method: String(mergeMethod ?? "MERGE").toLowerCase() },
    });
  }

  /**
   * @param {string} nodeId
   */
  markReady(nodeId) {
    return this.graphql(
      `mutation ($pullRequestId: ID!) {
         markPullRequestReadyForReview(input: {pullRequestId: $pullRequestId}) {
           pullRequest { number isDraft }
         }
       }`,
      { pullRequestId: nodeId },
    );
  }

  /**
   * Every item of a paginated `{total_count, <field>: []}` listing. A short or
   * unreadable listing refuses rather than passing on a partial view.
   *
   * @param {string} path
   * @param {string} field
   */
  async listAll(path, field) {
    const items = [];
    const separator = path.includes("?") ? "&" : "?";
    for (let page = 1; ; page += 1) {
      const body = await this.rest("GET", `${path}${separator}per_page=100&page=${page}`, { token: this.token });
      const batch = body?.[field];
      if (!Array.isArray(batch) || !Number.isInteger(body.total_count)) {
        throw new Refusal(502, "github_error", "GitHub did not list the commit's checks");
      }
      items.push(...batch);
      if (items.length >= body.total_count) return items;
      if (batch.length === 0) throw new Refusal(502, "github_error", "GitHub listed only part of the commit's checks");
    }
  }

  /**
   * Only a collision needs Actions reads. Do not widen the installation
   * token: if this repository won't expose lineage, keep the checks red.
   */
  async currentJobs(repository, suite, checks) {
    const id = actionsRunId(repository, checks[0]);
    if (!id || checks.some((check) => actionsRunId(repository, check) !== id ||
        check.url?.toLowerCase() !== `${this.apiBase}/repos/${repository}/check-runs/${check.id}`.toLowerCase())) return null;
    const path = `/repos/${repository}/actions/runs/${id}`;
    try {
      const workflow = await this.rest("GET", path, { token: this.token });
      if (workflow?.id !== id || !positiveId(workflow.workflow_id) || workflow.head_sha !== suite.head_sha ||
          workflow.check_suite_id !== suite.id || !positiveId(workflow.run_attempt) ||
          workflow.status !== "completed" || !GREEN_CONCLUSIONS.has(workflow.conclusion)) return null;
      const all = await this.listAll(`${path}/jobs?filter=all`, "jobs");
      const latest = workflow.run_attempt === 1 ? all : await this.listAll(`${path}/jobs?filter=latest`, "jobs");
      return verifiedJobs(workflow, checks, all, latest);
    } catch (error) {
      if (!(error instanceof Refusal) || error.code !== "github_error") throw error;
      log({ event: "check_lineage_unreadable", repository, run_id: id, upstream_status: error.upstreamStatus });
      return null;
    }
  }

  /**
   * Read all attempts, not GitHub's default time-filtered check runs.
   * Suites are independent gates: Actions reuses a suite on a rerun, and
   * two distinct suites never supersede one another, even with identical jobs.
   *
   * @param {string} repository
   * @param {string} sha
   * @returns {Promise<{name: string, state: string, green: boolean, pending: boolean}[]>}
   */
  async commitChecks(repository, sha) {
    const commit = `/repos/${repository}/commits/${sha}`;
    const [runs, statuses, suites] = await Promise.all([
      this.listAll(`${commit}/check-runs?filter=all`, "check_runs"),
      this.listAll(`${commit}/status`, "statuses"),
      this.listAll(`${commit}/check-suites`, "check_suites"),
    ]);
    const groups = new Map();
    for (const suite of suites) {
      const valid = positiveId(suite?.id) && positiveId(suite.app?.id) && suite.head_sha === sha && !groups.has(suite.id);
      groups.set(suite?.id, valid ? { suite, checks: [] } : null);
    }
    const verdicts = [];
    const seen = new Map();
    for (const check of runs) {
      const group = groups.get(check?.check_suite?.id);
      const previous = seen.get(check?.id);
      if (!group || !positiveId(check.id) || check.head_sha !== sha ||
          check.app?.id !== group.suite.app.id || check.app.slug !== group.suite.app.slug ||
          typeof check.name !== "string" || !check.name.trim() ||
          (previous && (previous.check_suite.id !== group.suite.id || previous.name !== check.name))) {
        verdicts.push(checkVerdict(check, false));
        continue;
      }
      seen.set(check.id, check);
      group.checks.push(check);
    }
    for (const group of groups.values()) {
      if (!group || !group.checks.length) continue;
      const { suite, checks } = group;
      const actions = suite.app.slug === "github-actions";
      const collision = checks.length > 1 && new Set(checks.map((check) => check.name)).size !== checks.length;
      let current = checks;
      if (collision) {
        current = actions ? await this.currentJobs(repository, suite, checks) : null;
      }
      for (const check of current ?? checks) {
        const verified = current !== null && (collision || !actions || actionsRunId(repository, check) !== null);
        verdicts.push(checkVerdict(check, verified));
      }
    }
    return [
      ...verdicts,
      ...statuses.map((status) => {
        const state = String(status?.state ?? "unknown");
        return { name: String(status?.context), state, green: state === "success", pending: state === "pending" };
      }),
      ...suites.flatMap((suite) => {
        const status = String(suite?.status ?? "unknown");
        const name = `${suite?.app?.slug ?? "unknown"} suite`;
        if (status === "completed") {
          const state = String(suite?.conclusion ?? "unknown");
          if (!GREEN_CONCLUSIONS.has(state)) return [{ name, state, green: false, pending: false }];
          return groups.get(suite.id) ? [] : [{ name, state: "unverified", green: false, pending: false }];
        }
        // An unfinished suite always blocks the merge: a workflow that is
        // still `in_progress` (or whose next job has no check run yet) has
        // nothing green to point at, and a suite GitHub has not finished is not
        // proof of anything. Only a `queued`, run-less suite that nothing runs
        // in is ignored, and only when the app that opened it is either on the
        // dormant list or this broker's own App (which opens one for itself on
        // every repository it holds `checks: write` on, including the
        // non-verdict bases this branch reads). Never `github-actions`, never
        // an `in_progress` suite, never a suite that already carries a run, and
        // never an app that is neither.
        const runs = Number(suite?.latest_check_runs_count ?? 0);
        const runless = runs === 0 && !groups.get(suite.id)?.checks.length;
        if (status === "queued" && runless &&
            (DORMANT_CHECK_APPS.has(suite?.app?.slug) || isOwnApp(suite?.app, this.ownAppId, this.ownAppSlug))) return [];
        return [{ name, state: status, green: false, pending: true }];
      }),
    ];
  }

  /**
   * Read one issue (a board) so a closed or undescribed board is refused
   * before any comment is posted.
   *
   * @param {string} repository
   * @param {number} issueNumber
   */
  issue(repository, issueNumber) {
    return this.rest("GET", `/repos/${repository}/issues/${issueNumber}`, { token: this.token });
  }

  /**
   * Post one comment to an issue, board or pull request.
   *
   * @param {{repository: string, issueNumber: number, body: string}} params
   */
  commentOnIssue({ repository, issueNumber, body }) {
    return this.rest("POST", `/repos/${repository}/issues/${issueNumber}/comments`, {
      token: this.token,
      body: { body },
    });
  }
}

/* ------------------------------------------------------------------ *
 * Request validation
 * ------------------------------------------------------------------ */

/** Parse the Function URL body, refusing anything that is not a JSON object. */
function parseRequest(event) {
  let text = event?.body;
  if (text === undefined || text === null || text === "") {
    throw new Refusal(400, "bad_request", "request body is required");
  }
  if (event?.isBase64Encoded) {
    text = Buffer.from(String(text), "base64").toString("utf8");
  }
  let parsed;
  try {
    parsed = JSON.parse(String(text));
  } catch {
    throw new Refusal(400, "bad_request", "request body is not valid JSON");
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Refusal(400, "bad_request", "request body must be a JSON object");
  }
  return parsed;
}

/**
 * Validate the operation, repository, pull request number and commit pin.
 *
 * `expected_head_sha` is mandatory for **every** operation: the pin is what
 * makes the call safe against a push that lands between the decision and the
 * GitHub call, so closing and readying are pinned exactly like approving.
 */
function validateRequest(body) {
  const operation = body.operation;
  if (typeof operation !== "string" || !OPERATIONS.includes(operation)) {
    throw new Refusal(400, "bad_request", `operation must be one of ${OPERATIONS.join(", ")}`);
  }
  const repo = body.repo;
  if (typeof repo !== "string" || !REPO_PATTERN.test(repo)) {
    throw new Refusal(400, "bad_request", "repo must be 'owner/name'");
  }
  const reason = typeof body.reason === "string" ? body.reason : "";

  // Comments carry no commit pin because they cannot merge: a board comment is
  // pinned to an allow-listed board, a pull request comment to a pull request.
  const isBoard = operation === "post_board_comment";
  const numberField = isBoard ? "issue_number" : "pull_number";
  const number = body[numberField];
  if (!Number.isInteger(number) || number < 1) {
    throw new Refusal(400, "bad_request", `${numberField} must be a positive integer`);
  }
  const pullNumber = isBoard ? null : number;
  const issueNumber = isBoard ? number : null;

  if (isBoard || operation === "comment_pr") {
    const comment = body.comment;
    if (typeof comment !== "string" || comment.trim() === "") {
      throw new Refusal(400, "bad_request", "comment must be a non-empty string");
    }
    if (comment.length > MAX_COMMENT_LENGTH) {
      throw new Refusal(
        400,
        "bad_request",
        `comment must be at most ${MAX_COMMENT_LENGTH} characters`,
      );
    }
    return { operation, repo, reason, issueNumber, comment, pullNumber, expectedHeadSha: null };
  }

  const expectedHeadSha = body.expected_head_sha;
  if (typeof expectedHeadSha !== "string" || !SHA_PATTERN.test(expectedHeadSha)) {
    throw new Refusal(400, "bad_request", "expected_head_sha must be a 40-character lowercase hex commit id");
  }
  return { operation, repo, pullNumber, expectedHeadSha, reason, issueNumber: null, comment: null };
}

/* ------------------------------------------------------------------ *
 * Handler
 * ------------------------------------------------------------------ */

/**
 * @typedef {object} Deps
 * @property {Record<string, string|undefined>} env
 * @property {{send: Function}} secretsManager
 * @property {{send: Function}} ssm
 * @property {{send: Function}} dynamodb
 * @property {{send: Function}} s3
 * @property {Function} fetch
 * @property {Record<string, (input: any) => any>} commands
 * @property {() => number} [now]
 * @property {() => string} [uuid]
 */

/**
 * Build the request handler from its dependencies.
 *
 * @param {Deps} deps
 * @returns {(event: any, context?: any) => Promise<{statusCode: number, headers: Record<string,string>, body: string}>}
 */
export function createHandler(deps) {
  const {
    env,
    secretsManager,
    ssm,
    dynamodb,
    s3,
    fetch,
    commands,
    now = () => Date.now(),
    uuid = () => randomUUID(),
  } = deps;

  const config = readConfig(env);

  /** Read and parse the Lead App private key. Any failure refuses the call. */
  async function loadApp() {
    let secret;
    try {
      secret = await secretsManager.send(commands.GetSecretValue({ SecretId: config.secretId }));
    } catch (error) {
      throw new Refusal(
        503,
        "secret_unavailable",
        `cannot read the Lead GitHub App secret: ${redact(error?.message ?? error)}`,
      );
    }
    const text = secret?.SecretString ?? null;
    if (!text) {
      throw new Refusal(503, "secret_unavailable", "Lead GitHub App secret has no SecretString");
    }
    try {
      return parseAppSecret(text, config.appIdOverride);
    } catch (error) {
      throw new Refusal(503, "secret_unavailable", redact(error.message));
    }
  }

  /** The kill switch must read exactly `"true"`; anything else (including an error) closes it. */
  async function killSwitchOpen() {
    let parameter;
    try {
      parameter = await ssm.send(
        commands.GetParameter({ Name: config.killSwitchParam, WithDecryption: false }),
      );
    } catch (error) {
      log({ event: "kill_switch_error", error: redact(error?.message ?? error) });
      return false;
    }
    return parameter?.Parameter?.Value === "true";
  }

  /**
   * Reserve one unit of this Lead's hourly quota.
   *
   * `ADD` with a conditional check is atomic in DynamoDB, so the (cap + 1)th
   * concurrent attempt fails the condition rather than both succeeding. The
   * reservation happens before any GitHub call.
   *
   * @param {string} key
   * @returns {Promise<number>} the count after this reservation
   */
  async function reserveQuota(key) {
    let result;
    try {
      result = await dynamodb.send(
        commands.UpdateItem({
          TableName: config.quotaTable,
          Key: { pk: { S: key } },
          UpdateExpression: `SET ${QUOTA_EXPIRY} = :ttl ADD ${QUOTA_COUNT} :one`,
          ConditionExpression: `attribute_not_exists(${QUOTA_COUNT}) OR ${QUOTA_COUNT} < :max`,
          ExpressionAttributeNames: { [QUOTA_COUNT]: "count", [QUOTA_EXPIRY]: QUOTA_TTL_ATTRIBUTE },
          ExpressionAttributeValues: {
            ":one": { N: "1" },
            ":max": { N: String(config.maxApprovalsPerHour) },
            ":ttl": { N: String(Math.floor(now() / 1000) + QUOTA_TTL_SECONDS) },
          },
          ReturnValues: "UPDATED_NEW",
        }),
      );
    } catch (error) {
      if (error?.name === "ConditionalCheckFailedException") {
        throw new Refusal(429, "rate_limited", "hourly attempt cap reached for this lead role", {
          quota_key: key,
          quota_cap: config.maxApprovalsPerHour,
          // The window the counter is keyed to ends at the top of the next
          // hour; an agent can wait for it rather than probing.
          reset_at_utc: new Date(
            Math.floor(now() / 3_600_000) * 3_600_000 + 3_600_000,
          ).toISOString(),
        });
      }
      throw new Refusal(
        503,
        "quota_unavailable",
        `cannot reserve quota: ${redact(error?.message ?? error)}`,
      );
    }
    const used = Number(result?.Attributes?.count?.N ?? "0");
    return Number.isInteger(used) && used > 0 ? used : 1;
  }

  /** The S3 key prefix for one Lead, one hour. */
  function hourPrefix(slug, at) {
    return `${config.auditPrefix}/${slug}/${new Date(at).toISOString().slice(0, 13)}/`;
  }

  /** Append one immutable audit object. Throws so the caller can decide. */
  async function putAudit(key, body) {
    await s3.send(
      commands.PutObject({
        Bucket: config.auditBucket,
        Key: key,
        Body: JSON.stringify(scrub(body)),
        ContentType: "application/json",
      }),
    );
  }

  /**
   * @param {any} event
   */
  return async function handler(event) {
    const started = now();
    const stamp = new Date(started).toISOString().replace(/[:.]/g, "-");
    const requestId = uuid();
    let caller = null;
    let roleArn = null;
    let lead = null;
    let prefix = null;
    let intentKey = null;
    let request = null;
    let quotaKey = null;
    let quotaUsed = null;
    let baseRef = null;
    let baseSha = null;
    let headSha = null;
    let author = null;
    let commentSha = null;

    /**
     * The completion record, written after the decision on every audited path.
     *
     * `mutationApplied` is deliberately tri-state: `true`, `false`, or the
     * string `"unknown"` when a write was requested but its result never came
     * back. `extra` carries outcome-specific fields (today: `review_id`), so a
     * partial success can be recorded precisely instead of being flattened
     * into a bare "denied".
     */
    async function writeCompletion(outcome, error, mutationApplied, extra = {}) {
      if (!prefix) return true;
      const key = `${prefix}${stamp}-${requestId}.result.json`;
      try {
        await putAudit(key, {
          phase: "result",
          at: new Date(started).toISOString(),
          request_id: requestId,
          principal_arn: caller,
          lead_role_arn: roleArn,
          lead_slug: lead?.slug ?? null,
          action: request?.operation ?? null,
          repo: request?.repo ?? null,
          pull_number: request?.pullNumber ?? null,
          base_ref: baseRef,
          head_sha: request?.expectedHeadSha ?? null,
          pinned_head_sha: request?.expectedHeadSha ?? null,
          issue_number: request?.issueNumber ?? null,
          comment_sha256: commentSha,
          quota_key: quotaKey,
          quota_used: quotaUsed,
          quota_cap: config.maxApprovalsPerHour,
          outcome,
          error: error ?? null,
          mutation_applied: mutationApplied,
          review_id: null,
          elapsed_ms: now() - started,
          ...extra,
        });
        return true;
      } catch (writeError) {
        log({
          event: "audit_write_failed",
          severity: "CRITICAL",
          phase: "result",
          key,
          error: redact(writeError?.message ?? writeError),
        });
        return false;
      }
    }

    try {
      // 1. Identity comes from the signature AWS verified, never from the body.
      caller = callerArn(event);
      if (!caller) {
        log({ event: "unauthenticated" });
        throw new Refusal(403, "unauthenticated", "no verified IAM caller ARN on this invocation");
      }
      roleArn = normalizeRoleArn(caller);
      if (!roleArn) {
        log({ event: "unrecognised_caller", caller });
        throw new Refusal(403, "forbidden_role", "caller is not an IAM role");
      }
      if (config.trustedAccountId) {
        const account = callerAccount(event);
        // A pinned account is only believed when AWS supplied one; an absent
        // account id falls through to the role-name lookup below.
        if (account && account !== config.trustedAccountId) {
          log({ event: "wrong_account", caller, account });
          throw new Refusal(403, "forbidden_role", "caller is outside the trusted account");
        }
      }

      // 2. The role must be provisioned for this broker.
      lead = resolveLead(config.roleMap, roleArn);
      if (!lead) {
        log({ event: "forbidden_role", caller, role: roleArn });
        throw new Refusal(403, "forbidden_role", "lead role is not registered with this broker");
      }

      // 3. Well-formed request.
      request = validateRequest(parseRequest(event));
      commentSha = request.comment
        ? createHash("sha256").update(request.comment, "utf8").digest("hex")
        : null;
      prefix = hourPrefix(lead.slug, started);
      quotaKey = quotaKeyFor(roleArn, started);

      // 4. This role may only run the operations it holds, and only name what
      //    it is allowed to touch: its own repositories for a pull request,
      //    and its own boards for a board comment. Checked before the quota is
      //    touched, so a probe cannot spend the Lead's budget.
      if (!lead.actions.includes(request.operation)) {
        throw new Refusal(403, "operation_not_allowed", `this lead role does not hold ${request.operation}`);
      }
      if (request.operation === "post_board_comment") {
        const boards = Array.isArray(lead.boards) ? lead.boards : [];
        if (!boards.includes(`${request.repo}#${request.issueNumber}`)) {
          throw new Refusal(403, "board_not_allowed", "issue is not a board this lead role may comment on");
        }
      } else if (!lead.repositories.includes(request.repo)) {
        throw new Refusal(403, "repo_not_allowed", "repository is not allowed for this lead role");
      }

      // 5. Kill switch.
      if (!(await killSwitchOpen())) {
        throw new Refusal(503, "kill_switch_closed", "the broker kill switch is not open");
      }

      // 6. Reserve quota before any GitHub call at all.
      quotaUsed = await reserveQuota(quotaKey);

      // 7. Write-ahead audit object. No record, no action.
      intentKey = `${prefix}${stamp}-${requestId}.intent.json`;
      try {
        await putAudit(intentKey, {
          phase: "intent",
          at: new Date(started).toISOString(),
          request_id: requestId,
          principal_arn: caller,
          lead_role_arn: roleArn,
          lead_slug: lead.slug,
          action: request.operation,
          repo: request.repo,
          pull_number: request.pullNumber,
          pinned_head_sha: request.expectedHeadSha,
          issue_number: request.issueNumber,
          comment_sha256: commentSha,
          quota_key: quotaKey,
          quota_used: quotaUsed,
          quota_cap: config.maxApprovalsPerHour,
          reason: request.reason,
        });
      } catch (error) {
        throw new Refusal(
          503,
          "audit_unavailable",
          `cannot write the audit log: ${redact(error?.message ?? error)}`,
        );
      }

      // 8. Load the App and mint a token scoped to exactly what this operation
      //    can use: `pull_requests: write` alone for closing and for a pull
      //    request comment, `contents: write, pull_requests: write` for
      //    readying, `contents: write, pull_requests: write, checks: read,
      //    statuses: read` for the merge-capable verb (its green-checks guard
      //    reads the commit's checks, and on a private repository a token
      //    without those read scopes is refused 403), and `issues: write` alone
      //    for a board comment. An installation that was never granted the read
      //    scopes answers the mint with 422; the merge then retries with
      //    `contents: write, pull_requests: write`, which still reads a public
      //    repository's checks, and a private repository's checks fail closed.
      //    `ready_pr` needs
      //    `contents: write` too: GitHub gates the GraphQL
      //    `markPullRequestReadyForReview` mutation behind Contents write, so a
      //    `pull_requests: write`-only token is refused with "Resource not
      //    accessible by integration" (#175/7952315586). Unlike the merge verb
      //    it still cannot write a commit: it lifts the draft flag and nothing
      //    else, and the repository Ruleset/CODEOWNERS gate stays in force.
      const app = await loadApp();
      // This App's own identity, taken from the secret already in hand (no
      // `/app` round trip) and from the pinned reviewer login when the operator
      // set one, so `commitChecks` can recognise the run-less suite the App's
      // own `checks: write` opens on every repository the installation covers.
      const ownAppId = Number(app.appId);
      const github = new GitHub({
        fetch,
        apiBase: config.apiBase,
        graphqlUrl: config.graphqlUrl,
        ownAppId: positiveId(ownAppId) ? ownAppId : null,
        ownAppSlug: config.appLoginOverride,
      });
      const jwt = appJwt({ appId: app.appId, privateKey: app.privateKey, now: started });
      const permissions =
        request.operation === "approve_and_automerge"
          ? { contents: "write", pull_requests: "write", checks: "read", statuses: "read" }
          : request.operation === "ready_pr"
            ? { contents: "write", pull_requests: "write" }
            : request.operation === "post_board_comment"
              ? { issues: "write" }
              : { pull_requests: "write" };
      // The merge verb prefers the checks read scopes, but the installation may
      // not hold them: ask, and let `installationToken` fall back to the write
      // set rather than failing a merge the write set can still complete.
      const fallbackPermissions =
        request.operation === "approve_and_automerge"
          ? { contents: "write", pull_requests: "write" }
          : null;
      await github.installationToken({
        jwt,
        repository: request.repo,
        permissions,
        fallbackPermissions,
      });

      const quota = { key: quotaKey, used: quotaUsed, cap: config.maxApprovalsPerHour };

      /** Refuse a live base branch the role does not hold for this operation. */
      const requireBase = (baseBranch) => {
        const allowed = basesFor(lead, request.operation, request.repo);
        if (baseAllowed(allowed, baseBranch)) return;
        throw new Refusal(
          403,
          "base_branch_not_allowed",
          `this lead role cannot ${request.operation} on base '${baseBranch}' of ${request.repo}; ` +
            (allowed.length > 0 ? `allowed bases: ${allowed.join(", ")}` : "it has no base there"),
          { base_branch: baseBranch, allowed_bases: allowed },
        );
      };

      // 9. Comments are eligibility-checked and posted here, then return. None
      //    of the merge machinery below can run for them, so neither comment
      //    verb can reach a merge path.
      if (request.operation === "post_board_comment" || request.operation === "comment_pr") {
        const commentNumber = request.issueNumber ?? request.pullNumber;
        const target =
          request.operation === "comment_pr"
            ? { pull_number: request.pullNumber }
            : { issue_number: request.issueNumber };
        if (request.operation === "comment_pr") {
          // Reading it as a pull request refuses a plain issue number, so this
          // verb cannot write to a board the role does not list.
          const pull = await github.pull(request.repo, request.pullNumber);
          if (!pull || typeof pull.number !== "number") {
            throw new Refusal(502, "github_error", "GitHub did not describe the pull request");
          }
          baseRef = typeof pull.base?.ref === "string" ? pull.base.ref : null;
          requireBase(baseRef);
        } else {
          const issue = await github.issue(request.repo, request.issueNumber);
          if (!issue || typeof issue.number !== "number") {
            throw new Refusal(502, "github_error", "GitHub did not describe the board issue");
          }
          if (issue.state !== "open") {
            throw new Refusal(409, "issue_not_open", "the board issue is closed", {
              state: typeof issue.state === "string" ? issue.state : null,
            });
          }
        }
        let posted;
        try {
          posted = await github.commentOnIssue({
            repository: request.repo,
            issueNumber: commentNumber,
            body: request.comment,
          });
        } catch (error) {
          // A 4xx is GitHub rejecting the comment, so nothing was written. A
          // 5xx or a transport failure may hide a comment GitHub already
          // recorded, so the outcome is unknown rather than "nothing happened".
          const rejectedUpstream =
            error instanceof Refusal &&
            typeof error.upstreamStatus === "number" &&
            error.upstreamStatus < 500;
          if (rejectedUpstream) throw error;
          const recorded = await writeCompletion(
            "unknown_after_comment_request",
            "comment_outcome_unknown",
            "unknown",
          );
          log({
            event: "unknown_after_comment_request",
            operation: request.operation,
            repo: request.repo,
            ...target,
            error: redact(error?.message ?? error),
            elapsed_ms: now() - started,
          });
          return respond(502, {
            ok: false,
            error: "comment_outcome_unknown",
            message:
              "the comment request did not complete and GitHub may have recorded it; inspect the issue comments before retrying",
            retryable: false,
            next_action: "inspect the issue comments on GitHub before retrying",
            operation: request.operation,
            repo: request.repo,
            ...target,
            comment_id: null,
            lead: { role_arn: roleArn, slug: lead.slug },
            quota,
            audit: {
              intent_key: intentKey,
              result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
              result_written: recorded,
            },
          });
        }
        const commentId = posted?.id ?? null;
        const recorded = await writeCompletion("ok", null, true, { comment_id: commentId });
        log({
          event: "ok",
          operation: request.operation,
          repo: request.repo,
          ...target,
          lead_slug: lead.slug,
          quota_used: quotaUsed,
          elapsed_ms: now() - started,
        });
        return respond(200, {
          ok: true,
          operation: request.operation,
          repo: request.repo,
          ...target,
          comment_id: commentId,
          comment_url: typeof posted?.html_url === "string" ? posted.html_url : null,
          lead: { role_arn: roleArn, slug: lead.slug },
          github: { state: "commented", comment_id: commentId },
          quota,
          audit: {
            intent_key: intentKey,
            result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
            result_written: recorded,
          },
        });
      }

      // 10. Review eligibility (pull requests). The read itself is
      //     authenticated, so a private repository is described rather than
      //     reported as missing.
      const pull = await github.pull(request.repo, request.pullNumber);
      const liveSha = pull?.head?.sha;
      baseRef = typeof pull?.base?.ref === "string" ? pull.base.ref : null;
      // The base commit is pinned too: a base that is retargeted and then
      // advanced (or a branch that is force-pushed) must not slip past the
      // pre-merge re-read, so the merge call compares commits, not names.
      baseSha = typeof pull?.base?.sha === "string" ? pull.base.sha : null;
      headSha = typeof liveSha === "string" ? liveSha : null;
      author = typeof pull?.user?.login === "string" ? pull.user.login : null;
      if (typeof liveSha !== "string" || !SHA_PATTERN.test(liveSha)) {
        throw new Refusal(502, "github_error", "GitHub did not return a pull request head commit");
      }
      if (typeof author !== "string" || author === "") {
        throw new Refusal(502, "github_error", "GitHub did not return a pull request author");
      }
      // GitHub is the source of truth for the pull request's state: a merged
      // or closed pull request must never be approved again, so this is
      // checked before any mutation rather than left to GitHub to refuse.
      if (pull?.state !== "open") {
        throw new Refusal(409, "pull_request_not_open", "the pull request is already merged or closed", {
          state: typeof pull?.state === "string" ? pull.state : null,
        });
      }

      // The live base branch is read from GitHub, never from the caller, and
      // must be one this role may act on. A retarget into a protected base is
      // additionally impossible because the repository's Ruleset pins the base
      // branch; this check refuses it early and on the record.
      requireBase(baseRef);
      // Preflight pin. approve_and_automerge then has GitHub enforce the same
      // pin again (review `commit_id`, auto-merge `expectedHeadOid`), and the
      // Ruleset's `dismiss_stale_reviews` / `require_last_push_approval`
      // invalidate the approval if a commit lands after it. close_pr and
      // ready_pr stop here, which is sound: neither can merge.
      if (liveSha !== request.expectedHeadSha) {
        throw new Refusal(
          409,
          "head_sha_mismatch",
          "STOP: PR head moved after verification; re-review new commits before approving",
          { live_head_sha: liveSha },
        );
      }
      if (request.operation === "approve_and_automerge") {
        // GitHub refuses to approve a draft, and an unreadable draft flag is
        // treated the same way rather than assumed absent.
        if (pull?.draft !== false) {
          throw new Refusal(
            409,
            "draft_pull_request",
            "a draft pull request cannot be approved; run ready_pr first",
            { draft: pull?.draft === true },
          );
        }
        // The App must never be both author and reviewer: that would defeat
        // CODEOWNERS, which is the gate this approval exists to satisfy.
        const reviewer = `${config.appLoginOverride || (await github.appLogin(jwt))}[bot]`;
        if (author.toLowerCase() === reviewer) {
          throw new Refusal(403, "self_approval", "the Lead App may not approve its own pull request", {
            author,
          });
        }
      }

      const nodeId = pull?.node_id;
      if (typeof nodeId !== "string" || nodeId === "") {
        throw new Refusal(502, "github_error", "GitHub did not return a pull request node id");
      }

      // On a base GitHub does not gate, the checks on the pinned commit are
      // the gate, and they are read before anything is written.
      // A repository/base the role explicitly opts into a trusted landing
      // verdict is gated by that one verdict instead of by every raw check; it
      // always merges directly at the pinned head, never by deferred auto-merge.
      // An opt-in this role cannot read for this repository refuses closed:
      // silently dropping the rule would leave the base it was written to guard
      // on an auto-merge queue with no gate at all.
      if (request.operation === "approve_and_automerge" && lead.invalid_verdict_repos.includes(request.repo)) {
        throw new Refusal(403, "invalid_verdict_config",
          `this role's trusted_verdict_checks entry for ${request.repo} cannot be read, so no merge there is authorized`, {
            repository: request.repo,
            owner: "gate owner",
          });
      }
      const verdictRule =
        request.operation === "approve_and_automerge" ? trustedVerdictFor(lead, request.repo, baseRef) : null;
      const guarded =
        request.operation === "approve_and_automerge" && !verdictRule && baseAllowed(lead.green_check_bases, baseRef);
      const pinnedMerge = guarded || verdictRule !== null;
      // The base this merge is pinned to is the branch's live tip, read from
      // the ref: `pull.base.sha` is GitHub's cached copy and can lag the branch
      // by minutes, which is how a merge lands on a verdict that was issued for
      // a base the branch had already left.
      if (pinnedMerge) baseSha = await github.branchTip(request.repo, baseRef);
      let verdictBinding = null;
      /**
       * Read the live candidate and the trusted verdict for it; refuses with a
       * structured reason. `liveBaseSha` is the branch's live tip, never
       * `live.base.sha`: GitHub serves that field from a cache, and a verdict
       * must be bound to the commit the branch actually holds.
       */
      const readVerdict = async (live, treeSha, liveBaseSha) => {
        const headRepo = live?.head?.repo?.full_name;
        if (typeof headRepo !== "string" || headRepo === "") {
          throw new Refusal(502, "github_error", "GitHub did not return the pull request head repository");
        }
        if (!SHA_PATTERN.test(liveBaseSha ?? "")) {
          throw new Refusal(502, "github_error", "GitHub did not return the base branch tip commit");
        }
        if (live?.draft !== false) {
          throw new Refusal(409, "draft_pull_request", "a draft pull request cannot be landed; run ready_pr first", {
            draft: live?.draft === true,
          });
        }
        if (live?.mergeable_state === "dirty" || live?.mergeable_state === "behind") {
          throw new Refusal(409, "stale_base", `the pull request is ${live.mergeable_state} against its base`, {
            mergeable_state: live.mergeable_state,
          });
        }
        const tuple = {
          repo: request.repo,
          pullNumber: request.pullNumber,
          baseRef: live?.base?.ref,
          baseSha: liveBaseSha,
          headSha: live?.head?.sha,
          treeSha,
        };
        const runs = await github.namedCheckRuns(request.repo, request.expectedHeadSha, verdictRule.check_name);
        const run = requireTrustedVerdict(verdictRule, runs, tuple);
        // Read the protected policy at this boundary, every time: the publisher's
        // own drift check ran before the evidence was posted, and a verdict that
        // is still the newest run can predate a change or withdrawal of the policy.
        await requireCurrentPolicy(verdictRule, run, request.repo, () => github.protectedPolicy({
          jwt,
          repository: verdictRule.policy_repo,
          ref: verdictRule.policy_ref,
          path: verdictRule.policy_path,
        }));
        return { headRepo, tuple, run };
      };
      if (verdictRule) {
        const headTree = await github.gitCommit(request.repo, request.expectedHeadSha);
        verdictBinding = await readVerdict(pull, headTree.tree, baseSha);
        verdictBinding.treeSha = headTree.tree;
      } else if (guarded) {
        const checks = await github.commitChecks(request.repo, request.expectedHeadSha);
        const red = checks.filter((check) => !check.green);
        if (checks.length === 0 || red.length > 0) {
          const waiting = red.every((check) => check.pending);
          const names = red.slice(0, 10).map((check) => `${check.name}: ${check.state}`);
          throw new Refusal(
            409,
            "checks_not_green",
            checks.length === 0
              ? "no check has reported on this commit, so it is not proven green"
              : `${red.length} of ${checks.length} checks are not green (${names.join("; ")})`,
            {
              checks: names,
              retryable: waiting,
              ...(waiting ? { next_action: "wait for the checks to finish, then retry" } : {}),
            },
          );
        }
      }

      // 11. Act. approve_and_automerge is the only merge-capable verb and the
      //     only one that pins the commit again at GitHub; close_pr and ready_pr
      //     are preflight-checked above and carry no commit precondition.
      const note = request.reason === "" ? "" : `\n\n${request.reason}`;
      let outcome = {};
      let applied = true;

      if (request.operation === "approve_and_automerge") {
        const mergeMethod = verdictRule?.merge_method ?? lead.merge_method ?? config.mergeMethod;
        let review;
        try {
          review = await github.approve({
            repository: request.repo,
            pullNumber: request.pullNumber,
            commitId: request.expectedHeadSha,
            body: `Approved by the Lead GitHub broker for ${lead.slug}.${note}`.trim(),
          });
        } catch (error) {
          // A 4xx is GitHub saying it rejected the review: nothing was written
          // and the caller may fix the request. Anything else -- a 5xx or a
          // transport failure -- may hide a review GitHub already recorded, so
          // the outcome is "unknown" rather than "nothing happened", which
          // would invite a duplicate approval.
          const rejectedUpstream =
            error instanceof Refusal &&
            typeof error.upstreamStatus === "number" &&
            error.upstreamStatus < 500;
          if (rejectedUpstream) throw error;
          const recorded = await writeCompletion(
            "unknown_after_approve_request",
            "approval_outcome_unknown",
            "unknown",
          );
          log({
            event: "unknown_after_approve_request",
            operation: request.operation,
            repo: request.repo,
            pull_number: request.pullNumber,
            error: redact(error?.message ?? error),
            elapsed_ms: now() - started,
          });
          return respond(502, {
            ok: false,
            error: "approval_outcome_unknown",
            message:
              "the approval request did not complete and GitHub may have recorded it; inspect the pull request reviews before retrying",
            retryable: false,
            next_action: "inspect PR reviews on GitHub before retrying",
            operation: request.operation,
            repo: request.repo,
            pull_number: request.pullNumber,
            base_branch: baseRef,
            head_sha: request.expectedHeadSha,
            author,
            approved: "unknown",
            auto_merge: false,
            review_id: null,
            lead: { role_arn: roleArn, slug: lead.slug },
            quota,
            audit: {
              intent_key: intentKey,
              result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
              result_written: recorded,
            },
          });
        }
        const reviewId = review?.id ?? null;

        // From here the review exists at GitHub. If auto-merge then fails the
        // approval stands, so both the completion object and the response must
        // say so rather than reporting that nothing was mutated.
        let autoMerge = null;
        let autoMergeFailure = null;
        let mergeNow = false;
        if (pinnedMerge) {
          // Nothing to queue on: the checks were read green above. The merge
          // pins only the head, so the base is read again here -- both GitHub's
          // cached copy of it on the pull request and the branch's live tip --
          // and the base commit is compared, not just its name: a base that
          // moved under the pull request after its checks were read must stop
          // the merge, even while GitHub's cache still names the old commit.
          try {
            const fresh = await github.pull(request.repo, request.pullNumber);
            const freshTip = await github.branchTip(request.repo, baseRef);
            mergeNow =
              fresh?.state === "open" &&
              fresh?.head?.sha === request.expectedHeadSha &&
              fresh?.base?.ref === baseRef &&
              typeof baseSha === "string" &&
              fresh?.base?.sha === baseSha &&
              freshTip === baseSha;
            if (mergeNow && verdictBinding) {
              // The same candidate, re-read: repository of the head, draft flag,
              // mergeability and the trusted verdict itself (a superseding red run
              // or a moved base withdraws it), right before the pinned merge.
              const again = await readVerdict(fresh, verdictBinding.treeSha, freshTip);
              mergeNow = again.headRepo === verdictBinding.headRepo &&
                again.run.id >= verdictBinding.run.id;
              // The run read last is the operative one: a newer valid run that
              // arrived during the approval is what the merge rests on, so the
              // receipt names it and its evidence, never the superseded first read.
              if (mergeNow) verdictBinding = { ...again, treeSha: verdictBinding.treeSha };
            }
            if (!mergeNow) autoMergeFailure = "the pull request changed after its checks were read";
          } catch (error) {
            mergeNow = false;
            autoMergeFailure = error instanceof Refusal ? `${error.code}: ${redact(error.message)}` : redact(error?.message ?? error);
          }
        } else {
          try {
            const queued = await github.enableAutoMerge({
              nodeId,
              headSha: request.expectedHeadSha,
              mergeMethod,
            });
            autoMerge = queued?.enablePullRequestAutoMerge?.pullRequest?.autoMergeRequest ?? null;
            if (!autoMerge) autoMergeFailure = "GitHub did not enable auto-merge";
          } catch (error) {
            // GitHub refuses auto-merge on a pull request that already satisfies
            // every rule ("Pull request is in clean status"). That is not a
            // failure: the merge can be completed directly, still pinned to the
            // exact commit, and GitHub still enforces every Ruleset, required
            // check and CODEOWNERS rule.
            if (error instanceof Refusal && /clean status/i.test(error.message)) {
              mergeNow = true;
            } else {
              autoMergeFailure = redact(error?.message ?? error);
            }
          }
        }

        if (mergeNow) {
          let merged = null;
          try {
            merged = await github.merge({
              repository: request.repo,
              pullNumber: request.pullNumber,
              sha: request.expectedHeadSha,
              mergeMethod,
            });
          } catch (error) {
            autoMergeFailure = redact(error?.message ?? error);
          }
          // GitHub's merge response is the only proof the merge happened.
          // `merged: true` and the resulting commit sha are both required: a
          // 200 that says the pull request was not merged (or names no commit)
          // must never be reported as `state: "merged"`, and the pull request
          // head sha must never be substituted for a merge commit GitHub did
          // not hand back.
          if (!autoMergeFailure) {
            if (merged?.merged !== true || typeof merged?.sha !== "string" || merged.sha === "") {
              autoMergeFailure = "GitHub did not confirm the merge (no merged flag and resulting commit sha)";
            } else {
              let landed = null;
              if (verdictBinding) {
                // GitHub's word that it merged is not the candidate's identity:
                // read the merge commit back and require the tree that was tested
                // and, for a merge commit, exactly the two parents [base, head].
                try {
                  landed = await github.gitCommit(request.repo, merged.sha);
                } catch (error) {
                  landed = { error: redact(error?.message ?? error) };
                }
                const wantParents = mergeMethod === "MERGE" ? [baseSha, request.expectedHeadSha] : mergeMethod === "SQUASH" ? [baseSha] : null;
                const problems = [];
                if (landed.error) problems.push(landed.error);
                else {
                  if (landed.tree !== verdictBinding.treeSha) problems.push(`tree ${landed.tree} is not the tested tree ${verdictBinding.treeSha}`);
                  if (wantParents && JSON.stringify(landed.parents) !== JSON.stringify(wantParents)) {
                    problems.push(`parents [${landed.parents.join(", ")}] are not [${wantParents.join(", ")}]`);
                  }
                }
                if (problems.length > 0) {
                  const recorded = await writeCompletion("merged_unverified", "merge_verification_failed", true, {
                    review_id: reviewId,
                    merge_sha: merged.sha,
                  });
                  log({
                    event: "merged_unverified",
                    repo: request.repo,
                    pull_number: request.pullNumber,
                    merge_sha: merged.sha,
                    problems,
                    elapsed_ms: now() - started,
                  });
                  return respond(502, {
                    ok: false,
                    error: "merge_verification_failed",
                    message: `GitHub merged the pull request but the merge commit is not the verified candidate: ${problems.join("; ")}`,
                    retryable: false,
                    next_action: REFUSAL_HINTS.merge_verification_failed.next_action,
                    operation: request.operation,
                    repo: request.repo,
                    pull_number: request.pullNumber,
                    base_branch: baseRef,
                    head_sha: request.expectedHeadSha,
                    author,
                    approved: true,
                    merged: true,
                    merge_sha: merged.sha,
                    auto_merge: false,
                    review_id: reviewId,
                    lead: { role_arn: roleArn, slug: lead.slug },
                    quota,
                    audit: {
                      intent_key: intentKey,
                      result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
                      result_written: recorded,
                    },
                  });
                }
              }
              outcome = {
                review_id: reviewId,
                review_state: review?.state ?? null,
                auto_merge: false,
                ...(verdictBinding
                  ? {
                      landing_verdict_merge: true,
                      landing_verdict: {
                        check_name: verdictRule.check_name,
                        app_id: verdictRule.app_id,
                        run_id: verdictBinding.run.id,
                        evidence_url: evidenceUrl(verdictBinding.run),
                        tree_sha: verdictBinding.treeSha,
                        base_sha: baseSha,
                        merge_parents: landed.parents,
                      },
                    }
                  : guarded ? { green_checks_merge: true } : { clean_status_merge: true }),
                state: "merged",
                merged: true,
                merge_sha: merged.sha,
                merge_method: mergeMethod,
              };
            }
          }
        }

        if (autoMergeFailure) {
          const recorded = await writeCompletion(
            "partial_approved_automerge_failed",
            "automerge_failed",
            true,
            { review_id: reviewId },
          );
          log({
            event: "partial_approved_automerge_failed",
            operation: request.operation,
            repo: request.repo,
            pull_number: request.pullNumber,
            review_id: reviewId,
            error: autoMergeFailure,
            elapsed_ms: now() - started,
          });
          return respond(502, {
            ok: false,
            error: "automerge_failed",
            message: `the review was submitted but the merge could not be completed: ${autoMergeFailure}`,
            retryable: false,
            next_action: "inspect the review and auto-merge state on GitHub before retrying",
            operation: request.operation,
            repo: request.repo,
            pull_number: request.pullNumber,
            base_branch: baseRef,
            head_sha: request.expectedHeadSha,
            author,
            approved: true,
            auto_merge: false,
            review_id: reviewId,
            lead: { role_arn: roleArn, slug: lead.slug },
            quota,
            audit: {
              intent_key: intentKey,
              result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
              result_written: recorded,
            },
          });
        }

        if (!mergeNow) {
          outcome = {
            review_id: reviewId,
            review_state: review?.state ?? null,
            auto_merge: true,
            state: "queued_waiting_on_required_reviews_or_checks",
            merge_method: autoMerge.mergeMethod ?? mergeMethod,
          };
        }
      } else if (request.operation === "close_pr") {
        const closed = await github.close({ repository: request.repo, pullNumber: request.pullNumber });
        outcome = { state: closed?.state ?? "closed" };
      } else if (pull?.draft !== true) {
        // Already ready: do not bother GitHub with a mutation that would fail.
        applied = false;
        outcome = { is_draft: false, was_draft: false, already_ready: true };
      } else {
        const ready = await github.markReady(nodeId);
        outcome = {
          is_draft: ready?.markPullRequestReadyForReview?.pullRequest?.isDraft ?? false,
          was_draft: true,
          already_ready: false,
        };
      }

      const recorded = await writeCompletion("ok", null, applied, outcome.landing_verdict
        ? { landing_verdict: outcome.landing_verdict, merge_sha: outcome.merge_sha, merge_method: outcome.merge_method }
        : {});
      log({
        event: "ok",
        operation: request.operation,
        repo: request.repo,
        pull_number: request.pullNumber,
        lead_slug: lead.slug,
        quota_used: quotaUsed,
        elapsed_ms: now() - started,
      });

      return respond(200, {
        ok: true,
        operation: request.operation,
        repo: request.repo,
        pull_number: request.pullNumber,
        base_branch: baseRef,
        head_sha: request.expectedHeadSha,
        author,
        lead: { role_arn: roleArn, slug: lead.slug },
        github: outcome,
        quota,
        audit: {
          intent_key: intentKey,
          result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
          result_written: recorded,
        },
      });
    } catch (error) {
      if (!(error instanceof Refusal)) {
        log({ event: "unexpected_error", error: redact(error?.message ?? error) });
        await writeCompletion("error", "internal_error", false);
        return respond(500, {
          ok: false,
          error: "internal_error",
          message: "unexpected broker failure",
          retryable: false,
          next_action: "stop; the broker hit an unexpected failure",
        });
      }
      log({
        event: "refused",
        status: error.statusCode,
        code: error.code,
        message: error.message,
        operation: request?.operation ?? null,
        repo: request?.repo ?? null,
      });
      const recorded = await writeCompletion("denied", error.code, false);
      const payload = error.toPayload();
      if (prefix) {
        payload.audit = {
          intent_key: intentKey,
          result_key: recorded ? `${prefix}${stamp}-${requestId}.result.json` : null,
          result_written: recorded,
        };
      }
      return respond(error.statusCode, payload);
    }
  };
}

/**
 * The deployed entry point. The AWS SDK v3 command classes are imported lazily
 * so the module can be loaded (and tested) with no SDK present.
 *
 * @type {(event: any, context?: any) => Promise<{statusCode: number, headers: Record<string,string>, body: string}>}
 */
let cached = null;

async function defaultHandler() {
  if (!cached) {
    const [secrets, ssm, dynamodb, s3] = await Promise.all([
      import("@aws-sdk/client-secrets-manager"),
      import("@aws-sdk/client-ssm"),
      import("@aws-sdk/client-dynamodb"),
      import("@aws-sdk/client-s3"),
    ]);
    cached = createHandler({
      env: process.env,
      secretsManager: new secrets.SecretsManagerClient({}),
      ssm: new ssm.SSMClient({}),
      dynamodb: new dynamodb.DynamoDBClient({}),
      s3: new s3.S3Client({}),
      fetch: globalThis.fetch,
      commands: {
        GetSecretValue: (input) => new secrets.GetSecretValueCommand(input),
        GetParameter: (input) => new ssm.GetParameterCommand(input),
        UpdateItem: (input) => new dynamodb.UpdateItemCommand(input),
        PutObject: (input) => new s3.PutObjectCommand(input),
      },
    });
  }
  return cached;
}

/**
 * @param {any} event
 * @param {any} [context]
 */
export const handler = async (event, context) => {
  const inner = await defaultHandler();
  return inner(event, context);
};
