"""Offline-only installed host exercise. Pass the stage directory and revision.

The local inputs are trusted source fixtures: an unactivated staged controller,
fleet.py, queue_launch.py and a Git archive of coordinator scripts, otto and dev.
Run only in an empty environment as documented in docs/fleet-inbox.md.
"""
from contextlib import ExitStack
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess as sp
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

PS = """#!/bin/sh
echo "$PPID Wed Dec 16 01:02:03 2026 ? python"
echo "{pid} Wed Dec 16 01:02:03 2026 ? omp --session-id {session}"
"""
BOARDS = """
from pathlib import Path
import sys,json
root=Path(__file__).parent.parent
assert sys.argv[1:5]==['api','--hostname','github.com','graphql'],sys.argv
repo={'ref':{'target':{'oid':(root/'base').read_text()}}}
for b in (174,422,*range(423,430)):
    tip={174:1,422:2,424:int((root/'tip').read_text())}.get(b,b)
    url=f'https://github.com/banodoco/otto/issues/{b}#issuecomment-{tip}'
    row=dict(url=url,createdAt='2026-12-16T00:01:02Z',updatedAt='2026-12-16T00:01:02Z',body='Fixture')
    repo[f'b{b}']=dict(number=b,state='OPEN',comments=dict(nodes=[row],pageInfo=dict(hasPreviousPage=False)))
print(json.dumps(dict(data=dict(repository=repo))))
"""
RPC = """
import json,sys
for line in sys.stdin:
    query=json.loads(line)
    assert query['type']=='get_state'
    data=dict(sessionId=sys.argv[1],isStreaming=False,queuedMessageCount=0,
              model=dict(provider='modal-deepseek',id='deepseek-ai/DeepSeek-V4.1-Flash-1214'))
    print(json.dumps(dict(id=query['id'],success=True,data=data)),flush=True)
"""


