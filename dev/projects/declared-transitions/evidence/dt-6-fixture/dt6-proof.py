"""DT-6 offline proof harness (rebuilt fixture). Fake transports and an injected clock only.

Restores the fixture records before each scenario, runs the real `otto` CLI from the
shared wheel in a subprocess, and asserts exit codes, receipt codes, fake provider
send/lookup counts and record contents. Scratch: not part of the fixture.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
OTTO = str(ROOT.parent / "venv" / "bin" / "otto")
PRISTINE = ROOT.parent / "pristine"
FIXTURE = ["projects/dt6-piece", "campaigns/dt6-launch-campaign.md",
           "channels/scratch-discord.md", "channels/scratch-x.md", "channels/scratch-x-alt.md"]
FRIDAY = "2026-12-11T10:00:00+01:00"
ARGS = ["dt6-launch-campaign", "dt6-piece", "--session", "producer:pom-1",
        "--planned", "2026-12-11"]
results = []


def restore():
    if (ROOT / ".dt6").exists():
        shutil.rmtree(ROOT / ".dt6")
    for rel in FIXTURE:
        target = ROOT / rel
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        source = PRISTINE / rel
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy(source, target)
    for rel in ("README.md", "views/calendar.md", "campaigns/dt6-launch-campaign.md",
                "channels/scratch-discord.md", "channels/scratch-x.md",
                "channels/scratch-x-alt.md", "series/made-with-astrid/README.md"):
        shutil.copy(PRISTINE / rel, ROOT / rel)


def edit(rel, old, new):
    path = ROOT / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, (rel, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def provider():
    path = ROOT / ".dt6" / "fake-provider.json"
    if not path.exists():
        return {"discord": {"sends": 0, "lookups": 0}, "x": {"sends": 0, "lookups": 0}}
    state = json.loads(path.read_text(encoding="utf-8"))
    return {k: {"sends": v["sends"], "lookups": v["lookups"]} for k, v in state.items()}


def provider_posts(provider_name=None):
    """The provider-side posts map: {provider: {operation_id: attempt_id}}, or one provider's.

    A definitive refusal must never appear here, or a later lookup would confirm an
    operation the scenario says was never sent.
    """
    path = ROOT / ".dt6" / "fake-provider.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    posts = {k: dict(v.get("posts", {})) for k, v in state.items()}
    return posts if provider_name is None else posts.get(provider_name, {})


def confirmed_url(provider_name):
    """The one confirmed URL a provider owns, or None if it has not confirmed exactly one."""
    ids = list(provider_posts(provider_name))
    return f"https://example.invalid/{provider_name}/{ids[0]}" if len(ids) == 1 else None


def ack_lost(provider_name):
    path = ROOT / ".dt6" / "fake-provider.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return bool(state.get(provider_name, {}).get("ack-lost"))


def run(*extra, clock=FRIDAY, sub="transition campaign-launch", change=None,
        session="producer:pom-1"):
    env = dict(os.environ, DT6_TRANSPORT="fake", DT6_CLOCK=clock)
    if change:
        env["DT6_CHANGE"] = json.dumps(change)
    argv = (["dt6-launch-campaign", "dt6-piece", "--session", session, "--planned", "2026-12-11"]
            if sub.startswith("transition") else [])
    out = subprocess.run([OTTO, "--root", str(ROOT), *sub.split(), *argv, *extra],
                         capture_output=True, text=True, env=env)
    return out.returncode, out.stdout + out.stderr


def rows():
    text = (ROOT / "projects/dt6-piece/README.md").read_text(encoding="utf-8")
    found = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and cells[0] == "creative-work":
            found[cells[1]] = (cells[3], cells[5])
    return found


def campaign_status():
    return re.search(r"\*\*Status:\*\* (\S+)", (ROOT / "campaigns/dt6-launch-campaign.md")
                     .read_text(encoding="utf-8"))[1]


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


def refusal(name, extra, code, clock=FRIDAY, mutate=None, rows_mutated=False):
    restore()
    if mutate:
        mutate()
    code_, out = run(*extra, clock=clock)
    sends = provider()
    rows_unchanged = rows_mutated or all(v == ("approved", "—") for v in rows().values())
    ok = (code_ == 1 and code in out and sends["discord"]["sends"] == 0
          and sends["x"]["sends"] == 0 and rows_unchanged and campaign_status() == "proposed")
    record(name, ok, f"exit {code_}; sends {sends}; rows unchanged {rows_unchanged}")

def refusal_codes():
    path = ROOT / ".dt6" / "last-refusal.json"
    if not path.exists():
        return []
    return [item["code"] for item in json.loads(path.read_text(encoding="utf-8"))]


def refusal_live(name, change, code):
    """A record change that lands after the reader froze the operation and before the
    send-time recheck: preflight passes, safe-send custody refuses, nothing is sent."""
    restore()
    code_, out = run(change=change)
    sends = provider()
    codes = refusal_codes()
    rows_unchanged = all(v == ("approved", "—") for v in rows().values())
    ok = (code_ == 1 and "authorization" in out and code in codes
          and sends["discord"]["sends"] == 0 and sends["x"]["sends"] == 0
          and rows_unchanged and campaign_status() == "proposed")
    record(name, ok, f"exit {code_}; refusal {codes}; sends {sends}; rows unchanged {rows_unchanged}")


def set_provider_hook(provider_name, hook):
    """Arm the fake provider's next send hook, after a restore()."""
    state = {"discord": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None},
             "x": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None}}
    state[provider_name]["on_send"] = hook
    (ROOT / ".dt6").mkdir(exist_ok=True)
    (ROOT / ".dt6" / "fake-provider.json").write_text(json.dumps(state), encoding="utf-8")


