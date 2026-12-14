---
description: Read GitHub and watch a pull request's checks on the one shared token.
---

# GitHub requests

Every session on a machine reads GitHub with the same token. A poll built from
per-check requests (`gh pr checks --watch`, `gh pr view`, `gh run view`) drains
the shared REST core quota, and a run that exhausts it stops working for every
other session on the account. Read through `otto gh`, which is built to stay
cheap; use a bare `gh` command only for a single, one-off look.

## Read once

`otto gh read <endpoint>` is `gh api` for reads. It sends the ETag of the last
response for that exact endpoint, so GitHub answers `304 Not Modified`, which
does not count against the rate limit, and the cached body is returned. Entries
live under `${XDG_CACHE_HOME:-~/.cache}/otto/gh-etag`; `OTTO_GH_CACHE=0` turns
the cache off. Never run `gh api` inside a loop.

```sh
otto gh read '/repos/banodoco/otto/issues/72/comments?per_page=100'
```

## Watch a pull request's checks

`otto gh checks <owner/name> <number>` is one batched request for the whole
rollup: the head commit, the state (`success`, `failure` or `pending`), the
check count and the failing check names. `--watch` polls until the checks finish
or `--timeout` (1800 seconds) elapses; `--interval` (60 seconds) is the minimum
gap between polls, and a poll that reports the rate limit exhausted waits for
the reported reset instead. One request per poll, never one per check.

```sh
otto gh checks banodoco/otto 123            # one request: the current rollup
otto gh checks banodoco/otto 123 --watch    # bounded polling until it finishes
otto gh checks banodoco/otto 123 --json     # the rollup as JSON
```

The exit status is 0 for success, 1 for failure and 3 when the checks are still
pending at the timeout, so a caller reads the result without parsing the line.
