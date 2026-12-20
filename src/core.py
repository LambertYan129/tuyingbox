"""Private UTF-8 JSON lines transport between the signed local UI and media workers."""

from __future__ import annotations
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from jobs import Jobs, DEFAULTS, clean, read, save
import media
import updates

VERSION = "1.3.1"


def png(image):
    with image, io.BytesIO() as out:
        image.save(out, format="PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def scan(paths, mode, stop, log):
    import conversion
    if mode == "collage":
        mode = "image"
    if mode not in conversion.DIRECTORY_MODES:
        raise ValueError("请选择任务类型。")
    seen = {}
    for value in paths:
        stop.check()
        path = media.clean_path(value)
        if path.is_dir():
            for file in conversion.scan_inputs([path], mode, seen, stop, log):
                seen[file] = None
        elif path.is_file() and path.suffix.lower()[1:] in conversion.INPUTS[mode].split():
            seen[path] = None
        else:
            log(f"已跳过不匹配的文件或无效路径 · {path.name}")
    return list(map(str, seen))


class Service:
    def __init__(self, root, folder, send):
        self.jobs = Jobs(folder, send)
        self.send = send
        self.updater = updates.Updater(root, VERSION)
        self.scan_control = media.ToolControl()
        self.preview_lock = threading.Lock()
        self.preview_id = None
        self.preview_control = media.ToolControl()
        self.up_lock = threading.Lock()
        self.cancel = threading.Event()
        self.install_on_exit = False
        self.last_result = self.updater.last_result()

    def call(self, name, p):
        j = self.jobs
        s = j.settings
        u = self.updater
        if name == "init":
            with j.lock:
                return dict(
                    settings=s,
                    version=VERSION,
                    logs=list(j.logs),
                    history=[],
                    tasks=list(j.tasks.values()),
                    result=self.last_result,
                    installed=(u.root / "installed.flag").exists(),
                )
        if name == "history":
            with j.lock:
                return j.history.copy()
        if name == "settings":
            return j.configure(p)
        if name == "reset":
            return j.configure(DEFAULTS)
        if name == "export":
            dest = media.clean_path(p["path"])
            if p["type"] == "log":
                if dest.suffix.lower() != ".txt":
                    raise ValueError("请选择 TXT 文件。")
                with j.lock:
                    text = "\n".join(j.logs)
                dest.write_text(text, "utf8")
            else:
                if dest.suffix.lower() != ".json" or dest == j.folder / "settings.json":
                    raise ValueError("请选择独立的 JSON 文件。")
                save(
                    dest,
                    {
                        k: v
                        for k, v in s.items()
                        if k not in ("proxy", "cookies", "startup", "lastCheck", "skipped", "later")
                    },
                )
            return "已导出"
        if name == "import":
            path = media.clean_path(p["path"])
            if path.suffix.lower() != ".json" or path.stat().st_size > 2_000_000:
                raise ValueError("请选择有效的设置 JSON 文件。")
            data = read(path, {})
            if not set(data).intersection(DEFAULTS):
                raise ValueError("配置文件无法识别。")
            return j.configure(
                {
                    k: v
                    for k, v in data.items()
                    if k not in ("startup", "proxy", "lastCheck", "skipped", "later")
                }
            )
        if name in ("cookies", "network"):
            import downloads
        if name == "cookies":
            return {site: downloads.cookie_status(site, s["cookies"].get(site, "")) for site in media.SITES}
        if name == "network":
            return downloads.test_network(p["site"], s["proxy"], s["timeout"])
        if name == "open":
            if not p.get("path", "").strip():
                raise ValueError("目录为空。")
            path = media.clean_path(p["path"])
            if not path.exists() and path == media.clean_path(DEFAULTS["output"]):
                path.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                path = path.parent
            if not path.is_dir():
                raise ValueError("目录不存在，完成首次保存后再打开。")
            os.startfile(path)
            return True
        if name == "scan":
            self.scan_control.cancel()
            self.scan_control = media.ToolControl()
            return scan(p["paths"], p["mode"], self.scan_control, j.log)
        if name == "cancel_scan":
            self.scan_control.cancel()
            return True
        if name == "preview":
            img, (w, h) = media.preview_collage(
                [media.clean_path(x) for x in p["paths"]], p["horizontal"], (1450, 840)
            )
            return dict(url=png(img), width=w, height=h)
        if name == "thumbnail":
            from PIL import Image, ImageOps
            with Image.open(media.clean_path(p["path"])) as source:
                source.thumbnail((200, 200))
                return png(ImageOps.exif_transpose(source).convert("RGBA"))
        if name == "probe":
            from editor_tasks import probe
            return probe(media.clean_path(p["path"]))
        if name == "encoders":
            from encoders import detect
            return detect()
        if name == "subtitleList":
            from editor_tasks import subtitle_list
            return subtitle_list(p)
        if name == "cancelPreview":
            with self.preview_lock:
                if self.preview_id == p["key"]:
                    self.preview_control.cancel()
            return True
        if name == "subtitlePreview":
            import subtitles
            with self.preview_lock:
                self.preview_control.cancel()
                self.preview_id = p.get("key")
                self.preview_control = ctl = media.ToolControl()
            image = subtitles.preview(media.clean_path(p["path"]), p["options"], float(p["time"]), ctl)
            return "data:image/png;base64," + base64.b64encode(image).decode("ascii")
        if name == "submit":
            return j.submit(p)
        if name == "action":
            if p["action"] == "cancel":
                # Clear waiting items before stopping a running process frees a slot.
                p["ids"].sort(key=lambda key: key in j.controls)
            for key in p["ids"]:
                j.action(key, p["action"])
            return True
        if name == "clear_log":
            with j.lock:
                j.logs.clear()
            return True
        if name == "clear_history":
            with j.lock:
                save(j.folder / "history.json", [])
                j.history.clear()
            return True
        if name == "components":
            versions = {}
            for tool, display, flag in [
                ("yt-dlp", "yt-dlp", "--version"),
                ("ffmpeg", "FFmpeg", "-version"),
                ("deno", "Deno", "--version"),
            ]:
                try:
                    text = subprocess.check_output(
                        [media.require_tool(tool), *(["--ignore-config"] if tool == "yt-dlp" else []), flag],
                        stdin=subprocess.DEVNULL,
                        stderr=subprocess.STDOUT,
                        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                        creationflags=media.NO_WINDOW,
                        timeout=10,
                        encoding="utf8",
                        errors="replace",
                    ).splitlines()[0]
                    versions[display] = text[:64]
                except (OSError, RuntimeError, subprocess.SubprocessError, IndexError):
                    versions[display] = "未检测到"
            versions["Chromium"] = (
                "已安装" if (u.root / "tools/chromium/chrome-headless-shell.exe").is_file() else "未检测到"
            )
            return versions
        if name == "cancel_update":
            self.cancel.set()
            return True
        if name in ("check", "prepare", "install", "discard"):
            if not self.up_lock.acquire(False):
                raise ValueError("更新任务正在进行，请稍候。")
            try:
                if name == "check":
                    if p.get("auto"):
                        if (
                            not s["autoCheck"]
                            or time.time() - s["lastCheck"] < 21600
                            or time.time() < s["later"]
                        ):
                            return None
                        j.configure(dict(lastCheck=int(time.time())))
                    info = u.check()
                    if p.get("auto") and (not info["available"] or s["skipped"] == info["version"]):
                        return None
                    return info
                if name == "prepare":
                    self.install_on_exit = False
                    self.cancel.clear()

                    def progress(n, text):
                        self.send(dict(event="update", value=dict(percent=n, text=text)))

                    return u.prepare(p.get("path", ""), p.get("component", ""), progress, self.cancel)
                if name == "discard":
                    self.install_on_exit = False
                    u.discard()
                    return True
                if p.get("onExit"):
                    self.install_on_exit = True
                else:
                    with j.lock:
                        if j.active():
                            raise ValueError("请等待任务结束，再安装更新。")
                        u.install()
                        j.closing = True
                    self.send(dict(event="quit", value=True))
                return True
            finally:
                self.up_lock.release()
        raise ValueError("未知操作。")


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["--gallery-worker"]:
        import gallery_dl

        del sys.argv[1]
        return gallery_dl.main()
    channel = sys.stdout
    sys.stdout = sys.stderr
    lock = threading.Lock()

    def send(message):
        with lock:
            print(json.dumps(message, ensure_ascii=False, separators=(",", ":")), file=channel, flush=True)

    root = media.app_directory()
    data = Path(os.environ["LOCALAPPDATA"]) / "TuYingBox" if (root / "installed.flag").is_file() else root
    service = Service(root, data, send)

    def handle(msg):
        try:
            result = service.call(msg["method"], msg.get("payload", {}))
            send(dict(id=msg["id"], value=result))
        except Exception as exc:
            error = clean(exc) or type(exc).__name__
            service.jobs.log(error)
            send(dict(id=msg["id"], error=error))

    with ThreadPoolExecutor(max_workers=6) as pool:
        for line in sys.stdin:
            try:
                msg = json.loads(line.lstrip("\ufeff"))
            except ValueError:
                continue
            if msg.get("method") == "shutdown":
                break
            if msg.get("method") in ("settings", "action", "submit", "reset", "init"):
                handle(msg)
            else:
                pool.submit(handle, msg)
        service.cancel.set()
        service.scan_control.cancel()
        service.preview_control.cancel()
        service.jobs.shutdown()
        deadline = time.monotonic() + 3
        while service.jobs.controls and time.monotonic() < deadline:
            time.sleep(0.05)
        if service.install_on_exit and not service.jobs.controls:
            service.updater.install()
        elif service.updater.pending:
            service.updater.discard()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
