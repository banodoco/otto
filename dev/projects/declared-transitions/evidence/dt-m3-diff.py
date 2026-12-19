"""DT-M3 reduction: DT-M2's §3-§4 difference report from the raw comparison JSON.

Read-only: reads one JSON file, writes nothing. Run on the current-pin
comparison (dt-m3-comparison.json) and on DT-M2's (dt-m2-results.json) to check
the method reproduces DT-M2's own 26-difference shape.

Usage: python3 dt-m3-diff.py <comparison.json>
"""
import json, sys, collections

# Retired buckets whose progress text is a closed line (dt-m1-inventory.classify).
CLOSED = {
    "merged-tool-base", "merged-tool-with-also", "other-closed-[x]",
    "legacy-hand-closed-commit", "carried-closed-merged", "carried-closed-landed",
    "review-verdict-closed", "record-correction", "proof-only", "landed-only",
    "legacy-review-overlimit", "continuation-38-closed-segment",
}
PLAN_GATE = ("requires an active authorized plan", "is not recorded for role")


def first_fact(refusals):
    """DT-M2 §4 first-fact category from a card's refusal lines (in reader order)."""
    joined = " ".join(refusals).lower()
    if "is not recorded for role" in joined:
        return "The plan records no session for the role"
    if "requires an active authorized plan" in joined:
        return "The plan is not active"
    if "credentials unavailable" in joined:
        return "A recorded board link does not resolve"
    if "cross-plan dependency" in joined:
        return "A cross-plan dependency is not satisfied"
    if "unmerged dependencies" in joined:
        return "The card has dependencies that are not merged"
    if "claim an open non-review task card" in joined:
        return "The card is not an open card"
    return "other"


def main(path):
    d = json.load(open(path))
    cards, plans = d["cards"], d["plans"]
    out = []
    out.append(f"checkout `{d['checkout']}` — {len(cards)} cards compared, "
               f"{sum(1 for p in plans.values() if 'rows' in p)} plans read, "
               f"{sum(1 for p in plans.values() if 'error' in p)} plans with a context error.")
    v = collections.Counter(c["verdict"] for c in cards)
    out.append(f"\nVerdicts: {dict(v)}.")

    out.append("\n### First fact that refuses the claim (DT-M2 §4 form)\n")
    out.append("| First fact | Cards |\n| --- | --- |")
    for f, n in collections.Counter(first_fact(c["refusals"]) for c in cards).most_common():
        out.append(f"| {f} | {n} |")

    # §3 closed state: only cards whose first refusal is not a plan/role gate are compared.
    agree = differ = 0
    diffs = collections.Counter()
    for c in cards:
        first = c["refusals"][0] if c["refusals"] else ""
        if any(g in first for g in PLAN_GATE):
            continue
        if "claim an open non-review task card" not in first:
            continue  # refused on a later fact; the closed read is not the refusing fact
        if c["retired"] in CLOSED:
            agree += 1
        else:
            differ += 1
            diffs[c["retired"]] += 1
    out.append(f"\n### Closed state (DT-M2 §3 form) over the {agree + differ} compared cards\n")
    out.append(f"**agree {agree}**, **differ {differ}**.\n")
    out.append("| Retired shape of a difference | Cards |\n| --- | --- |")
    for b, n in diffs.most_common():
        out.append(f"| `{b}` | {n} |")
    return "\n".join(out)


if __name__ == "__main__":
    print(main(sys.argv[1]))
