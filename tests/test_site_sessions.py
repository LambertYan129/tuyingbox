"""Use only synthetic site sessions under a temporary app data directory."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import downloads
import site_sessions as sessions

TEXT = ("# Netscape HTTP Cookie File\n"
        "#HttpOnly_.instagram.com\tTRUE\t/\tTRUE\t\texample\tsynthetic-test-data\n")


@unittest.skipUnless(os.name == "nt", "Windows DPAPI")
class SessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root)))
        self.path = sessions.managed_path("instagram")
        self.path.parent.mkdir(parents=True)
        self.store(TEXT)

    def store(self, value):
        import win32crypt
        self.path.write_bytes(win32crypt.CryptProtectData(
            value.encode(), "", b"TuYingBox:session:v1:instagram", None, None, 1))

    def test_cookie_path_compatibility_and_cleanup(self):
        self.assertNotIn(b"synthetic-test-data", self.path.read_bytes())
        self.assertEqual(downloads.cookie_status("instagram", self.path), "已配置")
        with sessions.download_cookie("instagram", self.path) as temp:
            self.assertEqual(temp.read_text(), TEXT)
            self.assertNotEqual(temp, self.path)
        self.assertFalse(temp.exists())
        source = self.root / "manual.txt"
        source.write_text(TEXT)
        with sessions.download_cookie("instagram", source) as path:
            self.assertEqual(source, path)
        self.assertTrue(source.exists())

    def test_invalid_input_and_site_mismatch(self):
        other = sessions.managed_path("twitter")
        other.write_bytes(self.path.read_bytes())
        with self.assertRaises(ValueError):
            with sessions.download_cookie("twitter", other):
                self.fail("wrong site")
        self.store(TEXT.replace(".instagram.com", ".instagram.com.invalid"))
        self.assertIn("重新登录", downloads.cookie_status("instagram", self.path))
        self.path.write_bytes(b"broken")
        self.assertIn("重新登录", downloads.cookie_status("instagram", self.path))

    def test_worker_cleanup_even_on_error(self):
        seen = []
        def read_inside(*args):
            seen.append(args[4])
            self.assertEqual(args[4].read_text(), TEXT)
            raise ValueError("intentional error")
        with patch.object(downloads, "_save_download", side_effect=read_inside), self.assertRaises(ValueError):
            downloads.run("image", "https://www.instagram.com/stories/test/123/",
                          self.root, {"instagram": str(self.path)}, {"site": "instagram"},
                          downloads.DownloadControl(), lambda _: None, lambda *_: None)
        self.assertFalse(seen[0].exists())
        self.assertTrue(self.path.exists())
