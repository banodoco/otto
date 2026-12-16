# Examples

Copy-paste starting points for the OMP issue extension (`adapters/omp`). None of
them spend a turn on their own: attaching binds an issue and captures a baseline,
and delivery only starts once `/issue watch` runs.

Full setup, config schema and behaviour: [`adapters/omp/README.md`](../adapters/omp/README.md).

## 1. Local, one person, no server

```bash
export OMP_ISSUE_HOME=/tmp/omp-issue-demo
omp -e "$PWD/adapters/omp/index.ts"
# in the session:
#   /issue attach owner/repo#42
#   /issue watch comments --from alice
#   /issue status
```

## 2. Automation file (no typing in the session)

[`omp-issue-config.json`](omp-issue-config.json) is a config v1 you can point the
extension at before launch. Attaching does not watch; `mode` selects delivery.

```bash
export OMP_ISSUE_CONFIG="$PWD/examples/omp-issue-config.json"
omp -e "$PWD/adapters/omp/index.ts"
```

## 3. Hosted hub (optional)

Same extension, transport `hub`: it long-polls the existing `server/`/`worker/`
API instead of `gh`. Set `ISSUECHAN_URL`/`API_KEY` first (see the root README),
then use `{"transport":"hub","mode":"bot"}`. Details:
[`adapters/omp/hub/README.md`](../adapters/omp/hub/README.md).

## 4. Astrid Dev board through Otto

Turn a structured board assignment into a config, validate it, then hand a
session to OMP. `emit`/`check` never launch anything.

```bash
node adapters/omp/otto/launch.mjs emit examples/otto-assignment.json > /tmp/otto-config.json
node adapters/omp/otto/launch.mjs check /tmp/otto-config.json      # prints "ok"
export OMP_ISSUE_HOME=/tmp/otto-state
node adapters/omp/otto/launch.mjs run /tmp/otto-config.json        # tail -f /tmp/otto-state/otto/events.jsonl
```

The launcher writes the config and execs OMP; `--dry-run` prints both without
touching anything:

```bash
node integrations/astrid/launch.mjs --board owner/repo#42 --name manager \
  --mode board --transport otto --trusted alice \
  --python /usr/bin/python3 --otto-path /opt/otto --workspace /opt/ws \
  --run release-17-plan-145 --session manager --dry-run
```

See [`adapters/omp/otto/README.md`](../adapters/omp/otto/README.md) for the
transport, [`integrations/otto/README.md`](../integrations/otto/README.md) for the
Otto rules it preserves, and [`integrations/astrid/README.md`](../integrations/astrid/README.md)
for the machine install/doctor.
