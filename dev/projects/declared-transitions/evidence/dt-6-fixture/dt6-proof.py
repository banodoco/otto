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


def run(*extra, clock=FRIDAY, sub="transition campaign-launch", change=None, session=None):
    env = dict(os.environ, DT6_TRANSPORT="fake", DT6_CLOCK=clock)
    if change:
        env["DT6_CHANGE"] = json.dumps(change)
    argv = list(ARGS) if sub.startswith("transition") else []
    if session:
        argv[argv.index("--session") + 1] = session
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


def provider_posts(name):
    """The posts the fake provider itself recorded, as {operation_id: attempt_id}."""
    path = ROOT / ".dt6" / "fake-provider.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))[name]["posts"]


def link(channel):
    """One Posts row's Link cell; `rows()` reads each row as (Status, Link)."""
    return rows()[channel][1]


def operation_of(url):
    """The operation id a fake confirmation URL names."""
    return url.rsplit("/", 1)[-1]


def confirmed(channel, name):
    """The row is posted, carries the confirmed link for its **own** operation, and the
    provider's own record names that same operation."""
    return (rows()[channel][0] == "posted"
            and link(channel).startswith(f"https://example.invalid/{name}/")
            and operation_of(link(channel)) in provider_posts(name))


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


def set_hook(provider_name, hook):
    def mutate():
        state = {"discord": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None},
                 "x": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None}}
        state[provider_name]["on_send"] = hook
        (ROOT / ".dt6").mkdir(exist_ok=True)
        (ROOT / ".dt6" / "fake-provider.json").write_text(json.dumps(state), encoding="utf-8")
    return mutate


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

# R1.8: the Marketing evidence matrix. Six named scenarios, each asserting the fake
# provider's own recorded state beside the outcome, so no case can pass on a receipt the
# provider never produced. Cases (c), (d) and (f) drive the send hooks: the provider
# refuses the post, or accepts it and loses the acknowledgement.

# (a) Per-row links: each required send records its own confirmed link on its own row.
restore()
code, out = run()
discord_link, x_link = link("scratch-discord"), link("scratch-x")
record("R1.8 (a) per-row links: each required send confirms its own row",
       code == 0 and "applied" in out
       and confirmed("scratch-discord", "discord") and confirmed("scratch-x", "x")
       and discord_link != x_link
       and rows()["scratch-x-alt"] == ("approved", "—")
       and provider()["discord"]["sends"] == 1 and provider()["x"]["sends"] == 1,
       f"exit {code}; discord {discord_link}; x {x_link}")

# (b) The immediate post-launch check: green with no retry in between, and the refreshed
# views carrying the two links the launch just recorded.
code, out = run(sub="check")
calendar = (ROOT / "views/calendar.md").read_text(encoding="utf-8")
posted = "2026-12-11 posted — Creative work"
record("R1.8 (b) immediate post-launch check: green, views carry both links",
       code == 0 and discord_link in calendar and x_link in calendar
       and posted in (ROOT / "channels/scratch-discord.md").read_text(encoding="utf-8")
       and posted in (ROOT / "channels/scratch-x.md").read_text(encoding="utf-8"),
       f"exit {code}")

# (c) Truthful failure: the provider refuses the X send, so the run is reported as a
# failure and nothing is recorded as sent — the row keeps no link, the campaign stays
# proposed, and the provider's own state holds the attempt and no post.
restore()
set_hook("x", "not-sent")()
code, out = run()
record("R1.8 (c) truthful failure: refusal reported and nothing recorded as sent",
       code == 1 and "not-sent" in out
       and confirmed("scratch-discord", "discord")
       and rows()["scratch-x"] == ("approved", "—")
       and provider_posts("x") == {}
       and campaign_status() == "proposed",
       f"exit {code}; x sends {provider()['x']['sends']}; x posts {provider_posts('x')}; "
       f"campaign {campaign_status()}")

# (d) Restart: the provider accepted the X post and the acknowledgement was lost, so the
# run fails with the outcome unknown and nothing is recorded. A fresh invocation
# reconciles that attempt by lookup instead of resending it.
restore()
set_hook("x", "lose-ack")()
code, out = run()
record("R1.8 (d) restart: the interrupted attempt is unknown, not recorded as sent",
       code == 1 and "unknown" in out
       and rows()["scratch-x"] == ("approved", "—")
       and provider()["x"]["sends"] == 1 and len(provider_posts("x")) == 1
       and campaign_status() == "proposed",
       f"exit {code}; x sends {provider()['x']['sends']}; x posts {provider_posts('x')}")
code, out = run(clock="2026-12-11T10:30:00+01:00")
record("R1.8 (d) restart: a fresh invocation reconciles instead of resending",
       code == 0 and provider()["discord"]["sends"] == 1 and provider()["x"]["sends"] == 1
       and provider()["discord"]["lookups"] == 1 and provider()["x"]["lookups"] == 1
       and confirmed("scratch-x", "x") and campaign_status() == "active",
       f"exit {code}; sends/lookups {provider()}")
code, out = run(sub="check")
record("R1.8 (d) restart: check is green once the reconciliation is recorded",
       code == 0, f"exit {code}")

# (e) Independent callers: a second caller with its own actor identity cannot send again,
# and it records the first caller's confirmed result rather than a second one.
restore()
code_a, _ = run(session="producer:pom-1")
first = (link("scratch-discord"), link("scratch-x"))
code_b, _ = run(session="owner:pom-1", clock="2026-12-11T11:00:00+01:00")
sent = provider()
record("R1.8 (e) independent callers: the second caller cannot send again",
       code_a == 0 and code_b == 0
       and sent["discord"]["sends"] == 1 and sent["x"]["sends"] == 1
       and sent["discord"]["lookups"] == 1 and sent["x"]["lookups"] == 1,
       f"exit {code_a}/{code_b}; sends {sent}")
second = (link("scratch-discord"), link("scratch-x"))
record("R1.8 (e) independent callers: the second caller sees the first's confirmed result",
       second == first
       and confirmed("scratch-discord", "discord") and confirmed("scratch-x", "x"),
       f"{first} -> {second}")

# (f) Activation order: the campaign is activated only once every required send is
# confirmed. With the X send truthfully refused, activation is withheld, and a reconcile
# of that state refuses rather than inventing the missing confirmation.
restore()
set_hook("x", "not-sent")()
code, out = run()
record("R1.8 (f) activation order: one unconfirmed send withholds activation",
       code == 1 and confirmed("scratch-discord", "discord")
       and rows()["scratch-x"] == ("approved", "—") and campaign_status() == "proposed",
       f"exit {code}; campaign {campaign_status()}")
code, out = run("--mode", "reconcile", clock="2026-12-12T10:00:00+01:00")
record("R1.8 (f) activation order: reconcile never invents the missing confirmation",
       code == 1 and "pending" in out
       and provider()["x"]["sends"] == 1 and provider_posts("x") == {}
       and rows()["scratch-x"] == ("approved", "—") and campaign_status() == "proposed",
       f"exit {code}; campaign {campaign_status()}; x {provider()['x']}")

restore()
failed = [name for name, ok, _ in results if not ok]
print(f"\n{len(results)} assertions; FAILURES: {failed or 'none'}")
sys.exit(1 if failed else 0)
