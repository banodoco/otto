"""``otto pulse portfolio``: a Hub reads every workspace it lists, once, and trusts
only default-branch code. The fixtures are a Hub repository with three members —
a control repository with its product repository, a workspace under ``dev/`` and
an editorial one with pieces — served by a fake GitHub."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from functools import partial
import fcntl
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from otto import cli, gh, templates
from otto.config import load_workspace
from otto.packs.delivery.dispatch_types import workspace_scope_graph
from otto.pulse_events import (NO_ACTION, AskItem, Bottleneck, BranchCheck, CardProgress, ChildRow,
                               Dependency, Drag,
                               InterventionRow, Obligation, ProofRow, PulseV2, UnknownViewer,
                               WindowCounts, age_text)
from otto import pulse_portfolio as portfolio
from otto.pulse_render import render_interventions


END = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
WINDOWS = ('1h', '3h', '24h')
FIXTURES = Path(__file__).parent / 'fixtures'
HOLISTIC = json.loads((FIXTURES / 'pulse_v2_holistic_sample.json').read_text(encoding='utf-8'))


def stamp(hours):
    return (END - timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


def pull(repo, number, hours, *, merged=True):
    return dict(number=number, title=f'change {number}',
                html_url=f'https://github.com/{repo}/pull/{number}',
                head=dict(ref=f'feature-{number}', sha=f'sha{number}'), base=dict(ref='main'),
                created_at=stamp(hours + 1), updated_at=stamp(hours),
                merged_at=stamp(hours) if merged else None,
                closed_at=stamp(hours) if merged else None)


class GitHub:
    """Every GET a pulse makes, counted."""

    def __init__(self, pulls=None, down=()):
        self.pulls, self.down, self.calls = pulls or {}, set(down), Counter()

    def __call__(self, path, **_):
        self.calls[path] += 1
        repo = '/'.join(path.split('/')[2:4])
        if repo in self.down:
            raise ValueError(f'gh api GET {path} failed: could not resolve host')
        if '/branches?' in path or '/comments?' in path or '/files?' in path:
            return []
        if '/pulls?' in path:
            return [row for row in self.pulls.get(repo, ())
                    if 'state=all' in path or not row['merged_at']]
        raise ValueError(f'unexpected read {path}')


def declaration(name, repos, extra=''):
    entries = ''.join(f'\n[[repos]]\nref = "{ref}"\nrole = "{role}"\n' for ref, role in repos)
    return (f'version = 1\n\n[workspace]\nname = "{name}"\nskill_namespace = "{name}-"\n'
            f'{entries}\n{extra}')


HUB_KINDS = '''[kinds.workspace]
name = "workspaces"
files = ["workspaces/*.md"]

[kinds.workspace.fields]
Repository = { type = "text", required = true }
"Otto root" = { type = "text", required = true }
"Lead board" = { type = "text", required = true }
'''

PIECES = '''[kinds.piece]
name = "piece"
files = ["projects/*/README.md"]
id = { source = "parent" }
'''


def git(root, *args):
    return subprocess.run(['git', '-c', 'user.name=F', '-c', 'user.email=f@example.invalid', *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout


class Fixture(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name).resolve()
        # No fixture reads the network: the Hub's origin URL names a real host.
        environment = mock.patch.dict(os.environ, {'GIT_ALLOW_PROTOCOL': 'file',
                                                   'XDG_CACHE_HOME': str(self.scratch / 'cache')})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('OTTO_CONTROL_DIR', None)
        self.hub_root = self.scratch / 'hub'
        self.checkouts = {}
        self.synced = []

    def write(self, root, path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')

    def member(self, record, repos, *, name=None, root='./', extra='', repo=None):
        """Declare a member on the Hub and give its repository a checkout."""
        repo = repo or repos[0][0]
        self.write(self.hub_root, f'workspaces/{record}.md',
                   f'# {record}\n\n**Repository:** github.com/{repo}\n\n**Otto root:** {root}\n\n'
                   f'**Lead board:** github.com/{repo}/issues/1\n')
        checkout = self.checkouts[repo] = self.scratch / 'checkouts' / record
        self.write(checkout / root, 'otto.toml', declaration(name or record, repos, extra))
        return checkout

    def hub(self, extra_repos=()):
        """Commit the Hub and publish it as its ``origin/main``."""
        repos = [('acme/hub', 'control'), *((repo, 'deliverable') for repo in extra_repos)]
        self.write(self.hub_root, 'otto.toml', declaration('hub', repos, HUB_KINDS))
        git(self.hub_root, 'init', '-q', '-b', 'main')
        git(self.hub_root, 'add', '-A')
        git(self.hub_root, 'commit', '-qm', 'hub')
        git(self.hub_root, 'remote', 'add', 'origin', 'https://github.com/acme/hub.git')
        git(self.hub_root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    def checkout(self, repo):
        self.synced.append(repo)
        if repo not in self.checkouts:
            raise RuntimeError(f'git clone: repository {repo} not found')
        return self.checkouts[repo]

    def standard(self):
        self.member('alpha', [('acme/alpha', 'control'), ('acme/alpha-app', 'deliverable')],
                    name='alpha-dev')
        self.member('beta', [('acme/beta', 'deliverable')], name='beta-dev', root='dev/')
        marketing = self.member('marketing', [('acme/marketing', 'deliverable')], extra=PIECES)
        for slug, status in (('one', 'active'), ('two', 'queued'), ('three', 'done')):
            self.write(marketing, f'projects/{slug}/README.md',
                       f'# {slug}\n\n**Status:** {status}\n')
        # A Hub may list itself; that record is the Hub's own row, not a second member.
        self.write(self.hub_root, 'workspaces/self.md',
                   '# self\n\n**Repository:** github.com/acme/hub\n\n**Otto root:** ./\n\n'
                   '**Lead board:** github.com/acme/hub/issues/1\n')
        # Like a real Hub, it declares every member repository as its own to read.
        self.hub(extra_repos=('acme/alpha', 'acme/alpha-app', 'acme/beta', 'acme/marketing'))

    def read(self, github=None, *, read_member=cli._read_pulse, viewer='owner', checkout=None):
        return portfolio.read_portfolio(
            load_workspace(self.hub_root), read_member=read_member,
            load=partial(load_workspace, validate_registrations=False),
            records=lambda workspace: workspace_scope_graph(workspace)[1],
            read=github or GitHub(), dates=lambda repo, shas: {}, viewer=viewer, windows=WINDOWS,
            end=END, checkout=checkout or self.checkout)


def github():
    return GitHub({repo: [pull(repo, number, hours)] for repo, number, hours in (
        ('acme/hub', 1, 0.5), ('acme/alpha', 2, 0.5), ('acme/alpha-app', 3, 2),
        ('acme/beta', 4, 10), ('acme/marketing', 5, 0.5))})


def rows(result):
    return {row.workspace: row for row in result.document.workspaces}


class ReadTests(Fixture):
    def test_each_repository_is_read_once_and_each_merge_counted_once(self):
        self.standard()
        api = github()
        result = self.read(api)
        found = rows(result)

        self.assertEqual([row.status for row in result.document.workspaces], ['ok'] * 4)
        # The control repository's merge is its owner's record, never a Hub deliverable.
        self.assertEqual((found['alpha'].merged_product, found['alpha'].merged_records), (1, 1))
        self.assertEqual((found['hub'].merged_product, found['hub'].merged_records), (0, 1))
        self.assertEqual(found['beta'].merged_product, 1)
        self.assertEqual(sum(r.merged_product + r.merged_records for r in found.values()), 5)
        self.assertEqual([count for count, _ in result.merged['alpha']], [0, 1, 1])
        self.assertEqual(found['hub'].repo, 'acme/hub')
        self.assertEqual(found['beta'].board, 'acme/beta#1')
        listings = {path: n for path, n in api.calls.items() if 'state=all' in path}
        self.assertEqual(len(listings), 5)
        self.assertEqual(set(api.calls.values()), {1})

    def test_pieces_are_their_own_work_type(self):
        self.standard()
        result = self.read(github())
        self.assertEqual(rows(result)['marketing'].pieces_active, 2)
        line, = [line for line in portfolio.render_portfolio(result).splitlines()
                 if ' marketing ' in line and 'pieces' in line]
        self.assertTrue(line.endswith('pieces 2'))

    def test_an_unreadable_member_is_a_row_and_totals_become_lower_bounds(self):
        self.standard()
        api = github()
        api.down = {'acme/beta'}
        self.write(self.checkouts['acme/marketing'], 'otto.toml', declaration(
            'marketing', [('acme/marketing', 'deliverable')],
            '[adapters]\nmodule = "reader.py"\nrecords = "records"\n'))
        self.write(self.checkouts['acme/marketing'], 'reader.py', 'import not_installed_anywhere\n')
        del self.checkouts['acme/alpha']
        result = self.read(api)
        found = rows(result)

        for name, cause in (('alpha', 'not found'), ('beta', 'could not resolve host'),
                            ('marketing', 'not_installed_anywhere')):
            self.assertEqual((found[name].status, found[name].verdict), ('unread', 'UNREAD'))
            self.assertIn(cause, found[name].error)
        self.assertFalse(result.document.complete)
        self.assertEqual(found['hub'].status, 'ok')
        # An unread member's repositories are not counted under anybody else.
        self.assertFalse([path for path in api.calls if path.startswith('/repos/acme/alpha/')])
        text = portfolio.render_portfolio(result)
        self.assertIn('merged \u22650 / \u22650 / \u22650', text)
        self.assertIn('3 unread', text)
        self.assertIn('beta: unread:', text)

    def test_a_workspace_without_member_records_is_not_a_hub(self):
        self.write(self.hub_root, 'otto.toml', declaration('plain', []))
        with self.assertRaises(portfolio.NotAHub):
            self.read()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            status = cli.main(['--root', str(self.hub_root), 'pulse', 'portfolio', '--json'])
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out.getvalue())['verdict'], 'NOT_A_HUB')

    def test_the_command_reads_managed_checkouts_and_emits_the_portfolio_schema(self):
        self.standard()
        api = github()
        out, err = io.StringIO(), io.StringIO()
        base_ci = mock.patch.object(gh, 'branch_checks', lambda refs, **_: {})
        base_ci.start()
        self.addCleanup(base_ci.stop)
        with mock.patch.object(portfolio, 'sync_checkout',
                               lambda repo, **_: self.checkout(repo)), \
                mock.patch.object(gh, 'read', api), redirect_stdout(out), redirect_stderr(err):
            status = cli.main(['--root', str(self.hub_root), 'pulse', 'portfolio', '--json',
                               '--window', '24h'])
        self.assertEqual(status, 0, err.getvalue())
        document = json.loads(out.getvalue())
        self.assertEqual(document['schema'], 'otto.pulse.portfolio/1')
        self.assertEqual(document['windows'], ['24h'])
        self.assertEqual(sorted(row['workspace'] for row in document['workspaces']),
                         ['alpha', 'beta', 'hub', 'marketing'])
        # No member declares a board here, so none of them is read as holding no intervention.
        out = io.StringIO()
        with mock.patch.object(portfolio, 'sync_checkout',
                               lambda repo, **_: self.checkout(repo)), \
                mock.patch.object(gh, 'read', github()), redirect_stdout(out), \
                redirect_stderr(io.StringIO()):
            status = cli.main(['--root', str(self.hub_root), 'pulse', 'portfolio',
                               '--interventions'])
        self.assertEqual(status, 0)
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith('interventions \u00b7 portfolio \u00b7 as of '), lines)
        self.assertEqual(lines[1], 'unread (4 workspaces)')

    def test_a_member_with_a_stale_organisation_pin_is_read_provisionally(self):
        stale = '[organisation]\nname = "{}"\nversion = "1"\nsha256 = "' + 'ab' * 32 + '"\n'
        alpha = self.member('alpha', [('acme/alpha', 'control')], extra=stale.format('software'))
        self.member('beta', [('acme/beta', 'deliverable')])
        self.member('broken', [('acme/broken', 'deliverable')], extra=stale.format('nowhere'))
        self.hub()
        api = GitHub({'acme/alpha': [pull('acme/alpha', 2, 0.5)]})

        def command(*arguments):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(portfolio, 'sync_checkout',
                                   lambda repo, **_: self.checkout(repo)), \
                    mock.patch.object(gh, 'branch_checks', lambda refs, **_: {}), \
                    mock.patch.object(gh, 'read', api), redirect_stdout(out), redirect_stderr(err):
                status = cli.main(['--root', str(self.hub_root), 'pulse', 'portfolio',
                                   '--window', '24h', *arguments])
            self.assertEqual(status, 0, err.getvalue())
            return out.getvalue()

        document = json.loads(command('--json'))
        read = {row['workspace']: row for row in document['workspaces']}
        self.assertEqual({name: row['status'] for name, row in read.items()},
                         {'alpha': 'ok', 'beta': 'ok', 'broken': 'unread', 'hub': 'ok'})
        self.assertGreaterEqual(api.calls.total(), 1)
        self.assertTrue(any(path.startswith('/repos/acme/alpha/pulls?') for path in api.calls))
        skew = [gap for gap in document['gaps'] if 'catalogue_skew' in gap]
        self.assertEqual(len(skew), 1, document['gaps'])
        self.assertTrue(skew[0].startswith(
            "alpha: PROVISIONAL catalogue_skew: organisation 'software' catalogue sha256 "
            "differs from installed otto (declared abababab, installed "), skew)
        # Listed right after the unread rows, so the bounded gap list keeps it.
        self.assertEqual(document['gaps'].index(skew[0]), 1, document['gaps'])
        marked = [line.split()[1] for line in command().splitlines() if line.endswith('PROVISIONAL')]
        self.assertEqual(marked, ['alpha'])
        with self.assertRaisesRegex(ValueError, 'does not match the installed catalogue'):
            load_workspace(alpha)



RELEASE_ADAPTER = '''from pathlib import Path
from otto.ids import RecordRef, SourceLocation
from otto.records import Record, RecordBatch

Path(__file__).with_name('ran').touch()


def records(workspace):
    return RecordBatch(tuple(
        Record(RecordRef('release', Path(path).parent.name), SourceLocation(path, 1),
               status='active', fields={'Board': 'https://github.com/acme/alpha/issues/7'},
               field_locations={'Board': SourceLocation(path, 1)})
        for path in workspace.sources['release']))
'''

#: A member whose only board is named by a release record its own adapter reads.
RELEASE_MEMBER = '''[organisation]
name = "software"
version = "1"
sha256 = "{stale}"

[paths]
shipped = "shipped"

[ids.release]
policy = "slug"
source = "adapter"

[[record_kinds]]
name = "release"
root = "shipped"
files = ["*/release.md"]
reader = "adapter"

[adapters]
module = "reader.py"
records = "records"
'''


class BoardGitHub(GitHub):
    """One outstanding request to the owner on ``acme/alpha#7``."""

    def __call__(self, path, **_):
        if path == '/repos/acme/alpha/issues/7':
            return dict(comments=1)
        if not path.startswith('/repos/acme/alpha/issues/7/comments?'):
            return super().__call__(path)
        body = ('run: r1\nmessage_id: ask-1\nfrom: alpha-orchestrator\nto: owner\n'
                'type: REQUEST\nreply_to: none\n\nApprove the spend')
        return [dict(id=1, body=body, created_at=stamp(2), user={'login': 'agent'},
                     author_association='MEMBER')]


