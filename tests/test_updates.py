from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / 'src'), str(BASE / 'scripts')]
import build_updates
import updates
import update_worker


class Response:
    def __init__(self, data, start=None, end=None):
        self.status_code = 200
        self.data = data
        self.headers = {}
        if start is not None:
            self.status_code = 206
            self.data = data[start:end + 1]
            self.headers = {'Content-Range': f'bytes {start}-{end}/{len(data)}'}

    def iter_content(self, _size):
        yield self.data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class UpdateTests(unittest.TestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.key = key
        self.enterContext(patch.object(updates, 'PUBLIC_KEY', key.public_key().public_bytes_raw()))
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.current = self.folder / '旧程序'
        self.release = self.folder / '新版'
        self.out = self.folder / '发布'
        for version, root in [('1.2.0', self.current), ('1.2.1', self.release)]:
            (root / 'tools').mkdir(parents=True)
            (root / updates.MAIN).write_text(version)
            (root / updates.WORKER).write_bytes(b'helper')
            (root / 'tools' / 'yt-dlp.exe').write_text(version)
            (root / 'unchanged').write_bytes(bytes(1000000))
            (root / 'empty').touch()
            if root == self.current:
                (root / 'obsolete').write_bytes(b'old')
            else:
                (root / 'new').write_bytes(bytes(1000000))
            self.package = build_updates.build(root, self.out, version, key)
        (self.current / 'settings.json').write_bytes(b'keep me')
        (self.current / 'installed.flag').touch()
        self.updater = updates.Updater(self.current, '1.2.0')
        self.manifest = (self.release / updates.MANIFEST).read_bytes()
        self.archive = self.package.read_bytes()

    def test_local_update_uses_only_changed_files(self):
        info = self.updater.prepare(self.package)
        self.assertEqual(3, info['files'])
        self.assertFalse((self.updater.pending / 'new' / 'unchanged').exists())
        update_worker.apply_update(self.current, self.updater.pending)
        self.assertFalse((self.current / 'obsolete').exists())
        self.assertEqual((self.current / 'new').read_bytes(), bytes(1000000))
        self.assertTrue((self.current / 'installed.flag').exists())
        self.assertEqual((self.current / 'settings.json').read_bytes(), b'keep me')
        self.assertEqual((self.current / updates.MANIFEST).read_bytes(), self.manifest)

    def test_rollback_on_restart_failure(self):
        old = (self.current / updates.MANIFEST).read_bytes()
        self.updater.prepare(self.package)
        with self.assertRaises(OSError):
            update_worker.apply_update(self.current, self.updater.pending,
                                       lambda root: (_ for _ in ()).throw(OSError('test')))
        self.assertEqual(old, (self.current / updates.MANIFEST).read_bytes())
        self.assertEqual('1.2.0', (self.current / updates.MAIN).read_text())
        self.assertTrue((self.current / 'obsolete').is_file())
        self.assertFalse((self.current / 'new').exists())

    def test_refuse_altered_signature_or_payload(self):
        envelope = json.loads(self.manifest)
        envelope['manifest']['version'] = '9.9.9'
        with self.assertRaisesRegex(updates.UpdateError, '签名'):
            updates.verify(updates.canonical(envelope))
        self.updater.prepare(self.package)
        (self.updater.pending / 'new' / updates.MAIN).write_bytes(b'bad')
        with self.assertRaisesRegex(updates.UpdateError, '校验'):
            update_worker.apply_update(self.current, self.updater.pending)
        self.assertEqual('1.2.0', (self.current / updates.MAIN).read_text())

    def test_refuse_unsafe_paths_and_downgrade(self):
        for name in ('a/../b', 'C:/a', '../somewhere', 'aux.txt', 'a\\b', '.tu-update/x', 'settings.json'):
            with self.subTest(name=name), self.assertRaises(updates.UpdateError):
                updates.safe_path(name)
        with self.assertRaisesRegex(updates.UpdateError, '更高版本'):
            updates.Updater(self.release, '1.2.10').prepare(self.package)

    def test_cancel_before_download(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(updates.Cancelled):
            self.updater.prepare(self.package, cancel=cancel)
        self.assertIsNone(self.updater.pending)

    def use_release(self, partial=True):
        release = {'tag_name': 'v1.2.1', 'body': 'release', 'assets': [
            {'name': self.package.name, 'size': len(self.archive)},
            {'name': 'tuyingbox-v1.2.1-update.json', 'size': len(self.manifest)}]}

        def fake_get(url, headers=None):
            if url == updates.API:
                return Response(json.dumps(release).encode())
            if url.endswith('.json'):
                return Response(self.manifest)
            self.assertTrue(url.endswith(self.package.name))
            if headers and partial:
                start, end = map(int, headers['Range'].split('=')[1].split('-'))
                return Response(self.archive, start, end)
            return Response(self.archive)
        self.enterContext(patch.object(updates, 'get', fake_get))

    def test_incremental_online_component_upgrade(self):
        self.use_release()
        info = self.updater.check()
        self.assertTrue(info['available'])
        self.assertEqual(info['components'], ['yt-dlp'])
        prepared = self.updater.prepare(component='yt-dlp')
        self.assertEqual(prepared['files'], 1)
        self.assertLess(prepared['download_size'], len(self.archive))
        update_worker.apply_update(self.current, self.updater.pending)
        self.assertEqual('1.2.1', (self.current / 'tools/yt-dlp.exe').read_text())
        self.assertEqual('1.2.0', (self.current / updates.MAIN).read_text())
        self.assertEqual([], self.updater.check()['components'])

    def test_unsupported_ranges_fallback_to_complete_download(self):
        self.use_release(False)
        self.assertEqual(len(self.archive), self.updater.prepare()['download_size'])
        update_worker.apply_update(self.current, self.updater.pending)
        self.assertEqual('1.2.1', (self.current / updates.MAIN).read_text())
