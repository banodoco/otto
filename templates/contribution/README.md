# Contribution form resources

These are the three generic PR forms selected for the contribution interface. Reuse the workspace's existing issue Intake and triage unchanged. The existing root agent pointer and installed guidance reader already locate the workspace and authority; do not add another front door.

| Resource | Route | Proposed repository destination through accepted setup |
| --- | --- | --- |
| [project-scope.md](project-scope.md) | Scope/catalog decision | `.github/PULL_REQUEST_TEMPLATE/project-scope.md` |
| [implementation-review.md](implementation-review.md) | Exact implementation evidence review | `.github/PULL_REQUEST_TEMPLATE/implementation-review.md` |
| [project-completion.md](project-completion.md) | Independent integrated evidence review | `.github/PULL_REQUEST_TEMPLATE/project-completion.md` |

[chunk-check.md](chunk-check.md) is not a fourth route. It is the one-page rubric a chunk answers before admission, so work is judged against the same six questions wherever it routes; it gets no `.github/PULL_REQUEST_TEMPLATE/` destination of its own.

[adaptation.md](adaptation.md) is the fourth form, and it is not an organisation route: it is the record a pack adaptation or pin bump carries, judged by the two `pr` checks (`packs-isolation`, `adapt-facts`) over the PR's own tracked provenance shard and Semantic PR document, so it takes no `.github/PULL_REQUEST_TEMPLATE/` destination either.

These are packaged content, not a project template manifest or installer. The existing foundation preview/apply/result owner selects/places resources and preserves authored local forms, fields, labels and destinations; CA-4 owns repository wiring, not these form bodies. Availability does not activate automation or change live settings. Keep claim and product-specific review forms local; do not replace the issue vocabulary or add a competing intake.

Replace placeholder fields with actual identity from the workspace's canonical declarations; do not infer a record from a path prefix or hardcode a workspace label, release branch, product tuple or repo. The exact `Project:` and `Review request:` lines identify the proposed review route, not authority. If a local review interface is unavailable, route manually to the authorized reviewer and report the missing setup. Use Otto's inherited merge workstream (`otto:workstreams/merge`, intake and review requests).
