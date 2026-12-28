"""usage: rd6_changed_source.py <clone> <preview_id_from_original_package>"""
import sys, json
from pathlib import Path
from otto.packs.delivery.delivery import delivery_setup
repo = Path(sys.argv[1]).resolve(); root = repo / "dev"
opts = dict(release="workspace-delivery", lane="workspace-delivery",
            projects=("complete-workspace-foundation", "release-lane-delivery", "contribution-automation",
                      "change-aware-validation", "astrid-dev-adoption"),
            owner="README.md", intake="agent/triage.md", candidate=True, create_records=False,
            context={"purpose": "RD-6 disposable rehearsal only; no real transfer",
                     "custody": "scratch clone of main; live custody not verified here",
                     "authority": "RD-6 worker assignment; no owner GO for adoption"})
p = delivery_setup(repo, root, **opts)
print("preview_id", p["preview_id"], "resources_sha256", p["package"]["resources_sha256"],
      "record", p["package"]["distribution_record_sha256"], "effects", p["effects"], "refusals", p["refusals"])
r = delivery_setup(repo, root, preview_id=sys.argv[2], **opts)
print("apply old preview:", r["status"], r.get("reason"), "completed", r.get("completed"))
