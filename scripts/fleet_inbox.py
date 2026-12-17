"""One Fleet parent, one durable claim intent per GO and one bounded executor.

The authenticated host owns the reviewed packet catalogue, complete plan, routes,
slot allotment, cursors and effect readbacks. There is deliberately no auto-claim
loop or automatic retry of any external action.
"""
from argparse import Namespace
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import fcntl
import json
import sqlite3

from otto.dispatch_capacity import _hash
from otto.dispatch_execution import execution_rows, inspect_execution, occupied
from otto.dispatch_fleet_pool import FleetPool
from otto.dispatch_workers import _overlap, _write
from scripts import otto_dev_dispatch as dev

ROLE = 'fleet-dispatcher'
LANE, BOARDS = dev.LANES[ROLE]
require = dev.require


def reservation_body(common,go,session,start):
    """Render identical bytes for owner review and the original one-shot writer."""
    issuer,sid=dev._ORCHESTRATORS[ROLE]
    reserve=dict(common,type='RESERVE',message_id=f'fleet-reserve-{go}',to=issuer,
                 to_session=sid,from_session=session,reply_to=start['html_url'],**{'from':ROLE})
    return '\n'.join(f'{k}: {v}' for k,v in reserve.items())+'\n\nScoped author only.\n\nSigned: '+ROLE


def enable_inbox(store):
    """Explicit, one-time migration by the current owner. Never install on open."""
    with _write(store) as db:
        db.execute('SELECT digest FROM fleet_execution_receipts LIMIT 0')
        require(not db.execute("SELECT 1 FROM worker_handoffs WHERE phase!='closed'").fetchone(),
                'drain or reconcile the original journal first')
        db.execute("""CREATE TABLE fleet_owner_records(
            context TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence>0),
            digest TEXT NOT NULL, PRIMARY KEY(context,sequence)) WITHOUT ROWID""")
        db.execute("""CREATE TRIGGER newer_fleet_owner BEFORE INSERT ON fleet_owner_records
            WHEN EXISTS(SELECT 1 FROM fleet_owner_records WHERE context=NEW.context
                         AND sequence>=NEW.sequence)
            BEGIN SELECT RAISE(ABORT,'owner record replay'); END""")
        for verb in ('UPDATE','DELETE'):
            db.execute(f"""CREATE TRIGGER preserve_owner_{verb} BEFORE {verb} ON fleet_owner_records
                BEGIN SELECT RAISE(ABORT,'retain original owner record'); END""")
        db.execute("""CREATE TABLE fleet_intake(
            operation TEXT PRIMARY KEY NOT NULL, allocation TEXT UNIQUE,
            phase TEXT NOT NULL CHECK(phase IN ('claiming','reserved','starting')),
            task TEXT NOT NULL, repo TEXT NOT NULL, branch TEXT NOT NULL, paths TEXT NOT NULL,
            route TEXT NOT NULL, base TEXT NOT NULL, policy TEXT NOT NULL, slot_limit INTEGER NOT NULL,
            owner TEXT NOT NULL, approval TEXT NOT NULL, packet TEXT NOT NULL, body TEXT NOT NULL)""")
        db.execute("""CREATE TRIGGER unique_fleet_claim BEFORE INSERT ON fleet_intake
            WHEN EXISTS (SELECT 1 FROM fleet_intake WHERE operation=NEW.operation
              OR allocation=NEW.allocation OR rowid=NEW.rowid)
            BEGIN SELECT RAISE(ABORT,'original intake already exists'); END""")
        db.execute("""CREATE TRIGGER preserve_fleet_claim BEFORE DELETE ON fleet_intake
            BEGIN SELECT RAISE(ABORT,'keep original claim'); END""")
        db.execute("""CREATE TRIGGER advance_fleet_claim BEFORE UPDATE ON fleet_intake
            WHEN NEW.rowid!=OLD.rowid OR NEW.operation!=OLD.operation OR NEW.task!=OLD.task
              OR NEW.repo!=OLD.repo OR NEW.branch!=OLD.branch OR NEW.paths!=OLD.paths
              OR NEW.route!=OLD.route OR NEW.base!=OLD.base OR NEW.policy!=OLD.policy
              OR NEW.slot_limit!=OLD.slot_limit OR NEW.owner!=OLD.owner
              OR NEW.approval!=OLD.approval OR NEW.packet!=OLD.packet OR NEW.body!=OLD.body
              OR EXISTS(SELECT 1 FROM fleet_intake WHERE allocation=NEW.allocation AND rowid!=OLD.rowid)
              OR NOT ((OLD.phase='claiming' AND NEW.phase='reserved' AND NEW.allocation IS NOT NULL)
                   OR (OLD.phase='reserved' AND NEW.phase='starting' AND NEW.allocation=OLD.allocation))
            BEGIN SELECT RAISE(ABORT,'invalid claim transition'); END""")


