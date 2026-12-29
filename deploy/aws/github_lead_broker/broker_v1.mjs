import { createHash, randomUUID } from "node:crypto";
import {
  ACTIONS, commitSha, hasShape, object, positive, repositoryName, roleOf, segment,
  shortBranch, verifyCustody,
} from "./custody_v1.mjs";

export const MAX_BUNDLE_BYTES = 2 * 1024 * 1024;
const MAX_CONTROL_AGE_MS = 60_000;
const RECEIPT_VALID_MS = 300_000;
const IAM_SESSION = /^(arn:(?:aws|aws-us-gov|aws-cn)):sts::([0-9]{12}):assumed-role\/([A-Za-z0-9+=,.@_-]+)\/([A-Za-z0-9+=,.@_-]+)$/u;
const BASE_FIELDS = ["schema", "action", "repository", "base", "head", "commit", "lane", "job", "generation"];
const REQUIRED = {
  push: ["bundle"],
  "open-pull-request": ["draft", "title"],
  "request-merge": ["pull_number"],
  merge: ["pull_number"],
  post_board_comment: ["issue_number", "body"],
};

export class BrokerRefusal extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
const digest = (fields) => sha256(JSON.stringify(fields));
const refuse = (status, code, message) => { throw new BrokerRefusal(status, code, message); };
const ownValue = (obj, key) => object(obj) && Object.hasOwn(obj, key) ? obj[key] : undefined;

export function verifiedCaller(event) {
  // Only AWS_IAM Function URLs with direct invocation denied can use this
  // adapter. Direct invocation has no authenticated caller context.
  const iam = event?.requestContext?.authorizer?.iam;
  const match = typeof iam?.userArn === "string" && IAM_SESSION.exec(iam.userArn);
  if (event?.version !== "2.0" || event?.requestContext?.http?.method !== "POST"
    || !match || iam.accountId !== match[2]) {
    refuse(403, "unverified-caller", "Use the IAM-authenticated broker URL with an approved role session.");
  }
  return { session_arn: iam.userArn, role_arn: `${match[1]}:iam::${match[2]}:role/${match[3]}` };
}

function parseRequest(event, capability) {
  let body;
  try {
    if (typeof event.body !== "string" || event.body.length > 3 * MAX_BUNDLE_BYTES) throw Error();
    body = JSON.parse(event.isBase64Encoded ? Buffer.from(event.body, "base64").toString("utf8") : event.body);
  } catch {
    refuse(400, "bad-request", "Send a version 1 JSON broker request within the input size limit.");
  }
  if (!ACTIONS[capability].includes(body?.action) && !(capability === "merge" && body?.action === "post_board_comment")) {
    refuse(403, "action-not-allowed", "That operation is unavailable on this broker capability.");
  }
  const open = body.action === "open-pull-request";
  if (!hasShape(body, [...BASE_FIELDS, ...REQUIRED[body.action]], open ? ["body"] : [])
    || body.schema !== 1 || !repositoryName(body.repository) || !shortBranch(body.base)
    || !shortBranch(body.head) || body.head === body.base || !commitSha(body.commit)
    || !segment(body.lane) || !segment(body.job) || body.lane.length > 200 || body.job.length > 200
    || !positive(body.generation)) {
    refuse(400, "bad-request", "Supply the version, operation, repository, distinct branches, exact commit and job generation.");
  }
  if (open && (typeof body.draft !== "boolean" || typeof body.title !== "string"
    || !body.title.trim() || body.title.length > 256
    || (Object.hasOwn(body, "body") && (typeof body.body !== "string" || body.body.length > 64_000)))) {
    refuse(400, "bad-request", "Supply a draft flag, pull request title and optional body within the input size limits.");
  }
  if (["request-merge", "merge"].includes(body.action) && !positive(body.pull_number)) {
    refuse(400, "bad-request", "Supply a positive pull request number.");
  }
  if (body.action === "post_board_comment" && (!positive(body.issue_number) || typeof body.body !== "string"
    || !body.body.trim() || body.body.length > 65_536 || !body.body.isWellFormed())) {
    refuse(400, "bad-request", "Supply a positive issue number and a nonempty board comment within the input size limit.");
  }
  if (body.action === "push") {
    if (typeof body.bundle !== "string" || body.bundle.length > Math.ceil(MAX_BUNDLE_BYTES / 3) * 4) {
      refuse(400, "bad-bundle", "Supply a Git bundle of up to 2 MiB encoded as standard base64.");
    }
    const bundle = Buffer.from(body.bundle, "base64");
    if (bundle.length === 0 || bundle.length > MAX_BUNDLE_BYTES || bundle.toString("base64") !== body.bundle) {
      refuse(400, "bad-bundle", "Supply a Git bundle of up to 2 MiB encoded as standard base64.");
    }
    body.bundle = bundle;
  }
  return body;
}

