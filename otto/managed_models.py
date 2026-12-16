"""Read workspace-owned managed defaults. A request never proves a model ran."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import tomllib

ROLES = ("N", "X", "S", "completion_reviewer")


def _name(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]*", value)


def load_profile(workspace, name=None):
    """Select a profile for a new managed run. Never rebind an existing holder."""
    config = tomllib.loads((Path(workspace) / "managed-models.toml").read_text(encoding="utf-8"))
    if set(config) != {"default", "profiles"} or not isinstance(config["profiles"], dict):
        raise ValueError("expected default and profiles")
    selected = config["default"] if name is None else name
    if not _name(selected) or selected not in config["profiles"]:
        raise ValueError("unknown managed model profile")
    profile = config["profiles"][selected]
    if not isinstance(profile, dict) or set(profile) != {*ROLES, "helper", "delegate_most"}:
        raise ValueError("expected N, X, S, completion_reviewer, helper and delegate_most")
    if profile["helper"] != "N" or profile["delegate_most"] != ["X", "S"]:
        raise ValueError("delegate most X and S work to the N route")
    for role in ROLES:
        entry = profile[role]
        if (not isinstance(entry, dict) or set(entry) != {"provider", "model", "effort", "transport"}
                or not all(_name(value) for value in entry.values())
                or entry["transport"] not in ("cli", "native")):
            raise ValueError(f"invalid managed model binding for {role}")
    return {"name": selected, **profile}


def assignment(profile, *, kind, route):
    """Reviews have their own identity even when evidence collection is N."""
    if kind in {"trial", "lead"}:
        return None
    if kind == "review":
        return {"role": "completion_reviewer", **profile["completion_reviewer"],
                "independent": True, "read_only": True}
    if kind != "worker" or route not in ("N", "X", "S"):
        raise ValueError("expected a managed worker route or a separate review")
    result = {"role": route, **profile[route]}
    if route in profile["delegate_most"]:
        result["helper"] = dict(profile[profile["helper"]])
    return result


def instructions(binding):
    if not binding:
        raise ValueError("this row has no model assignment")
    request = (f"Requested model: {binding['provider']} / {binding['model']} "
               f"(effort {binding['effort']}). Verify availability before reserving. "
               "Hold mismatches and report the model actually observed.")
    if binding["role"] == "completion_reviewer":
        return request + " Use a fresh independent read-only session. Own the verdict."
    if "helper" in binding:
        helper = binding["helper"]
        request += (f" Delegate most implementation, research and checks to {helper['model']} "
                    f"via {helper['provider']} on N. Bound each subtask and its proof. "
                    "Keep hard decisions, integration and verification with the parent. "
                    "Report unavailable helpers to the supervisor.")
    return request


def permit_fragment(profile):
    """Astrid resolves this selector locally. Avoid exporting a redefined profile."""
    expected = {
        "N": ("modal-deepseek", "deepseek-ai/DeepSeek-V4.1-Flash-1214", "default", "cli"),
        "X": ("modal-glm", "GLM-5.4", "default", "native"),
        "S": ("codex", "gpt-6.3-astra", "high", "native"),
    }
    expected["completion_reviewer"] = expected["S"]
    fields = ("provider", "model", "effort", "transport")
    if profile["name"] != "modal-v1" or any(
        tuple(profile[role][key] for key in fields) != expected[role] for role in ROLES
    ):
        raise ValueError("the Astrid profile selector requires the complete modal-v1 profile")
    return {"managed_profile": profile["name"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="workspace directory")
    parser.add_argument("--profile", help="explicitly selected profile for a new run")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--role", choices=ROLES)
    output.add_argument("--permit-fragment", action="store_true",
                        help="managed profile selector for Astrid, never a complete permit")
    args = parser.parse_args()
    try:
        profile = load_profile(args.root, args.profile)
        if args.permit_fragment:
            result = permit_fragment(profile)
        elif args.role:
            kind = "review" if args.role == "completion_reviewer" else "worker"
            binding = assignment(profile, kind=kind, route=args.role)
            result = {"requested": binding, "instructions": instructions(binding)}
        else:
            result = profile
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