class FleetInbox:
    """Active only under the incumbent's existing PID/session/generation guard.

    One event loop invokes these methods. All transactional work runs in the
    pool's writer. Futures return in any order; durable state is always keyed by GO.
    """
    def __init__(self, store, cfg, binding, *, readiness, read_effects):
        self.store, self.cfg = store, dict(cfg)
        self.control = store.path.parent
        self.coord = self.control.parent/'otto'
        self.identity = {k:binding[k] for k in ('session','pid','generation')}
        self.owner = _hash([self.identity,cfg['revision'],cfg['limit'],cfg['index']])
        self.readiness, self.read_effects = readiness, read_effects
        self.futures = {}
        self.pool = None

    def _guard(self):
        require((self.control/'otto-current').resolve(strict=True)==dev.HERE
                and self.control==Path(self.cfg['root'])/'control'
                and self.cfg==json.loads((dev.HERE/'host.json').read_text())
                and self.cfg['index']==list(self.store.binding[1:])
                and self.store.path==self.control/'author-handoffs.sqlite3'
                and self.cfg['grants_after']=='2026-12-13T02:02:11Z','reconcile installed controller')
        dev.guard(Namespace(role=ROLE,action='check',state_dir=self.control,**self.identity))

    def __enter__(self):
        self._guard()
        require(self.pool is None and not self.futures,'use a new inbox after restart')
        require(callable(self.readiness) and callable(self.read_effects),'missing host evidence adapters')
        lock=(self.control/'fleet-intake.lock').open('a')
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with closing(self.store._index_open()) as db:
                db.execute('SELECT operation FROM fleet_intake LIMIT 0')
            self.pool=FleetPool(self.store,dev.RUN,self.cfg['limit'])
            self.lock=lock
        except BaseException:
            lock.close()
            raise
        return self

    def __exit__(self,*exc):
        try:
            self.pool.__exit__(*exc)
        finally:
            self.lock.close()
            self.pool=None

    def _ready(self,p,digest,go,approval=None):
        self._guard()
        task=f"task:{p['project']}/{p['row']}"
        state=self.readiness(task,go)
        pin=_hash(state["approval"])
        require(approval is None or pin==approval,"approval drift")
        card=state['plan'][task]
        require(p['branch']=='main' and 'trial' not in p and card['kind']=='worker'
                and p['row'] not in ('FQ-0','FQ-5','R','RS1') and card['done'] is False
                and card['route']==p['route'] and p['route'] in state['routes']
                and state['approved_digest']==digest and state['base']==p['base']
                and state['authority_current'] is True,'unapproved scope, route, base or authority')
        for dep in card['dependencies']:
            require(state['plan'][dep]['done'] is True and dep in state['accepted'],
                    'dependency not accepted')
        return pin

    def _args(self,go,packet,seen,reserve=None):
        return Namespace(operation='launch',action='check',state_dir=self.control,packet=Path(packet),
                         go=go,reserve=reserve,role=ROLE,seen=list(seen),**self.identity)

    def claim(self,go,packet,seen,post_once):
        """One external write after durable intent. Timeout leaves 'claiming' charged."""
        require(type(go) is int and go>0,'wrong GO')
        args=self._args(go,packet,seen)
        p,digest=dev.packet(args.packet.read_bytes(),ROLE)
        approval=self._ready(p,digest,go)
        board=BOARDS[p['project']]
        require(f'{board}={go}' in args.seen,'read the GO before claiming')
        dev.board_scope(p)
        branch=f"task/{p['project']}/{p['row']}"
        dev.current(self.coord,p,branch)
        dev.check_test_names(self.coord,p['base'],p['tests'],p['paths'])
        dev.eligible(self.coord,ROLE,p['project'],p['row'],p['route'])
        dev.author_environment(p['route'])
        dev.author_command(p['route'],now=datetime.now(timezone.utc))
        start=dev.read_comment(go)
        fields,issued=dev._comment(start,board)
        issuer,sid=dev._ORCHESTRATORS[ROLE]
        common=dict(run=dev.RUN,task=p['row'],route=p['route'],base=p['base'],packet_sha256=digest)
        expected=dict(common,type='GO',to=ROLE,to_session=args.session,from_session=sid,**{'from':issuer})
        require(all(fields.get(k)==v for k,v in expected.items()) and issued<datetime.now(timezone.utc),
                'unconfirmed GO')
        dev.checkpoint(self.coord,args,p)
        body=reservation_body(common,go,args.session,start)

        def intent():
            self._ready(p,digest,go,approval)
            dev.checkpoint(self.coord,args,p)
            task='task:'+branch[5:]
            with _write(self.store) as db:
                rows=execution_rows(db)
                require(not any(r['phase'] in ('claiming','reserved','starting','preparing','taken')
                                and r['task'].startswith(f"task:{p['project']}/") for r in rows),
                        'activation or reconciliation pending on project board')
                require(occupied(rows)<self.cfg['limit'],'no capacity')
                for r in rows:
                    require(r['operation']!=f'go-{go}', 'GO already recorded')
                    require(not (r['task']==task and (r['phase']!='closed' or r['head'])),
                            'task retained')
                    if r['phase']!='closed' and r['repo']==dev.REPO:
                        require(r['branch']!=branch and not _overlap(p['paths'],json.loads(r['paths'])),
                                'branch or path held')
                db.execute("""INSERT INTO fleet_intake VALUES (?,NULL,'claiming',?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (f'go-{go}',task,dev.REPO,branch,json.dumps(p['paths']),p['route'],p['base'],
                            self.cfg['revision']+'-'+digest,self.cfg['limit'],self.owner,approval,
                            str(args.packet.resolve(strict=True)),body))
        self.pool.writer.submit(intent).result()
        # If authority changed after intent, retain the charge for explicit reconciliation.
        self._ready(p,digest,go,approval)
        dev.checkpoint(self.coord,args,p)
        receipt=post_once(start,body,board)
        self.reconcile(go,receipt['id'])
        return receipt['id']

    def _record(self,go,phase):
        self._guard()
        with closing(self.store._index_open()) as db:
            db.row_factory=sqlite3.Row
            row=db.execute('SELECT * FROM fleet_intake WHERE operation=?',(f'go-{go}',)).fetchone()
        require(row and row['phase']==phase and row['owner']==self.owner,'reconcile original intake')
        packet=Path(row['packet'])
        p,digest=dev.packet(packet.read_bytes(),ROLE)
        require(row['policy']==self.cfg['revision']+'-'+digest,'packet drift')
        return row,p,digest

    def reconcile(self,go,reserve):
        """Read back the original response only. Never invoke the transport again."""
        row,p,digest=self._record(go,'claiming')
        event=dev.read_comment(reserve)
        dev.verify_grant(dev.read_comment(go),event,board=BOARDS[p['project']],role=ROLE,
                         session=self.identity['session'],task=p['row'],route=p['route'],
                         base=p['base'],packet=digest)
        require(event['body']==row['body'],'different reservation')
        def confirm():
            self._guard()
            with _write(self.store) as db:
                require(not db.execute('SELECT 1 FROM worker_handoffs WHERE allocation=?',
                                       (f'reserve-{reserve}',)).fetchone(),'reservation reused')
                changed=db.execute("""UPDATE fleet_intake SET phase='reserved',allocation=?
                    WHERE operation=? AND phase='claiming' AND owner=?""",
                    (f'reserve-{reserve}',row['operation'],self.owner))
                require(changed.rowcount==1,'reconcile original response')
        self.pool.writer.submit(confirm).result()

    def launch(self,go,seen):
        """Verify and submit to the existing bounded pool. Do not wait for an author."""
        row,p,digest=self._record(go,'reserved')
        self._ready(p,digest,go,row['approval'])
        reserve=int(row['allocation'].removeprefix('reserve-'))
        args=self._args(go,row['packet'],seen,reserve)
        require(f"{BOARDS[p['project']]}={reserve}" in args.seen,'unread reservation')
        dev.checkpoint(self.coord,args,p)
        def start():
            self._ready(p,digest,go,row['approval'])
            with _write(self.store) as db:
                changed=db.execute("""UPDATE fleet_intake SET phase='starting'
                    WHERE operation=? AND phase='reserved' AND owner=?""",(row['operation'],self.owner))
                require(changed.rowcount==1,'reconcile launch intent')
            def exact(packet,sha):
                require(sha==digest,'packet changed after enqueue')
                self._ready(packet,sha,go,row['approval'])
                return True
            return dev.execute(args,self.cfg,self.store,self.coord,pool=self.pool,
                               observe_exit=self.read_effects,recheck=exact)
        future=self.pool.writer.submit(start).result()
        self.futures[go]=future
        return future

    def results(self):
        """No global cursor. Consume a completed operation independently of its siblings."""
        done={}
        for go,future in list(self.futures.items()):
            if future.done():
                done[go]=self.futures.pop(go)
        return done

    def recovery(self):
        """Restart inspection. A launch intent without a handoff needs human reconciliation."""
        self._guard()
        return {r['operation']:r for r in inspect_execution(self.store)}