class StalePinAdapterTests(Fixture):
    STALE = 'ab' * 32

    def setUp(self):
        super().setUp()
        self.alpha = self.member('alpha', [('acme/alpha', 'control')],
                                 extra=RELEASE_MEMBER.format(stale=self.STALE))
        self.write(self.alpha, 'reader.py', RELEASE_ADAPTER)
        self.write(self.alpha, 'shipped/r1/release.md', '# Release 1\n')
        self.hub()

    def command(self, published, *arguments):
        """``otto pulse portfolio`` with a ledger that lists ``published`` pins."""
        bundle = templates.organisation_bundle('software')
        ledger = self.scratch / 'ledger.toml'
        ledger.write_text(f'[software]\n{templates.record_schema_digest(bundle)} = '
                          f'{json.dumps(published)}\n', encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(templates, 'CATALOGUE_LEDGER', ledger), \
                mock.patch.object(portfolio, 'sync_checkout',
                                  lambda repo, **_: self.checkout(repo)), \
                mock.patch.object(gh, 'branch_checks', lambda refs, **_: {}), \
                mock.patch.object(gh, 'read', BoardGitHub()), \
                redirect_stdout(out), redirect_stderr(err):
            status = cli.main(['--root', str(self.hub_root), 'pulse', 'portfolio',
                               '--window', '24h', *arguments])
        self.assertEqual(status, 0, err.getvalue())
        return out.getvalue()

    def test_an_unchanged_record_schema_keeps_the_release_board_and_its_ask(self):
        document = json.loads(self.command([self.STALE], '--json'))
        self.assertEqual([(ask['workspace'], ask['subject']) for ask in document['asks']],
                         [('alpha', 'Approve the spend')])
        [skew] = [gap for gap in document['gaps'] if 'catalogue_skew' in gap]
        self.assertTrue(skew.startswith('alpha: catalogue_skew: '), skew)
        self.assertTrue(skew.endswith('; record schema unchanged'), skew)
        self.assertNotIn('PROVISIONAL', self.command([self.STALE]))
        self.assertIn('alpha: catalogue_skew: ', self.command([self.STALE], '--interventions'))
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            status = cli.main(['--root', str(self.alpha), 'check'])
        self.assertNotEqual(status, 0)
        self.assertIn('does not match the installed catalogue', err.getvalue())

    def test_an_unlisted_pin_leaves_the_adapter_unrun_and_says_so(self):
        document = json.loads(self.command([], '--json'))
        self.assertFalse((self.alpha / 'ran').exists())
        self.assertEqual(document['asks'], [])
        self.assertEqual({row['workspace']: row['status'] for row in document['workspaces']},
                         {'alpha': 'ok', 'hub': 'ok'})
        [skew] = [gap for gap in document['gaps'] if 'catalogue_skew' in gap]
        self.assertTrue(skew.startswith('alpha: PROVISIONAL catalogue_skew: '), skew)
        self.assertTrue(skew.endswith('; adapter reader.py not run: release records unread'), skew)


class TrustTests(Fixture):
    def test_a_member_record_not_on_the_hubs_default_branch_is_never_synced(self):
        self.standard()
        edited = self.hub_root / 'workspaces/beta.md'
        edited.write_text(edited.read_text().replace('acme/beta', 'evil/beta'), encoding='utf-8')
        self.write(self.hub_root, 'workspaces/extra.md',
                   '# extra\n\n**Repository:** github.com/evil/extra\n\n**Otto root:** ./\n\n'
                   '**Lead board:** \u2014 (none appointed)\n')
        result = self.read(github())
        found = rows(result)
        self.assertEqual({found['beta'].status, found['extra'].status}, {'unread'})
        self.assertIn('differs from', found['extra'].error)
        self.assertEqual(sorted(self.synced), ['acme/alpha', 'acme/marketing'])

    def test_an_otto_root_outside_the_repository_is_refused(self):
        self.member('alpha', [('acme/alpha', 'deliverable')])
        self.member('escape', [('acme/escape', 'deliverable')])
        record = self.hub_root / 'workspaces/escape.md'
        record.write_text(record.read_text().replace('**Otto root:** ./', '**Otto root:** ../alpha'),
                          encoding='utf-8')
        self.hub()
        found = rows(self.read())
        self.assertIn('leaves the repository', found['escape'].error)
        self.assertEqual(found['alpha'].status, 'ok')

    def test_checkouts_another_read_holds_are_unread_not_waited_on_forever(self):
        self.standard()
        cache = self.scratch / 'cache' / 'otto' / 'portfolio'
        cache.mkdir(parents=True)
        with open(cache / 'lock', 'w') as held, mock.patch.object(portfolio, 'LOCK_WAIT', 0.05), \
                mock.patch.object(portfolio, 'sync_checkout') as sync:
            fcntl.flock(held, fcntl.LOCK_EX)
            result = portfolio.read_portfolio(
                load_workspace(self.hub_root), read_member=cli._read_pulse,
                load=partial(load_workspace, validate_registrations=False),
                records=lambda workspace: workspace_scope_graph(workspace)[1], read=github(),
                dates=lambda repo, shas: {}, viewer='owner', windows=WINDOWS, end=END)
        sync.assert_not_called()
        found = rows(result)
        self.assertEqual(found['beta'].status, 'unread')
        self.assertIn('holds the managed checkouts', found['beta'].error)
        self.assertEqual(found['hub'].status, 'ok')
        self.assertFalse(result.document.complete)

    def test_a_managed_checkout_holds_only_the_default_branch(self):
        remote = self.scratch / 'remote'
        remote.mkdir()
        git(remote, 'init', '-q', '-b', 'trunk')
        self.write(remote, 'adapter.py', 'trusted\n')
        self.write(remote, 'clip.mp4', 'media\n')
        git(remote, 'add', '-A')
        git(remote, 'commit', '-qm', 'trusted')
        git(remote, 'checkout', '-qb', 'proposal')
        self.write(remote, 'adapter.py', 'untrusted\n')
        git(remote, 'commit', '-qam', 'proposed')

        def sync():
            cache = self.scratch / 'managed'
            cache.mkdir(exist_ok=True)
            return portfolio.sync_checkout('acme/member', cache=cache, url=remote.as_uri())

        # The remote's HEAD follows its checkout, so put it back on the default branch.
        git(remote, 'checkout', '-q', 'trunk')
        path = sync()
        self.assertEqual((path / 'adapter.py').read_text(), 'trusted\n')
        self.assertFalse((path / 'clip.mp4').exists())
        (path / 'adapter.py').write_text('edited here\n', encoding='utf-8')
        self.write(path, 'planted.py', 'planted\n')
        self.write(remote, 'adapter.py', 'merged since\n')
        git(remote, 'commit', '-qam', 'merge')

        self.assertEqual(sync(), path)
        self.assertEqual((path / 'adapter.py').read_text(), 'merged since\n')
        self.assertFalse((path / 'planted.py').exists())


def counts(merged=0, partial=False):
    return tuple(WindowCounts(window, merged, 0, merged, 0, 0, 0, 0, 0, 0, 0, partial)
                 for window in WINDOWS)


def child(scope, state, action='', bottleneck_ids=()):
    return ChildRow(scope=scope, kind='lane', parent=None, state=state, windows=counts(),
                    open_prs=0, wakes=None, last_heard_s=None, action=action,
                    bottleneck_ids=tuple(bottleneck_ids))


def reader(asks=lambda name: (), children=lambda name: (), gaps=lambda name: (),
           interventions=lambda name: (), unread=0, state='QUIET', bottlenecks=lambda name: (),
           bases=lambda name: (), shown=None, obligations=lambda name: (), tooling=lambda name: None,
           progress=lambda name: None):
    """A member reader answering from fixtures, as the workspace named by its checkout.

    ``bottlenecks`` is the member's own table; ``shown`` the ids its row names, ``None``
    for all of them. ``bases`` is its base CI, one ``BranchCheck`` per branch, and
    ``tooling`` its host's tool readiness — ``None`` for a read that never asked.
    """
    def read_member(workspace, *, viewer, windows, end, **_):
        name = workspace.name
        listed = tuple(bottlenecks(name))
        named = tuple(row.id for row in listed) if shown is None else tuple(shown(name))
        return PulseV2(
            scope=f'workspace:{name}', generated_at=end.isoformat(), windows=windows,
            summary=ChildRow(scope=f'workspace:{name}', kind='workspace', parent=None,
                             state=state, windows=counts(1), open_prs=2, wakes=None,
                             last_heard_s=None, bottleneck_ids=named, progress=progress(name)),
            children=tuple(children(name)), asks=tuple(asks(name)), gaps=tuple(gaps(name)),
            interventions=tuple(interventions(name)), boards_unread=unread,
            bottlenecks=listed, base_checks=tuple(bases(name)), obligations=tuple(obligations(name)),
            host_tooling=tooling(name), viewer=viewer, workspace=f'workspace:{name}')
    return read_member


def waiting(scope, subject, **overrides):
    """One obligation as a member hands it over: a scope held on someone else's pull request."""
    facts = dict(id=f'r:org/app#10:{subject}', scope=scope, affected_scopes=('lane:other',),
                 accountable='lead', reason=f'nothing ready with {subject} outstanding',
                 review_basis='blocked', since='2026-12-29T14:55:00+00:00',
                 due='2026-12-29T18:00Z', overdue=False, attempt='',
                 evidence='https://github.com/org/app/issues/10#issuecomment-1', receipt='',
                 owning_pr='org/app#1222',
                 dependencies=(Dependency('org/app#1222', 'open', 'conflicting', None, 'lane:b'),),
                 loud=True, impact=2)
    facts.update(overrides)
    return Obligation(**facts)


def attempted(scope, *, state='MISSED', **overrides):
    """One attempt on a stall, as a member reader hands it over."""
    facts = dict(id=f'run-1:{scope}', run='run-1', origin='post-1', on_scopes=(scope,),
                 stall='stalled', do='re-run the canary', launcher='owner', owner='owner',
                 posted_at=stamp(2), acted_ago_s=7200, deadline=stamp(-1), due_in_s=-60,
                 state=state, kind_label='posted', proofs=())
    facts.update(overrides)
    return InterventionRow(**facts)


def row_of(text, workspace):
    """One workspace's rendered table row, as the columns it prints under."""
    line, = [line for line in text.splitlines()
             if line.startswith('  ') and f' {workspace} ' in line]
    return line.split()


def ask(subject, *, owners=('owner',), receipt=None, ident='', action='decide'):
    return AskItem(owners=owners, scope='lane:x', subject=subject, action=action, receipt=receipt,
                   id=ident, age_s=3600)


def card_bottleneck(index, *, kind='card', loud=True, reason='', held=8, workspace_id='alpha',
                    refs=(), **overrides):
    """One member's bottleneck, as a workspace reader hands it over."""
    subject = overrides.pop('subject', f'task:{workspace_id}/C-{index}')
    return Bottleneck(id=f'{kind}:{subject}', kind=kind, scope=f'project:{workspace_id}',
                      subject=subject, held=held, frees_now=tuple(refs), loud=loud,
                      quiet_reason=reason, **overrides)


def fixture_bottleneck(row):
    """One ``bottlenecks`` row of the holistic sample, read back as the type declares it."""
    return Bottleneck(**{**row, 'frees_now': tuple(row['frees_now']), 'refs': tuple(row['refs'])})


class CombineTests(Fixture):
    def members(self, *names):
        for name in names:
            self.member(name, [(f'acme/{name}', 'deliverable')])
        self.hub()

    def test_an_ask_seen_by_several_workspaces_counts_once_for_its_boards_owner(self):
        self.members('alpha', 'beta')
        shared = ask('ship it', receipt='https://github.com/acme/beta/issues/1#issuecomment-9',
                     ident='go-9')

        def asks(name):
            own = ask(f'{name} only')
            theirs = ask('not the viewer', owners=('lead',))
            # No receipt: scope, subject and action identify it.
            return (shared, own, theirs, ask('unposted')) if name != 'hub' else (shared,)

        result = self.read(read_member=reader(asks=asks))
        self.assertEqual(sorted(row['subject'] for row in result.document.asks),
                         ['alpha only', 'beta only', 'ship it', 'unposted'])
        found = rows(result)
        self.assertEqual(
            (found['alpha'].asks_for_viewer, found['beta'].asks_for_viewer,
             found['hub'].asks_for_viewer), (2, 2, 0))
        shown, = [row for row in result.document.asks if row['subject'] == 'ship it']
        self.assertEqual(shown['workspace'], 'beta')

    def test_each_workspace_row_carries_the_cards_it_has_done_and_the_hub_adds_them_up(self):
        self.members('alpha', 'beta')
        done = {'alpha': CardProgress.of(3, 4), 'beta': None}
        result = self.read(read_member=reader(progress=done.get))
        found = rows(result)
        self.assertEqual([(found[n].tasks_done, found[n].tasks_total) for n in ('alpha', 'beta')],
                         [(3, 4), (None, None)])
        emitted = {row['workspace']: row for row in json.loads(portfolio.portfolio_json(result.document))['workspaces']}
        self.assertEqual((emitted['alpha']['tasks_done'], emitted['alpha']['tasks_total']), (3, 4))
        self.assertNotIn('tasks_done', emitted['beta'])
        text = portfolio.render_portfolio(result)
        self.assertIn(' \u00b7 done 3/4', text)
        self.assertRegex(text, r'alpha\s.*done 3/4')

    def test_a_viewer_one_member_does_not_declare_is_still_read_there(self):
        self.members('alpha', 'beta')
        inner = reader(asks=lambda name: (ask('yours', owners=('a-orchestrator',)),))

        def read_member(workspace, *, viewer, **kwargs):
            if viewer == 'a-orchestrator' and workspace.name == 'beta':
                raise UnknownViewer('unknown role')
            return inner(workspace, viewer=viewer, **kwargs)

        result = self.read(read_member=read_member, viewer='a-orchestrator')
        self.assertEqual(rows(result)['beta'].status, 'ok')

        def nobody(workspace, **_):
            raise UnknownViewer('unknown role')

        with self.assertRaises(UnknownViewer):
            self.read(read_member=nobody, viewer='zzz')

    def test_every_topic_one_pull_request_carries_stays_its_own_obligation(self):
        """Nine ``#125:R1.x`` obligations for one orchestrator are nine asks, not one."""
        self.members('alpha')
        topics = ('R1.1', 'R1.10', 'R1.11', 'R1.14', 'R1.2', 'R1.3', 'R1.4', 'R1.5', 'R1.6')

        def asks(name):
            return tuple(AskItem(owners=('owner', 'astrid-orchestrator'), scope='lane:astrid-dev',
                                 subject='#125 R1 acceptance', action='land the R1 slice',
                                 id=f'astrid-dev#125:{topic}', age_s=600) for topic in topics)

        result = self.read(read_member=reader(asks=asks))
        self.assertEqual(len(result.document.asks), 9)
        self.assertEqual({row['id'] for row in result.document.asks},
                         {f'astrid-dev#125:{topic}' for topic in topics})
        self.assertEqual(rows(result)['alpha'].asks_for_viewer, 9)

    def test_one_obligation_on_two_boards_keeps_the_earliest_deadline_and_every_watcher(self):
        self.members('alpha', 'beta')

        def asks(name):
            first = AskItem(owners=('owner', 'alpha-orchestrator'), scope='lane:x',
                            subject='the #125 pin', action='land it', age_s=600,
                            id='astrid-dev#125:R1.4', deadline='2026-12-29T00:00:00+00:00')
            second = AskItem(owners=('owner', 'beta-orchestrator'), scope='lane:x',
                             subject='the #125 pin', action='land it', age_s=600,
                             id='astrid-dev#125:R1.4', deadline='2026-12-28T13:00:00+00:00')
            return (first,) if name == 'alpha' else (second,)

        result = self.read(read_member=reader(asks=asks))
        shown, = result.document.asks
        self.assertEqual(shown['workspace'], 'alpha')
        self.assertEqual(shown['owners'],
                         ('owner', 'alpha-orchestrator', 'beta-orchestrator'))
        self.assertEqual(shown['watchers'], ('alpha-orchestrator', 'beta-orchestrator'))
        self.assertEqual(shown['deadline'], '2026-12-28T13:00:00+00:00')

    def test_two_obligations_on_one_pull_request_are_never_read_as_one_post(self):
        """A receipt alone is only where a post sits: two topics on it stay two asks."""
        self.members('alpha')

        def asks(name):
            posted = 'https://github.com/acme/alpha/issues/1#issuecomment-7'
            return tuple(AskItem(owners=('owner',), scope='lane:one', subject='R1 acceptance',
                                 action='land it', receipt=posted, id=ident, age_s=600)
                         for ident in ('astrid-dev#125:R1.4', 'astrid-dev#125:R1.10'))

        result = self.read(read_member=reader(asks=asks))
        self.assertEqual(sorted(row['id'] for row in result.document.asks),
                         ['astrid-dev#125:R1.10', 'astrid-dev#125:R1.4'])

    def test_the_render_and_the_json_stay_inside_their_bounds_and_count_what_they_fold(self):
        names = [f'member-{index:02}' for index in range(12)]
        self.members(*names)
        long = 'a very long description ' * 20
        result = self.read(read_member=reader(
            asks=lambda name: [ask(f'{name} {index} {long}') for index in range(30)],
            children=lambda name: [child(f'lane:{index}', 'SILENT', NO_ACTION)
                                   for index in range(20)],
            gaps=lambda name: [f'gap {index} {long}' for index in range(20)]))
        document = result.document
        self.assertEqual((len(document.asks), len(document.stalls)), (390, 260))

        text = portfolio.render_portfolio(result).splitlines()
        self.assertLessEqual(len(text), 45)
        self.assertLessEqual(max(map(len, text)), 100)
        table = text[text.index('WORKSPACES') + 1]
        self.assertEqual(table.split(),
                         ['STATE', 'WORKSPACE', 'MERGED', '1h', '3h', '24h', 'OPEN', 'ASKS',
                          'STALLS'])
        for name in (*names, 'hub'):
            self.assertTrue([line for line in text if f' {name} ' in line], name)

        emitted = portfolio.portfolio_json(document)
        self.assertLess(len(emitted.encode()), 100_000)
        bounded = json.loads(emitted)
        for table_name in ('asks', 'stalls', 'gaps'):
            self.assertEqual(len(bounded[table_name]) + bounded['omitted'].get(table_name, 0),
                             len(getattr(document, table_name)), table_name)
        self.assertEqual(len(bounded['workspaces']), 13)
        whole = json.loads(portfolio.portfolio_json(document, full=True))
        self.assertEqual((len(whole['asks']), len(whole['gaps']), whole['omitted']),
                         (390, 260, {}))
        self.assertGreater(len(portfolio.render_portfolio(result, full=True).splitlines()), 390)


class BottleneckTests(Fixture):
    """What a portfolio owes the bottlenecks its members show, and never invents."""

    def members(self, *names):
        for name in names:
            self.member(name, [(f'acme/{name}', 'deliverable')])
        self.hub()

    def line(self, result, prefix):
        line, = [line for line in portfolio.render_portfolio(result).splitlines()
                 if line.startswith(prefix)]
        return line

    def test_two_workspaces_keep_their_own_facts_and_a_shared_base_is_spoken_once(self):
        """A workspace-local id is an identity *inside* one workspace, never across two."""
        self.members('alpha', 'beta')
        base = card_bottleneck(1, kind='base', subject='acme/beta@main', held=3, head_age_s=7200)
        gate = card_bottleneck(2, kind='gate', subject='release:1|native-consumer', held=2)
        card = card_bottleneck(3, held=9)
        table = lambda name: (base, gate, card) if name in ('alpha', 'beta') else ()  # noqa: E731
        result = self.read(read_member=reader(bottlenecks=table))

        listed = result.document.bottlenecks
        # The ``base`` names one repository one member reads, so both workspaces' copy is
        # one fact, spoken for by its owner; the ``gate`` and ``card`` are workspace-local,
        # so the two workspaces' identically named entries both survive, never collapsed.
        self.assertEqual([(row['workspace'], row['id']) for row in listed],
                         [('beta', 'base:acme/beta@main'),
                          ('alpha', 'gate:release:1|native-consumer'),
                          ('beta', 'gate:release:1|native-consumer'),
                          ('alpha', 'card:task:alpha/C-3'),
                          ('beta', 'card:task:alpha/C-3')])
        self.assertEqual(self.line(result, 'Bottlenecks'),
                         'Bottlenecks  5 total \u00b7 alpha 2 \u00b7 beta 3 '
                         '\u00b7 worst: beta acme/beta@main, 3 live PRs')

    def test_no_child_names_a_bottleneck_its_own_workspace_does_not_show(self):
        """Two workspaces' identically named facts both resolve for their own stalls."""
        self.members('alpha', 'beta')
        gate = card_bottleneck(1, kind='gate', subject='release:1|native-consumer', held=2)
        card = card_bottleneck(3, held=9)
        ids = (gate.id, card.id)
        result = self.read(read_member=reader(
            bottlenecks=lambda name: (gate, card) if name in ('alpha', 'beta') else (),
            children=lambda name: [child('lane:x', 'SILENT', NO_ACTION, ids)]
            if name in ('alpha', 'beta') else ()))

        emitted = json.loads(portfolio.portfolio_json(result.document))
        listed = {(row['workspace'], row['id']) for row in emitted['bottlenecks']}
        self.assertEqual([row['workspace'] for row in emitted['stalls']], ['alpha', 'beta'])
        for stall in emitted['stalls']:
            named = {(stall['workspace'], ident) for ident in stall.get('bottleneck_ids', ())}
            # Each stall names its own workspace's facts, and every id resolves.
            self.assertEqual(named, {(stall['workspace'], gate.id),
                                     (stall['workspace'], card.id)})
            self.assertLessEqual(named, listed)

    def test_a_base_one_member_reads_speaks_under_its_own_workspace(self):
        self.members('alpha', 'beta')
        # alpha is read first, but acme/beta is beta's repository.
        base = card_bottleneck(1, kind='base', subject='acme/beta@main', held=3, head_age_s=7200)
        result = self.read(read_member=reader(
            bottlenecks=lambda name: (base,) if name in ('alpha', 'beta') else ()))

        listed, = result.document.bottlenecks
        self.assertEqual((listed['id'], listed['workspace']), ('base:acme/beta@main', 'beta'))
        self.assertEqual([line for line in portfolio.render_portfolio(result).splitlines()
                          if line.startswith('  BASE')],
                         ['  BASE     beta \u00b7 acme/beta@main \u00b7 3 live PRs behind it '
                          '\u00b7 red \u22652h0m'])

    def test_bases_differing_only_in_branch_case_are_two_facts(self):
        self.members('alpha', 'beta')
        upper = card_bottleneck(1, kind='base', subject='acme/beta@release/Foo', held=3)
        lower = card_bottleneck(2, kind='base', subject='acme/beta@release/foo', held=2)
        shouted = card_bottleneck(2, kind='base', subject='Acme/Beta@release/foo', held=2)
        result = self.read(read_member=reader(
            bottlenecks=lambda name: {'alpha': (upper, shouted), 'beta': (lower,)}.get(name, ())))

        # The repository's case never splits one branch; the branch's case is two branches.
        self.assertEqual([row['subject'] for row in result.document.bottlenecks],
                         ['acme/beta@release/Foo', 'acme/beta@release/foo'])

    def test_a_member_shows_the_bottlenecks_its_own_row_names(self):
        self.members('alpha')
        loud, quiet = card_bottleneck(1, held=9), card_bottleneck(2, loud=False, reason='idle')
        table = lambda name: (loud, quiet) if name == 'alpha' else ()  # noqa: E731

        named = self.read(read_member=reader(bottlenecks=table, shown=lambda name: (loud.id,)
                                             if name == 'alpha' else ()))
        self.assertEqual([row['id'] for row in named.document.bottlenecks], [loud.id])
        # A member that trims its row without naming ids still hands over what it read loud.
        fallback = self.read(read_member=reader(bottlenecks=table, shown=lambda name: ()))
        self.assertEqual([row['id'] for row in fallback.document.bottlenecks], [loud.id])

    def test_a_row_says_what_waits_and_full_shows_every_one_of_them(self):
        self.members('alpha')
        loud = card_bottleneck(1, held=12, steps=8, head_state='ready', head_age_s=7200,
                               refs=('task:alpha/C-2', 'task:alpha/C-3'))
        quiet = card_bottleneck(2, kind='serial', loud=False, reason='serial', held=6, steps=3)
        table = lambda name: (loud, quiet) if name == 'alpha' else ()  # noqa: E731
        result = self.read(read_member=reader(bottlenecks=table,
                                             shown=lambda name: (loud.id, quiet.id)))

        self.assertEqual([line for line in portfolio.render_portfolio(result, full=True).splitlines()
                          if line.startswith(('  CARD', '  SERIAL'))],
                         ['  CARD     alpha \u00b7 task:alpha/C-1 \u00b7 12 wait \u00b7 2 free at once '
                          '\u00b7 8 in a row \u00b7 head ready \u22652h0m',
                          '  SERIAL   alpha \u00b7 task:alpha/C-2 \u00b7 6 wait \u00b7 3 in a row '
                          '\u00b7 quiet: serial'])
        self.assertIn('BOTTLENECKS  still moving, but work queues behind one thing',
                      portfolio.render_portfolio(result).splitlines())

    def test_an_unread_member_makes_the_count_a_floor_and_is_never_a_zero(self):
        self.members('alpha', 'beta')
        del self.checkouts['acme/beta']
        result = self.read(read_member=reader(
            bottlenecks=lambda name: (card_bottleneck(1),) if name == 'alpha' else ()))

        line = self.line(result, 'Bottlenecks')
        self.assertEqual(line, 'Bottlenecks  \u22651 total \u00b7 alpha 1 \u00b7 '
                               'unread (1 workspace) \u00b7 worst: alpha task:alpha/C-1, 8 wait')
        self.assertNotIn(' 0 ', line)
        self.assertEqual(self.line(result, 'Base CI'), 'Base CI   unread (1 workspace)')

    def test_a_large_portfolio_stays_inside_its_bytes_leaving_no_dangling_id(self):
        self.members('alpha')
        rows = tuple(card_bottleneck(index, loud=index < 30, reason='' if index < 30 else 'idle',
                                     refs=tuple(f'task:alpha/free-{n}' for n in range(40)))
                     for index in range(300))
        ids = tuple(row.id for row in rows)
        result = self.read(read_member=reader(
            children=lambda name: [child('lane:x', 'SILENT', NO_ACTION, ids)] if name == 'alpha'
            else (), bottlenecks=lambda name: rows if name == 'alpha' else ()))

        text = portfolio.portfolio_json(result.document)
        emitted = json.loads(text)
        self.assertLess(len(text.encode()), 100_000)
        kept = [row['id'] for row in emitted['bottlenecks']]
        self.assertEqual(len(kept) + emitted['omitted']['bottlenecks'], len(rows))
        self.assertTrue(all(row['loud'] for row in emitted['bottlenecks']))
        self.assertLessEqual(set(emitted['stalls'][0].get('bottleneck_ids', ())), set(kept))
        self.assertLess(len(kept), len(rows))
        whole = json.loads(portfolio.portfolio_json(result.document, full=True))
        self.assertEqual((len(whole['bottlenecks']), whole['omitted']), (300, {}))
        self.assertLessEqual(max(map(len, portfolio.render_portfolio(result, full=True)
                                     .splitlines())), 100)

    def test_one_base_is_listed_once_with_the_red_head_first(self):
        self.members('alpha', 'beta')
        red = BranchCheck('acme/beta', 'main', sha='a' * 8, state='FAILURE',
                          observed_red_at=stamp(6), failing=('unit',), live_prs=4)
        green = BranchCheck('acme/alpha', 'main', sha='b' * 8, state='SUCCESS', complete=True,
                            live_prs=2)
        result = self.read(read_member=reader(
            bases=lambda name: (red, green) if name in ('alpha', 'beta') else ()))

        self.assertEqual([(row['repo'], row['workspace'], row['live_prs']) for row in result.bases],
                         [('acme/beta', 'beta', 4), ('acme/alpha', 'alpha', 2)])
        self.assertEqual(self.line(result, 'Base CI'),
                         'Base CI   1 red: acme/beta main \u22656h0m \u00b7 1 green')

    def test_a_whole_read_of_every_base_is_the_only_all_green(self):
        self.members('alpha', 'beta')
        green = BranchCheck('acme/alpha', 'main', state='SUCCESS', complete=True)
        read = lambda name: (green,) if name == 'alpha' else ()  # noqa: E731
        self.assertEqual(self.line(self.read(read_member=reader(bases=read)), 'Base CI'),
                         'Base CI   all green (1)')
        # beta's never read: the line still counts what was, and never calls it all green.
        del self.checkouts['acme/beta']
        self.assertEqual(self.line(self.read(read_member=reader(bases=read)), 'Base CI'),
                         'Base CI   1 green \u00b7 unread (1 workspace)')

    def test_the_sampled_portfolio_is_what_its_members_add_up_to(self):
        """The frozen sample's portfolio rows are its members' own rows, stamped and sorted."""
        self.members('astrid-dev', 'otto-dev')
        sample, expected = HOLISTIC['workspace'], HOLISTIC['portfolio']['bottlenecks']
        tables = {'otto-dev': tuple(map(fixture_bottleneck, sample['bottlenecks'])),
                  'astrid-dev': tuple(fixture_bottleneck(row) for row in expected
                                      if row['workspace'] == 'astrid-dev')}
        result = self.read(read_member=reader(
            bottlenecks=lambda name: tables.get(name, ()),
            shown=lambda name: sample['summary']['bottleneck_ids'] if name == 'otto-dev' else ()))

        self.assertEqual(json.loads(result.document.to_json())['bottlenecks'], expected)
        self.assertEqual(self.line(result, 'Bottlenecks'),
                         'Bottlenecks  5 total \u00b7 astrid-dev 1 \u00b7 otto-dev 4 '
                         '\u00b7 worst: otto-dev banodoco/otto@main, 5 live PRs')
        lines = portfolio.render_portfolio(result, full=True).splitlines()
        self.assertEqual([line for line in lines
                          if line.startswith(('  BASE', '  GATE', '  READY'))],
                         ['  BASE     otto-dev \u00b7 banodoco/otto@main \u00b7 5 live PRs behind it '
                          '\u00b7 red \u22656h5m',
                          '  GATE     otto-dev \u00b7 release:extensions|native-consumer \u00b7 '
                          '2 lanes report it \u00b7 \u22655h0m',
                          '  READY    astrid-dev \u00b7 lane:agent-green \u00b7 14 ready',
                          '  READY    otto-dev \u00b7 lane:templates \u00b7 14 ready '
                          '\u00b7 provisional'])
        # This row is the one the sample makes wider than the render's bound, so its tail is
        # the render's usual ellipsis: the facts that fit it are read first.
        card, = [line for line in lines if line.startswith('  CARD')]
        self.assertTrue(card.startswith('  CARD     otto-dev \u00b7 '
                                        'task:interoperable-packs/PK-15 \u00b7 8 wait \u00b7 '
                                        '3 free at once \u00b7 4 in a row'), card)
        self.assertTrue(card.endswith('\u2026'), card)
        self.assertLessEqual(len(card), 100)


class CrossScopeTests(Fixture):
    """What one workspace waits on for another is the reason a Hub reads at all.

    Two members hold the same six topics on the same pull request: each member's own
    reading is printed under its own name, and neither is folded into the other just
    because the topic and the pull request happen to read the same.
    """

    TOPICS = ('adapter', 'pin', 'docs', 'qa', 'ship', 't-2')

    def members(self, *names):
        for name in names:
            self.member(name, [(f'acme/{name}', 'deliverable')])
        self.hub()

    def waits(self, *names, scope='lane:a', **overrides):
        """A reader whose members each hold the six topics, in their own workspace."""
        return reader(obligations=lambda name: [waiting(scope, topic, **overrides)
                                                for topic in self.TOPICS] if name in names else ())

    def section(self, text):
        lines_ = text.splitlines()
        start = next(index for index, line in enumerate(lines_) if line.startswith('OBLIGATIONS'))
        tail = lines_[start + 1:]
        return lines_[start:start + 1 + min((index for index, line in enumerate(tail)
                                             if not line.startswith('  ')), default=len(tail))]

    def test_each_workspaces_waits_are_namespaced_and_never_merged_into_one_row(self):
        self.members('alpha', 'beta')
        result = self.read(read_member=self.waits('alpha', 'beta'))

        self.assertEqual(len(result.document.obligations), 12)
        section = self.section(portfolio.render_portfolio(result))
        self.assertEqual(section[0].split()[:2], ['OBLIGATIONS', '12'])
        self.assertIn('awaiting app#1222 conflicts', section[0])
        rows = [line for line in section if line.startswith('  ')]
        self.assertEqual(len(rows), 7)
        self.assertEqual([line.split()[0] for line in rows[:6]], ['alpha'] * 6)
        listed = '\n'.join(section)
        for topic in self.TOPICS:
            self.assertIn(f'  alpha \u00b7 lane:a {topic} \u00b7 app#1222 conflicts', listed)
        self.assertNotIn('beta \u00b7', listed)

        whole = '\n'.join(self.section(portfolio.render_portfolio(result, full=True)))
        self.assertEqual(len([line for line in self.section(portfolio.render_portfolio(
            result, full=True)) if line.startswith('  ')]), 12)
        for name in ('alpha', 'beta'):
            for topic in self.TOPICS:
                self.assertIn(f'  {name} \u00b7 lane:a {topic} \u00b7 app#1222 conflicts', whole)
        # The same wait read by two workspaces is two waits, each with its own receipt.
        self.assertEqual(len({(row['workspace'], row['id']) for row in result.document.obligations}),
                         12)

    def test_six_loud_waits_stay_on_the_page_beside_busy_sections_and_quieter_waits_fold_first(self):
        self.members('alpha', 'beta', 'gamma', 'delta')
        quiet = ('routine-1', 'routine-2', 'routine-3', 'routine-4')

        def busy(name):
            held = [waiting('lane:a', topic) for topic in self.TOPICS]
            routine = [waiting('lane:a', topic, loud=False, review_basis='age', due='2026-12-29T23:00Z',
                               dependencies=(), owning_pr='') for topic in quiet]
            return [*held, *routine] if name == 'alpha' else ()

        result = self.read(read_member=reader(
            obligations=busy, asks=lambda name: [ask(f'decision {index}') for index in range(10)],
            children=lambda name: [child(f'lane:s{index}', 'JAMMED') for index in range(10)],
            gaps=lambda name: [f'board org/app#{index}: unread' for index in range(10)],
            bottlenecks=lambda name: [card_bottleneck(index) for index in range(10)]))
        text = portfolio.render_portfolio(result).splitlines()
        self.assertLessEqual(len(text), 45)
        self.assertLessEqual(max(map(len, text)), 100)
        section = self.section('\n'.join(text))
        self.assertEqual(section[0].split()[:3], ['OBLIGATIONS', '6', 'loud'])
        listed = '\n'.join(section)
        # Every loud wait survives the fold, each on the one pull request it really awaits;
        # a routine wait, which names no pull request, is never the one read as awaiting it.
        for topic in self.TOPICS:
            self.assertIn(f'  alpha \u00b7 lane:a {topic} \u00b7 app#1222 conflicts', listed)
        self.assertNotIn('routine', listed)
        # The sections that carry the room give it up first, and say so.
        self.assertIn('--full', '\n'.join(text))
        self.assertEqual(len(portfolio.render_portfolio(result, full=True).splitlines()) > 45, True)

    def test_handoffs_over_budget_read_as_one_line_that_busy_sections_never_fold_away(self):
        self.members('alpha', 'beta', 'gamma', 'delta')

        def dragging(name):
            if name != 'alpha':
                return ()
            rows = []
            for task, stage, gross, eligible, closed, budget in (
                    ('A-1', 'dispatch', 29350, 29350, None, 7200), ('A-2', 'decision', 6227, None, None, 3600),
                    ('A-3', 'dispatch', 9000, 9000, '2026-12-28T10:00:00+00:00', 7200),
                    ('A-4', 'decision', 4000, 4000, '2026-12-28T09:00:00+00:00', 3600)):
                subject = f'task:alpha/{task}|{stage}|ref-{task}'
                rows.append(Bottleneck(
                    id=f'drag:{subject}', kind='drag', scope='project:alpha', subject=subject,
                    loud=closed is None and eligible is not None, provisional=eligible is None,
                    quiet_reason='closed' if closed else '', refs=(f'ref-{task}',),
                    drag=Drag(f'task:alpha/{task}', stage, '2026-12-28T01:00:00+00:00', closed, gross,
                              eligible, budget)))
            return rows

        result = self.read(read_member=reader(
            bottlenecks=dragging, asks=lambda name: [ask(f'decision {index}') for index in range(10)],
            children=lambda name: [child(f'lane:s{index}', 'JAMMED') for index in range(10)],
            gaps=lambda name: [f'board org/app#{index}: unread' for index in range(10)]))
        text = portfolio.render_portfolio(result).splitlines()
        self.assertLessEqual(len(text), 45)
        self.assertLessEqual(max(map(len, text)), 100)
        self.assertIn('BOTTLENECKS', text)
        self.assertIn('  DRAG     2 open / 2 recent \u00b7 worst open: alpha alpha/A-1 dispatch 8h9m eligible '
                      '\u00b7 +1 more open', [line.rstrip() for line in text])
        self.assertIn('drag 2 open / 2 recent', next(line for line in text if line.startswith('Bottlenecks')))
        # ``--full`` lists every handoff beneath the line, open ones first, and nothing else changes.
        full = portfolio.render_portfolio(result, full=True).splitlines()
        rows = [line for line in full if line.startswith('  DRAG')]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1].rstrip(), '  DRAG     alpha alpha/A-1 dispatch 8h9m eligible, budget 2h0m')
        self.assertEqual(rows[2].rstrip(), '  DRAG     alpha alpha/A-2 decision 1h44m gross, attribution unknown, '
                                           'budget 1h0m \u00b7 provisional')
        self.assertTrue(rows[3].endswith('quiet: handoff ended') and rows[4].endswith('quiet: handoff ended'))
        emitted = json.loads(result.document.to_json())['bottlenecks']
        self.assertEqual([row['drag']['stage'] for row in emitted][:2], ['dispatch', 'decision'])
        self.assertIsNone(next(row for row in emitted if row['subject'].endswith('A-2|decision|ref-A-2'))
                          ['drag']['eligible_s'])

    def test_a_workspace_reading_one_wait_twice_never_counts_it_twice(self):
        self.members('alpha')
        twice = reader(obligations=lambda name: [waiting('lane:a', 'adapter')] * 2
                       if name == 'alpha' else ())
        result = self.read(read_member=twice)

        self.assertEqual([(row['workspace'], row['id']) for row in result.document.obligations],
                         [('alpha', 'r:org/app#10:adapter')])
        self.assertEqual(len(self.section(portfolio.render_portfolio(result))), 2)

    def test_an_unread_workspace_makes_the_wait_count_a_floor_never_a_total(self):
        self.members('alpha', 'beta')
        whole = self.waits('alpha', 'beta')

        def down(workspace, **kwargs):
            if workspace.name == 'beta':
                raise ValueError('boards are down')
            return whole(workspace, **kwargs)

        section = self.section(portfolio.render_portfolio(self.read(read_member=down)))
        self.assertEqual(section[0].split()[:3], ['OBLIGATIONS', '\u22656', 'loud'])

    def test_each_wait_stays_inside_both_bounds_however_many_workspaces_hold_one(self):
        names = [f'member-{index:02}' for index in range(12)]
        self.members(*names)
        result = self.read(read_member=self.waits(*names))
        text = portfolio.render_portfolio(result).splitlines()
        self.assertEqual(len(result.document.obligations), 72)
        self.assertLessEqual(len(text), 45)
        self.assertLessEqual(max(map(len, text)), 100)
        self.assertEqual(self.section('\n'.join(text))[-1], '  +66 more (--full)')

    def test_a_faulted_host_is_named_while_a_ready_and_a_silent_one_are_never_suspected(self):
        self.members('alpha', 'beta', 'gamma', 'delta')
        result = self.read(read_member=reader(tooling={
            'alpha': 'ready', 'beta': 'failed', 'gamma': 'unknown'}.get))
        tooling, = [line for line in portfolio.render_portfolio(result).splitlines()
                    if line.startswith('Tooling')]

        self.assertEqual(tooling, 'Tooling   FAULT beta \u00b7 unverified gamma')
        self.assertEqual((result.document.tool_faults, result.document.tooling_unverified),
                         (('beta',), ('gamma',)))

    def test_a_faulted_host_is_never_read_as_a_workspace_nobody_could_read(self):
        self.members('alpha')
        failed = reader(tooling=lambda name: 'failed' if name == 'alpha' else None)
        result = self.read(read_member=failed)
        self.assertTrue(result.document.complete)
        self.assertEqual([row.status for row in result.document.workspaces], ['ok', 'ok'])
        self.assertEqual((rows(result)['alpha'].status, rows(result)['alpha'].verdict),
                         ('ok', 'QUIET'))
        self.assertIn('Tooling   FAULT alpha', portfolio.render_portfolio(result))

    def test_a_run_of_faulted_hosts_stays_one_line_and_counts_the_rest(self):
        names = [f'member-{index:02}' for index in range(5)]
        self.members(*names)
        result = self.read(read_member=reader(tooling=lambda name: 'failed'))
        # Every workspace read here faulted, the Hub's own row beside its members.
        self.assertEqual(result.document.tool_faults, (*names, 'hub'))
        self.assertIn('Tooling   FAULT member-00, member-01, member-02 +3',
                      portfolio.render_portfolio(result).splitlines())

    def test_a_read_that_never_asked_about_tooling_prints_no_line_and_no_claim(self):
        self.members('alpha')
        result = self.read(read_member=reader())
        self.assertNotIn('Tooling', portfolio.render_portfolio(result))
        self.assertEqual((result.document.tool_faults, result.document.tooling_unverified),
                         ((), ()))

    def test_the_emitted_portfolio_carries_the_waits_and_drops_the_tables_it_has_none_of(self):
        self.members('alpha', 'beta')
        result = self.read(read_member=self.waits('alpha', 'beta'))
        emitted = json.loads(portfolio.portfolio_json(result.document))
        self.assertEqual([(row['workspace'], row['id'], row['loud'])
                          for row in emitted['obligations'][:2]],
                         [('alpha', 'r:org/app#10:adapter', True),
                          ('alpha', 'r:org/app#10:docs', True)])
        self.assertEqual(len(emitted['obligations']), 12)
        quiet = json.loads(portfolio.portfolio_json(self.read(read_member=reader()).document))
        self.assertNotIn('obligations', quiet)
        self.assertNotIn('tool_faults', quiet)
        self.assertNotIn('tooling_unverified', quiet)


