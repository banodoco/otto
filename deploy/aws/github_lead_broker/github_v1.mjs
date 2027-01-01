import { appJwt, parseAppSecret } from "./index.mjs";
import { BrokerRefusal } from "./broker_v1.mjs";
import { commitSha, object, positive } from "./custody_v1.mjs";
import { prepareBundlePublication } from "./publish_v1.mjs";

const API = "https://api.github.com";
const PAGE = 100;
const MAX_PAGES = 30;
const GREEN = ["success", "neutral", "skipped"];
const GITHUB_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/u;
const SECRET_TOKEN = /^ghs_[A-Za-z0-9_]{20,}$/u;
const MAX_TOKEN_LIFETIME = 65 * 60 * 1000;

const refuse = (status, code, message) => { throw new BrokerRefusal(status, code, message); };
const encodedRef = (branch) => branch.split("/").map(encodeURIComponent).join("/");

function exactPermissions(actual, requested) {
  return object(actual) && Object.keys(actual).length === Object.keys(requested).length
    && Object.entries(requested).every(([name, value]) => Object.hasOwn(actual, name) && actual[name] === value);
}

function permissionsFor(action) {
  if (action === "post_board_comment") return { metadata: "read", issues: "write" };
  if (action === "push") return { metadata: "read", contents: "write" };
  if (action === "open-pull-request") return { metadata: "read", contents: "read", pull_requests: "write" };
  if (action === "request-merge") return { metadata: "read", pull_requests: "read" };
  return { metadata: "read", contents: "write", pull_requests: "write", checks: "read", statuses: "read" };
}

