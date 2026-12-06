"""SHA-256 preservation manifest for the RD-6 rehearsal clone.
usage: rd6_manifest.py <repo> <out.json>"""
import hashlib, json, subprocess, sys
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
LANE = ("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
        "change-aware-validation", "astrid-dev-adoption")


def git(*a):
    return subprocess.check_output(["git", "-C", str(repo), *a], text=True)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


scoped = sorted(p for p in (repo / "dev/releases").rglob("*")
                if p.is_file() and p.relative_to(repo / "dev/releases").parts[0].startswith("workspace-delivery"))
for name in LANE:
    scoped += sorted(p for p in (repo / "dev/projects" / name).rglob("*") if p.is_file())
all_dev = sorted(repo / line for line in git("ls-files", "dev").splitlines())
untracked = git("status", "--porcelain", "--untracked-files=all", "--", "dev").splitlines()
out = {
    "head": git("rev-parse", "HEAD").strip(), "tree": git("rev-parse", "HEAD^{tree}").strip(),
    "status_dev": untracked,
    "scoped": {p.relative_to(repo).as_posix(): sha(p) for p in scoped},
    "dev_all": {p.relative_to(repo).as_posix(): sha(p) for p in all_dev if p.is_file()},
}
for k in ("scoped", "dev_all"):
    out[k + "_digest"] = hashlib.sha256(json.dumps(out[k], sort_keys=True).encode()).hexdigest()
    out[k + "_count"] = len(out[k])
Path(sys.argv[2]).write_text(json.dumps(out, indent=1, sort_keys=True))
print(json.dumps({k: out[k] for k in ("head", "tree", "scoped_count", "scoped_digest",
                                       "dev_all_count", "dev_all_digest")}), "status_lines", len(untracked))
