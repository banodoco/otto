#!/usr/bin/env python3
"""R1.4 verifier - the DT-5 trial snapshot and its strict closure map.

Read-only. Re-derives every fact R1.4 records from the pinned astrid-dev commit
and fails if any of them moved. Needs `gh` signed in for the pin's repository
(or GH_TOKEN); it writes nothing.

    python3 r1-4-snapshot.py            # verify the pinned snapshot
    python3 r1-4-snapshot.py --show     # also print the requirement -> test map
"""
import base64, hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAP = json.load(open(os.path.join(HERE, "r1-4-map.json")))
PIN, FILES = MAP["pin"], MAP["files"]

def api(path):
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if r.returncode:
        sys.exit("FATAL: gh api %s failed: %s" % (path, r.stderr.strip()[:300]))
    return r.stdout

def blob_text(path, ref):
    return base64.b64decode(json.loads(api("/repos/%s/contents/%s?ref=%s" % (PIN["repo"], path, ref)))["content"]).decode()

fails = []
def check(ok, label, got=None, want=None):
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else "  got=%r want=%r" % (got, want)))
    if not ok:
        fails.append(label)

print("pin: %s@%s" % (PIN["repo"], PIN["commit"]))
meta = json.loads(api("/repos/%s/commits/%s" % (PIN["repo"], PIN["commit"])))
check(meta["sha"] == PIN["commit"], "commit identity", meta["sha"], PIN["commit"])
check(meta["commit"]["tree"]["sha"] == PIN["tree"], "tree identity", meta["commit"]["tree"]["sha"], PIN["tree"])
check(meta["parents"][0]["sha"] == PIN["parent"], "parent (packet base)", meta["parents"][0]["sha"], PIN["parent"])
check(meta["commit"]["message"].splitlines()[0] == PIN["subject"], "subject", meta["commit"]["message"].splitlines()[0], PIN["subject"])

contents = {}
print("\nsix trial paths")
for path in sorted(FILES):
    raw = blob_text(path, PIN["commit"])
    contents[path] = raw
    b = raw.encode()
    check(hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest() == FILES[path]["blob"], path + " git blob", None, FILES[path]["blob"])
    check(hashlib.sha256(b).hexdigest() == FILES[path]["sha256"], path + " content sha256", None, FILES[path]["sha256"])
    check(len(b) == FILES[path]["bytes"], path + " bytes", len(b), FILES[path]["bytes"])

tests = re.findall(r"^\s*def (test_\w+)", contents["scripts/test_dev_transitions.py"], re.M)
check(len(tests) == MAP["tests_count"], "test count at the pin", len(tests), MAP["tests_count"])
check(len(set(tests)) == len(tests), "test names unique", len(set(tests)), len(tests))

print("\nstrict closure: each requirement names the test that proves it")
for row in MAP["map"]:
    bad = [t for t in row["tests"] if t not in tests]
    check(bool(row["tests"]) and not bad, "%-12s %s" % (row["command"], row["rule"]), bad, [])

named = {t for row in MAP["map"] for t in row["tests"]}
print("\ncoverage: %d of %d pinned tests are named by a requirement row" % (len(named), len(tests)))
print("not named (outside the three commands' declarations - plan/move/pulse/flow/review families):")
for t in sorted(set(tests) - named):
    print("   ", t)

if "--show" in sys.argv:
    for row in MAP["map"]:
        print("\n%s :: %s" % (row["command"], row["rule"]))
        print("  " + row["requirement"])
        for t in row["tests"]:
            print("    -", t)

print("\n%s" % ("FAILED: " + ", ".join(fails) if fails else "OK - snapshot identity, digests and every named proof check out"))
sys.exit(1 if fails else 0)
