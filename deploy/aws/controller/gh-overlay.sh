#!/usr/bin/env bash
# deploy/gh-overlay.sh — install or refresh the checksum-pinned `gh` runtime overlay.
#
# The host's `gh` is not upstream GitHub CLI: it is a GitHub-App broker wrapper
# that serves `gh issue`, read-only `gh api GET` reads, `gh pr
# view|list|checks|status`, and `gh pr create` — opened by the broker with a
# token this host never holds. It exits 4 on every other command so callers fall
# back to public reads instead of aborting. This script installs exactly that
# wrapper, atomically, from the verified instance bootstrap, and is safe to
# re-run on a live host.
#
# It is the release-side twin of the wake's Step 0 gate: the same wrapper, installed
# by `tick-prelude.sh` from the same immutable controller release bundle, after the
# prelude verified this file's digest against its own `G=` pin. `gh api
# /repos/banodoco/otto` must authenticate or the gate's step 2 reports a fault.
#
# This release copy is authoritative: it carries one bounded retry (see ``open_pr``)
# for the broker's single opaque transient refusal, and a host installs it from here.
# Run as the unprivileged worker user; it never needs sudo, and it refuses to run as
# root or against a git config another user owns, so a root-owned `~/.gitconfig`
# can never be created by it.
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
  echo "gh-overlay: refusing to run as root; run as the worker user; nothing changed" >&2
  exit 1
fi
# Every `git config --global` below must write the one file this user owns.
export GIT_CONFIG_GLOBAL="${GIT_CONFIG_GLOBAL:-${HOME}/.gitconfig}"
if [ -e "$GIT_CONFIG_GLOBAL" ] || [ -L "$GIT_CONFIG_GLOBAL" ]; then
  if [ -L "$GIT_CONFIG_GLOBAL" ] || [ ! -f "$GIT_CONFIG_GLOBAL" ] || [ ! -O "$GIT_CONFIG_GLOBAL" ]; then
    echo "gh-overlay: $GIT_CONFIG_GLOBAL is not a regular file owned by this user; nothing changed" >&2
    exit 1
  fi
fi

TARGET_REPO="${GH_OVERLAY_REPO:-banodoco/otto}"
BIN="${HOME}/.local/bin"
WRAPPER="${BIN}/github-worker.py"

mkdir -p "$BIN"

