# Programmatic dispatch development evidence

[Project](plan.md) · [Task rows](tasks.md) · [Draft implementation](https://github.com/banodoco/otto/pull/304)

## PD-1

Seven binding tests cover the original request, actual allocation, missing or wrong launch receipts, changed card or source, and refusal to convert a resume into another start. All passed. After rehearsing the join with TD-3 we used the admission API's existing exact replay path. The launch adapter refuses a fresh request before it can create an intent. The revised binding and worker suites passed together, 17 tests. Git's merge rehearsal against TD-3 project head `c6c5241` was clean. That checks textual integration only.

## PD-2

Eleven Git workspace tests passed with temporary repositories. They cover clean checkout ancestry, changes hidden by renames or later commits, branch movement before and during tests, proof environment separation and explicit preservation before cleanup. The local mirror is a trusted host input.

## PD-3

Ten worker and seven review cases passed. The two-project fixture uses the same local task ID in both projects. A delayed job waits until its sibling delivers proof. A second parent cannot obtain the same take. The CLI test holds a real subprocess until launch readback. The native test exercises the parent protocol with a test callback. No model provider is involved.

A repeated two-project run exposed a macOS SQLite lock error. Serializing writes alone did not resolve it. Using a local WAL journal passed ten consecutive two-project race runs. Review fixtures use an existing budget ledger and disposable records. HOLD alone grants no permission, and a linked repair only enters the ordinary preview after its prerequisites clear.

## PD-4

The [adoption guide](https://github.com/banodoco/otto/blob/d427efbe7764f786b8224f6eb7f159d77389af95/docs/programmatic-dispatch.md) records the adapter boundaries and how to migrate one project at a time. The development workspace passed source and pinned checks. A local wheel rehearsal imported all four modules. The 35 focused tests passed together before the admission replay refactor, then all 17 affected tests passed again on the refactor.

These are isolated development results. They establish neither a live rollout nor authorization to change consumer pins. Track hosted results on the draft PR.