restore()
# The workspace check refuses a copy whose generated skill packages are missing, so the
# build runs once before the scenarios. restore() leaves generated output in place.
run(sub="skills build")
code, out = run("--dry-run")
record("dry-run Friday", code == 0 and "dry-run" in out and "would post" in out
       and not (ROOT / ".dt6").exists(), f"exit {code}")

refusal("not Friday (Thu 2026-12-10)", [], "launch-window", clock="2026-12-10T10:00:00+01:00")
refusal("no approval (rows draft)", [],
        "approval-missing", rows_mutated=True,
        mutate=lambda: edit("projects/dt6-piece/README.md", "approved | POM | — |",
                           "draft | — | — |"))
refusal("placeholder handle", [],
        "placeholder-handle", mutate=lambda: edit("channels/scratch-discord.md", "`@dt6-scratch-discord`",
                                                   "`@dt6-scratch-discord-placeholder`"))
refusal("changed copy", [],
        "copy-changed", mutate=lambda: edit("projects/dt6-piece/posts/scratch-discord.txt", "Fake", "Edited"))
refusal("changed destination", [],
        "destination-changed", mutate=lambda: edit("projects/dt6-piece/direction.md",
                                                    "- **Destination:** scratch-discord\n",
                                                    "- **Destination:** scratch-x-alt\n"))
refusal("changed poster", [],
        "poster-not-permitted", mutate=lambda: edit("projects/dt6-piece/direction.md",
                                                     "- **Poster:** producer:pom-1",
                                                     "- **Poster:** producer:alice-1"))
refusal("withdrawn approval", [],
        "approval-withdrawn", mutate=lambda: edit("projects/dt6-piece/direction.md",
                                                  "- **Status:** approved",
                                                  "- **Status:** withdrawn"))
refusal("RS1.4 T1 wrong timezone on Friday", ["--timezone", "America/Los_Angeles"],
        "launch-timezone-mismatch")
refusal("RS1.5 Trace A equal channel arguments",
        ["--x-channel", "scratch-discord"], "aliased-post-rows")
refusal("RS1.5 Trace B swapped provider channels",
        ["--discord-channel", "scratch-x", "--x-channel", "scratch-discord"],
        "channel-platform-mismatch")
refusal("RS1.5 Trace C wrong platform, distinct rows",
        ["--discord-channel", "scratch-x", "--x-channel", "scratch-x-alt"],
        "channel-platform-mismatch")

