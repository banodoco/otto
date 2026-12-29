// Version 1 of the delivery pack's broker custody contract. The decision is
// constructed inside the broker from independent evidence, never sent by a host.
export const ACTIONS = Object.freeze({
  author: Object.freeze(["push", "open-pull-request"]),
  merge: Object.freeze(["request-merge", "merge"]),
});
const PRINCIPALS = new Map([
  ["worker", ["worker", "author"]],
  ["lead", ["lead", "author", "merge"]],
  ["chairman", ["lead", "author", "merge"]],
  ["pin-author", ["lead", "author"]],
  ["pin-merge", ["lead", "merge"]],
]);

export const SHA = /^[a-f0-9]{40}$/u;
export const REPOSITORY = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/u;
export const positive = (value) => Number.isSafeInteger(value) && value > 0;
export const object = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const whitespace = /[\p{White_Space}\x1c-\x1f]/u;
const token = (value) => typeof value === "string" && value !== "" && !whitespace.test(value);
export const segment = (value) => token(value) && !value.includes("/");
export const repositoryName = (value) => token(value) && REPOSITORY.test(value);
export const commitSha = (value) => typeof value === "string" && value.length === 40 && SHA.test(value);

export function shortBranch(value) {
  return token(value) && value !== "@" && value !== "HEAD" && !value.startsWith("-") && !value.startsWith("refs/")
    && !value.includes("..") && !value.includes("@{") && !/[\x00-\x20\x7f~^:?*\[\\]/u.test(value)
    && !value.endsWith(".") && value.split("/").every(
      (part) => part !== "" && !part.startsWith(".") && !part.endsWith(".lock"),
    );
}

export function hasShape(value, required, optional = []) {
  return object(value) && required.every((key) => Object.hasOwn(value, key))
    && Object.keys(value).every((key) => required.includes(key) || optional.includes(key));
}

export function roleOf(principal, capability) {
  const entry = PRINCIPALS.get(principal);
  return entry?.slice(1).includes(capability) ? entry[0] : null;
}

const validRequest = (value) => hasShape(value,
  ["repository", "base", "actor", "role", "action", "lane", "job", "head", "commit"], ["draft"])
  && repositoryName(value.repository) && shortBranch(value.base) && shortBranch(value.head)
  && token(value.actor) && segment(value.lane) && segment(value.job) && commitSha(value.commit)
  && (!Object.hasOwn(value, "draft") || typeof value.draft === "boolean");

const validLease = (value) => hasShape(value, ["repository", "base", "owner", "epoch"])
  && repositoryName(value.repository) && token(value.base) && typeof value.owner === "string"
  && value.owner.split("/").length === 2 && value.owner.split("/").every(segment) && positive(value.epoch);
const validChecks = (value) => hasShape(value, ["state", "total"], ["failing"])
  && ["success", "pending", "failure"].includes(value.state) && positive(value.total)
  && (!Object.hasOwn(value, "failing") || Array.isArray(value.failing) && value.failing.every(
    (entry) => typeof entry === "string" && entry.length > 0
      && !whitespace.test(entry[0]) && !whitespace.test(entry.at(-1)),
  ));
const validReview = (value) => hasShape(value, ["gate", "reviewer", "commit"])
  && ["met", "pending", "refused"].includes(value.gate) && token(value.reviewer) && commitSha(value.commit);

export function verifyCustody(principal, capability, repository, decision) {
  const refuse = (reason) => ({ ok: false, reason });
  if (!hasShape(decision, ["schema", "decided_by", "request", "current_epoch", "allowlist"],
    ["lease", "checks", "review"]) || decision.schema !== 1 || !token(decision.decided_by)
    || !validRequest(decision.request) || !positive(decision.current_epoch)
    || !Array.isArray(decision.allowlist) || decision.allowlist.length === 0
    || !decision.allowlist.every(token) || new Set(decision.allowlist).size !== decision.allowlist.length
    || (decision.lease != null && !validLease(decision.lease))
    || (decision.checks != null && !validChecks(decision.checks))
    || (decision.review != null && !validReview(decision.review))) {
    return refuse("unreadable-decision");
  }
  const { request, checks, review, lease } = decision;
  if (!roleOf(principal, capability) || request.role !== roleOf(principal, capability)
    || request.actor !== principal || !ACTIONS[capability].includes(request.action)) {
    return refuse("principal-action-not-allowed");
  }
  if (request.repository !== repository) return refuse("repository-not-allowed");
  if (request.base === request.head) return refuse("head-is-base");
  if (decision.decided_by !== "broker") return refuse("client-decision-refused");
  if (!decision.allowlist.includes(request.base)) return refuse("base-not-allowlisted");
  if (principal === "worker" && request.action === "open-pull-request" && request.draft !== true) {
    return refuse("worker-non-draft-pull-request");
  }
  if (request.action === "merge") {
    if (checks?.state !== "success" || checks.failing?.length) return refuse("checks-not-green");
    if (review?.gate !== "met") return refuse("review-gate-missing");
    if (review.commit !== request.commit) return refuse("review-gate-stale");
    if (lease?.repository !== repository || lease.base !== request.base) return refuse("lease-not-held");
    if (lease.owner !== `${request.lane}/${request.job}`) return refuse("lease-owner-mismatch");
    if (lease.epoch !== decision.current_epoch) return refuse("stale-lease-epoch");
  }
  return { ok: true, reason: "admitted" };
}
