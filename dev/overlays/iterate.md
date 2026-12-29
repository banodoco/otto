## Otto development iteration

Use the [development environment](workspace:otto-dev:shared/workstreams/prepare-a-development-environment) for the agreed base and proof target. Identify the observable behavior before and after the change. Regenerate derived files using the workspace commands and inspect `git diff` and `git status --short` for unexpected changes. Include the failure path in focused proof, separate follow-ups from required fixes, and preserve remaining failures. Hand off the exact diff, head, test results and outstanding claims. Use [landing](workspace:otto-dev:shared/workstreams/land) only within the assigned authority.

## Live loops

For the loop template, match the standing task in rounds.md to tasks.md. Record the baseline, method and stop rule before the first change. Reproduce one scenario, make a bounded change and repeat the same observation. Record the question, change, result, evidence, limits and next decision in the round. Stop at the agreed condition or budget. The [loop manager](workspace:otto-dev:roles/manager/live-loop) decides which unresolved case to pursue within the grant.
