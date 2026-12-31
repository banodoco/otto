"""Mechanical CLI flag allowlist for P3-2.

Walks the shipped parser (`otto.cli._parser()`) and fails on any flag outside the
recorded allowlist, so flag proliferation is caught at review. The allowlist is the
accepted flag set recorded with P3-2's per-verb mapping table
(`dev/projects/p3-strata-cli-and-pack-composition/evidence/p3-2-flag-map.md`): a
deliberate new flag is added here and to that table in the same change.

"""
import argparse
import copy
import unittest

from otto.cli import _parser


def _flag_inventory(parser, path=()):
    """verb path -> frozenset of its flags, excluding the implicit -h/--help."""
    inventory = {}
    flags = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            continue
        for option in action.option_strings:
            if option not in ("-h", "--help"):
                flags.add(option)
    inventory[" ".join(path) or "(root)"] = frozenset(flags)
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                inventory.update(_flag_inventory(sub, path + (name,)))
    return inventory


def _subparsers(parser):
    """The parser's verb table — argparse's own ``_SubParsersAction``."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action


def _unexpected_flags(inventory, allowlist):
    """``verb -> sorted flags`` the allowlist does not accept for that verb."""
    return {verb: sorted(flags - allowlist.get(verb, frozenset()))
            for verb, flags in inventory.items()
            if flags - allowlist.get(verb, frozenset())}


def _verbs_outside(inventory, allowlist):
    """The verb spellings (a public alias is one) the allowlist does not record."""
    return sorted(set(inventory) - set(allowlist))


def _parser_with_injected_flag(flag="--frobnicate"):
    """The live parser with one unlisted flag added to ``plan``."""
    parser = copy.deepcopy(_parser())
    _subparsers(parser).choices["plan"].add_argument(flag, action="store_true")
    return parser


def _parser_with_injected_alias(alias="plan-alias"):
    """The live parser with one extra public spelling for ``plan``."""
    parser = copy.deepcopy(_parser())
    choices = _subparsers(parser).choices
    choices[alias] = choices["plan"]
    return parser


#: verb -> the exact set of flags P3-2 accepts for it.
ALLOWLIST = {
    '(root)': frozenset({'--root', '--version'}),
    'plan': frozenset({'--actor', '--apply', '--at', '--audience', '--block', '--collection',
                       '--day', '--dependencies', '--due-only', '--group-by', '--initiative', '--item',
                       '--json', '--me', '--org', '--overdue', '--priority', '--project',
                       '--sort', '--source', '--view', '--week', '--workspace', '--zone'}),
    'today': frozenset({'--actor', '--at', '--day', '--json', '--next-actor', '--source', '--view', '--week', '--zone'}),
    'work': frozenset(),
    'work calendar': frozenset({'--at', '--json', '--kind', '--revision', '--source', '--stale-days', '--zone'}),
    'work edit': frozenset({'--apply', '--at', '--json', '--source', '--zone'}),
    'work insert': frozenset({'--at', '--json', '--source', '--zone'}),
    'work event': frozenset({'--actor', '--apply', '--at', '--event-id', '--evidence', '--json',
                            '--offer', '--recorded-at', '--source', '--subject', '--zone'}),
    'work portfolio': frozenset({'--at', '--audience', '--day', '--json', '--week', '--zone'}),
    'accounting': frozenset({}),
    'accounting ingest-local': frozenset({'--json', '--sessions', '--store'}),
    'accounting session-usage': frozenset({'--json'}),
    'adherence': frozenset({'--artifact-windows', '--json', '--lane', '--now', '--record', '--window-seconds', '--windows'}),
    'agent-test': frozenset({}),
    'agent-test checkout': frozenset({'--artifact-boundary', '--blinded', '--no-prior-artifacts'}),
    'agent-test coverage': frozenset({}),
    'agent-test judge': frozenset({'--checkout', '--report'}),
    'agent-test list': frozenset({}),
    'agent-test prompt': frozenset({'--checkout', '--upstream', '--upstream-report'}),
    'agent-test status': frozenset({}),
    'appointments': frozenset({}),
    'appointments inspect': frozenset({'--json', '--live', '--project', '--state-dir', '--workspace', '--workspace-name'}),
    'appointments list': frozenset({'--json', '--live', '--project', '--state-dir', '--workspace', '--workspace-name'}),
    'board': frozenset({}),
    'board ensure': frozenset({'--bindings', '--body', '--json', '--reconcile', '--repo', '--title'}),
    'board health': frozenset({'--board', '--cache-dir', '--fixture', '--issue', '--json', '--now', '--repo', '--run', '--settings', '--tick-receipts', '--trusted-author'}),
    'board outstanding': frozenset({'--board', '--cache-dir', '--fixture', '--issue', '--json', '--missing-source', '--now', '--repo', '--run', '--settings', '--snapshot', '--source', '--to', '--to-session', '--trusted-author'}),
    'board post': frozenset({'--actor', '--actor-session', '--board', '--interrupt', '--issue', '--json', '--message-file', '--project', '--reason', '--reconcile', '--repo', '--run'}),
    'board read': frozenset({'--actionable-type', '--board', '--cache-dir', '--fail-on-unparsed-requests', '--issue', '--json', '--repo', '--run', '--scan', '--tail', '--to', '--to-session', '--trusted-author', '--watermark'}),
    'board repair-root': frozenset({'--dry-run', '--issue', '--json', '--poster', '--repo', '--run'}),
    'board reset-reserved': frozenset({'--attempt-id', '--dry-run', '--evidence', '--json', '--operation-id'}),
    'board sender': frozenset({'--actor-session', '--for', '--initialize', '--install', '--json'}),
    'board watch': frozenset({'--actionable-type', '--binding-id', '--board', '--cache-dir', '--capture-watermark', '--generation', '--issue', '--json', '--repo', '--run', '--state-dir', '--to', '--to-session', '--trusted-author', '--watermark'}),
    'board watermark': frozenset({'--board', '--cache-dir', '--issue', '--json', '--repo', '--run'}),
    'broker': frozenset({}),
    'broker schema': frozenset({'--out'}),
    'broker verify': frozenset({'--decision', '--json'}),
    'calibrate': frozenset({}),
    'calibrate calibrate': frozenset({'--corpus', '--out', '--pin', '--pin-repo', '--repo', '--tasks'}),
    'calibrate capture': frozenset({'--base', '--brief', '--brief-file', '--clean-config', '--context', '--hard-stuff', '--hidden', '--id', '--kind', '--no-verify', '--out-dir', '--overlay', '--pin', '--reference', '--repo', '--route', '--rubric-summary', '--visible', '--watch-outs', '--writable'}),
    'calibrate card': frozenset({'--accept-nits', '--allow-unknown-scope', '--format', '--out', '--require-judge', '--reviews', '--synthesis'}),
    'calibrate ec2': frozenset({'--arms', '--budget-minutes', '--campaign-id', '--collect', '--corpus-ref', '--dry-run', '--host-name', '--judge-model', '--live', '--max-job-minutes', '--mode', '--repeat', '--repo-ref', '--reserve-minutes', '--size', '--state-dir', '--tasks', '--tools', '--workspace'}),
    'calibrate export-blind': frozenset({'--materialize-repo'}),
    'calibrate judge': frozenset({'--allow-run-dir', '--model', '--out', '--thinking', '--timeout'}),
    'calibrate ledger': frozenset({'--db'}),
    'calibrate ledger export': frozenset({'--csv'}),
    'calibrate ledger status': frozenset({'--campaign'}),
    'calibrate materialize': frozenset({'--dest', '--phase', '--repo', '--trial'}),
    'calibrate post-issue': frozenset({'--accept-nits', '--allow-unknown-scope', '--dry-run', '--issue', '--repo', '--require-judge', '--reviews', '--run', '--synthesis'}),
    'calibrate probe': frozenset({'--arms', '--arms-file', '--mode', '--out', '--timeout'}),
    'calibrate review': frozenset({'--allow-run-dir', '--judge-id', '--out', '--pre-review'}),
    'calibrate run': frozenset({'--accept-nits', '--allow-unknown-scope', '--arms', '--arms-file', '--budget', '--corpus', '--fail-fast', '--jobs', '--ledger', '--live', '--mode', '--no-ledger', '--out', '--pin', '--pin-repo', '--repeat', '--repo', '--require-judge', '--seed', '--subagent-arm', '--tasks', '--units'}),
    'calibrate synthesize': frozenset({'--model', '--out', '--thinking', '--timeout'}),
    'calibrate unblind': frozenset({'--blind-id', '--ledger', '--no-ledger', '--reviews'}),
    'chat': frozenset({}),
    'chat attach': frozenset({'--coordination', '--expected-generation', '--holder', '--issue', '--json', '--operation-id', '--repo-id', '--routes'}),
    'chat directory': frozenset({'--assignments', '--json', '--liveness', '--out'}),
    'chat next': frozenset({'--comments', '--cursor', '--cursor-file', '--issue', '--json', '--owner-id', '--repo-id', '--routes', '--timeout', '--wait'}),
    'chat start': frozenset({'--coordination', '--holder', '--issue', '--json', '--operation-id', '--repo-id', '--routes'}),
    'chat take-over': frozenset({'--coordination', '--expected-generation', '--holder', '--issue', '--json', '--operation-id', '--repo-id', '--routes'}),
    'check': frozenset({'--base', '--body-file', '--event'}),
    'claim': frozenset({'--appointment', '--claimant', '--json', '--receipt-file', '--state-dir'}),
    'comms': frozenset({}),
    'comms ack': frozenset({'--issue', '--json', '--repo', '--run', '--session', '--state-dir'}),
    'comms check-in': frozenset({'--ack', '--actor', '--actor-session', '--blocked', '--body-file', '--did', '--issue', '--json', '--next', '--repo', '--role', '--run', '--slot', '--state', '--to', '--to-session'}),
    'comms dive-brief': frozenset({'--board', '--json', '--pass', '--scope', '--window'}),
    'comms dive-record': frozenset({'--actor', '--actor-session', '--body-file', '--json', '--role', '--run', '--slot', '--to', '--to-session'}),
    'comms inbox': frozenset({'--issue', '--json', '--repo', '--role', '--run', '--session', '--state-dir'}),
    'comms lines': frozenset({'--json', '--role', '--session'}),
    'comms resolve': frozenset({'--issue', '--json', '--note', '--reply-to', '--repo', '--run', '--session', '--state-dir'}),
    'comms send': frozenset({'--actor', '--actor-session', '--body-file', '--for-ask', '--issue', '--json', '--kind', '--message-id', '--reply-to', '--repo', '--run'}),
    'comms show': frozenset({'--issue', '--json', '--repo', '--run'}),
    'contract': frozenset({}),
    'contract verify': frozenset({'--contract', '--json'}),
    'docs': frozenset({}),
    'docs grammar': frozenset({'--check', '--path', '--write'}),
    'gh': frozenset({}),
    'gh checks': frozenset({'--interval', '--json', '--operation', '--timeout', '--watch'}),
    'gh read': frozenset({'--operation'}),
    'graph': frozenset({}),
    'graph capture': frozenset({'--carried', '--out', '--release', '--repo'}),
    'graph resolve': frozenset({'--graph', '--json', '--local'}),
    'guidance': frozenset({}),
    'guidance list': frozenset({'--json'}),
    'guidance show': frozenset({'--json'}),
    'host': frozenset({}),
    'host artifacts': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--session', '--state-dir'}),
    'host capabilities': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--native-id', '--session', '--state-dir', '--url'}),
    'host controller-serve': frozenset({'--omp-executable', '--state-dir'}),
    'host controller-shutdown': frozenset({'--state-dir'}),
    'host deliver': frozenset({'--adapter', '--base-url', '--binding-id', '--digest', '--generation', '--json', '--message-id', '--mode', '--session', '--state-dir', '--text', '--text-file'}),
    'host heartbeat': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--session', '--state-dir'}),
    'host observe': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--session', '--state-dir'}),
    'host reconcile': frozenset({'--adapter', '--base-url', '--binding-id', '--digest', '--generation', '--json', '--message-id', '--session', '--state-dir'}),
    'host restart': frozenset({'--adapter', '--base-url', '--binding-id', '--cap', '--generation', '--json', '--kind', '--session', '--state-dir'}),
    'host schedule': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--readback', '--session', '--slot-table', '--state-dir'}),
    'host start': frozenset({'--actor', '--adapter', '--adopt', '--base-url', '--binding-id', '--changes-evidence', '--confirmation-evidence', '--confirmed-by', '--generation', '--governing-owner', '--json', '--native-id', '--predecessor-pid', '--retirement-evidence', '--run', '--session', '--state-dir', '--url'}),
    'host stop': frozenset({'--adapter', '--base-url', '--binding-id', '--generation', '--json', '--session', '--state-dir'}),
    'host-profile': frozenset({}),
    'host-profile resolve': frozenset({'--json', '--profile'}),
    'ci': frozenset(),
    'ci plan': frozenset({'--github'}),
    'ci run': frozenset({'--base', '--projects', '--receipt', '--scope', '--tree'}),
    'ci audit': frozenset({'--github', '--receipt'}),
    'impact': frozenset({'--base', '--candidate', '--full', '--groups'}),
    'lanes': frozenset({'--alert-command', '--config', '--control', '--dry-run', '--free-disk-gib', '--json', '--lane', '--launch', '--model', '--resume', '--session-root', '--timeout', '--workspace'}),
    'launch': frozenset({'--assignment', '--backend', '--board', '--cadence', '--claimant', '--dispatcher-command', '--dry-run', '--fallback', '--focus', '--host', '--json', '--lane', '--lane-mode', '--lead-board', '--model', '--owner-hold', '--profile', '--project', '--project-mode', '--reference-doc', '--release', '--repo', '--role', '--role-guidance', '--route', '--run-id', '--size', '--state-dir', '--target', '--task', '--test-cmd', '--ttl-seconds', '--workspace', '--workspace-name'}),
    'list': frozenset({}),
    'new': frozenset({'--apply', '--ci', '--name', '--pack-source', '--pin-commit', '--pin-tag', '--preview', '--repo-root', '--root', '--template', '--title', '--without-vision'}),
    'packs': frozenset({}),
    'packs check': frozenset({'--external-start', '--external-submission', '--json', '--run-batches'}),
    'packs add': frozenset({'--commit', '--origin', '--repo', '--select'}),
    'packs list': frozenset({'--json'}),
    'packs ratchet': frozenset({'--floor', '--json'}),
    'packs remove': frozenset({'--apply', '--expect', '--json'}),
    'packs show': frozenset({'--json'}),
    'packs update': frozenset({'--apply', '--commit', '--expect', '--json', '--repo'}),
    'packs decline': frozenset({'--authority', '--json'}),
    'packs reopen': frozenset({'--json'}),
    'packs status': frozenset({'--json', '--lease-store', '--now'}),
    'permissions': frozenset({}),
    'permissions check': frozenset({'--action', '--actor', '--amount', '--broker-allowlist', '--json', '--platform-allowlist', '--verify-fences'}),
    'permissions digest': frozenset({'--day', '--json', '--store'}),
    'permissions flag': frozenset({'--action', '--actor', '--amount', '--id', '--json', '--ref', '--store', '--undo'}),
    'permissions grant': frozenset({'--action', '--actor', '--approval-file', '--by', '--ceiling', '--decision', '--expires', '--json', '--notify', '--revision', '--rule', '--store', '--supersedes', '--write'}),
    'permissions revoke': frozenset({'--approval-file', '--by', '--json', '--rule', '--store', '--write'}),
    'permissions show': frozenset({'--json'}),
    'permissions tighten': frozenset({'--approval-file', '--by', '--decision', '--json', '--notify', '--rule', '--store', '--write'}),
    'pipeline': frozenset({}),
    'pipeline list': frozenset({}),
    'pipeline show': frozenset({}),
    'pin-instructions': frozenset({'--ack', '--actor-session', '--for', '--json'}),
    'pulse': frozenset({'--actor-session', '--at', '--because', '--by', '--did', '--expect', '--for', '--full', '--interventions', '--json', '--managed', '--possible-systemic', '--proof', '--recheck', '--reviews', '--window'}),
    'routing': frozenset({}),
    'routing clear': frozenset({'--json', '--project', '--routing', '--state', '--state-dir', '--workspace'}),
    'routing override': frozenset({'--for', '--json', '--project', '--reason', '--routing', '--state', '--state-dir', '--until', '--workspace'}),
    'routing pause': frozenset({'--for', '--json', '--reason', '--state', '--state-dir', '--until'}),
    'routing prefer': frozenset({'--json', '--reason', '--routing', '--state', '--state-dir', '--until', '--workspace'}),
    'routing record-outcome': frozenset({'--billing', '--for', '--json', '--observed', '--quota-exhausted', '--reason', '--requested', '--state', '--state-dir'}),
    'routing preview': frozenset({'--allocation', '--candidate', '--explicit', '--intent', '--json', '--project', '--routing', '--state', '--state-dir', '--target', '--template', '--workspace'}),
    'routing apply': frozenset({'--allocation', '--candidate', '--explicit', '--expect', '--intent', '--json', '--project', '--routing', '--state', '--state-dir', '--target', '--template', '--workspace'}),
    'routing resume': frozenset({'--json', '--state', '--state-dir'}),
    'routing status': frozenset({'--allocation', '--json', '--project', '--routing', '--state', '--state-dir', '--target', '--workspace'}),
    'routing switch': frozenset({'--compact', '--dry-run', '--expires', '--json', '--lane', '--no-compact', '--owner', '--project', '--reason', '--route', '--routing', '--session', '--state', '--state-dir', '--to', '--workspace'}),
    'routing undo': frozenset({'--json', '--routing', '--state', '--state-dir', '--workspace'}),
    'run': frozenset({}),
    'run check-start': frozenset({'--json', '--record'}),
    'run prepare': frozenset({'--authority', '--board', '--custody', '--hold-clearance', '--host', '--json', '--lane', '--manager', '--owner-decision', '--project', '--proof-command', '--proof-owner', '--proof-venue', '--release', '--reservation', '--review-allowance', '--run-start', '--session', '--source', '--task'}),
    'schedule': frozenset({}),
    'schedule add': frozenset({'--backend', '--command', '--dry-run', '--interval', '--json', '--lock-path', '--log-path', '--name', '--state-dir', '--timeout', '--unit-dir', '--working-dir'}),
    'schedule disable': frozenset({'--backend', '--dry-run', '--json', '--name', '--state-dir', '--unit-dir'}),
    'schedule doctor': frozenset({'--backend', '--json', '--name', '--state-dir', '--unit-dir'}),
    'schedule enable': frozenset({'--backend', '--dry-run', '--json', '--name', '--state-dir', '--unit-dir'}),
    'schedule list': frozenset({'--backend', '--json', '--name', '--state-dir', '--unit-dir'}),
    'schedule remove': frozenset({'--backend', '--dry-run', '--json', '--name', '--state-dir', '--unit-dir'}),
    'schedules': frozenset({'--default-check-in', '--format', '--json', '--out'}),
    'session': frozenset({}),
    'session history': frozenset({'--board', '--json', '--manifests', '--run', '--task', '--usage'}),
    'session tree': frozenset({'--board', '--json', '--manifests', '--run', '--summary', '--task', '--usage'}),
    'settings': frozenset({}),
    'setup': frozenset({'--apply', '--candidate', '--ci', '--context', '--intake', '--owner', '--protect-path', '--repo-root'}),
    'skills': frozenset({}),
    'skills build': frozenset({}),
    'skills check': frozenset({}),
    'skills install': frozenset({'--destination', '--dry-run', '--out'}),
    'task': frozenset({}),
    'task flow': frozenset({'--at', '--json', '--window-seconds'}),
    'task pulse': frozenset({'--at', '--full', '--hours', '--json', '--window-seconds'}),
    'task queue': frozenset({'--at', '--json', '--owed-by', '--window-seconds'}),
    'task ready': frozenset({'--at', '--free', '--json', '--window-seconds'}),
    'task-events': frozenset({}),
    'task-events emit': frozenset({'--actor', '--board', '--commit', '--json', '--kind', '--meta',
                                   '--plan', '--reason', '--remote', '--repo', '--route', '--task'}),
    'task-events show': frozenset({'--json', '--plan', '--repo'}),
    'task-events sync': frozenset({'--json', '--plan', '--remote', '--repo'}),
    'tool': frozenset({'--input-root', '--json', '--out'}),
    'transition': frozenset({'--dry-run'}),
    'transitions': frozenset({}),
    'transitions list': frozenset({}),
    'transitions show': frozenset({}),
    'upgrade': frozenset({'--apply', '--authority', '--intake', '--owner', '--pin-commit', '--pin-tag', '--preview', '--previous-package', '--protect-path', '--repo-root', '--template-version'}),
    'usage': frozenset({}),
    'usage record': frozenset({'--actor', '--basis', '--evidence', '--host-binding', '--input-tokens', '--invocation-id', '--json', '--model', '--observed-at', '--output-tokens', '--override', '--provider', '--reasoning-effort', '--role', '--route', '--run', '--store', '--supersedes', '--task', '--total-tokens'}),
    'usage summary': frozenset({'--json', '--store'}),
    'views': frozenset({}),
    'views generate': frozenset({}),
    'wake-role': frozenset({'--account', '--at', '--attempt-id', '--board-issue', '--cache-dir', '--comment-id', '--deploy-root', '--envelope', '--event-secret-file', '--exit', '--health-observations', '--instance-id', '--json', '--lease-store', '--ledger', '--manifests', '--operation-id', '--reason', '--repo', '--role', '--run', '--session', '--state-dir', '--tail-limit', '--trusted-sender', '--ttl-seconds'}),
    'workstreams': frozenset({'--all', '--format', '--json', '--no-shared', '--role', '--search', '--shared'}),
}


class FlagAllowlistTests(unittest.TestCase):
    def test_no_flag_outside_the_allowlist(self):
        unexpected = _unexpected_flags(_flag_inventory(_parser()), ALLOWLIST)
        self.assertEqual(
            unexpected, {},
            f"flags outside the P3-2 allowlist: {unexpected}")

    def test_no_verb_spelling_outside_the_allowlist(self):
        # argparse records a public alias as its own verb spelling, so a rename
        # that silently adds or drops one is refused here, not only by the
        # per-flag comparison above.
        outside = _verbs_outside(_flag_inventory(_parser()), ALLOWLIST)
        self.assertEqual(
            outside, [],
            f"verb spellings outside the P3-2 allowlist: {outside}")

    def test_the_allowlist_names_no_retired_verb(self):
        inventory = _flag_inventory(_parser())
        stale = sorted(set(ALLOWLIST) - set(inventory))
        self.assertEqual(
            stale, [],
            f"allowlist names verbs the parser no longer has: {stale}")

    def test_an_injected_unlisted_flag_is_refused(self):
        inventory = _flag_inventory(_parser_with_injected_flag())
        self.assertEqual(
            {"plan": ["--frobnicate"]}, _unexpected_flags(inventory, ALLOWLIST),
            "the check must name the flag and the verb that carries it")
        self.assertEqual([], _verbs_outside(inventory, ALLOWLIST),
                         "a new flag does not invent a verb")

    def test_an_injected_public_alias_is_refused(self):
        inventory = _flag_inventory(_parser_with_injected_alias())
        self.assertEqual(["plan-alias"], _verbs_outside(inventory, ALLOWLIST),
                         "an unrecorded spelling of a verb is refused by name")
        self.assertEqual(["plan-alias"], sorted(_unexpected_flags(inventory, ALLOWLIST)),
                         "the alias's own row is not in the allowlist")

    def test_synonym_clusters_are_pinned_for_the_rename_plan(self):
        """A silent collapse of a synonym cluster is caught; see the mapping table."""
        inventory = _flag_inventory(_parser())
        self.assertEqual(
            sorted(v for v, f in inventory.items() if {'--json', '--format'} <= f),
            ['schedules', 'workstreams'])
        self.assertEqual(
            sorted(v for v, f in inventory.items() if {'--to', '--to-session'} <= f),
            ['board outstanding', 'board read', 'board watch', 'comms check-in',
             'comms dive-record'])


if __name__ == "__main__":
    unittest.main()
