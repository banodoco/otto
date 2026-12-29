# Two wakes, one bounded CLI turn

On a Linux host with Python 3.11+, run the following twice from the repository root.
Use the same private state directory for both invocations.

    python3 examples/codex-dispatch/dispatch.py --state-dir /tmp/otto-example-$UID

The offline fixture submits a schedule slot, a comment pointer and a duplicate
comment. Inspect one turn ID, two distinct fixture obligations and a successful
receipt. The second process reads them back without dispatching. Only synthetic
evidence settles these events. A command returning zero never proves a real
board update or discharges a timer. The example uses a local SQLite queue. Real
watchers must authenticate comment origin and permissions, enforce the active
role generation, and verify each effect independently before settlement.
An unknown attempt requires reconciliation before reuse.

## Optional read-only Codex transport check

Use a dedicated private HOME (including a private .codex directory, both mode
0700) outside the checkout with an existing ChatGPT login. Use a trusted native
codex executable, not a package manager shim. Check your installation's exact
version line. Preparing a manifest hashes the file without running it.

    python3 examples/codex-dispatch/dispatch.py --prepare \
      --binary "$BINARY" --version-line "$VERSION"

Review the rendered manifest and verify the artifact against the trusted
release independently. The final JSON line contains the two pins. A live run
uses the subscription, a temporary empty Git repository and one ephemeral turn.

    python3 examples/codex-dispatch/dispatch.py --live \
      --profile-home "$PRIVATE_HOME" --state-dir "$PRIVATE_STATE" \
      --binary "$BINARY" --version-line "$VERSION" --model "$MODEL" --effort high \
      --artifact-sha256 "$ARTIFACT" --manifest-sha256 "$MANIFEST"

The template expects JSONL agent messages with phase final_answer followed by
turn.completed. Missing phase or missing completion yields an uncertain result.
Use only a compatible version. Check the real pinned CLI before enrolling a host.
See [local executor profiles](../../docs/local-cli-executors.md) for installing
this pack or adding another CLI. Only the transport and recipe belong to CE-2.
Long-lived role admission, clock and GitHub consumers belong to P4.

## Process ownership

The runner uses a private child subreaper per bounded command on Linux. For
other finite jobs the wrapper is available as
`python3 -m otto.executor_process --timeout 900 -- command args`.
It captures bounded output and terminates descendants on completion. Do not
wrap a service or an intentional background launch. A host whose PID 1 already
has orphaned zombies needs a reaping init at the next controlled replacement.
The wrapper cannot reap another process's children.

### Routing this pack

Choose an opt-in route with read_only set to true and an explicit effort
listed in the manifest (for example high). Set its model-allocation rail
to transport cli, executor codex, a qualified model such as
openai/gpt-6.3-astra and billing codex-subscription. Choose a model and
effort supported by the actual account. Configure the matching private host
profile. Confirm the dry-run reports "would run pinned CLI executor".
Changing a global default or relying on PATH alone selects a different path.

A completed read-only transport does not redeem a write-requiring appointment.
Use it for bounded read-only work. The separate role controller must still
verify custody and each intended effect. The optional JSON event selectors
and usage mapping are proposed additions to CE-1 for contract review. No
review stop, upstream login setup or host rollout is implied by these tests.
