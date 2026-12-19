import sys
import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import core
import jobs


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.events = []
        self.app = core.Service(self.root, self.root, self.events.append)
        self.addCleanup(self.app.jobs.shutdown)

    def wait(self):
        until = time.monotonic() + 6
        while self.app.jobs.active() and time.monotonic() < until:
            time.sleep(0.01)
        with self.app.jobs.lock:
            self.assertFalse(self.app.jobs.active())
            return list(self.app.jobs.tasks.values())

    def test_config_export_and_migration(self):
        path = self.root / "old.json"
        path.write_text(
            json.dumps({"output": str(self.root), "cookies": {"twitter": "old.txt"}, "startup": True})
        )
        st = self.app.call("import", dict(path=str(path)))
        self.assertEqual(st["cookies"]["twitter"], "old.txt")
        self.assertFalse(st["startup"])
        self.app.call("settings", dict(nav="top", proxy="direct", concurrency=500))
        export = self.root / "copy.json"
        self.app.call("export", dict(path=str(export), type="settings"))
        data = json.loads(export.read_text("utf8"))
        self.assertNotIn("cookies", data)
        self.assertNotIn("proxy", data)
        self.assertEqual(data["nav"], "top")
        self.assertEqual(data["concurrency"], 5)
        self.assertEqual(jobs.Jobs(self.root, self.events.append).settings["nav"], "top")

    def test_real_images_and_repeated_paths(self):
        for f in [self.root, self.root / "嵌套 目录"]:
            f.mkdir(exist_ok=True)
            Image.new("RGB", (12, 8)).save(f / "封面.png")
        files = self.app.call("scan", dict(mode="image", paths=[str(self.root), str(f)]))
        self.assertEqual(len(files), 2)
        preview = self.app.call("preview", dict(paths=files, horizontal=True))
        self.assertEqual(preview["width"], 24)
        self.app.call("submit", dict(kind="convert", paths=files, options=dict(mode="image", target="JPG")))
        self.assertEqual([t["status"] for t in self.wait()], ["done", "done"])
        self.assertEqual(len(list(self.root.rglob("*.jpg"))), 2)

    def test_history_privacy_and_clear(self):
        data = dict(kind="videos", raw="https://youtu.be/validsample", output=str(self.root))
        with patch("downloads.run", return_value="ok"):
            self.app.call("submit", data)
            self.wait()
            self.app.call("settings", dict(private=True))
            self.app.call("submit", data)
            self.wait()
        self.assertEqual(len(self.app.jobs.history), 1)
        self.app.call("clear_history", {})
        self.assertEqual(jobs.Jobs(self.root, self.events.append).history, [])

    def test_failure_then_retry(self):
        data = dict(kind="videos", raw="https://youtu.be/validsample", output=str(self.root))
        with patch("downloads.run", side_effect=[ValueError("拒绝访问"), "ok"]):
            key = self.app.call("submit", data)["ids"][0]
            self.assertEqual(self.wait()[0]["status"], "failed")
            self.app.call("action", dict(ids=[key], action="retry"))
            self.assertEqual(self.wait()[0]["status"], "done")