function getPolicy(policy, capability, caller, request) {
  const entry = ownValue(policy?.callers, caller.role_arn);
  if (!roleOf(entry?.principal, capability) || !positive(entry.hourly_limit) || entry.hourly_limit > 1000
    || typeof entry.quota_key !== "string" || !/^[A-Za-z0-9._-]{1,128}$/u.test(entry.quota_key)) {
    refuse(403, "role-not-allowed", "This IAM role has no configured policy on the capability.");
  }
  const repo = ownValue(entry.repositories, request.repository);
  if (![repo?.repository_id, repo?.account_id, repo?.installation_id].every(positive)) {
    refuse(403, "repository-not-allowed", "The verified role is not configured for this repository.");
  }
  if (!Array.isArray(repo.bases) || !repo.bases.every(shortBranch) || !repo.bases.includes(request.base)) {
    refuse(403, "base-not-allowed", "The verified role is not configured for this base branch.");
  }
  if (!Array.isArray(repo.head_prefixes) || !repo.head_prefixes.every(
    (prefix) => typeof prefix === "string" && prefix.endsWith("/") && shortBranch(`${prefix}branch`),
  ) || !repo.head_prefixes.some((prefix) => request.head.startsWith(prefix))
    || repo.bases.includes(request.head)) {
    refuse(403, "head-not-allowed", "Use a branch in the role's publication namespace.");
  }
  if (request.action === "open-pull-request" && entry.principal === "worker" && request.draft !== true) {
    refuse(403, "draft-required", "Worker pull requests must be drafts.");
  }
  if (["request-merge", "merge"].includes(request.action) && !["merge", "squash", "rebase"].includes(repo.merge_method)) {
    refuse(503, "merge-method-unavailable", "Configure an independently proven merge method for this repository.");
  }
  if (request.action === "post_board_comment" && (!["lead", "chairman"].includes(entry.principal)
    || !Array.isArray(repo.board_issues) || !repo.board_issues.every(positive) || !repo.board_issues.includes(request.issue_number))) {
    refuse(403, "board-not-allowed", "The verified role is not configured to post to this issue board.");
  }
  return { entry, repo };
}

export function controlKey(capability, roleArn, repositoryId, { lane, job, base }) {
  return `v1/${capability}/control/${digest([roleArn, repositoryId, lane, job, base])}`;
}

export function controlKeys(capability, roleArn, repositoryId, request) {
  const path = `v1/${capability}/control`;
  return {
    job: controlKey(capability, roleArn, repositoryId, request),
    writer: `${path}/writer/${digest([repositoryId])}`,
    branch: `${path}/branch/${digest([repositoryId, request.base])}`,
    generation: `${path}/generation/${digest([roleArn, request.lane, request.job])}`,
  };
}

function freshControl(state, now) {
  if (!state || typeof state.revision !== "string" || !state.revision
    || !positive(state.checked_at) || !positive(state.expires_at)
    || state.checked_at > now || state.expires_at <= now || now - state.checked_at > MAX_CONTROL_AGE_MS) {
    refuse(503, "missing-or-stale-evidence", "Refresh the trusted generation and repository evidence before trying again.");
  }
}

