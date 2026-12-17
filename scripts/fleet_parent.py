"""Incumbent-only Fleet event loop. No starter, migration, transfer, or issuer."""
from datetime import timedelta
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from uuid import UUID, uuid4

from otto import dispatch_reserved
from otto.dispatch_capacity import _hash
from scripts.fleet_inbox import BOARDS, LANE, ROLE, FleetInbox, dev, require
from scripts.otto_dev_status import _check
from scripts.fleet_owner import OwnerRecords
from scripts.fleet_proof import preflight
from scripts.fleet_board import verify_action, verify_approval, verify_pin


def check_layout(root):
    """Workspace-write also grants writable temporary roots. Keep control outside."""
    require(root.is_absolute() and root.resolve(strict=True)==root, 'unresolved host root')
    writable = [Path('/tmp'),Path('/var/tmp'),Path('/dev/shm')]
    writable += [Path(os.environ[key]) for key in ('TMPDIR','TMP','TEMP','CODEX_HOME')
                 if os.environ.get(key)]
    if os.environ.get('HOME'):
        writable.append(Path(os.environ['HOME'])/'.codex')
    for candidate in writable:
        path = candidate.resolve()
        require(candidate.is_absolute() and not root.is_relative_to(path)
                and not path.is_relative_to(root), 'host overlaps a writable temporary or agent root')
    for relative in ('run','control','otto','control/fleet-owner'):
        path = root/relative
        require(not path.is_symlink() and path.resolve()==path, 'redirected control path')


def _peer(connection):
    return struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


class Readback:
    """Linux private local control socket. Only the pinned supervisor may answer."""
    def __init__(self, path, uid, context):
        require(type(uid) is int and uid >= 0 and uid != os.geteuid(), 'independent supervisor required')
        self.path, self.uid, self.context = path, uid, context

    def __call__(self, operation, **query):
        request = dict(context=self.context, nonce=uuid4().hex, operation=operation, query=query)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
            conn.settimeout(5)
            conn.connect(str(self.path))
            require(_peer(conn) == self.uid, 'wrong supervisor')
            payload = json.dumps(request).encode()
            require(conn.send(payload) == len(payload), 'truncated request')
            raw, _, flags, _ = conn.recvmsg(65536)
            require(raw and flags == 0, 'missing or truncated readback')
            reply = json.loads(raw)
        require(reply['request_sha256'] == _hash(request) and reply['current'] is True
                and type(reply['until']) is int and time.time() < reply['until'] <= time.time()+60,
                'stale or unbound readback')
        return reply['result']


