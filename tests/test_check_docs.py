"""Focused tests for the plan catalog generator and validator."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from otto.checks import local_links


class CatalogTests(unittest.TestCase):
    def test_relative_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'plans').mkdir()
            (root / 'README.md').write_text('[ok](plans/) and [missing](absent.md)\n')
            self.assertEqual(len(local_links(root, Path('README.md'))), 1)


class InlineCodeTests(unittest.TestCase):
    def test_single_backtick_span_hides_example_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'README.md').write_text(
                '`[example](missing.md)`\n[real](missing.md)\n')
            findings = local_links(root, Path('README.md'), located=True)
            self.assertEqual(findings, ['README.md:2: missing link target missing.md'])

    def test_multi_backtick_span_hides_example_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'README.md').write_text('``[fake](missing.md)``\n')
            self.assertEqual(local_links(root, Path('README.md')), [])


class GitignoreTests(unittest.TestCase):
    def setUp(self):
        if shutil.which('git') is None:
            self.skipTest('git is not available')

    def test_ignored_existing_target_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git', 'init', '-q', str(root)], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            (root / '.gitignore').write_text('*.png\n')
            (root / 'ignored.png').write_bytes(b'x')
            (root / 'kept.txt').write_text('x')
            (root / 'README.md').write_text('[png](ignored.png) and [keep](kept.txt)\n')
            findings = local_links(root, Path('README.md'), located=True)
            self.assertEqual(findings, ['README.md:1: link target ignored.png is gitignored'])

    def test_non_repository_directory_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'kept.txt').write_text('x')
            (root / 'README.md').write_text('[keep](kept.txt)\n')
            self.assertEqual(local_links(root, Path('README.md')), [])