async function jsonCall(fetch, token, path, method = "GET", body, allowMissing = false) {
  const result = await fetch(`${API}${path}`, {
    method, redirect: "error", signal: AbortSignal.timeout(10_000),
    headers: {
      accept: "application/vnd.github+json", authorization: `Bearer ${token}`,
      "x-github-api-version": "2022-11-28", "content-type": "application/json",
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (allowMissing && result.status === 404) return null;
  if (!result.ok) {
    if (result.status === 404 || result.status === 422) {
      refuse(409, "github-scope-unavailable", "GitHub did not accept the pinned repository, installation, object or permissions. Check the App installation and repository policy in GitHub Settings.");
    }
    if (result.status === 409) {
      refuse(409, "github-conflict", "GitHub reported a conflict for the exact requested target.");
    }
    refuse(502, "github-unavailable", "GitHub did not confirm the current App, repository or operation.");
  }
  return result.status === 204 ? null : result.json();
}

async function pages(call, path, key, expectedCount, validate = () => true) {
  const items = [];
  const join = path.includes("?") ? "&" : "?";
  for (let page = 1; page <= MAX_PAGES; page += 1) {
    const result = await call(`${path}${join}per_page=${PAGE}&page=${page}`);
    if (!validate(result)) break;
    const batch = key ? result?.[key] : result;
    if (key) {
      expectedCount ??= result?.total_count;
      if (!Number.isSafeInteger(expectedCount) || expectedCount < 0 || result?.total_count !== expectedCount) break;
    }
    if (!Array.isArray(batch) || batch.length > PAGE) break;
    items.push(...batch);
    if (expectedCount !== undefined && items.length === expectedCount) return items;
    if (batch.length < PAGE && expectedCount === undefined) return items;
    if (batch.length < PAGE || (expectedCount !== undefined && items.length > expectedCount)) break;
  }
  refuse(409, "incomplete-github-evidence", "GitHub did not supply a complete set of the required evidence.");
}

export function verifyPaths(paths) {
  if (!Array.isArray(paths) || paths.some((path) => typeof path !== "string" || path.length === 0)) {
    refuse(409, "incomplete-github-evidence", "A complete, readable file list is required.");
  }
  for (const path of paths) {
    const name = path.toLowerCase();
    if (name === ".github/workflows" || name.startsWith(".github/workflows/")) {
      refuse(409, "human-workflow-review-required", "Changes under .github/workflows require human handling.");
    }
  }
}

function verifyFileList(files) {
  if (!Array.isArray(files)) verifyPaths(null);
  const paths = [];
  for (const file of files) {
    if (!["added", "removed", "modified", "renamed", "copied", "changed", "unchanged"].includes(file?.status)) {
      verifyPaths(null);
    }
    paths.push(file.filename);
    if (file.status === "renamed" || file.status === "copied") paths.push(file.previous_filename);
  }
  verifyPaths(paths);
}

function validApp(app, repo) {
  return [app?.id, app?.owner_id, app?.bot_id].every(positive) && typeof app.slug === "string"
    && GITHUB_NAME.test(app.slug) && Array.isArray(app.installation_ids) && app.installation_ids.every(positive)
    && app.installation_ids.length === 1 && app.installation_ids[0] === repo.installation_id
    && Array.isArray(app.repository_ids) && app.repository_ids.every(positive)
    && new Set(app.repository_ids).size === app.repository_ids.length && app.repository_ids.includes(repo.repository_id);
}

function validRepo(repository, pin, name) {
  return repository?.id === pin.repository_id && repository.owner?.id === pin.account_id
    && repository.full_name === name;
}

function holdInstall(repo, slug) {
  refuse(403, "github-installation-mismatch", `Verify the pinned App and select ${repo} at https://github.com/apps/${slug}/installations/new.`);
}

const tokenPresent = (grant) => typeof grant?.token === "string" && SECRET_TOKEN.test(grant.token);

// Keep credentials and provider error text out of audit records and responses.
async function revokeGrant(fetch, grant) {
  try {
    await jsonCall(fetch, grant.token, "/installation/token", "DELETE");
  } catch {
    const error = new Error("Installation token revocation was not confirmed");
    error.code = "grant-revocation-unconfirmed";
    error.grant_expires_at = typeof grant.expires_at === "string" && Number.isFinite(Date.parse(grant.expires_at))
      ? new Date(Date.parse(grant.expires_at)).toISOString() : null;
    throw error;
  }
}

function exactGrant(grant, requested, now) {
  const expiry = Date.parse(grant?.expires_at);
  return tokenPresent(grant) && Number.isFinite(expiry) && expiry - now >= 60_000
    && expiry - now <= MAX_TOKEN_LIFETIME && grant.repository_selection === "selected"
    && exactPermissions(grant.permissions, requested);
}

async function verifiedGrant({ readSigningKey, fetch, now, app, pin, request }) {
  if (!validApp(app, pin) || !request.repository.split("/").every((name) => GITHUB_NAME.test(name))) {
    refuse(503, "github-identity-unconfigured", "Configure the App, installation, account, repository and bot numeric identities.");
  }
  const key = parseAppSecret(await readSigningKey(), app.id);
  const mismatch = () => holdInstall(request.repository, app.slug);
  if (String(app.id) !== String(key.appId)) mismatch();
  const jwt = appJwt({ ...key, now: now() });
  const installationCall = async (token, path, method, body) => {
    try { return await jsonCall(fetch, token, path, method, body); } catch (error) {
      if (error instanceof BrokerRefusal && error.code === "github-scope-unavailable") mismatch();
      throw error;
    }
  };
  const appCall = (path, method, body) => installationCall(jwt, path, method, body);
  const profile = await appCall("/app");
  if (profile?.id !== app.id || profile.slug !== app.slug || profile.owner?.id !== app.owner_id
    || profile.public !== false) mismatch();
  const installs = await pages(appCall, "/app/installations");
  if (installs.length !== app.installation_ids.length || new Set(installs.map((item) => item?.id)).size !== installs.length
    || !installs.every((item) => app.installation_ids.includes(item?.id) && item.app_id === app.id
      && item.repository_selection === "selected" && item.suspended_at === null)) mismatch();
  const install = installs.find((item) => item.id === pin.installation_id);
  if (install?.account?.id !== pin.account_id) mismatch();
  const mintAt = `/app/installations/${pin.installation_id}/access_tokens`;
  // A single-repo token cannot reveal additional selected repositories.
  // Audit the installation's membership using metadata-only access first.
  const metadata = { metadata: "read" };
  const membershipGrant = await appCall(mintAt, "POST", { permissions: metadata });
  try {
    if (!exactGrant(membershipGrant, metadata, now())) mismatch();
    const membership = await pages((path) => installationCall(membershipGrant.token, path),
      "/installation/repositories", "repositories");
    if (membership.length !== app.repository_ids.length || new Set(membership.map((item) => item?.id)).size !== membership.length
      || !membership.every((item) => app.repository_ids.includes(item?.id) && item.owner?.id === pin.account_id)
      || !membership.some((item) => validRepo(item, pin, request.repository))) mismatch();
  } finally {
    if (tokenPresent(membershipGrant)) await revokeGrant(fetch, membershipGrant);
  }
  const requested = permissionsFor(request.action);
  const granted = await appCall(mintAt, "POST", {
    repository_ids: [pin.repository_id], permissions: requested,
  });
  const call = (path, method, body, allowMissing) => jsonCall(fetch, granted.token, path, method, body, allowMissing);
  const revoke = () => revokeGrant(fetch, granted);
  try {
    if (!exactGrant(granted, requested, now())
      || !Array.isArray(granted.repositories) || granted.repositories.length !== 1
      || !validRepo(granted.repositories[0], pin, request.repository)) mismatch();
    const repository = await installationCall(granted.token, `/repos/${request.repository}`);
    const bot = await installationCall(granted.token, `/users/${encodeURIComponent(`${app.slug}[bot]`)}`);
    if (!validRepo(repository, pin, request.repository) || bot?.id !== app.bot_id
      || bot.type !== "Bot" || bot.login !== `${app.slug}[bot]`) mismatch();
    return { token: granted.token, call, revoke, grant_expires_at: new Date(Date.parse(granted.expires_at)).toISOString() };
  } catch (error) {
    if (tokenPresent(granted)) await revoke();
    throw error;
  }
}

export function gitHubConnector({ readSigningKey, fetch = globalThis.fetch, now = Date.now, gitExecutable }) {
  return {
    async connect(app, pin, request, capability) {
      const grant = await verifiedGrant({ readSigningKey, fetch, now, app, pin, request });
      const repo = `/repos/${request.repository}`;
      const api = (path, method, body, allowMissing) => grant.call(`${repo}${path}`, method, body, allowMissing);
      const readRef = async (branch, allowMissing = false) => {
        const ref = await api(`/git/ref/heads/${encodedRef(branch)}`, "GET", undefined, allowMissing);
        if (ref === null && allowMissing) return null;
        if (ref?.ref !== `refs/heads/${branch}` || ref.object?.type !== "commit" || !commitSha(ref.object.sha)) {
          refuse(409, "branch-unconfirmed", "The exact branch ref and commit could not be confirmed.");
        }
        return ref.object.sha;
      };
      const pull = (number) => api(`/pulls/${number}`);
      const observe = async (intent) => {
        if (intent.action === "push") return await readRef(intent.head, true) === intent.commit;
        if (intent.action === "post_board_comment") {
          const comments = await pages(api, `/issues/${intent.issue_number}/comments`);
          return comments.some((comment) => comment.user?.id === app.bot_id && comment.body === intent.body);
        }
        if (intent.action === "open-pull-request") {
          const owner = intent.repository.split("/")[0];
          const matches = await pages(api, `/pulls?${new URLSearchParams({
            head: `${owner}:${intent.head}`, base: intent.base, state: "all",
          })}`);
          return matches.some((item) => item.head?.sha === intent.commit && item.head.repo?.id === pin.repository_id
            && item.base?.repo?.id === pin.repository_id);
        }
        const pr = await pull(intent.pull_number);
        if (pr?.base?.repo?.id !== pin.repository_id || pr.number !== intent.pull_number) return false;
        if (pr.merged === true && pr.head?.sha === intent.commit) return "merged";
        // Approval can have reached GitHub even when merge did not. A later
        // dismissal does not undo the fact that the write was submitted.
        const reviews = await pages(api, `/pulls/${intent.pull_number}/reviews`);
        const submitted = reviews.filter((review) => review.user?.id === app.bot_id
          && review.commit_id === intent.commit && positive(review.id));
        if (submitted.some((review) => review.state === "APPROVED")) return "approved";
        if (submitted.some((review) => review.state === "DISMISSED")) return "dismissed";
        return false;
      };
      if (capability === "author") {
        return {
          revoke: grant.revoke, grant_expires_at: grant.grant_expires_at, observe,
          async preparePublication(intent) {
            const base = await readRef(intent.base);
            const prior = await readRef(intent.head, true);
            return prepareBundlePublication({ gitExecutable, intent, base, prior, token: grant.token, verifyPaths });
          },
          async verifyAuthorHead(intent) {
            const base = await readRef(intent.base);
            if (await readRef(intent.head) !== intent.commit) {
              refuse(409, "head-moved", "The published head no longer matches the requested commit.");
            }
            const comparison = await api(`/compare/${base}...${intent.commit}`);
            // GitHub caps this list at 300 and does not provide a complete
            // count. A response at the cap cannot prove all paths were read.
            if (comparison?.base_commit?.sha !== base || comparison.status !== "ahead"
              || !positive(comparison.ahead_by) || !Array.isArray(comparison.files) || comparison.files.length >= 300) {
              refuse(409, "incomplete-github-evidence", "The exact branch comparison did not supply a complete file list.");
            }
            verifyFileList(comparison.files);
            if (await readRef(intent.head) !== intent.commit || await readRef(intent.base) !== base) {
              refuse(409, "head-moved", "The branch or base moved during verification.");
            }
          },
          async openPull(intent) {
            const opened = await api("/pulls", "POST", {
              base: intent.base, head: intent.head, draft: intent.draft,
              title: intent.title, body: intent.body ?? "",
            });
            if (!positive(opened?.id) || !positive(opened.number) || opened.user?.id !== app.bot_id
              || opened.state !== "open" || opened.draft !== intent.draft
              || opened.head?.sha !== intent.commit || opened.head.ref !== intent.head
              || opened.base?.ref !== intent.base || opened.head.repo?.id !== pin.repository_id
              || opened.base.repo?.id !== pin.repository_id || opened.title !== intent.title
              || (opened.body ?? "") !== (intent.body ?? "")) throw new Error("Unacknowledged pull request");
            return { state: "opened", object_id: opened.id, pull_number: opened.number,
              title: opened.title, body: opened.body ?? "" };
          },
        };
      }
      if (request.action === "post_board_comment") {
        const issue = `/issues/${request.issue_number}`;
        return {
          revoke: grant.revoke, grant_expires_at: grant.grant_expires_at, observe,
          async verifyBoard(number) {
            const board = await api(issue);
            if (!positive(board?.id) || board.number !== number || board.state !== "open"
              || Object.hasOwn(board, "pull_request") || board.repository_url !== `${API}${repo}`) {
              refuse(409, "board-unavailable", "Post only to an open, configured GitHub issue board.");
            }
          },
          async postBoardComment(number, body) {
            if (number !== request.issue_number) throw new Error("Unacknowledged issue board");
            const comment = await api(`${issue}/comments`, "POST", { body });
            if (!positive(comment?.id) || comment.user?.id !== app.bot_id || comment.body !== body
              || comment.issue_url !== `${API}${repo}${issue}`) throw new Error("Unacknowledged board comment");
            return { state: "commented", comment_id: comment.id, body: comment.body };
          },
        };
      }
      return {
        revoke: grant.revoke, grant_expires_at: grant.grant_expires_at, pull, observe,
        async verifyPullFiles(pr) {
          if (!Number.isSafeInteger(pr.changed_files) || pr.changed_files < 1 || pr.changed_files >= PAGE * MAX_PAGES) {
            refuse(409, "incomplete-github-evidence", "The pull request is outside the complete file listing limit.");
          }
          const files = await pages(api, `/pulls/${pr.number}/files`, undefined, pr.changed_files);
          if (new Set(files.map((file) => file?.filename)).size !== files.length) verifyPaths(null);
          verifyFileList(files);
        },
        async checks(commit, required) {
          if (!Array.isArray(required) || required.length === 0 || !required.every((item) =>
            object(item) && ["check_run", "status"].includes(item.kind) && typeof item.name === "string"
            && item.name.length > 0 && item.name.trim() === item.name && positive(item.source_id))) {
            refuse(503, "checks-policy-unavailable", "Configure the required check names and trusted sources.");
          }
          const [runs, suites, statuses] = await Promise.all([
            pages(api, `/commits/${commit}/check-runs?filter=latest`, "check_runs"),
            pages(api, `/commits/${commit}/check-suites`, "check_suites"),
            pages(api, `/commits/${commit}/status`, "statuses", undefined, (result) => result?.sha === commit),
          ]);
          const unique = (values) => values.every((entry) => positive(entry?.id))
            && new Set(values.map((entry) => entry.id)).size === values.length;
          const green = (entry) => entry.status === "completed" && GREEN.includes(entry.conclusion)
            && entry.head_sha === commit;
          const total = runs.length + suites.length + statuses.length;
          if (total === 0 || ![runs, suites, statuses].every(unique)) {
            refuse(409, "checks-unconfirmed", "Require a complete nonempty check rollup for the exact commit.");
          }
          const requiredGreen = required.every((item) => item.kind === "check_run"
            ? runs.some((run) => run.name === item.name && run.app?.id === item.source_id && green(run))
            : statuses.some((status) => status.context === item.name && status.creator?.id === item.source_id
              && status.state === "success"));
          return { state: requiredGreen && runs.every(green) && suites.every(green)
            && statuses.every((item) => item.state === "success") ? "success" : "pending", total };
        },
        async approve(pr, commit) {
          const review = await api(`/pulls/${pr.number}/reviews`, "POST", { event: "APPROVE", commit_id: commit });
          if (!positive(review?.id) || review.commit_id !== commit || review.state !== "APPROVED"
            || review.user?.id !== app.bot_id) throw new Error("Unacknowledged review");
          return review.id;
        },
        async merge(pr, commit, method) {
          const merged = await api(`/pulls/${pr.number}/merge`, "PUT", { sha: commit, merge_method: method });
          if (merged?.merged !== true || !commitSha(merged.sha)) throw new Error("Unacknowledged merge");
          return { state: "merged", object_id: pr.id, merge_commit: merged.sha };
        },
      };
    },
  };
}
