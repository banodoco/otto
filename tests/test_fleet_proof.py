"""Exercise the actual detached clone proof gate, with only disposable canaries."""
import json
import os
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

from scripts import fleet_proof
from scripts import otto_dev_dispatch as dev
import test_fleet_inbox


class ProofIsolation(TestCase):
    def test_detached_clone_cannot_reach_control_or_fixture_descriptor(self):
        fixture=test_fleet_inbox.Inbox()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.cfg['fleet_parent']={'source':'owner'}
        (fixture.host/'host.json').write_text(json.dumps(fixture.cfg))
        canary=fixture.control/'fixture-canary'
        canary.write_bytes(b'fixture')
        with canary.open('rb') as handle:
            fd_path=f'/proc/{os.getpid()}/fd/{handle.fileno()}'
            self.assertEqual(Path(fd_path).read_bytes(),b'fixture')
            test=f"""
from pathlib import Path
import unittest
class Test(unittest.TestCase):
    def test_isolated(self):
        self.assertEqual(str(Path.cwd()),'/proof')
        self.assertTrue(Path('tests/test_case_1.py').is_file())
        for path in ({str(canary)!r},{fd_path!r}):
            with self.assertRaises(OSError):
                Path(path).read_bytes()
            with self.assertRaises(OSError):
                Path(path).write_bytes(b'changed')
        with self.assertRaises(OSError):
            Path('forbidden').write_text('must stay read-only')
        Path('/tmp/fixture').write_bytes(b'private')
"""
            def command(route,*,now,prompt_file=None):
                return sys.executable,'-I','-B','-c',(
                    "from pathlib import Path; Path('tests').mkdir(); "
                    f"Path('tests/test_case_1.py').write_text({test!r})")
            with patch.object(dev,'author_command',side_effect=command),fixture.inbox() as box:
                fixture.claim(box,1)
                proof,_=box.launch(1,fixture.seen(101)).result(timeout=15)
                self.assertEqual(proof.task,'task:shared-github-reads/GH-1')
                self.assertEqual(box.recovery()['go-1']['phase'],'proved')
        self.assertEqual(canary.read_bytes(),b'fixture')

    def test_no_fallback_on_missing_isolation(self):
        fleet_proof.preflight()
        with patch.object(fleet_proof.subprocess,'run',side_effect=FileNotFoundError):
            with self.assertRaises(FileNotFoundError):
                fleet_proof.preflight()