def exercise(stage, revision, root, stack, owner):
    control, run, coord = root/'control', root/'run', root/'otto'
    host = control/('otto-'+revision)
    (run/'packets').mkdir(parents=True)
    (root/'bin').mkdir()
    shutil.copytree(stage/'control'/host.name,host)
    for name in ('fleet.py','queue_launch.py'):
        shutil.copyfile(stage/name,root/name)
    for directory in (control,run):
        (directory/'otto-current').symlink_to(host)
    sys.path[:0] = [str(host/'lib'),str(host),str(root),str(Path(__file__).resolve().parent)]
    import fleet
    import queue_launch as writer
    from scripts import fleet_parent as fp
    from scripts.fleet_board import event_pin,cursor_pin,ISSUER
    import fleet_receipt_fixtures as data
    from scripts.fleet_owner import publish_reviewed
    from scripts import otto_dev_dispatch as dev
    from otto.dispatch_capacity import _hash
    from otto.dispatch_execution import enable_execution_receipts,occupied
    from otto.dispatch_reserved import HandoffIndex
    from otto.dispatch_workers import enable_handoffs
    from scripts.fleet_inbox import ROLE,enable_inbox,reservation_body
    from test_dispatch_workspace import git
    from test_fleet_inbox import Inbox

    t = Inbox()
    t.root, t.digests, t.notes, t.plan, t.posted = root, {}, {}, {}, []
    sid = str(uuid4())
    proc = stack.enter_context(sp.Popen([sys.executable,'-I','-B','-u','-c',RPC,sid],
                                       stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0))
    stack.callback(proc.stdin.close)
    t.binding = dict(pid=proc.pid,session=sid,generation=4)
    for name, body in [('gh',f'#!{sys.executable}\n'+BOARDS),('ps',PS.format(**t.binding))]:
        file = root/'bin'/name
        file.write_text(body)
        file.chmod(0o700)
    os.environ['PATH'] = str(root/'bin')+':/usr/bin:/bin'
    anchors = data.populate(t)
    for number,board in ((1,174),(2,422)):
        event=t.event(number,'Reviewed fixture receipt '+str(number))
        for key in ('issue_url','html_url'):
            event[key]=event[key].replace('/424','/'+str(board))
        t.notes[number]=event
        event['user']['login']='fixture-reader'
    with sqlite3.connect(control/'dispatchers.sqlite3') as db:
        db.execute('CREATE TABLE bindings(role,generation,session,pid,started,handoff,PRIMARY KEY(role,generation))')
        db.execute('INSERT INTO bindings VALUES (?,?,?,?,?,?)',
                   (ROLE,4,sid,proc.pid,'Wed Dec 16 01:02:03 2026',t.notes[data.RELEASE]['html_url']))
    journal = control/'author-handoffs.sqlite3'
    journal.touch()
    store = HandoffIndex(journal)
    enable_handoffs(store)
    enable_execution_receipts(store)
    enable_inbox(store)
    coord.mkdir()
    sp.run(['tar','-xf',str(stage/'plan.tar')],cwd=coord,check=True)
    git(coord,'init','-q','-b','main')
    git(coord,'add','.')
    git(coord,'commit','-qm','original offline plan')
    original, profile = fp.read_plan(coord,git(coord,'rev-parse','HEAD'))
    assert original['task:shared-github-reads/GH-3']['route']=='X'
    assert original['task:fleet-qualification/FQ-0.1']['kind']=='worker'
    print('Real plan read:',len(original),'cards',flush=True)
    tasks = coord/'dev/projects/shared-github-reads/tasks.md'
    ids = list(range(4,14))
    names = ', '.join(f'GH-{i}' for i in ids)
    content = tasks.read_text().replace('GH-3, R.',f'GH-3, {names}, R.')
    content = content.replace('| GH-2, GH-3 |',f'| GH-2, GH-3, {names} |')
    rows = ''.join(f'| GH-{i} Fixture {i} | N | — | scope | checks | [ ] |\n' for i in ids)
    tasks.write_text(content.replace('| R Check',rows+'| R Check'))
    git(coord,'commit','-qam','ten synthetic disjoint tasks')
    base = t.base = git(coord,'rev-parse','HEAD')
    git(coord,'update-ref','refs/remotes/origin/main',base)
    (root/'base').write_text(base)
    (root/'tip').write_text('4')
    for n in ids:
        t.packet(n)
        data.designate(t.notes[n])
        digest = t.digests[f'task:shared-github-reads/GH-{n}']
        shutil.copyfile(root/f'p-{n}',run/'packets'/(digest+'.json'))
    pins = dict(source='owner',base=base) if owner else dict(uid=0,base=base)
    pins['handoff']=anchors[data.RELEASE]
    for name in ('fleet','queue_launch'):
        pins[name+'_sha256'] = sha256((root/(name+'.py')).read_bytes()).hexdigest()
    cfg = dict(root=str(root),revision=revision,limit=10,index=list(store.binding[1:]),
               grants_after='2026-12-13T02:02:11Z',fleet_parent=pins)
    (host/'host.json').write_text(json.dumps(cfg))
    def send(command, *, input, text, timeout):
        assert command[1:6] == ['api','--hostname','github.com','--method','POST']
        n = int((root/'tip').read_text())
        assert (run/f'claim-{n}.json').exists()
        response = t.post(t.notes[n],json.loads(input)['body'],424)
        (root/'tip').write_text(str(n+100))
        return json.dumps(response)
    def command(route, *, now, prompt_file=None):
        if prompt_file is None:
            return ('fixture',)
        n = int(prompt_file.parent.name.split('-')[-1])-100
        return sys.executable,'-I','-B','-c',f"""
from pathlib import Path
import time
root=Path({str(root)!r})
(root/'ready-{n}').touch()
deadline=time.monotonic()+120
while not (root/'finish').exists() or ({n}==4 and not (root/'last').exists()):
    if time.monotonic()>deadline: raise TimeoutError('serialized authors')
    time.sleep(.02)
Path('tests').mkdir(exist_ok=True)
Path('tests/test_case_{n}.py').write_text('import unittest\\nclass Test(unittest.TestCase):\\n    def test_local(self): self.assertTrue(True)\\n')
print('child-{n}')
"""
    stack.enter_context(patch.object(writer,'sp',SimpleNamespace(check_output=send)))
    stack.enter_context(patch.object(dev,'read_comment',side_effect=t.notes.__getitem__))
    stack.enter_context(patch.object(dev,'remote_refs',return_value={'main':base}))
    stack.enter_context(patch.object(dev,'author_environment',return_value={'HOME':str(root),'PATH':os.environ['PATH']}))
    stack.enter_context(patch.object(dev,'author_command',side_effect=command))
    lock = stack.enter_context((run/'client.lock').open('a'))
    with t.assertRaisesRegex(ValueError,'client lock free'):
        fp.Parent(fleet,writer,proc,sid,lock)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if not owner:
        address = control/'fleet-supervisor.sock'
        with t.assertRaises(FileNotFoundError):
            fp.Parent(fleet,writer,proc,sid,lock)
        listener = stack.enter_context(socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET))
        listener.bind(str(address))
        listener.listen()
        listener.settimeout(.2)
        with t.assertRaisesRegex(ValueError,'wrong supervisor'):
            fp.Parent(fleet,writer,proc,sid,lock)
        listener.accept()[0].close()
        # The disposable server below runs as the same test UID. Production forbids this.
        stack.enter_context(patch.object(fp,'_peer',return_value=0))
    action = None
    reviewer = dict(**data.reviewer(anchors),model=profile['completion_reviewer'],independent=True,read_only=True)
    until = int(time.time())+600
    flags = dict(cancelled=False,supervised=True,route_verified=True,budget_reserved=True,sealed=True)
    accepted = data.accepted(anchors)
    def answer(op,q):
        if op in ('sealed','send'):
            return True
        if op=='next':
            return action
        if op=='authority':
            task=q['task']
            approval=dict(**q,go_receipt=event_pin(t.notes[q['go']],424,role=ISSUER),base=base,deadline=until,route='N',model=profile['N'],
                          packet_sha256=t.digests[task],reviewer=reviewer,accepted=accepted)
            return dict(approval=approval,**flags)
        assert op=='terminal'
        report=dict(operation=q.pop('operation_id'),**q,coverage='complete',
                    outstanding=[],descendants=[],ambiguous=[])
        if report['operation']=='go-13':
            report['ambiguous']=['lost-effect-readback']
        return dict(tree_closed=True,effects_final=True,report=report)
    stop = threading.Event()
    def supervise():
        while not stop.is_set():
            try:
                peer,_ = listener.accept()
            except TimeoutError:
                continue
            with peer:
                request=json.loads(peer.recv(65536))
                reply=dict(request_sha256=_hash(request),current=True,until=int(time.time())+30)
                reply['result']=answer(request['operation'],request['query'])
                peer.sendall(json.dumps(reply).encode())
    kwargs = {}
    if owner:
        with t.assertRaisesRegex(ValueError,'owner pipe'):
            fp.Parent(fleet,writer,proc,sid,lock)
        directory=control/'fleet-owner'
        directory.mkdir()
        source, sink = os.pipe()
        stack.callback(os.close,source)
        stack.callback(os.close,sink)
        kwargs['owner_fd']=source
        context=dict(run=dev.RUN,role=ROLE,dispatcher=t.binding,host_sha256=_hash(cfg))
        sequence=0
        def publish():
            nonlocal sequence
            sequence+=1
            approvals={}
            for go in ids if action or sequence>1 else ():
                task=f'task:shared-github-reads/GH-{go}'
                item=answer('authority',dict(task=task,go=go,plan_sha256=parent.plan_digest))
                common=dict(run=dev.RUN,task=f'GH-{go}',route='N',base=base,packet_sha256=t.digests[task])
                body=reservation_body(common,go,sid,t.notes[go])
                item['send']=dict(go=go,board=424,body_sha256=sha256(body.encode()).hexdigest())
                approvals[str(go)]=item
            raw=json.dumps(dict(context=context,sequence=sequence,sealed=True,until=until,
                                action=action,approvals=approvals)).encode()
            pin=sha256(raw).hexdigest()
            publish_reviewed(directory,sink,raw,pin)
        publish()
    else:
        worker=threading.Thread(target=supervise,daemon=True)
        worker.start()
        stack.callback(worker.join,2)
        stack.callback(stop.set)
    parent = fp.Parent(fleet,writer,proc,sid,lock,**kwargs)
    def step():
        if action:
            action['readbacks']={b:cursor_pin(t.notes[n],int(b)) for b,n in action['seen'].items()}
        if owner:
            publish()
        return parent.step()
    def proof(n):
        if owner:
            with t.assertRaisesRegex(ValueError,'retains execution'):
                parent.box.futures[n].result(timeout=60)
        else:
            parent.box.futures[n].result(timeout=60)
    class Idle(Exception):
        pass
    with patch.object(fp.time,'sleep',side_effect=Idle), t.assertRaises(Idle):
        parent.run()
    heartbeat = json.loads((run/'status.json').read_text())
    assert heartbeat['phase']=='waiting' and heartbeat['omp']['session']==sid
    with parent.box:
        try:
            for n in ids:
                (root/'tip').write_text(str(n))
                action=dict(kind='claim',task=f'task:shared-github-reads/GH-{n}',go=n,
                            seen={'174':1,'422':2,'424':n})
                if n==4:
                    for key in flags:
                        flags[key]=not flags[key]
                        with t.assertRaisesRegex(ValueError,'approval'):
                            step()
                        flags[key]=not flags[key]
                    reviewer['independent']=False
                    with t.assertRaisesRegex(ValueError,'reviewer'):
                        step()
                    reviewer['independent']=True
                    assert not t.posted and not parent.box.recovery()
                assert step()
                action.update(kind='launch',reserve=n+100)
                action['seen']['424']=n+100
                if n==4:
                    original=reviewer['session']
                    reviewer['session']=str(uuid4())
                    with t.assertRaisesRegex(ValueError,'independent reviewer'):
                        step()
                    reviewer['session']=original
                assert step()
                end=time.monotonic()+15
                while not (root/f'ready-{n}').exists():
                    if parent.box.futures[n].done():
                        parent.box.futures[n].result()
                    assert time.monotonic()<end
                    time.sleep(.02)
            assert occupied(parent.box.recovery().values())==10
            assert len(list(run.glob('claim-*')))==10 and t.posted==ids
            print('Ten concurrent fixture authors and ten durable markers',flush=True)
            action=None
            (root/'finish').touch()
            for n in ids[1:-1]:
                proof(n)
            if owner:
                proof(13)
            else:
                with t.assertRaisesRegex(Exception,'incomplete effect'):
                    parent.box.futures[13].result(timeout=60)
            assert not step()
            assert set(parent.box.futures)=={4}
            assert occupied(parent.box.recovery().values())==(10 if owner else 2)
        finally:
            (root/'finish').touch(exist_ok=True)
            (root/'last').touch(exist_ok=True)
        proof(4)
        assert not step()
    if owner:
        publish()
    with fp.Parent(fleet,writer,proc,sid,lock,**kwargs).box as box:
        rows=box.recovery()
        assert occupied(rows.values())==(10 if owner else 1) and len(rows)==10
        assert all(r['phase']=='proved' for r in rows.values())
        assert 'execution_receipt' not in rows['go-13']
        assert len(list(run.glob('outcome-*.json')))==10
        print('Reopened same journal, ten proofs retained, execution slots charged:',occupied(rows.values()))


if __name__=='__main__':
    assert __debug__ and sys.flags.isolated and os.geteuid()!=0
    assert set(os.environ) <= {'PATH','HOME','TMPDIR','LANG','LC_CTYPE','GIT_ALLOW_PROTOCOL','GIT_CONFIG_NOSYSTEM'}
    # Host roots must be siblings of writable temp directories.
    with tempfile.TemporaryDirectory(dir=Path(sys.argv[1]).resolve()) as temp, ExitStack() as stack:
        exercise(Path(sys.argv[1]).resolve(),sys.argv[2],Path(temp).resolve(),stack,sys.argv[3:]==['owner'])