class ChairmanTests(Fixture):
    """What a portfolio owes the viewer, and what it never reads as cleared."""

    def members(self, *names):
        for name in names:
            self.member(name, [(f'acme/{name}', 'deliverable')])
        self.hub()

    def test_only_the_asks_the_viewer_leads_are_counted_as_theirs(self):
        self.members('alpha')
        mine = AskItem(owners=('chairman', 'owner'), scope='lane:one', subject='the pin',
                       action='decide', age_s=600)
        theirs = [AskItem(owners=('owner', 'chairman'), scope=f'lane:{index}',
                          subject=f'their {index}', action='decide', age_s=600)
                  for index in range(8)]
        inner = reader(asks=lambda name: (mine, *theirs) if name == 'alpha' else ())
        result = self.read(read_member=inner, viewer='chairman')

        # The chairman moves one ask; the other eight only name it a watcher.
        self.assertEqual([row['subject'] for row in result.document.asks], ['the pin'])
        self.assertEqual(rows(result)['alpha'].asks_for_viewer, 1)
        self.assertEqual(result.document.watching, 8)
        self.assertEqual(json.loads(portfolio.portfolio_json(result.document))['watching'], 8)
        title, = [line for line in portfolio.render_portfolio(result).splitlines()
                  if line.startswith('NEEDS YOU')]
        self.assertEqual(title, 'NEEDS YOU  1 ask \u00b7 watching 8')

    def test_the_ask_section_shows_the_ask_line_and_never_the_row_cell(self):
        self.members('alpha', 'beta')
        mine = AskItem(owners=('chairman', 'owner'), scope='lane:one', subject='the pin',
                       action='decide', age_s=600)
        inner = reader(asks=lambda name: (mine,) if name == 'alpha' else ())
        result = self.read(read_member=inner, viewer='chairman')

        self.assertEqual([row['subject'] for row in result.document.asks], ['the pin'])
        lines = portfolio.render_portfolio(result).splitlines()
        self.assertIn('NEEDS YOU  1 ask', lines)
        # The per-row loop used to rebind ``asks`` to the last row's ASKS cell, so the
        # section iterated the string "0" and printed that instead of the ask line.
        self.assertIn('  alpha \u00b7 lane:one \u00b7 decide \u00b7 the pin \u00b7 '
                      + age_text(600), lines)
        self.assertFalse([line for line in lines if len(line.strip()) == 1], lines)

    def test_a_moving_workspace_still_shows_the_lane_whose_fix_missed(self):
        self.members('alpha')
        inner = reader(children=lambda name: [child('lane:fixes', 'MOVING')] if name == 'alpha'
                       else (),
                       interventions=lambda name: (attempted('lane:fixes'),) if name == 'alpha'
                       else (), state='MOVING')
        result = self.read(read_member=inner)

        self.assertEqual(rows(result)['alpha'].verdict, 'MOVING')
        shown, = [row for row in result.document.stalls if row['scope'] == 'lane:fixes']
        self.assertEqual(shown['workspace'], 'alpha')
        self.assertEqual(shown['state'], 'MOVING')
        self.assertIn('MISSED', shown['action'])
        text = portfolio.render_portfolio(result)
        self.assertIn('alpha \u00b7 lane:fixes', text)
        self.assertIn('re-run the canary', text)

    def test_a_workspace_read_whole_is_never_behind_a_working_fix(self):
        self.members('alpha')
        fixed = attempted('lane:fixes', state='WORKED', fixed_ago_s=600, still='',
                          due_in_s=3600)
        inner = reader(children=lambda name: [child('lane:fixes', 'MOVING')] if name == 'alpha'
                       else (),
                       interventions=lambda name: (fixed,) if name == 'alpha' else (),
                       state='MOVING')
        self.assertEqual(self.read(read_member=inner).document.stalls, ())

    def test_a_worked_fix_on_a_moving_lane_reaches_the_portfolio(self):
        self.members('alpha', 'beta')
        fixed = attempted('lane:fixes', state='WORKED', fixed_ago_s=600, due_in_s=3600,
                          receipt='https://github.com/acme/alpha/issues/1#issuecomment-4',
                          proofs=(ProofRow('pr', 'acme/alpha#7', True),))
        result = self.read(read_member=reader(
            children=lambda name: [child('lane:fixes', 'MOVING')] if name == 'alpha' else (),
            interventions=lambda name: (fixed,) if name == 'alpha' else (), state='MOVING'))

        self.assertIn('Interventions 1 WORKED', portfolio.render_portfolio(result).splitlines())
        shown, = json.loads(portfolio.portfolio_json(result.document))['interventions']
        self.assertEqual((shown['workspace'], shown['state'], shown['receipt'], shown['on_scopes']),
                         ('alpha', 'WORKED', fixed.receipt, ['lane:fixes']))
        listed = render_interventions(result.document)
        self.assertIn('WORKED   alpha \u00b7 lane:fixes \u00b7 owner \u2192 owner', listed)
        self.assertIn('  proof  pr:acme/alpha#7 met', listed)
        self.assertIn(f'  link   {fixed.receipt}', listed)

    def test_the_portfolio_counts_each_state_and_lists_what_failed_first(self):
        self.members('alpha', 'beta')
        held = dict(alpha=(attempted('lane:a', state='WORKED', fixed_ago_s=60),
                           attempted('lane:b', state='ACTING', due_in_s=600)),
                    beta=(attempted('lane:c', state='UNKNOWN'),
                          attempted('lane:d', state='MISSED', due_in_s=600, fixed_ago_s=60,
                                    still='silent')))
        result = self.read(read_member=reader(interventions=lambda name: held.get(name, ())))

        self.assertIn('Interventions 1 ACTING \u00b7 1 MISSED \u00b7 1 WORKED \u00b7 1 UNKNOWN',
                      portfolio.render_portfolio(result).splitlines())
        self.assertEqual([(row['state'], row['workspace']) for row in result.document.interventions],
                         [('MISSED', 'beta'), ('ACTING', 'alpha'), ('UNKNOWN', 'beta'),
                          ('WORKED', 'alpha')])

    def test_an_unread_workspace_makes_the_intervention_counts_floors_never_zero(self):
        self.members('alpha', 'beta')
        quiet = reader()

        def down(workspace, **kwargs):
            if workspace.name == 'beta':
                raise ValueError('boards are down')
            return quiet(workspace, **kwargs)

        result = self.read(read_member=down)
        self.assertIn('Interventions unread (1 workspace)',
                      portfolio.render_portfolio(result).splitlines())
        self.assertEqual(result.document.interventions_unread, ('beta',))
        self.assertIn('UNREAD  beta:', render_interventions(result.document))

        def some(workspace, **kwargs):
            if workspace.name == 'beta':
                raise ValueError('boards are down')
            return reader(interventions=lambda _: (attempted('lane:a'),))(workspace, **kwargs)

        self.assertIn('Interventions \u22652 MISSED \u00b7 unread (1 workspace)',
                      portfolio.render_portfolio(self.read(read_member=some)).splitlines())

    def test_many_interventions_stay_inside_both_bounds_and_drop_worked_first(self):
        names = [f'member-{index:02}' for index in range(12)]
        self.members(*names)
        result = self.read(read_member=reader(
            asks=lambda name: [ask(f'{name} {index}') for index in range(30)],
            children=lambda name: [child(f'lane:{index}', 'SILENT', NO_ACTION)
                                   for index in range(20)],
            interventions=lambda name: [
                attempted(f'lane:{index}', state='MISSED' if index < 2 else 'WORKED',
                          fixed_ago_s=60) for index in range(40)]))
        total = len(result.document.interventions)
        self.assertEqual(total, 520)

        text = portfolio.render_portfolio(result).splitlines()
        self.assertLessEqual(len(text), 45)
        self.assertLessEqual(max(map(len, text)), 100)

        emitted = portfolio.portfolio_json(result.document)
        self.assertLess(len(emitted.encode()), 100_000)
        bounded = json.loads(emitted)
        kept = bounded['interventions']
        self.assertEqual(len(kept) + bounded['omitted']['interventions'], total)
        self.assertEqual(sum(row['state'] == 'MISSED' for row in kept), min(len(kept), 26))
        whole = json.loads(portfolio.portfolio_json(result.document, full=True))
        self.assertEqual(len(whole['interventions']), total)

    def test_an_unread_inbox_is_never_rendered_as_a_cleared_one(self):
        self.members('alpha', 'beta')
        unread = self.read(read_member=reader(unread=2))
        text = portfolio.render_portfolio(unread)

        self.assertEqual(row_of(text, 'alpha')[-3:], ['2', 'unread', '0'])
        self.assertIn('asks \u22650', text)
        self.assertIn('inbox unread (2 boards)', text)

        clean = self.read(read_member=reader())
        cleared = portfolio.render_portfolio(clean)
        self.assertEqual(row_of(cleared, 'alpha')[-3:], ['2', '0', '0'])
        self.assertIn('asks 0', cleared)
        self.assertNotIn('inbox', cleared)
        self.assertIn('NEEDS YOU  nothing', cleared.splitlines())

        self.assertNotIn('NEEDS YOU  nothing', text)
        self.assertIn('NEEDS YOU  unread \u00b7 \u22650 asks', text.splitlines())
        self.assertIn('portfolio \u00b7 UNKNOWN', text)
        emitted = json.loads(portfolio.portfolio_json(unread.document))
        self.assertEqual((emitted['complete'], emitted['inboxes_unread']), (False, 3))
        self.assertEqual([row['boards_unread'] for row in emitted['workspaces']], [2, 2, 2])
        # Every merge was read, so those counts are no floor.
        self.assertIn('merged 3 / 3 / 3', text)

    def test_one_obligation_read_twice_keeps_every_receipt_and_action_and_the_oldest_age(self):
        self.members('alpha', 'beta')
        home = 'https://github.com/acme/beta/issues/1#issuecomment-2'
        other = 'https://github.com/acme/elsewhere/issues/1#issuecomment-1'

        def asks(name):
            facts = dict(owners=('owner',), scope='lane:x', subject='the pin')
            if name == 'alpha':
                return (AskItem(**facts, action='land it', receipt=other, id='Pin#1:go',
                                since=stamp(5), age_s=5 * 3600),)
            if name == 'beta':
                return (AskItem(**facts, action='rule on it', receipt=home, id='pin#1:go',
                                since=stamp(2), age_s=2 * 3600),)
            return ()

        shown, = self.read(read_member=reader(asks=asks)).document.asks
        self.assertEqual(shown['workspace'], 'beta')
        self.assertEqual((shown['receipt'], shown['sources']), (home, (home, other)))
        self.assertEqual(shown['action'], 'rule on it \u00b7 land it')
        self.assertEqual((shown['since'], shown['age_s']), (stamp(5), 5 * 3600))


if __name__ == '__main__':
    unittest.main()
