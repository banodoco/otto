# OMP issue receiver

Use one GitHub issue as the home of a running oh-my-pi session. Choose a [local watch](adapters/omp/README.md), a [hosted subscription](adapters/omp/hub/README.md) or an [addressed Otto board](adapters/omp/otto/README.md). Only the board transport uses Otto's mailbox rules. A wake is a pointer to a comment. Task authority still comes from the current assignment and holder record.

This optional integration runs from a source checkout. It is separate from the Python distribution. Keep the checkout available while using the launcher. Versions tested with local GitHub and model fixtures are OMP 17.4.0 and 19.6.1. The separate Otto controller still requires 17.4.0.

## Attach to an issue

With authenticated `gh` and OMP, from this directory run `omp -e "$PWD/adapters/omp/index.ts"`. In the new session use `/issue attach owner/repo#42`, `/issue trust alice`, then `/issue watch comments --from alice` (or `--to chairman` to admit only comments whose Otto envelope addresses that name). Check `/issue status` or stop with `/issue detach`. Local mode reads one `since`-windowed comments page per poll, fetches events only for `label`/`all`, and diffs by id. Large fleets should share reads.

## Use an assigned Astrid Dev board

Set `OTTO_ROOT` to an absolute, trusted Otto source checkout containing this integration. Use a separate interpreter for the watcher and leave the Astrid Dev pin in place. From this directory use Node 24 and run the [installer and doctor](integrations/astrid/README.md).

```bash
bash integrations/astrid/install.sh --dry-run
bash integrations/astrid/install.sh
bash integrations/astrid/doctor.sh
```

From the accepted assignment supply the board URL, run, mailbox session, trusted login and absolute paths. Use a private, persistent state directory per assignment. Set the watcher workspace to the directory holding the board's otto.toml.

```bash
"$HOME/.local/bin/omp-issue" --board "$BOARD" --name manager \
  --transport otto --mode board --trusted "$TRUSTED" \
  --run "$RUN" --session "$MAILBOX" --home "$STATE" \
  --python "$WATCHER_PYTHON" --otto-path "$OTTO_ROOT" --workspace "$WORKSPACE" \
  --ready "$STATE/ready.json" --dry-run
```

Remove `--dry-run` to start the assigned session. Confirm readiness and liveness. A trusted addressed REQUEST should produce one turn with the event URL. Check native evidence before retrying an ambiguous send. Resume with the same OMP session and state directory. A normalized JSON receipt with `board` and `name` can replace those two arguments via `--claim`. The default mode is off. Installing, attaching and watching each leave task dispatch under the existing manager's control.

## Offline checks

Run from this directory with Node 24, a disposable home and no live credentials. Set `OTTO_TEST_ASTRID_DEV` to an Astrid Dev checkout, `OTTO_TEST_PIN_PYTHON` to its venv interpreter with the pinned Otto installed, and `OTTO_TEST_PYTHON` to a separate Python 3.11+ interpreter. The watcher defaults to the enclosing Otto checkout. Set `OMP_BIN` to the absolute OMP executable for each version.

```bash
node --test --test-concurrency=2 adapters/omp/test/*.test.mjs adapters/omp/hub/*.test.mjs integrations/*/*.test.mjs tests/astrid-otto/*.test.mjs
node --test --test-concurrency=1 tests/omp-e2e/*.test.mjs
node --test --test-concurrency=1 tests/receiver-e2e/*.test.mjs
```

Skipped cases indicate missing proof. See the [acceptance contract](OMP-SPEC.md), [host checks](tests/omp-e2e/README.md) and [signed receiver checks](tests/receiver-e2e/README.md). No live cloud deployment is implied.

## Source and license

The [MIT license](LICENSE) from [iamwrm/issue-channel at 4f1acd5](https://github.com/iamwrm/issue-channel/tree/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62) accompanies this adaptation. The two files under `core/` and two under `server/` come unchanged from that revision. The upstream [hosted deployment instructions](https://github.com/iamwrm/issue-channel/blob/4f1acd552d6be32dc7891b7d6ed3bdce29f9ec62/README.md) describe the separate hosted service.
