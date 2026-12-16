# DT-7 evidence — publish and adopt: released-wheel verification and consumer smokes

**Task:** DT-7, publish and adopt (records PR, dispatcher evidence per GO
#131/7738421971, GO-02 #131/7741207486 and GO-03 #131/7754061884). Tier:
Ember evidence work, run on the current route. No consumer pin changes; the
owner lands both consumer pins as a separate step. Nothing written to
Astrid; all consumer runs were in disposable copies with fake transports.

## Part one — published identity verified

- Released wheel: `banodoco_otto-0.5.0-py3-none-any.whl`, recorded SHA-256
  `9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4`, built
  from annotated tag `v0.5.0` at commit
  `31249c4d46c88c55825c4fba2be005d4b02bbcd2` (tree
  `287113498a9322fe536df8e1d8e30f2f23faaf5e`, verified identical in the
  clean checkout used).
- Local rebuild per the ruling (fresh venv at the tag commit,
  `pip install setuptools==84.2.1 wheel`,
  `SOURCE_DATE_EPOCH=1700000000 python -m pip wheel --no-build-isolation
  --no-deps`): digest `9fe7ab55…`, matching the record exactly. The earlier
  mismatch (`b3573e3d…`, reported on #131) was this shell's umask 077
  making checkout files mode 600, hence zip entries mode 600; under umask
  022 the pinned build reproduces the recorded digest byte for byte
  (747,679 bytes). The record stands; no amendment needed.
- All proofs below ran on that wheel (digest named per proof):
  `/tmp/tdmgr/dt7wheel4/banodoco_otto-0.5.0-py3-none-any.whl` installed
  into a fresh venv (`otto 0.5.0`).

## Part two — consumer smoke tests on the released wheel

### Astrid (trial workspace, three declarations)

Bounded rerun in the retained DT-5 trial folder (discovery
`-s scripts -p 'test_*.py'`, prescribed-interpreter form, under the proof
lock at the 10 GiB floor): `timeout 45m` (exit 124), started 09:41:05Z,
killed at the bound 10:26:05Z — no Ran line, so no pass is claimed. In the
partial verbose log: 566 completed-ok test lines and 12 FAIL/ERROR
results (test_auto_merge ×2 FAIL; test_boards ×3 ERROR; branches ×2 FAIL;
checks/docs ×5 FAIL — full names in the #131 correction post). The test in
flight at timeout was
`test_accept_shares_exact_primary_run_for_secondary_repository`. The
suite's tail tests wait minutes on subprocesses (DT-5's final candidate
run took 7,381s; two reruns under lock rulings were stopped at 2h53 and
4h19 with advancing logs and no failure headings). Tracebacks for the 12
results are not in the bounded log, so cause (released wheel vs
trial-folder drift vs environment) is not determinable from this run; the
trial declarations themselves are exercised throughout the ok lines
(claim/accept/close paths in test_dev_transitions).

### Marketing (campaign-launch fixture)

Fixture `dev/projects/declared-transitions/evidence/dt-6-fixture` at the
tag commit, reconstructed for the run (the committed fixture omits the
generated views and the series record its views need; a minimal series
record plus `otto views generate` restored `otto check` green before any
scenario — recorded here because the reconstruction is part of this
evidence's provenance). Harness `dt6-proof.py` on the released wheel,
run in the tag worktree: **16 assertions, FAILURES: none**, including:

- dry-run Friday: exit 0, plans both records, zero sends, no writes;
- every refusal gate (window, approval, placeholder, copy, destination,
  poster, withdrawn, timezone, RS1.5 traces A–C): exit 1, zero sends;
- launch Friday: exit 0, one send per provider, both Posts rows posted
  with confirmed links, campaign `Status: active`;
- idempotent retry: exit 0 no-op, lookups only;
- `otto check` after launch: exit 0 (in the /tmp copy of the fixture the
  same check fails on generated-skill link drift from the copy itself;
  in-repo it passes, which is the venue DT-6 used).

## Part three — confirmed-result behaviour (second engine repair)

Both cases run on the released wheel in the fixture (fake transports,
injected Friday clock):

- **Send with confirmed result → dependants pass.** Harness "launch
  Friday": Discord and X sends each confirmed, both rows `posted` with
  links, campaign `active`, exit 0.
- **Send with no confirmed result → dependants fail.** Manual run with
  the X fake transport's `not-sent` hook (provider proves the attempt was
  not sent): exit 1 with `not-sent: provider proved this attempt was not
  sent; fresh authorization required`; Discord row `posted` with its
  confirmed link stands, X row remains `approved` with no link, campaign
  remains `proposed`. The dependants (X row completion, campaign
  activation) fail instead of passing on a receipt.

## Part four — recovery pins

Machine-readable record: `dt-7-recovery.json`. Summary:

- **Astrid** (astrid-dev `main` at `eea37e3e77cfceb5fec91bf197a5364adeab34b1`
  at this read): pin commit `bea16be4712545516aba154361527b965ca00f13`
  (no `tag` field; contained in otto `v0.4.0`), workspace `astrid-dev`.
  Declarations held on main: legacy `[transitions] register =
  "register_dev_transitions"` in `scripts/otto_dev.py` (no
  `transitions/` directory on main). The private trial holds the three
  declaration files `task-claim/task-accept/task-close.toml` (DT-5,
  unlanded; pin change stays with the owner).
- **Marketing** (DT-6 fixture workspace `astrid-marketing`): pin commit
  `2c444949cf8a691431345c2199ca7df08ca8b65c`, tag `v0.3.0`. Declaration
  held: `transitions/campaign-launch.toml`.

Recovery on paper: restoring either consumer's previous pin is a one-line
`[otto] commit` change (plus `tag` for Marketing) in its `otto.toml`;
Astrid's declarations revert to the legacy registrations already on main,
Marketing's to no declaration (the fixture is disposable).

## Commands run (proof-relevant)

- Wheel build: fresh venv, `pip install setuptools==84.2.1 wheel`,
  `SOURCE_DATE_EPOCH=1700000000 python -m pip wheel --no-build-isolation
  --no-deps` under umask 022 from a clean worktree at `31249c4`.
- Astrid bounded: proof-locked `timeout 45m <venv> -I -B -m unittest
  discover -s scripts -p 'test_*.py' -v` in the retained trial folder.
- Marketing: proof-locked `<venv> dt6-proof.py <fixture>` in the tag
  worktree; manual not-sent launch via the real `otto` CLI with
  `DT6_TRANSPORT=fake` and the injected clock.
- Workspace check for this PR: `otto skills build` + `otto check` from
  `dev/` in a clean worktree at this branch's head under the proof lock
  (results in the PR thread / #131 completion post).

Signed: transitions-dispatch-manager (records evidence, no author launch)
