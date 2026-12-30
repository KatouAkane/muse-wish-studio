import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from zipfile import ZipFile

from scripts import build_portable_release as portable


def fixture():
    names = ('app/LICENSE', 'app/THIRD_PARTY_NOTICES.md', 'app/studio_cli.py', 'app/frontend/index.html',
             'runtime/python.exe', 'runtime/LICENSE.txt', 'runtime/python312.zip', 'runtime/python312.dll',
             'runtime/python312._pth', 'vendor/example/__init__.py')
    return [('Start.cmd', portable.LAUNCH), *((name, b'synthetic only\n') for name in names)]


class PortableBuilderTests(unittest.TestCase):
    def test_deterministic_manifest_and_no_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = (Path(tmp) / name for name in ('first.zip', 'second.zip'))
            one = portable.write_bundle(fixture(), first, source_commit='a' * 40, runtime_sha256='b' * 64)
            portable.write_bundle(reversed(fixture()), second, source_commit='a' * 40, runtime_sha256='b' * 64)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with ZipFile(second) as archive:
                self.assertEqual(json.loads(archive.read('manifest.json')), one)
                for row in one['members']:
                    data = archive.read(row['name'])
                    self.assertEqual(len(data), row['bytes'])
                    self.assertEqual(hashlib.sha256(data).hexdigest(), row['sha256'])
                launcher = archive.read('Start.cmd')
                self.assertIn(b'runtime\\python.exe', launcher)
                self.assertIn(b'127.0.0.1', launcher)
                self.assertNotIn(b'pip ', launcher)
            with self.assertRaises(FileExistsError):
                portable.write_bundle(fixture(), first, source_commit='c' * 40, runtime_sha256='b' * 64)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_tracked_members_use_the_reported_commit_not_a_moving_head(self):
        commit = 'a' * 40
        blob = 'b' * 40
        contents = b'synthetic README\n'
        rows = f'100644 blob {blob}\tREADME.md\x00100644 blob {blob}\tprojects/local.wav\x00'.encode()
        with patch.object(portable, 'git', side_effect=(rows, str(len(contents)).encode(), contents)) as git:
            self.assertEqual(list(portable.app_payload(commit)), [('app/README.md', contents)])
            self.assertEqual([call.args for call in git.call_args_list],
                             [('ls-tree', '-rz', commit), ('cat-file', '-s', blob), ('cat-file', 'blob', blob)])
        with patch.object(portable, 'git') as git, self.assertRaisesRegex(ValueError, 'exact source commit'):
            list(portable.app_payload('HEAD'))
        git.assert_not_called()

    def test_wrong_runtime_metadata_and_incomplete_bundle_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            incoming = root / 'wrong.zip'
            incoming.write_bytes(b'not the pinned CPython archive')
            with self.assertRaisesRegex(ValueError, 'pinned SHA-256'):
                list(portable.runtime_payload(incoming))
            output = root / 'not-built.zip'
            with self.assertRaisesRegex(ValueError, 'Missing runtime'):
                portable.write_bundle(fixture()[:2], output, source_commit='a' * 40, runtime_sha256='b' * 64)
            self.assertFalse(output.exists())

    def test_windows_case_ambiguity_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'not-built.zip'
            with self.assertRaisesRegex(ValueError, 'Ambiguous Windows'):
                portable.write_bundle(fixture() + [('APP/license', b'other label')], output,
                                      source_commit='a' * 40, runtime_sha256='b' * 64)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