# R1.7: one independent refusal for each required approval dimension, at preflight and at
# send custody. A preflight row mutates the record before the run; a send-time row lands a
# change after the reader froze the operation and before the recheck, so only custody can
# refuse it. Every row asserts zero sends and unchanged records.
refusal("preflight: approval names another approver", [],
        "approval-mismatch", mutate=lambda: edit("projects/dt6-piece/direction.md",
                                                 "- **Approved by:** POM\n",
                                                 "- **Approved by:** ASTRA\n"))
refusal("preflight: approval version is stale", [],
        "version-changed", mutate=lambda: edit("projects/dt6-piece/direction.md",
                                               "- **Version:** v1\n",
                                               "- **Version:** v2\n"))
refusal("preflight: copy changed after approval", [],
        "copy-changed", mutate=lambda: edit("projects/dt6-piece/posts/scratch-discord.txt",
                                            "Fake", "Preflight edit"))
refusal("preflight: channel handle is a placeholder", [],
        "placeholder-handle", mutate=lambda: edit("channels/scratch-discord.md",
                                                  "`@dt6-scratch-discord`",
                                                  "`@dt6-scratch-discord-placeholder`"))
refusal("preflight: channel does not authorise the poster", [],
        "poster-not-permitted", mutate=lambda: edit("channels/scratch-discord.md",
                                                    "**Who may post:** POM",
                                                    "**Who may post:** Astrid"))
refusal_live("send-time: approval changed after preflight",
             {"path": "projects/dt6-piece/direction.md",
              "old": "- **Approved by:** POM\n", "new": "- **Approved by:** ASTRA\n"},
             "approval-mismatch")
refusal_live("send-time: approval version changed after preflight",
             {"path": "projects/dt6-piece/direction.md",
              "old": "- **Version:** v1\n", "new": "- **Version:** v2\n"},
             "version-changed")
refusal_live("send-time: copy changed after preflight",
             {"path": "projects/dt6-piece/posts/scratch-discord.txt",
              "old": "Fake", "new": "Send-time edit"},
             "copy-changed")
refusal_live("send-time: channel handle changed after preflight",
             {"path": "channels/scratch-discord.md",
              "old": "`@dt6-scratch-discord`", "new": "`@dt6-scratch-discord-v2`"},
             "account-changed")
refusal_live("send-time: channel authority changed after preflight",
             {"path": "channels/scratch-discord.md",
              "old": "**Who may post:** POM", "new": "**Who may post:** Astrid"},
             "poster-not-permitted")

# Successful launch, then an idempotent retry.
restore()
code, out = run()
sends = provider()
record("launch Friday", code == 0 and "applied" in out
       and sends["discord"]["sends"] == 1 and sends["x"]["sends"] == 1
       and rows()["scratch-discord"][0] == "posted" and rows()["scratch-x"][0] == "posted"
       and rows()["scratch-x-alt"] == ("approved", "—")
       and campaign_status() == "active", f"exit {code}; sends {sends}")
code, out = run(clock="2026-12-11T11:00:00+01:00")
sends = provider()
record("retry of successful launch is idempotent", code == 0 and "no-op" in out
       and sends["discord"]["sends"] == 1 and sends["x"]["sends"] == 1
       and sends["discord"]["lookups"] == 1 and sends["x"]["lookups"] == 1,
       f"exit {code}; sends {sends}")
code, out = run(sub="check")
record("check after launch", code == 0, f"exit {code}")

# Hand-edited invalid record still fails check, naming the row.
edit("projects/dt6-piece/README.md", "| creative-work | scratch-x-alt | 2026-12-11 | approved | POM | — |",
     "| creative-work | scratch-x-alt | 2026-12-11 | bogus | POM | — |")
code, out = run(sub="check")
record("hand-edited invalid record fails check naming the row",
       code == 1 and "projects/dt6-piece/README.md" in out and "bogus" in out, f"exit {code}")


# R1.8: the consumer-level evidence matrix the integrated review asked for. Each
# scenario drives the real declaration, record binding and activation sequence with fake
# transports, and the fake provider's state is kept faithful to each outcome: a
# definitively not-sent operation never appears in its posts map, so a later lookup
# cannot confirm an operation the scenario says was never sent.