function checkControls({ job, writer, branch, generation }, env, caller, request, repo, app, principal, now) {
  [job, writer, branch, generation].forEach((row) => freshControl(row, now));
  if (generation.session_arn !== caller.session_arn || generation.generation !== request.generation
    || job.generation !== request.generation) {
    refuse(403, "stale-generation", "Use the current role session and job generation.");
  }
  if (job.enabled !== true || writer.enabled !== true || writer.repository_id !== repo.repository_id
    || writer.writer !== env.writer || !positive(writer.writer_epoch) || job.writer_epoch !== writer.writer_epoch) {
    refuse(503, "writer-disabled", "The current authorization does not enable this broker writer.");
  }
  if (job.repository_id !== repo.repository_id || job.head !== request.head || job.base !== request.base
    || !positive(app?.id) || job.private_app_id !== app.id
    || branch.repository_id !== repo.repository_id || branch.base !== request.base || !positive(branch.current_epoch)
    || job.publication_ref_proven !== true || job.writer_restriction_proven !== true
    || job.independent_review_checks_proven !== true) {
    refuse(503, "protections-unproved", "Current evidence for this repository, publication ref and base is required.");
  }
  if (request.action === "merge" && (job.retarget_guard_proven !== true || job.merge_queue_required !== false
    || job.review_pull_number !== request.pull_number || !commitSha(job.review_base_sha)
    || job.stacked_pr !== false)) {
    refuse(409, "merge-held", "Confirm the exact pull request review and protection against retargeting. Required merge queues are held.");
  }
  if (request.action === "merge" && (!positive(branch.lease_expires_at) || branch.lease_expires_at <= now)) {
    refuse(409, "lease-not-held", "The authoritative branch lease has expired or is missing.");
  }
  if (principal === "pin-merge" && (job.pin_changes_proven !== true || job.pin_changes_commit !== request.commit)) {
    refuse(409, "pin-changes-unproved", "Require trusted pin-change evidence for this exact commit.");
  }
  if (request.action === "post_board_comment" && (job.board_issue !== request.issue_number
    || job.board_commit !== request.commit || job.board_body_sha256 !== sha256(request.body))) {
    refuse(403, "board-content-not-authorized", "Issue, commit and comment content must exactly match the trusted job authorization.");
  }
  return { current_epoch: branch.current_epoch, lease: branch.lease, review: job.review, writer_epoch: writer.writer_epoch,
    review_base_sha: job.review_base_sha, pin_changes_base_sha: job.pin_changes_base_sha };
}

function contractDecision(request, entry, repo, capability, state, checks) {
  const intent = {
    repository: request.repository, base: request.base, head: request.head, commit: request.commit,
    lane: request.lane, job: request.job, actor: entry.principal, role: roleOf(entry.principal, capability),
    action: request.action,
  };
  if (request.action === "open-pull-request") intent.draft = request.draft;
  const verdict = verifyCustody(entry.principal, capability, request.repository, {
    schema: 1, decided_by: "broker", request: intent, allowlist: repo.bases,
    current_epoch: state.current_epoch, lease: state.lease ?? null,
    review: state.review ?? null, checks: checks ?? null,
  });
  if (!verdict.ok) refuse(409, verdict.reason, "Current trusted custody evidence does not authorize the operation.");
}

function checkPull(pull, request, repo, mergeBot, principal) {
  if (!positive(pull?.id) || !positive(pull.number) || pull.number !== request.pull_number
    || pull.state !== "open" || pull.merged !== false || pull.draft !== false
    || pull.auto_merge !== null || !positive(pull.user?.id) || pull.user.id === mergeBot
    || (principal === "pin-merge" && (!positive(repo.author_bot_id) || pull.user.id !== repo.author_bot_id))
    || pull.base?.repo?.id !== repo.repository_id || pull.head?.repo?.id !== repo.repository_id
    || pull.base.ref !== request.base || !commitSha(pull.base.sha)
    || pull.head.ref !== request.head || pull.head.sha !== request.commit) {
    refuse(409, "pull-request-held", "Use an open, ready, same-repository pull request at the exact head and base, with a different author and no GitHub auto-merge request.");
  }
}

function validResult(value, state) {
  if (!object(value)) return false;
  if (state === "published") return commitSha(value.commit);
  if (state === "opened") return positive(value.pull_number) && positive(value.object_id)
    && typeof value.title === "string" && typeof value.body === "string";
  if (state === "merged") return positive(value.object_id) && commitSha(value.merge_commit);
  if (state === "commented") return positive(value.comment_id) && typeof value.body === "string";
  return false;
}

const response = (statusCode, body) => ({
  statusCode,
  headers: { "content-type": "application/json", "cache-control": "no-store" },
  body: JSON.stringify({ schema: 1, ...body }),
});

function successPayload(request, effectId, result, receipt) {
  const github = result.state === "merged" ? { merge_commit: result.merge_commit }
    : result.state === "opened" ? { pull_number: result.pull_number }
      : result.state === "published" ? { commit: result.commit }
        : result.state === "commented" ? { comment_id: result.comment_id } : undefined;
  return { ok: true, state: result.state, effect_id: effectId, receipt, github };
}

