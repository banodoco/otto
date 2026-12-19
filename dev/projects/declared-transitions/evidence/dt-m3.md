# DT-M3 — shadow comparison (fleet run, WIP)

**Task:** DT-M3 in [tasks.md](../tasks.md), GO re-issued on fleet host
`i-0dca88d476ef46dfc` ([#131, 7867584964](https://github.com/banodoco/otto/issues/131#issuecomment-7867584964),
superseding the Mac GO [#131, 7810227486](https://github.com/banodoco/otto/issues/131#issuecomment-7810227486)).
Read-only: no record is written, no pin changes, no live send, no credential.

**Status: WIP.** This records a **completed read-only run** of DT-M2's comparison script and its
raw output. The old-vs-new interpretation (zero unexplained differences) is the next step and is
**not** claimed here.

## 1. Exact inputs

| Item | Value |
| --- | --- |
| Comparison script | `dev/projects/declared-transitions/evidence/dt-m2-compare.py` (DT-M2's script, unmodified) |
| Records (workspace) | `banodoco/astrid-dev` at the pin `1ae0e9b4db8706790f241f915c134cff994cc45d` |
| DT-5 trial side overlaid | `otto.toml`, `scripts/otto_dev.py`, `transitions/*.toml` from trial commit `b1ac3fe1d30c89f0ddbdfa8213ab96145c9bf5bc` (branch `dt-5-trial-b1ac3fe`) |
| Otto | `banodoco_otto-0.5.0-py3-none-any.whl`, SHA-256 `2705a77bb3288f50f58ba4065fecd44bcf1e51614d93ca3749691cecc040bfc6` (content-equivalent host build; DT-M2/DT-5 named `f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d`) |
| Interpreter | Python 3.12.3 |

The three overlaid trial files reproduce R1.4's pinned content digests exactly
(`otto.toml` `cddaff9f724c7a5d`, `scripts/otto_dev.py` `c709a484115dd6d5`,
`transitions/task-accept.toml` `1c14cf4493a24100`), so the overlay is the proved DT-5 artifact.

## 2. Reproduction

```
git -C <astrid-dev> worktree add --detach <ws> 1ae0e9b4
cd <ws> && git checkout b1ac3fe1 -- otto.toml scripts/otto_dev.py transitions/
ASTRID_DEV_REPOSITORY=banodoco/astrid-dev <otto-0.5.0-venv>/bin/python \
  dev/projects/declared-transitions/evidence/dt-m2-compare.py <ws> comparison.json
```

## 3. Result

Run wall time **292.9 s** (completed, exit 0). Raw output: [dt-m3-comparison.json](dt-m3-comparison.json)
(checkout `1ae0e9b4`, sha256 `a680613af38feff0…`).

```
cards compared: 1225 | by verdict: {'refused': 1225}
plans read: 54 | plans with a context error: 85
inventory exit: 0
```

The declared reader refuses all 1225 cards (expected: DT-M2 §4 — "the declared command reports one
refusal per card", the bulk being "not an open card"). The 85 plan context errors mirror DT-M2's
"84 plans the DT-5 reader cannot read". Retired buckets observed: `merged-tool-base` 436,
`legacy-hand-closed-commit` 212, `recorded-hold` 147, `open-note` 93, `unclaimed-bare` 92,
`other-closed-[x]` 87, `other-open` 28, `held-by-holder` 26.

## 4. Not yet done (next step)

- The **old-vs-new difference report** (DT-M2 §3–§4 form: closed / holder / dependency / next
  action, agree and differ counts, every difference dispositioned). The raw per-card
  `verdict` + `refusals` + `retired` are in the JSON; the reduction is not claimed.
- **Cards in flight** listed and shown to close or resume.
- **One revert rehearsed** on a scratch copy.

No record was edited by hand. Signed: transitions-dispatch-orchestrator
