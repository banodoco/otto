// Read-only GitHub access through the `gh` CLI. Every call is a GET-equivalent
// `gh api` read: the extension never writes to GitHub. Output is treated as
// untrusted data and only ever parsed for identity, ids, labels and links.
const MISSING_CLI = /\bENOENT\b|command not found|not recognized as an internal or external command/i;

/** Classified GitHub read failure. `kind` drives retry/pause policy. */
export class GitHubError extends Error {
  constructor(kind, message) {
    super(message);
    this.name = 'GitHubError';
    this.kind = kind;
  }
}

function classify(status, stderr, stdout) {
  const text = `${stderr || ''}\n${stdout || ''}`;
  if (status === 401) return 'auth';
  if (status === 403) return /rate limit|secondary rate/i.test(text) ? 'rate_limit' : 'auth';
  if (status === 404) return 'notfound';
  if (status === 410) return 'retention';
  if (typeof status === 'number' && status >= 500) return 'transient';
  if (/rate limit|secondary rate/i.test(text)) return 'rate_limit';
  if (/gh auth login|authentication|not logged|HTTP 401/i.test(text)) return 'auth';
  if (/Could not resolve host|network|ETIMEDOUT|ECONNRESET|EAI_AGAIN/i.test(text)) return 'transient';
  return 'transient';
}

function extractStatus(text) {
  const m = text.match(/HTTP (\d{3})/);
  return m ? Number(m[1]) : undefined;
}

/**
 * GitHub read gateway. `exec(command, args, options)` mirrors OMP's
 * `pi.exec`; the default field is injected so tests can supply a fake `gh`.
 */
export class GitHubGateway {
  constructor(exec) {
    if (typeof exec !== 'function') throw new Error('GitHubGateway needs an exec function');
    this.exec = exec;
  }

  async #api(args, { cwd, signal } = {}) {
    let result;
    try {
      result = await this.exec('gh', args, { cwd, signal, timeout: 30_000 });
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      throw new GitHubError(MISSING_CLI.test(message) ? 'cli' : 'transient', message);
    }
    const stdout = typeof result?.stdout === 'string' ? result.stdout : '';
    const stderr = typeof result?.stderr === 'string' ? result.stderr : '';
    if (result?.killed) throw new GitHubError('transient', 'gh read was cancelled or timed out');
    if (result?.code !== 0) {
      const status = extractStatus(stderr) ?? extractStatus(stdout);
      throw new GitHubError(classify(status, stderr, stdout), (stderr || stdout).trim() || `gh exited ${result?.code}`);
    }
    let value;
    try {
      value = JSON.parse(stdout);
    } catch {
      throw new GitHubError('transient', 'gh returned invalid JSON');
    }
    if (value && typeof value === 'object' && !Array.isArray(value) && typeof value.message === 'string' && value.documentation_url) {
      throw new GitHubError(classify(undefined, '', value.message), value.message);
    }
    return value;
  }

  /** Authenticated login for self-exclusion. */
  async user(options) {
    const value = await this.#api(['api', 'user'], options);
    if (!value || typeof value.login !== 'string' || !value.login) throw new GitHubError('transient', 'gh api user returned no login');
    return value.login;
  }

  /** Confirm the number is an issue (not a PR) and return its identity. */
  async issue({ owner, repo, number }, options) {
    const value = await this.#api(['api', `repos/${owner}/${repo}/issues/${number}`], options);
    if (!value || typeof value !== 'object') throw new GitHubError('transient', 'gh api issue returned no object');
    if (value.pull_request) throw new GitHubError('notfound', `${owner}/${repo}#${number} is a pull request`);
    if (Number(value.number) !== number) throw new GitHubError('transient', 'issue number mismatch');
    return {
      number,
      title: typeof value.title === 'string' ? value.title : '',
      url: typeof value.html_url === 'string' ? value.html_url : `https://github.com/${owner}/${repo}/issues/${number}`,
      labels: Array.isArray(value.labels) ? value.labels.map((l) => (typeof l === 'string' ? l : l?.name)).filter(Boolean) : [],
    };
  }

  /**
   * Issue comments, flattened across pages. `since` (ISO 8601) narrows the read
   * to comments updated after that instant, so a steady poll is one page instead
   * of the whole thread; paging still applies if a window ever exceeds a page.
   */
  async comments({ owner, repo, number }, { since, ...options } = {}) {
    const window = since ? `&since=${encodeURIComponent(since)}` : '';
    const value = await this.#api(['api', '--paginate', '--slurp', `repos/${owner}/${repo}/issues/${number}/comments?per_page=100${window}`], options);
    return flattenPages(value);
  }

  /** All issue events, flattened across pages. */
  async events({ owner, repo, number }, options) {
    const value = await this.#api(['api', '--paginate', '--slurp', `repos/${owner}/${repo}/issues/${number}/events?per_page=100`], options);
    return flattenPages(value);
  }
}

function flattenPages(value) {
  if (!Array.isArray(value)) throw new GitHubError('transient', 'expected a JSON array from gh api');
  if (value.length === 0) return [];
  if (value.every((page) => Array.isArray(page))) return value.flat();
  // A single page may be returned unwrapped; a mix is malformed.
  if (value.every((item) => item && typeof item === 'object' && !Array.isArray(item))) return value;
  throw new GitHubError('transient', 'unexpected paginated payload shape from gh api');
}