function receiptRecord(context, request, result, now) {
  const isPull = result.state === "opened" || result.state === "merged";
  const number = result.pull_number ?? request.pull_number;
  const content = result.state === "opened" ? JSON.stringify([result.title, result.body])
    : result.state === "merged" ? result.merge_commit : result.state === "commented" ? result.body : result.commit;
  const target = isPull ? `pulls/${number}` : result.state === "commented" ? `issues/${request.issue_number}` : `refs/heads/${request.head}`;
  return {
    principal: context.session_arn, role: context.principal, job_id: request.job, generation: request.generation,
    operation: request.action, repository_id: context.repository_id,
    target,
    github_object_id: String(result.object_id ?? result.comment_id ?? result.commit),
    content_sha256: sha256(content), issued_at: new Date(now).toISOString(),
    expires_at: new Date(now + RECEIPT_VALID_MS).toISOString(),
  };
}

export function createBrokerV1(capability, { env, policy, control, audit, github, now = Date.now }) {
  if (!Object.hasOwn(ACTIONS, capability)) throw new TypeError("Unknown broker capability");
  return async (event) => {
    let api;
    let publication;
    let effect;
    let auditPrefix;
    let auditContext;
    let reserved = false;
    let started = false;
    const recordExposure = async (expiry) => {
      // Never log provider errors or token material, including malformed expiry strings.
      const time = typeof expiry === "string" ? Date.parse(expiry) : NaN;
      const warning = { schema: 1, error: "grant-revocation-unconfirmed",
        effect_id: effect.key.split("/").at(-1), observed_at: new Date(now()).toISOString(),
        grant_expires_at: Number.isFinite(time) ? new Date(time).toISOString() : null };
      try {
        await audit.append(`${auditPrefix}/revocation-${randomUUID()}.json`, warning);
      } catch {
        // A cleanup problem must never turn a completed mutation into a retry.
        console.error(JSON.stringify(warning));
      }
    };
    try {
      if (env?.enabled !== true || typeof env.writer !== "string" || env.writer.length === 0) {
        refuse(503, "writer-disabled", "The version 1 broker writer is disabled.");
      }
      const caller = verifiedCaller(event);
      const request = parseRequest(event, capability);
      const { entry, repo } = getPolicy(policy, capability, caller, request);
      if (entry.principal === "pin-merge" && (request.head !== "chore/otto-pin-bump" || request.lane !== "pin-bump"
        || !caller.session_arn.endsWith(`/otto-pin-${request.job}-${request.generation}`))) {
        refuse(403, "pin-workflow-mismatch", "Use the approved pin-bump job session, publication branch and lane.");
      }
      const keys = Object.entries(controlKeys(capability, caller.role_arn, repo.repository_id, request));
      const controls = async () => Object.fromEntries(await Promise.all(
        keys.map(async ([name, key]) => [name, await control.read(key)]),
      ));
      const initialRows = await controls();
      const first = checkControls(initialRows, env, caller, request, repo, policy.app, entry.principal, now());
      const current = async () => {
        const rows = await controls();
        const state = checkControls(rows, env, caller, request, repo, policy.app, entry.principal, now());
        if (keys.some(([name]) => rows[name].revision !== initialRows[name].revision)) {
          refuse(409, "custody-changed", "Current custody changed during the request. Re-evaluate the exact operation.");
        }
        return state;
      };
      const identity = digest([capability, repo.repository_id, request.action, request.head,
        request.action === "push" ? null : request.base, request.commit, request.pull_number ?? null,
        request.issue_number ?? null, request.action === "post_board_comment" ? sha256(request.body) : null]);
      const effectKey = `v1/${capability}/effects/${identity}`;
      auditPrefix = `v1/${capability}/${entry.principal}/${identity}`;
      const receipt = `${auditPrefix}/result.json`;
      const context = {
        principal: entry.principal, role: roleOf(entry.principal, capability), repository_id: repo.repository_id,
        session_arn: caller.session_arn,
        action: request.action, lane: request.lane, job: request.job, generation: request.generation,
        writer_epoch: first.writer_epoch, base: request.base, head: request.head, commit: request.commit,
        pull_number: request.pull_number ?? null,
        ...(request.action === "post_board_comment" ? { issue_number: request.issue_number,
          board_body_sha256: sha256(request.body) } : {}),
      };
      auditContext = context;
      const inputDigest = digest([context, request.draft ?? null, request.title ?? null, request.body ?? null]);
      effect = { key: effectKey, input_digest: inputDigest,
        controls: keys.map(([name, key]) => ({ key, revision: initialRows[name].revision })),
        lock_key: `v1/${capability}/effects/ref/${digest([repo.repository_id, request.head])}` };
      const prior = await control.effect(effectKey);
      const retry = prior && positive(prior.attempt) && !prior.result &&
        (prior.state === "held" || (prior.state === "released" &&
          prior.recovery === `v1/${capability}/recovery/${identity}/${prior.attempt}`));
      if (prior && !retry) {
        if (prior.state === "complete" && prior.input_digest === inputDigest && prior.result) {
          return response(200, successPayload(request, identity, prior.result,
            prior.result.state === "pending" ? null : receipt));
        }
        // Never repeat unacknowledged writes. Compare against GitHub and hold
        // for independent reconciliation if the durable outcome is unsettled.
        if (prior.input_digest === inputDigest && ["applying", "unknown"].includes(prior.state)) {
          api = await github.connect(policy.app, repo, request, capability);
          const observed = await api.observe(request);
          if (observed) {
            if (observed === "approved" || observed === "dismissed") {
              const status = observed === "dismissed" ? "a dismissed review" : "an approval";
              refuse(409, "reconciliation-required", `GitHub shows ${status} for this commit. A merge is unconfirmed. Reconcile both writes before proceeding.`);
            }
            if (observed === "merged") {
              refuse(409, "reconciliation-required", "GitHub shows a merged pull request at this commit. Reconcile the merge and review history before proceeding.");
            }
            refuse(409, "reconciliation-required", "GitHub shows a matching effect. Reconcile it with the durable intent before proceeding.");
          }
        }
        refuse(409, "effect-already-reserved", "This exact GitHub effect already has a durable intent. Reconcile its outcome before proceeding.");
      }
      // Only a known non-submission can retry. Each attempt spends quota and
      // gets new audit keys. The successful receipt's public key remains stable.
      const attempt = prior ? prior.attempt + 1 : 1;
      if (!positive(attempt)) refuse(409, "attempt-limit", "Reconcile the exhausted attempt counter.");
      auditPrefix += `/attempts/${attempt}`;
      auditContext = { ...context, attempt };
      effect.previous = prior;
      effect.attempt = attempt;
      effect.attempt_key = `v1/${capability}/attempts/${identity}/${attempt}`;
      effect.recovery_key = prior ? `v1/${capability}/recovery/${identity}/${prior.attempt}` : null;
      effect.reservation = { schema: 1, ...auditContext, capability, repository: request.repository,
        input_digest: inputDigest, audit_prefix: auditPrefix, created_at: new Date(now()).toISOString() };
      const bucket = new Date(now()).toISOString().slice(0, 13).replace(/[-T]/gu, "");
      reserved = await control.reserve(effect, {
        key: `v1/${capability}/quota/${entry.quota_key}/${bucket}`, limit: entry.hourly_limit,
      });
      if (!reserved) refuse(409, "reservation-refused", "The writer or custody changed, another request won the reservation, or the quota is exhausted.");
      await audit.append(`${auditPrefix}/intent.json`, effect.reservation);
      api = await github.connect(policy.app, repo, request, capability);
      let result;
      if (request.action === "request-merge") {
        const pull = await api.pull(request.pull_number);
        checkPull(pull, request, repo, policy.app.bot_id, entry.principal);
        await api.verifyPullFiles(pull, request);
        contractDecision(request, entry, repo, capability, await current());
        result = { state: "pending" };
      } else {
        let apply;
        if (request.action === "push") {
          contractDecision(request, entry, repo, capability, first);
          publication = await api.preparePublication(request);
          apply = () => publication.apply();
        } else if (request.action === "open-pull-request") {
          contractDecision(request, entry, repo, capability, first);
          await api.verifyAuthorHead(request);
          apply = () => api.openPull(request);
        } else if (request.action === "post_board_comment") {
          await api.verifyBoard(request.issue_number);
          apply = () => api.postBoardComment(request.issue_number, request.body);
        } else {
          const preflight = async () => {
            const pull = await api.pull(request.pull_number);
            checkPull(pull, request, repo, policy.app.bot_id, entry.principal);
            const state = await current();
            if (state.review_base_sha !== pull.base.sha || state.review?.commit !== request.commit
              || (entry.principal === "pin-merge" && state.pin_changes_base_sha !== pull.base.sha)) {
              refuse(409, "merge-evidence-stale", "Require review and pin-change evidence for the exact base and head.");
            }
            const required = repo.required_checks;
            if (!Array.isArray(required) || required.length === 0 || !required.every((item) =>
              object(item) && ["check_run", "status"].includes(item.kind) && typeof item.name === "string"
              && item.name.trim() === item.name && item.name.length > 0 && positive(item.source_id))
              || new Set(required.map((item) => JSON.stringify([item.kind, item.name, item.source_id]))).size !== required.length) {
              refuse(503, "checks-policy-unavailable", "Configure the required check names and trusted sources.");
            }
            await api.verifyPullFiles(pull, request);
            const checks = await api.checks(request.commit, required);
            const live = await api.pull(request.pull_number);
            checkPull(live, request, repo, policy.app.bot_id, entry.principal);
            if (live.id !== pull.id || live.base.sha !== pull.base.sha || live.changed_files !== pull.changed_files) {
              refuse(409, "pull-request-moved", "Recheck the current pull request and base before merging.");
            }
            contractDecision(request, entry, repo, capability, await current(), checks);
            return live;
          };
          const pull = await preflight();
          apply = async () => {
            const review = await api.approve(pull, request.commit);
            await audit.append(`${auditPrefix}/approval.json`, { schema: 1, ...auditContext, review_id: review });
            const live = await preflight();
            if (live.id !== pull.id || live.base.sha !== pull.base.sha) {
              refuse(409, "pull-request-moved", "The pull request or base moved after approval. Reconcile the recorded review.");
            }
            return api.merge(live, request.commit, repo.merge_method);
          };
        }
        await control.mark(effect, "applying");
        await current();
        started = true;
        result = await apply();
        const expected = { push: "published", "open-pull-request": "opened", merge: "merged",
          post_board_comment: "commented" }[request.action];
        if (!validResult(result, expected) || result.state !== expected) throw new Error("Unacknowledged effect");
      }
      // Pending intents make no provider write and expose no receipt. A lost
      // append acknowledgement must not poison the next attempt's audit key.
      const resultKey = result.state === "pending" ? `${auditPrefix}/result.json` : receipt;
      await audit.append(resultKey, {
        schema: 1, ...auditContext, state: result.state,
        ...(result.state === "pending" ? {} : { receipt: receiptRecord(context, request, result, now()) }),
      });
      // Keep user text and installation credentials out of the replay ledger.
      const { state, commit, pull_number, merge_commit, comment_id } = result;
      await control.mark(effect, "complete", { state, commit, pull_number, merge_commit, comment_id });
      return response(200, successPayload(request, identity, result, state === "pending" ? null : receipt));
    } catch (error) {
      const known = error instanceof BrokerRefusal;
      if (effect && error?.code === "grant-revocation-unconfirmed") {
        await recordExposure(error.grant_expires_at);
      }
      if (reserved) {
        const outcome = started ? "unknown" : "held";
        try { await control.mark(effect, outcome); } catch { /* The reservation still fences retries. */ }
        try {
          await audit.append(`${auditPrefix}/${outcome}.json`, {
            schema: 1, ...auditContext, state: outcome, error: known ? error.code : "broker-unavailable",
          });
        } catch { /* Keep the initial write-ahead record and reconciliation hold. */ }
      }
      if (started) {
        return response(502, { ok: false, error: "effect-outcome-unconfirmed", effect_id: effect.key.split("/").at(-1), message:
          "An effect may have reached GitHub. Inspect the repository and reconcile its recorded intent before retrying." });
      }
      return response(known ? error.status : 503, {
        ok: false, error: known ? error.code : "broker-unavailable",
        message: known ? error.message : "Trusted broker evidence or a required service is unavailable. Try again after checking the broker controls.",
      });
    } finally {
      if (publication) await publication.dispose().catch(() => {});
      if (api) {
        try { await api.revoke(); }
        catch (error) { await recordExposure(error?.grant_expires_at ?? api.grant_expires_at); }
      }
    }
  };
}
