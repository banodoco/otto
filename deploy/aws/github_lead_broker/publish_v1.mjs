import { execFile } from "node:child_process";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { isAbsolute, join } from "node:path";
import { promisify } from "node:util";
import { BrokerRefusal } from "./broker_v1.mjs";

const exec = promisify(execFile);
const BUNDLE_HEADER = Buffer.from("# v2 git bundle\n", "ascii");
const MAX_COMMAND_OUTPUT = 2 * 1024 * 1024;

// Only the two Git network commands receive the token. Local pack and diff
// processing runs with a clean environment, no working tree or hooks, and
// no inherited credentials, Git config, helpers or remotes.
export async function prepareBundlePublication({ gitExecutable, intent, base, prior, token, verifyPaths }) {
  if (!gitExecutable || !isAbsolute(gitExecutable)) {
    throw new BrokerRefusal(503, "git-unavailable", "Configure the trusted Git executable for branch publication.");
  }
  if (!Buffer.isBuffer(intent.bundle) || !intent.bundle.subarray(0, BUNDLE_HEADER.length).equals(BUNDLE_HEADER)) {
    throw new BrokerRefusal(400, "bad-bundle", "Send a version 2 Git bundle with the exact commit and its prerequisites.");
  }
  const dir = await mkdtemp(join(tmpdir(), "otto-author-"));
  const dispose = () => rm(dir, { recursive: true, force: true });
  const env = {
    PATH: "/opt/bin:/usr/bin:/bin", HOME: dir, TMPDIR: dir, LC_ALL: "C",
    GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: "/dev/null", GIT_TERMINAL_PROMPT: "0",
    GIT_NO_REPLACE_OBJECTS: "1", GIT_ALLOW_PROTOCOL: "https",
  };
  const run = (args, network = false) => exec(gitExecutable, [
    "-c", "core.hooksPath=/dev/null", "-c", "gc.auto=0", "-c", "maintenance.auto=false",
    "-c", "http.followRedirects=false", "-c", "credential.helper=", "-c", "transfer.fsckObjects=true", ...args,
  ], {
    cwd: dir, timeout: 12_000, maxBuffer: MAX_COMMAND_OUTPUT, encoding: "buffer",
    env: network ? {
      ...env, GIT_CONFIG_COUNT: "1", GIT_CONFIG_KEY_0: "http.https://github.com/.extraHeader",
      GIT_CONFIG_VALUE_0: `Authorization: Basic ${Buffer.from(`x-access-token:${token}`).toString("base64")}`,
    } : env,
  }).then((result) => result.stdout);
  const remote = `https://github.com/${intent.repository}.git`;
  const target = `refs/heads/${intent.head}`;
  try {
    const bundlePath = join(dir, "request.bundle");
    await writeFile(bundlePath, intent.bundle, { flag: "wx", mode: 0o600 });
    await run(["init", "--bare", "--object-format=sha1", "--template=", "."]);
    const refs = [`refs/heads/${intent.base}:refs/remotes/broker/base`];
    if (prior) refs.push(`${target}:refs/remotes/broker/prior`);
    await run(["fetch", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head", remote, ...refs], true);
    const exact = async (ref, sha) => (await run(["rev-parse", "--verify", ref])).toString().trim() === sha;
    if (!await exact("refs/remotes/broker/base", base) || (prior && !await exact("refs/remotes/broker/prior", prior))) {
      throw new BrokerRefusal(409, "branch-moved", "The base or publication ref moved while preparing the bundle.");
    }
    await run(["bundle", "verify", bundlePath]);
    const heads = (await run(["bundle", "list-heads", bundlePath])).toString().split("\n");
    if (intent.commit === base || !heads.some((line) => line.startsWith(`${intent.commit} `))) {
      throw new BrokerRefusal(409, "bad-bundle", "The bundle must identify the exact target commit beyond the base.");
    }
    await run(["bundle", "unbundle", bundlePath]);
    if ((await run(["cat-file", "-t", intent.commit])).toString().trim() !== "commit") {
      throw new BrokerRefusal(409, "bad-bundle", "The exact target is not a commit in the verified bundle checkout.");
    }
    await run(["merge-base", "--is-ancestor", base, intent.commit]);
    if (prior) await run(["merge-base", "--is-ancestor", prior, intent.commit]);
    await run(["fsck", "--strict", "--no-reflogs", intent.commit]);
    // Disabling rename detection includes both sides of any rename. Inspect
    // both the resulting tree and every newly reachable commit's paths.
    for (const command of [
      ["diff", "--no-textconv", "--no-ext-diff", "--name-only", "--no-renames", "-z", base, intent.commit, "--"],
      ["log", "--format=", "--name-only", "--no-renames", "-m", "-z", `${base}..${intent.commit}`, "--"],
    ]) {
      const paths = (await run(command)).toString("utf8").split("\0").filter(Boolean);
      verifyPaths(paths);
    }
    return {
      dispose,
      async apply() {
        // The lease pins the old ref atomically. The preceding ancestry
        // checks independently prohibit a non-fast-forward update.
        await run(["push", "--no-verify", "--recurse-submodules=no", `--force-with-lease=${target}:${prior ?? ""}`,
          remote, `${intent.commit}:${target}`], true);
        return { state: "published", commit: intent.commit };
      },
    };
  } catch (error) {
    await dispose().catch(() => {});
    if (error instanceof BrokerRefusal) throw error;
    // Child process errors can contain environment or server output. Keep
    // those out of logs and client responses regardless of the failure.
    throw new BrokerRefusal(409, "bundle-unverified", "Could not verify the bundle, its prerequisites, complete file changes and fast-forward destination.");
  }
}
