"""Owner-reviewed snapshots for an incumbent without an independent exit monitor.

The existing custodian holds the write end of a private pipe. File creation alone
never authorizes work. No new daemon, issuer, network path or privileged account.
"""
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading
import time

from otto.dispatch_capacity import _hash
from otto.dispatch_workers import _write
from scripts.otto_dev_dispatch import require


class OwnerRecords:
    """Consume content addresses from the trusted owner, never from an author."""
    def __init__(self, directory, source, context, *, durable=False):
        self.durable, self.persisted = durable, 0
        require(type(source) is int and stat.S_ISFIFO(os.fstat(source).st_mode)
                and fcntl.fcntl(source,fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
                and re.fullmatch(r'pipe:\[[0-9]+\]',os.readlink(f'/proc/self/fd/{source}'))
                and not os.get_inheritable(source), 'private owner pipe required')
        self.directory, self.source, self.context = Path(directory), source, context
        self.lock = threading.Lock()
        self.snapshot = None
        self.sequence = 0
        self.failed = False
        os.set_blocking(source, False)

    def _update(self):
        require(not self.failed, 'owner channel lost')
        try:
            while True:
                try:
                    line = os.read(self.source,65)
                except BlockingIOError:
                    break
                require(re.fullmatch(rb'[a-f0-9]{64}\n',line), 'owner disconnected or invalid pin')
                digest = line[:-1].decode()
                path = self.directory/(digest+'.json')
                fd = os.open(path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd,'rb') as handle:
                    require(stat.S_ISREG(os.fstat(fd).st_mode), 'expected regular owner record')
                    raw = handle.read(131073)
                require(len(raw)<=131072 and sha256(raw).hexdigest()==digest, 'owner file drift')
                record = json.loads(raw)
                require(record['context']==self.context and type(record['sequence']) is int
                        and record['sequence']>self.sequence, 'wrong dispatcher or replayed owner record')
                self.sequence,self.snapshot,self.digest = record['sequence'],record,digest
        except BaseException:
            self.failed = True
            raise
        record = self.snapshot
        require(record and record['sealed'] is True and type(record['until']) is int
                and time.time()<record['until']<=time.time()+3600, 'unsealed or expired owner record')
        return record

    def poll(self, box):
        """Called only by the incumbent event loop. Never wait on the writer from itself."""
        def accept():
            box._guard()
            with self.lock:
                self._update()
                if self.sequence != self.persisted:
                    with _write(box.store) as db:
                        db.execute('INSERT INTO fleet_owner_records VALUES (?,?,?)',
                                   (_hash(self.context), self.sequence, self.digest))
                    self.persisted = self.sequence
        box.pool.writer.submit(accept).result()

    def __call__(self, operation, **query):
        with self.lock:
            record = self._update()
            if operation=='sealed':
                return True
            require(not self.durable or self.persisted==self.sequence,
                    'owner change awaits journal readback')
            if operation=='terminal':
                # A local permission, successful wait or empty process group cannot
                # independently attest all effects. Keep execution and proof charged.
                raise ValueError('owner mode retains execution until settlement')
            action = record['action']
            if operation=='next':
                return action
            item = record['approvals'][str(query['go'])]
            if operation=='authority':
                require(all(item['approval'][key]==value for key,value in query.items()),
                        'owner approval mismatch')
                return item
            require(operation=='send' and action and action['kind']=='claim'
                    and action['go']==query['go'] and item['send']==query
                    and item['cancelled'] is False and time.time()<item['approval']['deadline'],
                    'owner did not authorize this send')
            return True


def publish_reviewed(directory, sink, raw, expected):
    """Owner side only. Pin exact previously reviewed bytes before announcing the digest."""
    require(isinstance(raw,bytes) and 0<len(raw)<=131072 and sha256(raw).hexdigest()==expected,
            'reviewed owner bytes required')
    require(directory.resolve(strict=True)==directory and directory.is_dir()
            and stat.S_ISFIFO(os.fstat(sink).st_mode)
            and fcntl.fcntl(sink,fcntl.F_GETFL) & os.O_ACCMODE == os.O_WRONLY
            and re.fullmatch(r'pipe:\[[0-9]+\]',os.readlink(f'/proc/self/fd/{sink}'))
            and not os.get_inheritable(sink), 'expected private owner transport')
    path = directory/(expected+'.json')
    with tempfile.NamedTemporaryFile(dir=directory) as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
        os.link(out.name,path)
    fd = os.open(directory,os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    # A failed notification is ambiguous. Issue a new reviewed sequence.
    require(os.write(sink,(expected+'\n').encode())==65,'partial owner notification')