def read_plan(coord, base):
    """Use only the separately approved coordinator commit, never its working tree."""
    require(re.fullmatch('[a-f0-9]{40}', base), 'unapproved coordinator pin')
    _check(coord, base)
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp)
        archive = tree/'source.tar'
        subprocess.run(['git','archive','--format=tar','--output',str(archive),base,
                        'scripts','otto','dev'], cwd=coord, check=True, timeout=30)
        subprocess.run(['tar','-xf',str(archive)], cwd=tree, check=True, timeout=30)
        result = subprocess.check_output([sys.executable,'-I','-B','-c',"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from scripts.fleet_operations import plan
from otto.managed_models import load_profile, permit_fragment
profile = load_profile(Path('dev'))
permit_fragment(profile)
print(json.dumps([plan(),profile]))
"""], cwd=tree, env={'LANG':'C.UTF-8'}, timeout=30)
    _check(coord, base)
    cards, profile = json.loads(result)
    require({c['project'] for c in cards.values()} == set(BOARDS), 'different Fleet plan')
    return cards, profile


class Parent:
    """One instance inside the existing, locked Cloud client, after custody checks."""
    def __init__(self, client, writer, proc, session, lock, *, owner_fd=None):
        self.lock = lock
        self.client, self.writer, self.proc, self.session = client, writer, proc, session
        self.rpc = threading.Lock()
        cfg = self.cfg = json.loads((dev.HERE/'host.json').read_text())
        self.root = Path(cfg['root'])
        self.pins = cfg['fleet_parent']
        self._installed()
        dev.configure_proof_gate(cfg)
        preflight()
        live = client.invoke('status')
        self.identity = {k:live['binding'][k] for k in ('session','pid','generation')}
        self._status(live)
        store = dispatch_reserved.HandoffIndex(self.root/'control/author-handoffs.sqlite3')
        require(list(store.binding[1:]) == cfg['index'], 'journal changed')
        context = dict(run=dev.RUN, role=ROLE, dispatcher=self.identity, host_sha256=_hash(cfg))
        if self.pins.get('source') == 'owner':
            require('uid' not in self.pins, 'ambiguous authority')
            self.read = OwnerRecords(self.root/'control/fleet-owner', owner_fd, context, durable=True)
        else:
            require(owner_fd is None and 'source' not in self.pins, 'unknown authority')
            self.read = Readback(self.root/'control/fleet-supervisor.sock', self.pins['uid'], context)
        require(self.read('sealed') is True, 'legacy intake or missing supervision')
        self.cards, self.profile = read_plan(client.COORD, self.pins['base'])
        self.plan_digest = _hash([self.cards,self.profile])
        self.box = FleetInbox(store,cfg,self.identity,readiness=self.ready,read_effects=self.effects)

    def _installed(self):
        c, w = self.client, self.writer
        check_layout(self.root)
        lock = self.root/'run/client.lock'
        require(not lock.is_symlink() and os.path.samestat(os.fstat(self.lock.fileno()), lock.stat()),
                'wrong incumbent lock')
        # A separate open must conflict. Reassert on the provided descriptor
        # only after proving the incumbent already holds the lock.
        with lock.open('r') as probe:
            try:
                fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise ValueError('client lock free')
        fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(c.ROOT == self.root and c.RUN == self.root/'run' and c.COORD == self.root/'otto'
                and c.dev is dev and w.fleet is c and c.ROLE == ROLE
                and c.bridge() == dev.HERE/'scripts/otto_dev_dispatch.py'
                and dev.HERE == self.root/'control'/('otto-'+self.cfg['revision'])
                and Path(dispatch_reserved.__file__).resolve().is_relative_to(dev.HERE/'lib')
                and Path(__file__).resolve() == dev.HERE/'scripts/fleet_parent.py'
                and not (c.RUN/'approved-launch.json').exists(), 'split installation or old intake')
        for module, name in ((c,'fleet'),(w,'queue_launch')):
            source = self.root/(name+'.py')
            require(Path(module.__file__).resolve() == source
                    and sha256(source.read_bytes()).hexdigest() == self.pins[name+'_sha256'],
                    'unapproved client or writer')

    def _session(self):
        self._installed()
        with self.rpc:
            require(self.proc.poll() is None, 'dispatcher exited')
            rpc = self.client.state(self.proc,self.session)
        require(rpc['pid'] == self.proc.pid == self.identity['pid']
                and rpc['session'] == self.session == self.identity['session']
                and rpc['queued'] == 0 and rpc['streaming'] is False, 'dispatcher changed')
        return rpc

    def _status(self, live):
        self._session()
        b = live['binding']
        custody = verify_pin(self.pins['handoff'], {174,LANE,*BOARDS.values()})
        require(custody['html_url']==b['handoff'], 'dispatcher handoff changed')
        require(b['role'] == ROLE and b['process_present'] is True and b['session_matches'] is True
                and all(b[k] == v for k,v in self.identity.items())
                and live['revision'] == self.cfg['revision'] and live['main'] == self.pins['base']
                and live['shared_capacity']['limit'] == self.cfg['limit'], 'stale installation or plan')

    def ready(self, task, go):
        self._session()
        _check(self.client.COORD,self.pins['base'])
        card = self.cards[task]
        state = self.read('authority', go=go, task=task, plan_sha256=self.plan_digest)
        pin = state['approval']
        reviewer = pin['reviewer']
        require(str(UUID(reviewer['session'])) == reviewer['session']
                and reviewer['session'] not in (self.session,dev._ORCHESTRATORS[ROLE][1])
                and reviewer['model'] == self.profile['completion_reviewer']
                and reviewer['independent'] is True and reviewer['read_only'] is True,
                'missing independent completion reviewer')
        require(pin['go'] == go and pin['task'] == task and pin['base'] == self.pins['base']
                and pin['plan_sha256'] == self.plan_digest and pin['route'] == card['route']
                and pin['model'] == self.profile[card['route']]
                and re.fullmatch('[a-f0-9]{64}',pin['packet_sha256'])
                and type(pin['deadline']) is int and time.time() < pin['deadline']
                and state['cancelled'] is False and state['supervised'] is True
                and state['sealed'] is True and state['budget_reserved'] is True
                and state['route_verified'] is True, 'missing current approval or coverage')
        accepted = pin['accepted']
        verify_approval(pin,card,self.cards)
        return dict(plan=self.cards,base=pin['base'],approved_digest=pin['packet_sha256'],
                    approval=pin,routes={pin['route']},accepted=set(accepted),authority_current=True)

    def effects(self, choice, row, digest):
        self._session()
        result = self.read('terminal', operation_id=choice.grant, attempt=choice.receipt,
                           task=choice.task, agent=row['agent'], launch=row['launch'], proof_sha256=digest)
        require(result['tree_closed'] is True and result['effects_final'] is True,
                'process or effect readback incomplete')
        # ExitSupervisor also compares every report field to the real wait and proof.
        return result['report']

    def _send(self, go, body, board):
        self._session()
        require(self.read('send', go=go['id'], board=board, body_sha256=sha256(body.encode()).hexdigest())
                is True, 'reservation authority changed')
        return self.writer.claim_once(self.client.RUN,go,body,board)

    def step(self):
        """One reviewed action with operator-supplied cursors. No retry on lost writes."""
        self._session()
        if isinstance(self.read,OwnerRecords):
            self.read.poll(self.box)
        rows = self.box.recovery()
        for go, result in self.box.results().items():
            self.client.save(self.client.RUN/f'outcome-{go}.json',
                             dict(go=go, returned=not result.cancelled() and result.exception() is None))
        action = self.read('next', operations={k:r['phase'] for k,r in rows.items()})
        if action is None:
            return False
        go, task, kind = action['go'], action['task'], action['kind']
        require(type(go) is int and go > 0 and kind in ('claim','launch','reconcile'), 'invalid action')
        row = rows.get(f'go-{go}')
        if kind != 'claim':
            require(row and row['task'] == task and type(action['reserve']) is int
                    and action['reserve'] > 0, 'wrong attempt')
            if kind == 'reconcile':
                self.box.reconcile(go,action['reserve'])
                return True
            require(row['allocation'] == f"reserve-{action['reserve']}", 'different reservation')
        live = self.client.invoke('status')
        self._status(live)
        board = BOARDS[self.cards[task]['project']]
        seen = action['seen']
        require(task in live['open_tasks'] and set(seen) == {'174',str(LANE),str(board)}
                and all(type(n) is int and n > 0 and live['tips'][b] ==
                        f'https://github.com/{dev.REPO}/issues/{b}#issuecomment-{n}'
                        for b,n in seen.items()), 'stale task or cursors')
        verify_action(action,board)
        cursors = [f'{b}={n}' for b,n in seen.items()]
        if kind == 'launch':
            self.box.launch(go,cursors)
        else:
            require(row is None and live['shared_capacity']['available'] > 0, 'already held or full')
            state = self.ready(task,go)
            digest = state['approved_digest']
            packet = self.client.RUN/'packets'/(digest+'.json')
            p, actual = dev.packet(packet.read_bytes(),ROLE)
            require(actual == digest and task == f"task:{p['project']}/{p['row']}", 'different packet')
            self.box.claim(go,packet,cursors,self._send)
        return True

    def run(self):
        # A failed admission holds the operation. Loss of the incumbent itself
        # (or the ability to save a heartbeat) stops polling altogether.
        c = self.client
        sequence = 0
        with self.box:
            while self.proc.poll() is None:
                sequence += 1
                record = dict(pid=os.getpid(), sequence=sequence, started=c.now().isoformat(),
                              omp=self._session(), revision=self.cfg['revision'])
                try:
                    record['phase'] = 'serviced' if self.step() else 'waiting'
                except Exception as error:
                    record.update(phase='held', reason=type(error).__name__)
                self._session()
                rows = self.box.recovery()
                delay = {'serviced':0, 'waiting':1, 'held':5}[record['phase']]
                record.update(capacity=dev.shared_capacity(self.cfg['limit'],rows.values()),
                              finished=c.now().isoformat(),
                              next_pass=(c.now()+timedelta(seconds=delay)).isoformat())
                c.save(c.RUN/'status.json',record)
                if delay:
                    time.sleep(delay)