# The wrapper this release ships, in one place: the install below writes it and the
# freshness check compares against it, so the two can never disagree.
wrapper_source() {
cat <<'GITHUB_WORKER'
#!/usr/bin/env python3
"""Install on a trusted host as ec2-user: python3 github-worker.py install

Git uses HTTPS origins. GitHub CLI serves gh issue ..., read-only gh api GET reads
(nothing that writes: no -X/--method but GET, no -f/-F/--field/--raw-field/--input),
gh pr view|list|checks|status, and gh pr create — opened by the GitHub App broker
with a token this host never holds. Every unsupported flag is refused rather than
guessed at, and `gh issue comment --edit-last` is refused too: under an
installation token GitHub cannot resolve the comment's author, so the edit lands
on an unrelated, already-posted comment (see ``EDIT_LAST_REFUSED``). Every other
command exits 4 as an unauthenticated `gh` would, so callers fall back to public
reads instead of aborting.
Requires AWS_REGION, EC2 permission to invoke the GitHub App broker, and
~/.local/bin before /usr/bin on PATH. No cached GitHub token or private key.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
BIN = HOME / ".local/bin"
HELPER = BIN / "omp-git-credential"
PREFIX = "credential.https://github.com."
FUNCTION = "omp-astrid-github"


def _aws_bin(home=None, which=shutil.which, realpath=os.path.realpath):
    """The CLI to invoke the broker with, in precedence order.

    The repo-local install first (the same precedence as the fleet driver's
    ``detect_aws_bin``), then the first ``aws`` on ``PATH`` — unless that really
    resolves inside ``/snap``, because AppArmor refuses the snap shim under SSM —
    and only then the snap install itself. ``which``/``realpath`` are the seams a
    test drives so no real CLI has to exist.
    """
    home = HOME if home is None else home
    local = home / ".local/opt/omp-aws-cli/aws"
    if os.access(local, os.X_OK):
        return str(local)
    found = which("aws")
    if found:
        real = realpath(found)
        if not (real == "/snap" or real.startswith("/snap/")):
            return found
    return "/snap/bin/aws"


#: The resolved CLI path, fixed at import so every broker call names the same one.
AWS_BIN = _aws_bin()

AUTH_EXIT = 4
AUTH_MESSAGE = "gh: To use GitHub CLI in automation, set the GH_TOKEN environment variable.\n"

#: The `gh pr create` flags the broker can honor, mapped to the field each sets.
PR_CREATE_FLAGS = {"-R": "repo", "--repo": "repo", "-H": "head", "--head": "head",
                   "-B": "base", "--base": "base", "-t": "title", "--title": "title",
                   "-b": "body", "--body": "body", "-F": "body_file", "--body-file": "body_file"}
PR_CREATE_DRAFT = ("-d", "--draft")
#: Flags the broker will not honor. Refused (exit 4) rather than dropped, so a caller
#: is never told a PR carries a reviewer, label, fill or browser it does not.
PR_CREATE_REFUSED = ("-f", "--fill", "--fill-verbose", "-w", "--web", "--assignee",
                     "--reviewer", "--label", "--milestone", "--project", "--template",
                     "--editor", "--recover")
#: The one URL shape the broker returns for a pull request; anything else is refused.
PR_URL = re.compile(r"https://github\.com/[^\s]+/pull/\d+")

#: The `gh issue comment` flags that consume the next argument as data (`--flag v`,
#: and `--flag=v` inline). Anything after them is a body or a file name, never a
#: flag, so a body that quotes `--edit-last` is delivered as the text it is.
ISSUE_COMMENT_VALUE_FLAGS = ("-b", "--body", "-F", "--body-file", "-R", "--repo",
                             "-e", "--editor")
#: Why `--edit-last` is refused outright, on stderr, before any token is minted.
#: An installation token cannot resolve the comment's author (`GET /user` is 403),
#: so the broker-backed `gh` lands the edit on an unrelated, historical comment —
#: it silently rewrites a receipt somebody posted days ago. A board is append-only
#: here: post a fresh comment instead.
EDIT_LAST_REFUSED = (
    "gh: --edit-last is refused on this host: an installation token cannot resolve the"
    " comment's author (GET /user is 403), so the edit lands on an unrelated,"
    " already-posted comment. Post a new append-only CORRECTION comment instead.\n")

#: The broker's one opaque transient: ``omp-astrid-github`` folds an installation
#: token timeout and every GitHub 5xx into this single string, so a ``gh pr
#: create`` that hits a blip is retried instead of failing the whole lane.
OPEN_PR_TRANSIENT = "Repository or installation unavailable"
#: The bounded backoff between ``open_pr``'s attempts (2s, then 5s): three tries
#: in all, so a genuinely missing repository or permission still returns promptly.
OPEN_PR_BACKOFF = (2.0, 5.0)


class Refused(Exception):
    """A `gh pr create` argument the broker will not guess at; the caller exits 4."""


def declined():
    """Mirror an unauthenticated `gh`: one line on stderr, exit code 4.

    scripts/gh_cache.py treats exit 4 as "no login" and falls back to public
    reads; any other exit code aborts the calling lane (boards.py, task_dispatch).
    """
    sys.stderr.write(AUTH_MESSAGE)
    return AUTH_EXIT


def repo(value):
    name = value.removeprefix("https://github.com/").removesuffix(".git")
    if not re.fullmatch(r"(?:peteromallet|banodoco)/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", name, re.I):
        raise ValueError()
    return name


def origin_repository():
    origin = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()
    return repo(origin)


def head_branch():
    """The checked-out branch — the head `gh pr create` would infer for itself."""
    return subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], text=True).strip()


def create_args(args):
    """Parse `gh pr create` flags into a field map; refuse anything unsupported.

    Accepts only the flags the broker honors, reading a value both as `--flag v`
    and `--flag=v`. Every other argument — `--fill`, `--web`, reviewers, labels,
    positionals — is refused, so a caller never gets a PR missing a field it asked
    for. `-R/--repo` is normally consumed by `run` before this point.
    """
    fields = {"repo": None, "head": None, "base": None, "title": None,
              "body": None, "body_file": None, "draft": False}
    i = 0
    while i < len(args):
        arg = args[i]
        flag, sep, inline = arg.partition("=")
        if flag in PR_CREATE_REFUSED:
            raise Refused("gh pr create: " + flag + " is not supported on this host")
        if flag in PR_CREATE_DRAFT:
            fields["draft"] = True
        elif flag in PR_CREATE_FLAGS:
            field = PR_CREATE_FLAGS[flag]
            if not sep:
                i += 1
                if i >= len(args):
                    raise Refused("gh pr create: " + flag + " needs a value")
                inline = args[i]
            if fields[field] is not None:
                raise Refused("gh pr create: " + flag + " given twice")
            fields[field] = inline
        else:
            raise Refused("gh pr create: unsupported argument " + arg)
        i += 1
    if fields["body"] is not None and fields["body_file"] is not None:
        raise Refused("gh pr create: use --body or --body-file, not both")
    return fields


def pr_body(fields):
    """The pull request body: --body-file wins, then --body, else empty."""
    if fields["body_file"] is None:
        return fields["body"] or ""
    source = fields["body_file"]
    return sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")


def open_pr(payload):
    """Invoke the broker's open_pr action and return its parsed response.

    The response arrives on a captured pipe (never argv, never a file) and carries
    only the PR number/url/existing flag — never an installation token. The
    broker's one opaque transient refusal (:data:`OPEN_PR_TRANSIENT` — its
    catch-all for an installation-token timeout or a GitHub 5xx) is retried over
    :data:`OPEN_PR_BACKOFF`; anything else is refused at once.
    """
    args = [AWS_BIN, "lambda", "invoke", "--function-name", FUNCTION,
            "--region", os.environ.get("AWS_REGION", "us-east-1"), "--no-cli-pager",
            "--cli-binary-format", "raw-in-base64-out", "--payload", json.dumps(payload),
            "--query", "StatusCode", "--output", "text", "/dev/stdout"]
    for backoff in (*OPEN_PR_BACKOFF, None):
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                check=True, timeout=40)
        raw = result.stdout.decode().strip()
        response, end = json.JSONDecoder().raw_decode(raw)
        if (raw[end:].strip() == "200" and response.get("ok")
                and isinstance(response.get("url"), str) and PR_URL.fullmatch(response["url"])):
            return response
        # Only the broker's one opaque transient is worth another attempt.
        if backoff is None or response.get("error") != OPEN_PR_TRANSIENT:
            raise ValueError()
        time.sleep(backoff)


def pr_create(project, args):
    """Serve `gh pr create` through the broker: print the PR URL, exit 0.

    A refusal — an unsupported flag or a missing title — exits 4; a failure to
    resolve the repository/head branch or to reach the broker exits 1.
    """
    try:
        fields = create_args(args)
        if fields["title"] is None or not fields["title"].strip():
            raise Refused("gh pr create: --title is required")
        request = {"repository": repo(project) if project else origin_repository(),
                   "action": "open_pr", "head": fields["head"] or head_branch(),
                   "base": fields["base"] or "main", "title": fields["title"],
                   "body": pr_body(fields), "draft": fields["draft"]}
    except Refused as error:
        sys.stderr.write(str(error) + "\n")
        return AUTH_EXIT
    except Exception:
        sys.stderr.write("gh: could not resolve the repository or head branch for this pull request\n")
        return 1
    try:
        response = open_pr(request)
    except Exception:
        sys.stderr.write("gh: could not open the pull request through the GitHub App broker\n")
        return 1
    sys.stdout.write(response["url"] + "\n")
    return 0


def token(name):
    # Lambda response on a captured pipe. Never store the result or pass it in argv.
    args = [AWS_BIN, "lambda", "invoke", "--function-name", FUNCTION,
            "--region", os.environ.get("AWS_REGION", "us-east-1"), "--no-cli-pager",
            "--cli-binary-format", "raw-in-base64-out", "--payload", json.dumps({"repository": repo(name)}),
            "--query", "StatusCode", "--output", "text", "/dev/stdout"]
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=40)
    raw = result.stdout.decode().strip()
    grant, end = json.JSONDecoder().raw_decode(raw)
    if (raw[end:].strip() != "200" or not grant.get("ok")
            or not re.fullmatch(r"[a-zA-Z0-9_./~+=-]{20,1024}", grant["token"])):
        raise ValueError()
    return grant["token"]


def credential(args):
    if args != ["get"] or sys.stdout.isatty():
        return
    request = {}
    for line in sys.stdin:
        if not line.strip():
            break
        key, _, val = line.rstrip("\n").partition("=")
        request[key] = val
    if request.get("protocol") != "https" or request.get("host") != "github.com":
        return
    password = token(request["path"])
    sys.stdout.write("username=x-access-token\npassword=" + password + "\n\n")


def api_read(args):
    """The exact GET endpoint of a read-only `gh api`, and its named repository.

    A `gh api` call that names a method other than GET, or that carries a field
    or input flag, builds a request that changes GitHub: refuse it. The endpoint
    scopes the minted token to the one repository it reads, when it names one.
    """
    endpoint, method, i = None, "GET", 0
    value_flags = ("-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template", "--cache", "--hostname", "-p", "--preview")
    while i < len(args):
        arg = args[i]
        if arg in ("-X", "--method"):
            i += 1
            method = args[i] if i < len(args) else ""
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1]
        elif arg.startswith("-X") and len(arg) > 2:
            method = arg[2:]
        elif arg.startswith(("-f", "-F", "--field", "--raw-field", "--input")):
            raise ValueError()
        elif arg in value_flags:
            i += 1
        elif not arg.startswith("-"):
            if endpoint is not None:
                raise ValueError()
            endpoint = arg if arg.startswith("/") else "/" + arg
        i += 1
    if endpoint is None or method.upper() != "GET":
        raise ValueError()
    match = re.match(r"/repos/([^/]+/[^/]+)(?:/|$)", endpoint)
    return endpoint, repo(match[1]) if match else None


def issue_ref(command, project):
    """Rewrite `[owner/]repo#N` in `gh issue <subcmd> <ref> ...` into `N` + repo."""
    if len(command) < 3 or command[0] != "issue" or command[2].startswith("-"):
        return command, project
    match = re.fullmatch(r"(?:([A-Za-z0-9_-]+)/)?([A-Za-z0-9._-]+)#(\d+)", command[2])
    if not match:
        return command, project
    owner, name, number = match.groups()
    if owner is None:
        if name.lower() in ("2nd-renaissance-man", "otto-hub"):
            owner = "peteromallet"
        else:
            try:
                owner = (project or origin_repository()).split("/", 1)[0]
            except Exception:
                owner = "banodoco"
    resolved = repo(f"{owner}/{name}")
    if project and project != resolved:
        raise ValueError()
    return [*command[:2], number, *command[3:]], resolved


def refuses_edit_last(args):
    """True when a `gh issue comment` invocation asks to edit a comment in place.

    Only real flags count: the value of a value-taking flag (`-b`, `--body-file`,
    ...) is skipped whole, so a body mentioning ``--edit-last`` is never mistaken
    for the flag, and everything after ``--`` is positional by definition.
    """
    i = 0
    while i < len(args):
        flag, sep, _inline = args[i].partition("=")
        if flag == "--":
            return False
        if flag in ISSUE_COMMENT_VALUE_FLAGS:
            i += 1 if sep else 2
        elif flag == "--edit-last":
            return True
        else:
            i += 1
    return False


def run(args):
    # Do not let auth, config, aliases, or arbitrary CLI extensions reveal tokens.
    if args in (["--version"], ["version"]):
        return subprocess.run(["/usr/bin/gh", "--version"]).returncode
    command, project = [], None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-R", "--repo") or arg.startswith("--repo="):
            if project:
                raise ValueError()
            if "=" in arg:
                project = repo(arg.split("=", 1)[1])
            else:
                i += 1
                project = repo(args[i])
        elif arg.startswith("-R"):
            raise ValueError()
        else:
            command.append(arg)
        i += 1
    if not command:
        raise ValueError()
    # Refused first, before a token exists and before `/usr/bin/gh` runs: an
    # `--edit-last` that reached the wrapper would rewrite a historical comment
    # (see :data:`EDIT_LAST_REFUSED`).
    if command[0:2] == ["issue", "comment"] and refuses_edit_last(command[2:]):
        sys.stderr.write(EDIT_LAST_REFUSED)
        return AUTH_EXIT
    # `gh pr create` is served by the broker, never by a raw token minted here.
    if command[0:2] == ["pr", "create"]:
        return pr_create(project, command[2:])
    # `gh api` takes no --repo, so the tail --repo is added only where gh accepts it.
    tail = []
    if command[0] == "issue":
        command, project = issue_ref(command, project)
        project = project or origin_repository()
        tail = ["--repo", project]
    elif command[0] == "api":
        try:
            _endpoint, named = api_read(command[1:])
        except ValueError:
            return declined()
        project = named or project or origin_repository()
    elif command[0] == "pr" and command[1:2] in (["view"], ["list"], ["checks"], ["status"]):
        project = project or origin_repository()
        tail = ["--repo", project]
    elif command[0] == "run" and command[1:2] in (["view"], ["list"]):
        project = project or origin_repository()
        tail = ["--repo", project]
    else:
        return declined()
    with tempfile.TemporaryDirectory() as config:
        env = dict(PATH=os.environ["PATH"], HOME=str(HOME), LANG="C.UTF-8", GH_HOST="github.com",
                   GH_CONFIG_DIR=config, GH_TOKEN=token(project), GH_REPO=project,
                   GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_PAGER="cat")
        return subprocess.run(["/usr/bin/gh", *command, *tail], env=env).returncode


def install():
    if os.getuid() == 0:
        sys.exit("Install only as ec2-user.")
    BIN.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).read_bytes()
    targets = [HELPER, BIN / "gh"]
    for target in targets:
        if target.is_symlink() or (target.exists() and target.read_bytes() != source):
            sys.exit("A different local helper already exists. Review it before installing.")
    git = ["git", "config", "--global"]
    old = subprocess.run([*git, "--get-all", PREFIX + "helper"], capture_output=True, text=True)
    if old.returncode not in (0, 1) or any(value not in ("", str(HELPER)) for value in old.stdout.splitlines()):
        sys.exit("An existing GitHub credential helper needs review.")
    for target in targets:
        if not target.exists():
            with target.open("xb") as file:
                file.write(source)
        target.chmod(0o700)
    for action, field, val in [("--replace-all", "useHttpPath", "true"),
                               ("--replace-all", "helper", ""), ("--add", "helper", str(HELPER))]:
        subprocess.run([*git, action, PREFIX + field, val], check=True)
    print("Configured GitHub App access for HTTPS Git and gh issue.")


if __name__ == "__main__":
    try:
        if Path(sys.argv[0]).name == "gh":
            sys.exit(run(sys.argv[1:]))
        if Path(sys.argv[0]).name == HELPER.name:
            credential(sys.argv[1:])
        elif sys.argv[1:] == ["install"]:
            install()
        else:
            sys.exit(__doc__)
    except Exception:
        sys.exit("GitHub access unavailable. Check broker permissions and repository selection.")
GITHUB_WORKER
}

# One file's sha256 — the host's own coreutils on Linux, `shasum` on a Mac.
sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

HELPER="${BIN}/omp-git-credential"
#: The three managed executables: one wrapper, installed under three names.
MANAGED=("$WRAPPER" "${BIN}/gh" "$HELPER")

# Are all three exactly the release's wrapper?
all_current() {  # <release-sha256>
  local target
  for target in "${MANAGED[@]}"; do
    [ -f "$target" ] && [ ! -L "$target" ] &&
      [ "$(sha256_file "$target" 2>/dev/null)" = "$1" ] || return 1
  done
}

# Everything this script would overwrite must already be ours, checked before the
# first byte is replaced: each managed executable is absent, or a regular file
# (never a symlink) owned by this user that carries the wrapper, and no foreign
# global credential helper is configured.
preflight() {
  local target values line rc=0
  for target in "${MANAGED[@]}"; do
    [ -e "$target" ] || [ -L "$target" ] || continue
    if [ -L "$target" ] || [ ! -f "$target" ] || [ ! -O "$target" ] ||
       ! grep -q omp-astrid-github "$target"; then
      echo "gh-overlay: $target is not a managed wrapper owned by this user; nothing changed" >&2
      return 1
    fi
  done
  values="$(git config --global --get-all credential.https://github.com.helper)" || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "gh-overlay: cannot read the global git config; nothing changed" >&2
    return 1
  fi
  while IFS= read -r line; do
    case "$line" in
      '' | "$HELPER") ;;
      *) echo "gh-overlay: a foreign credential helper is configured ($line); nothing changed" >&2
         return 1 ;;
    esac
  done <<< "$values"
}

tmp="$(mktemp "${WRAPPER}.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
wrapper_source >"$tmp"
chmod 700 "$tmp"
release_sha="$(sha256_file "$tmp")"

# ``--sha256`` prints the wrapper's digest and installs nothing, so the wake's
# Step 0 gate can compare an installed wrapper with the release's without
# extracting a heredoc or running the installer.
if [ "${1:-}" = "--sha256" ]; then
  printf '%s\n' "$release_sha"
  exit 0
fi

# Freshness *before* authentication. The gate and this script used to stop at an
# authenticated `gh`, so a wrapper that changed — the bounded `open_pr` retry, a
# `_aws_bin` fix — never reached a host whose old copy still answered. Compare the
# bytes first: an overlay fix is worth installing even though the old one works.
if all_current "$release_sha" && "${BIN}/gh" api "/repos/${TARGET_REPO}" >/dev/null 2>&1; then
  echo "gh-overlay: gh already installed and authenticated for ${TARGET_REPO}"
  exit 0
fi

preflight
mv -f "$tmp" "$WRAPPER"          # atomic replace; no partial helper is ever seen
trap - EXIT
# A changed wrapper means the two copies beside it are stale too. Replace each one
# **atomically** — stage the wrapper's own bytes beside the target, then `mv` over
# it — rather than `rm`-then-recreate, so a failure here leaves the host's
# previous `gh` usable instead of deleting it first and hoping the rewrite lands.
# (These are the wrapper's own two copies, never any other CLI.) The copies are
# byte-identical to the wrapper, so `install` below finds them already in place
# and only re-applies the git credential wiring: the token is minted per call by
# the broker, so the swap loses no authentication.
for target in "${BIN}/gh" "${BIN}/omp-git-credential"; do
  helper_tmp="$(mktemp "${target}.XXXXXX")"
  cat "$WRAPPER" >"$helper_tmp"
  chmod 700 "$helper_tmp"
  mv -f "$helper_tmp" "$target"
done

python3 "$WRAPPER" install

if ! all_current "$release_sha"; then
  echo "gh-overlay: an installed executable does not match the release wrapper" >&2
  exit 1
fi
if ! "${BIN}/gh" api "/repos/${TARGET_REPO}" >/dev/null 2>&1; then
  echo "gh-overlay: gh is installed but NOT authenticated for ${TARGET_REPO}" >&2
  exit 1
fi
echo "gh-overlay: installed and authenticated for ${TARGET_REPO}"