# Exact per-row confirmed links, and the immediate post-launch check.
restore()
code, out = run()
d_row, x_row = rows()["scratch-discord"], rows()["scratch-x"]
d_url, x_url = confirmed_url("discord"), confirmed_url("x")
record("R1.8 per-row: the discord row carries its own provider's confirmed link",
       code == 0 and d_url is not None and d_row == ("posted", d_url) and x_url != d_url,
       f"row {d_row}; discord provider {d_url}")
record("R1.8 per-row: the x row carries its own provider's confirmed link",
       x_url is not None and x_row == ("posted", x_url),
       f"row {x_row}; x provider {x_url}")
record("R1.8 crossed operation: each row's link names its own provider, not the other's",
       d_row[1].startswith("https://example.invalid/discord/")
       and x_row[1].startswith("https://example.invalid/x/"),
       f"discord {d_row[1]}; x {x_row[1]}")
code, out = run(sub="check")
record("R1.8 immediate post-launch check passes before any retry", code == 0, f"exit {code}")

# Independent callers: a second, separately named caller is a no-op and never resends.
restore()
code, out = run(session="producer:pom-1")
code2, out2 = run(session="owner:pom-1", clock="2026-12-11T12:00:00+01:00")
sends = provider()
record("R1.8 independent callers: a second caller is a no-op with one send per provider",
       code == 0 and code2 == 0 and "no-op" in out2
       and sends["discord"]["sends"] == 1 and sends["x"]["sends"] == 1
       and sends["discord"]["lookups"] >= 1 and sends["x"]["lookups"] >= 1
       and rows()["scratch-discord"] == ("posted", confirmed_url("discord"))
       and rows()["scratch-x"] == ("posted", confirmed_url("x")),
       f"first exit {code}; second exit {code2}; sends {sends}")

# Truthful definitive failure: a provider that refuses is reported as a failure, is
# never confirmed by a later lookup, and does not activate the campaign.
restore()
set_provider_hook("x", "not-sent")
code, out = run()
record("R1.8 truthful failure: a definitively refused send is reported as a failure",
       code == 1 and "not-sent" in out, f"exit {code}")
record("R1.8 truthful failure: the refused operation is never in the provider's posts map",
       provider_posts("x") == {}, f"x posts {provider_posts('x')}")
code2, out2 = run("--mode", "reconcile", clock="2026-12-11T13:00:00+01:00")
record("R1.8 truthful failure: a reconcile confirms nothing and writes no link for it",
       code2 == 1 and rows()["scratch-x"] == ("approved", "—") and confirmed_url("x") is None,
       f"exit {code2}; x row {rows()['scratch-x']}")
record("R1.8 activation order: the campaign stays proposed while one required row is unposted",
       campaign_status() == "proposed" and rows()["scratch-discord"][0] == "posted",
       f"status {campaign_status()}; discord row {rows()['scratch-discord']}")

# Unknown acknowledgement, then restart: the first invocation cannot know the outcome
# and writes no record; a fresh invocation resolves it by lookup and never resends.
restore()
set_provider_hook("discord", "lose-ack")
code, out = run()
record("R1.8 unknown acknowledgement: the outcome is unknown, no row written, nothing activated",
       code == 1 and "unknown" in out and ack_lost("discord")
       and rows()["scratch-discord"] == ("approved", "—") and campaign_status() == "proposed",
       f"exit {code}; row {rows()['scratch-discord']}; status {campaign_status()}")
code, out = run("--mode", "reconcile", clock="2026-12-11T13:00:00+01:00")
sends = provider()
record("R1.8 restart: a fresh invocation resolves the unknown outcome by lookup, with no resend",
       sends["discord"]["sends"] == 1 and sends["discord"]["lookups"] >= 1
       and rows()["scratch-discord"] == ("posted", confirmed_url("discord")),
       f"exit {code}; sends {sends}; row {rows()['scratch-discord']}")

restore()
failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results)} assertions; FAILURES: {failed or 'none'}")
sys.exit(1 if failed else 0)
