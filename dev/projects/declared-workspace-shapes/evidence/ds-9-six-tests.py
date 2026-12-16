import importlib.util, json, os, shutil, subprocess, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "r11proof", str(Path(__file__).resolve().with_name("ds-9-rehearsal.py")))
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)

SCRATCH = Path(os.environ.get("DS9_SCRATCH", "/tmp/ds9-v050-six-scratch"))
OLD_PIN = "2c444949cf8a691431345c2199ca7df08ca8b65c"
CAND_HEAD = "31249c4d46c88c55825c4fba2be005d4b02bbcd2"  # exact v0.5.0 release base
env = dict(os.environ)
for k in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_USER"):
    env.pop(k, None)
env.update({"PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INDEX": "1", "SOURCE_DATE_EPOCH": "1700000000"})

if SCRATCH.exists(): shutil.rmtree(SCRATCH)
SCRATCH.mkdir(parents=True)
builder = M.builder_python(SCRATCH, shutil.which("python3.11") or "/opt/homebrew/bin/python3.11", env)
WITNESS = SCRATCH / "witness"
subprocess.run(["git", "clone", "--depth", "1",
                "https://github.com/banodoco/astrid-marketing", str(WITNESS)],
               cwd=SCRATCH, env=env, check=True)
subprocess.run(["git", "fetch", "--depth", "1", "origin",
                "ff9a8107951c5619404c9fd6dac80c02191f2b08"], cwd=WITNESS, env=env, check=True)
subprocess.run(["git", "checkout", "ff9a8107951c5619404c9fd6dac80c02191f2b08"],
               cwd=WITNESS, env=env, check=True)
wheelhouse = SCRATCH / "wheelhouse"; wheelhouse.mkdir()
old_source = SCRATCH / "old-source"; M.extract_tree(OLD_PIN, old_source, env)
cand_source = SCRATCH / "cand-source"; M.extract_tree(CAND_HEAD, cand_source, env)
_, old_sha = M.build_wheel(builder, old_source, M.OLD_VERSION, wheelhouse, env)
_, cand_sha = M.build_wheel(builder, cand_source, M.CANDIDATE_VERSION, wheelhouse, env)
print("wheels", old_sha[:12], cand_sha[:12], flush=True)
old_py, old_otto = M.fresh_venv(builder, SCRATCH, "old-venv", wheelhouse, M.OLD_VERSION, old_sha, env)
cand_py, cand_otto = M.fresh_venv(builder, SCRATCH, "cand-venv", wheelhouse, M.CANDIDATE_VERSION, cand_sha, env)

old_copy = SCRATCH / "old-copy"; M.copy_witness(WITNESS, old_copy)
cand_copy = SCRATCH / "cand-copy"; M.copy_witness(WITNESS, cand_copy)
for dest in (old_copy, cand_copy):
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    subprocess.run(["git", "remote", "add", "origin",
                    "https://github.com/banodoco/astrid-marketing.git"], cwd=dest, check=True)
(cand_copy / "scripts" / "candidate_adapter.py").write_text(M.CANDIDATE_ADAPTER, encoding="utf-8")
(cand_copy / "scripts" / "workspace.py").unlink()
M.patch_candidate_config(cand_copy, CAND_HEAD)
print("copies ready", flush=True)

def run_tests(py, root):
    p = subprocess.run([str(py), "-m", "unittest", "tests.test_made_with_astrid_posts", "-v"],
                       cwd=root, env=env, capture_output=True, text=True)
    return {"exit": p.returncode, "tail": (p.stdout + p.stderr).strip().splitlines()[-4:]}

