import errno
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import diagnostics
import jobs


class DiagnosticsTests(unittest.TestCase):
    task = dict(site="instagram", kind="videos", raw="https://www.instagram.com/stories/private_user/10403429/")

    def test_status_requires_real_context_and_takes_last_error(self):
        for message, expected in [
            ("[instagram][error] HttpError: '500 Internal Server Error'", 500),
            ("HTTP Error 403: Forbidden", 403),
            ("503 Server Error: Service Unavailable", 503),
            ("HTTP/2 401\nHTTP 429", 429),
            ("站点返回HTTP 404。", 404),
            ("状态码为 201", None),
            ("Clip [10403429] 500 MiB · 00:04:29", None),
            ("https://example.com/video/404?status=500", None),
        ]:
            with self.subTest(message=message):
                self.assertEqual(diagnostics.http_status(message), expected)

    def test_story_server_error_is_not_mislabeled_as_login_failure(self):
        details = diagnostics.failure(self.task, RuntimeError("若日志提示 401 或要求登录，请先登录。"), [
            "HTTP 500 · 1 秒后重试（1/2）。",
            "Stories 接口 · HttpError: '500 Internal Server Error' for 'https://api.example.org/private'",
        ])
        self.assertIn("HTTP 500", details["summary"])
        self.assertNotIn("登录", details["hint"])
        for phrase in ["Instagram 限时动态", "请求动态接口", "1/2"]:
            self.assertIn(phrase, details["details"])

    def test_fallback_records_both_causes(self):
        details = diagnostics.failure(
            self.task, ValueError("Stories 网页 · HTTP 401 · 需要登录"), ["Stories 接口 HTTP 500"]
        )
        self.assertIn("HTTP 401", details["summary"])
        self.assertIn("登录并导入", details["hint"])
        self.assertIn("HTTP 500 → HTTP 401", details["details"])
        self.assertIn("读取动态网页播放器", details["details"])
        timeout = diagnostics.failure(
            self.task, RuntimeError("Stories 网页播放器加载超时"), ["Stories 接口 HTTP 500"]
        )
        self.assertIn("超时", timeout["summary"])

    def test_media_failure_overrides_a_recovered_server_error(self):
        for issue, expected in [
            ("这条 Instagram Stories 是图片，没有视频。", "图片"),
            ("Stories 视频没有音轨，无法提取音频。", "没有音轨"),
            ("Stories 媒体下载 · 视频文件不完整或无法读取", "未能取得"),
            ("Stories 媒体下载 · HTTP 403", "HTTP 403"),
            ("Stories 网页 · HTTP 429", "HTTP 429"),
        ]:
            with self.subTest(issue=issue):
                parsed = diagnostics.failure(self.task, RuntimeError(issue), [
                    "Stories 接口 · HTTP 500，改用 Stories 网页播放器",
                    "Instagram Stories · 识别结果为视频。",
                ])
                self.assertIn(expected, parsed["summary"])
                self.assertIn("HTTP 500", parsed["details"])

    def test_private_log_and_copyable_text(self):
        samples = [
            "http://secret:password@127.0.0.1:1080/abc?signature=secret",
            "Authorization: Bearer secret",
            "Cookie: id=secret",
            "Set-Cookie: abc=secret; Secure",
            "auth_token=secret",
            "access_token=secret",
            "#HttpOnly_.example.org\tTRUE\t/\tTRUE\t0\tname\tsecret",
            r"C:\Users\secret\Downloads\my_filename.png",
        ]
        for sample in samples:
            self.assertNotIn("secret", diagnostics.clean(sample))
        err = OSError(errno.ENOSPC, "No space left on device", r"D:\my_filename.png")
        parsed = diagnostics.failure(self.task, err, [*samples, "raw values contain secret and 403"])
        self.assertIn("磁盘空间不足", parsed["summary"])
        self.assertIn("系统错误号", parsed["details"])
        copied = json.dumps(parsed, ensure_ascii=False)
        for word in ["secret", "private_user", "my_filename", "10403429", "403", "127.0.0.1", "https://"]:
            self.assertNotIn(word, copied)

    def test_parallel_failures_and_retry(self):
        barrier = threading.Barrier(2)

        def fail(kind, raw, dest, cookies, opts, control, log, progress):
            log("HTTP 429" if raw.endswith("2") else "HTTP 404")
            barrier.wait(timeout=3)
            raise RuntimeError("下载失败")

        def wait():
            stop = time.monotonic() + 6
            while queue.active() and time.monotonic() < stop:
                time.sleep(0.01)
            self.assertFalse(queue.active())

        with TemporaryDirectory() as folder:
            queue = jobs.Jobs(Path(folder), lambda _: None)
            self.addCleanup(queue.shutdown)
            data = dict(kind="videos", raw="https://youtu.be/1\nhttps://youtu.be/2", output=folder)
            with patch("downloads.run", side_effect=fail):
                a, b = queue.submit(data)["ids"]
                wait()
            self.assertIn("HTTP 404", queue.tasks[a]["error"]["summary"])
            self.assertIn("HTTP 429", queue.tasks[b]["error"]["summary"])
            with patch("downloads.run", return_value="成功"):
                queue.action(a, "retry")
                wait()
            self.assertEqual(queue.tasks[a]["status"], "done")
            self.assertNotIn("error", queue.tasks[a])
            self.assertNotIn("error", queue.history[0])


if __name__ == "__main__":
    unittest.main()
