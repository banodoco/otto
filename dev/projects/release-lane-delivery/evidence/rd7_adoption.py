"""RD-7 adoption through the reviewed mechanism (installed otto.packs.delivery.delivery.delivery_setup).

usage: rd7_adoption.py <repo> <out-dir> <label> preview A|B
       rd7_adoption.py <repo> <out-dir> <label> apply   A|B <preview-id>

Run with the installed Otto's python -I from outside the checkout. Route A is
the structural adoption with no trust change; Route B adds the reviewed
[delivery] planning-trust declaration (RD-6 Route B, R-accepted). A preview is
inert; apply takes only the exact preview ID produced by the same install.
candidate=False: the installed package must match the declared released pin.
"""
import json, sys
from pathlib import Path

import otto
from otto import cli as ocli
from otto.packs.delivery.delivery import delivery_setup

repo, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
label, mode, route = sys.argv[3], sys.argv[4], sys.argv[5]
root = repo / "dev"
out.mkdir(parents=True, exist_ok=True)
assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()), otto.__file__
assert not Path(otto.__file__).resolve().is_relative_to(repo), "source-tree Otto must not be used"

OPTS = dict(release="workspace-delivery", lane="workspace-delivery",
            projects=("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
                      "change-aware-validation", "astrid-dev-adoption"),
            owner="README.md", intake="agent/triage.md", candidate=False, create_records=False,
            context={"purpose": "RD-7 adoption of Otto dev with released v0.4.0",
                     "authority": "https://github.com/banodoco/otto/issues/61#issuecomment-7460964184",
                     "go": "https://github.com/banodoco/otto/issues/61#issuecomment-7459234997",
                     "custody": "fresh clone of main; live custody per transfer receipt"})
TRUST = dict(planning_origins=["https://github.com/banodoco/otto.git", "https://github.com/banodoco/otto"], planning_ref="refs/heads/main")

kwargs = dict(OPTS)
if route == "B":
    kwargs.update(TRUST)
    config = root / "otto.toml"
    reviewed = {"dev/otto.toml": {"before": ocli._setup_observe(config), "owner": "README.md",
                                  "authority": "R-accepted RD-6 Route B: append-only [delivery] trust table"}}
    # Only pass a reviewed update while the declaration still lacks [delivery];
    # a second run must not need (or receive) any reviewed update.
    import tomllib
    if "delivery" not in tomllib.loads(config.read_text(encoding="utf-8")):
        kwargs["reviewed_updates"] = reviewed
if mode == "apply":
    kwargs["preview_id"] = sys.argv[6]
result = delivery_setup(repo, root, **kwargs)
(out / f"{label}.json").write_text(json.dumps(result, indent=1, sort_keys=True, default=str))
package = result.get("package") or (result.get("preview") or {}).get("package") or {}
summary = {"label": label, "route": route, "mode": mode, "status": result.get("status", "preview"),
           "preview_id": result.get("preview_id"),
           "effects": [{"path": e["path"], "state": e.get("state"),
                        "before": (e.get("before") or {}).get("sha256"),
                        "after": (e.get("after") or {}).get("sha256")} for e in result.get("effects", [])],
           "refusals": result.get("refusals"), "reason": result.get("reason"),
           "completed": result.get("completed"), "failed": result.get("failed"),
           "uncertain": result.get("uncertain"), "unattempted": result.get("unattempted"),
           "preservation_changes": result.get("preservation_changes"),
           "preserved_count": len(result.get("preserved", {}) or (result.get("preview") or {}).get("preserved", {})),
           "package": {k: package.get(k) for k in ("version", "import_origin", "declared_pin",
                                                    "verified_tag_commit", "installed_vcs_commit",
                                                    "distribution_record_sha256", "qualification")}}
print(json.dumps(summary, indent=1, default=str))