old_result = run_tests(old_py, old_copy)
print("OLD six tests:", old_result, flush=True)
json.dump({"old": old_result}, open("/tmp/ds9-v050-six-result.json", "w"), indent=1)
REPOINTED = '''
"""Front-door repoint of the six original Marketing tests (DS-9 rehearsal).
Each test re-asserts its original semantic assertion through `otto check` /
`views generate` on the candidate copy (old provider deleted)."""
import os, re, subprocess, unittest
from pathlib import Path

ROOT = Path(os.environ["CAND_ROOT"])
OTTO = os.environ["OTTO_BIN"]
PIECE = ROOT / "projects/2084/README.md"
CHANNEL = ROOT / "channels/pom-x.md"
PACKAGE = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
ORDINARY = PACKAGE[1:]


class MadeWithAstridPosts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        r = subprocess.run([OTTO, "--root", str(ROOT), "skills", "build"], cwd=ROOT, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        r = subprocess.run([OTTO, "--root", str(ROOT), "views", "generate"], cwd=ROOT, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr

    def setUp(self):
        self._piece = PIECE.read_bytes()
        self._channel = CHANNEL.read_bytes()
        self.addCleanup(self._restore)
        self.title = PIECE.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()
        self.link = "../projects/2084/README.md"

    def _restore(self):
        PIECE.write_bytes(self._piece)
        CHANNEL.write_bytes(self._channel)

    def write(self, series, header, rows):
        text = PIECE.read_text(encoding="utf-8")
        text = re.sub(r"^\\*\\*Series:\\*\\*.*$", f"**Series:** {series}", text, count=1, flags=re.M)
        text = re.sub(r"^\\*\\*Channels:\\*\\*.*$", "**Channels:** pom-x", text, count=1, flags=re.M)
        table = "| " + " | ".join(header) + " |\\n" + "|" + " --- |" * len(header) + "\\n"
        table += "".join("| " + " | ".join(row) + " |\\n" for row in rows)
        text = re.sub(r"(?ms)^## Posts\\n.*?(?=^## |\\Z)", "## Posts\\n\\n" + table + "\\n", text, count=1)
        PIECE.write_text(text, encoding="utf-8")

    def run_otto(self, *args):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        p = subprocess.run([OTTO, "--root", str(ROOT), *args], cwd=ROOT, env=env,
                           capture_output=True, text=True)
        return p.returncode, (p.stdout or "") + (p.stderr or "")

    def check(self):
        grc, gout = self.run_otto("views", "generate")
        rc, out = self.run_otto("check")
        return (grc or rc), gout + out

    def views(self):
        rc, out = self.run_otto("views", "generate")
        self.assertEqual(rc, 0, out)
        return {"calendar": (ROOT / "views/calendar.md").read_text(encoding="utf-8"),
                "channel-pom-x": CHANNEL.read_text(encoding="utf-8")}

    def test_separate_deliverables_and_combined_remain_distinct(self):
        self.write("made-with-astrid", PACKAGE, [
            ["creative-work", "pom-x", "2026-12-07", "approved", "POM", "—"],
            ["making-of", "pom-x", "2026-12-07", "draft", "—", "—"],
            ["combined", "pom-x", "TBD", "draft", "—", "—"],
        ])
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        views = self.views()
        for label in ("Creative work", "Making-of", "Creative work + making-of"):
            self.assertIn(label, views["calendar"])
            self.assertIn(label, views["channel-pom-x"])
        self.assertIn(f"{self.title} — Creative work]({self.link}) | approved | POM", views["calendar"])
        self.assertIn(f"{self.title} — Making-of]({self.link}) | draft | —", views["calendar"])

    def test_invalid_deliverable_and_missing_package_column(self):
        self.write("made-with-astrid", PACKAGE, [
            ["unknown", "pom-x", "TBD", "draft", "—", "—"],
        ])
        rc, out = self.check()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("value 'unknown' is not one of", out)
        self.write("made-with-astrid", ORDINARY, [])
        rc, out = self.check()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("Deliverable", out)

    def test_approval_and_public_link_checks_still_apply_per_row(self):
        self.write("made-with-astrid", PACKAGE, [
            ["creative-work", "pom-x", "TBD", "approved", "POM", "—"],
            ["making-of", "pom-x", "TBD", "approved", "—", "—"],
            ["combined", "pom-x", "TBD", "posted", "POM", "—"],
        ])
        rc, out = self.check()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("must name who approved", out)
        self.assertIn("must link to the public post", out)
    def test_ordinary_posts_and_views_unchanged(self):
        self.write("astrid-explainers", ORDINARY, [
            ["pom-x", "2026-12-07", "draft", "—", "—"],
        ])
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        views = self.views()
        self.assertIn(f"| 2026-12-07 | pom-x | [{self.title}]({self.link}) | draft | — | — |", views["calendar"])
        self.assertIn(f"| [{self.title}]({self.link}) | active | astrid-explainers | 2026-12-07 draft |", views["channel-pom-x"])

    def test_creative_journey_uses_ordinary_posts(self):
        self.write("creative-journey", ORDINARY, [
            ["pom-x", "TBD", "draft", "—", "—"],
        ])
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.write("creative-journey", PACKAGE, [])
        rc, out = self.check()
        self.assertNotEqual(rc, 0, out)
        self.assertTrue(out.strip())

    def test_existing_channel_check_still_applies(self):
        self.write("made-with-astrid", PACKAGE, [
            ["creative-work", "pom-instagram", "TBD", "draft", "—", "—"],
        ])
        rc, out = self.check()
        self.assertNotEqual(rc, 0, out)
        self.assertIn("is not listed", out)


if __name__ == "__main__":
    unittest.main()
'''

(cand_copy / "tests" / "test_made_with_astrid_posts.py").write_text(REPOINTED, encoding="utf-8")
cand_env = dict(env)
cand_env.update({"CAND_ROOT": str(cand_copy), "OTTO_BIN": str(cand_otto)})
cand_result = run_tests(cand_py, cand_copy)
# run_tests uses env without CAND_ROOT/OTTO_BIN; rerun properly with them:
p = subprocess.run([str(cand_py), "-m", "unittest", "tests.test_made_with_astrid_posts", "-v"],
                   cwd=cand_copy, env=cand_env, capture_output=True, text=True)
cand_result = {"exit": p.returncode, "tail": (p.stdout + p.stderr).strip().splitlines()[-4:]}
print("CANDIDATE six tests:", cand_result, flush=True)
json.dump({"old": old_result, "candidate": cand_result}, open("/tmp/ds9-v050-six-result.json", "w"), indent=1)
print("scratch kept:", SCRATCH)
