"""Desktop jobs. Each source is a separately retryable task."""

from __future__ import annotations
import copy
import json
import os
import re
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from diagnostics import clean, failure
import media

DEFAULTS = dict(
    output=r"%USERPROFILE%\Downloads\图影盒",
    imageOutput="",
    videoOutput="",
    cookies={},
    video=dict(
        quality="best",
        format="auto",
        codec="auto",
        audio="video",
        subtitles="none",
        languages="zh.*,en.*",
        thumbnail=False,
        playlist=False,
    ),
    convert=dict(mode="video", target="MP4", quality="标准", output=""),
    editPresets=[],
    pdfDpi=600,
    template="{标题} [{ID}]",
    bySite=False,
    retries=2,
    concurrency=2,
    proxy="",
    timeout=25,
    duplicate="skip",
    autoOpen=False,
    notice=True,
    sound=False,
    private=False,
    tray=False,
    startup=False,
    remember=True,
    last="videos",
    theme="system",
    nav="side",
    accent="#066957",
    scale=100,
    transparency=38,
    blur=24,
    animations=True,
    lite=False,
    autoCheck=True,
    skipped="",
    lastCheck=0,
    later=0,
)
ACTIVE = {"running", "waiting", "paused", "stopping"}
REMOTE = ("images", "videos")


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with media.output_file(path, overwrite=True) as tmp:
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), "utf-8")


def read(path, fallback):
    try:
        result = json.loads(path.read_text("utf-8-sig"))
        return result if isinstance(result, type(fallback)) else fallback
    except (OSError, ValueError):
        return fallback


def validated(values):
    result = copy.deepcopy(DEFAULTS)
    for key, value in values.items():
        if key not in DEFAULTS or not isinstance(value, type(DEFAULTS[key])):
            continue
        if key == "cookies":
            result[key] = {k: v for k, v in value.items() if k in media.SITES and isinstance(v, str) and v}
        elif key == "editPresets":
            result[key] = [x for x in value if isinstance(x, dict)
                           and all(isinstance(x.get(k), str) for k in ("page", "name", "id"))
                           and isinstance(x.get("options"), dict)]
        elif isinstance(value, dict):
            result[key].update(
                {k: v for k, v in value.items() if k in result[key] and isinstance(v, type(result[key][k]))}
            )
        else:
            result[key] = value
    for key, lo, hi in [
        ("concurrency", 1, 5),
        ("retries", 0, 10),
        ("timeout", 5, 180),
        ("scale", 80, 150),
        ("transparency", 0, 85),
        ("blur", 0, 48),
    ]:
        result[key] = min(hi, max(lo, result[key]))
    if not re.fullmatch("#[a-fA-F0-9]{6}", result["accent"]):
        result["accent"] = DEFAULTS["accent"]
    if not result["output"].strip():
        result["output"] = DEFAULTS["output"]
    if result["last"] == "collage":
        result["last"] = "imageEdit"
        result["convert"]["mode"] = "collage"
    elif result["last"] == "convert":
        result["last"] = {"image":"imageEdit","audio":"audioEdit","extract":"audioEdit"}.get(
            result["convert"]["mode"], "videoEdit")
    return result


class Jobs:
    def __init__(self, folder, send):
        self.folder, self.send = folder, send
        self.lock = threading.RLock()
        self.settings = validated(read(folder / "settings.json", {}))
        self._history = None
        self.logs = deque(maxlen=800)
        self.tasks, self.controls, self.payloads = {}, {}, {}
        self.closing = False

    @property
    def history(self):
        with self.lock:
            if self._history is None:
                self._history = read(self.folder / "history.json", [])[:500]
            return self._history

    def configure(self, patch):
        with self.lock:
            values = validated({**self.settings, **patch})
            save(self.folder / "settings.json", values)
            self.settings = values
            self.schedule()
            return values

    def log(self, line, task=None):
        with self.lock:
            label = ""
            if task:
                name = media.SITES.get(task["site"], ("本地任务",))[0]
                label = f"[{name} · {task['id'][:6]}] "
            item = f"[{stamp()[11:]}] " + label + clean(line)
            self.logs.append(item)
            self.send(dict(event="log", value=item))

    def status(self, task):
        self.send(dict(event="task", value=task.copy()))

    def submit(self, data):
        kind = data["kind"]
        if kind == "videos":
            items = [
                dict(data, raw=x)
                for x in dict.fromkeys(x.strip() for x in data["raw"].splitlines() if x.strip())
            ]
        elif kind == "edit":
            from editor_tasks import split_tasks
            items = split_tasks(data)
        elif kind == "convert":
            items = [dict(data, paths=[x]) for x in dict.fromkeys(data["paths"])]
        elif kind in ("images", "pdf", "collage"):
            items = [data]
        else:
            raise ValueError("无法识别的任务。")
        if not items:
            raise ValueError("请先添加源文件或链接。")
        with self.lock:
            if self.closing:
                raise ValueError("程序正在退出。")
            ids = []
            for payload in items:
                key = uuid.uuid4().hex
                raw = payload.get("raw", "")
                if kind in REMOTE:
                    site = (
                        payload.get("options", {}).get("site")
                        if kind == "images"
                        else media.identify_site(raw)
                    )
                    label = media.SITES.get(site, ("下载",))[0]
                    title = label + " · " + raw.split("?")[0][:135]
                elif kind == "collage":
                    title = f"拼图 · {len(payload['paths'])} 张"
                else:
                    title = Path(payload["source"] if kind == "pdf" else payload["paths"][0]).name
                if kind == "edit":
                    opts = payload["options"]
                    label = {"image":"图片","audio":"音频","extract":"提取音轨","speed":"变速",
                             "subtitle":"字幕","video":"视频"}[opts["mode"]]
                    if opts.get("merge"):
                        label += f"合并 · {len(payload['paths'])} 个文件"
                    title = f"{label} · {title}"
                task = dict(
                    id=key,
                    kind=kind,
                    title=title,
                    status="waiting",
                    progress=0,
                    detail="",
                    created=stamp(),
                    output=payload.get("output", ""),
                    raw=raw,
                    site=site if kind in REMOTE else "",
                )
                self.tasks[key] = task
                self.payloads[key] = copy.deepcopy(payload)
                self.status(task)
                ids.append(key)
            self.schedule()
            return dict(count=len(ids), ids=ids)

    def active(self):
        return any(t["status"] in ACTIVE for t in self.tasks.values())

    def schedule(self):
        if self.closing:
            return
        local = any(self.tasks[k]["kind"] not in REMOTE for k in self.controls)
        slots = self.settings["concurrency"] - sum(self.tasks[k]["kind"] in REMOTE for k in self.controls)
        for key, task in self.tasks.items():
            if task["status"] != "waiting":
                continue
            if task["kind"] in REMOTE:
                if slots <= 0:
                    continue
                slots -= 1
                import downloads
                control = downloads.DownloadControl()
            else:
                if local:
                    continue
                local = True  # Serialize conversion and PDFium jobs, including same-name writes.
                control = media.ToolControl()
            task["status"] = "running"
            self.controls[key] = control
            self.status(task)
            threading.Thread(target=self.run, args=(task, control, self.settings), daemon=True).start()

    def action(self, key, action):
        with self.lock:
            t = self.tasks[key]
            ctl = self.controls.get(key)
            if action == "cancel" and t["status"] in ACTIVE:
                t["status"] = "stopping" if ctl else "cancelled"
                if ctl:
                    ctl.cancel()
            elif action == "pause" and t["kind"] in REMOTE and t["status"] in ("running", "waiting"):
                if ctl:
                    ctl.pause()
                t["status"] = "paused"
            elif action == "resume" and t["status"] == "paused":
                if ctl:
                    ctl.resume()
                t["status"] = "running" if ctl else "waiting"
            elif action == "retry" and not ctl and t["status"] in ("failed", "cancelled"):
                for field in ("error", "finished", "filename"):
                    t.pop(field, None)
                t.update(status="waiting", progress=0, detail="")
            elif action == "remove" and not ctl and t["status"] not in ACTIVE:
                del self.tasks[key], self.payloads[key]
                self.send(dict(event="remove", value=key))
                return
            self.status(t)
            self.schedule()

    def run(self, task, control, settings):
        key = task["id"]
        data = self.payloads[key]
        kind = data["kind"]
        last = 0
        recent = deque(maxlen=32)  # Per attempt, never mix concurrent jobs' logs.
        error = None

        def progress(number, detail=""):
            nonlocal last
            now = time.monotonic()
            if now - last < 0.18 and number < 100:
                return
            last = now
            with self.lock:
                task.update(progress=round(max(0, min(100, number)), 1), detail=clean(detail))
                self.status(task)

        def log(text):
            recent.append(clean(text))
            match = re.search(r'(?:Destination: |Merging formats into "|已保存 )(.+?)(?:"|$)', str(text))
            if match and kind in REMOTE:
                file = Path(match[1].strip()).name
                if file and Path(file).suffix:
                    task["filename"] = file
            self.log(text, task)

        log("开始处理")
        try:
            raw = data.get("output", "").strip()
            dest = media.clean_path(raw) if raw else None
            if kind in REMOTE:
                import downloads
                opts = {**settings["video"], **data.get("options", {})}
                opts.update(
                    {
                        k: settings[k]
                        for k in ["bySite", "template", "proxy", "timeout", "retries", "duplicate"]
                    }
                )
                dest = dest or media.clean_path(settings["output"])
                task["output"] = str(dest)
                result = downloads.run(
                    "image" if kind == "images" else "video",
                    data["raw"],
                    dest,
                    settings["cookies"],
                    opts,
                    control,
                    log,
                    progress,
                )
                if opts["bySite"] and task["site"] in media.SITES:
                    actual = dest / media.SITES[task["site"]][0].replace(" / ", "_")
                    if actual.is_dir():
                        task["output"] = str(actual)
            elif kind == "edit":
                from editor_tasks import execute
                targets = execute(data, dest, progress, log, control)
                task["output"] = str(targets[0].parent)
                result = "已保存 " + "、".join(t.name for t in targets)
            elif kind == "convert":
                import conversion
                source = media.clean_path(data["paths"][0])
                args = data["options"].copy()
                args["subtitle"] = media.clean_path(args["subtitle"]) if args.get("subtitle") else None
                options = conversion.Options(**args)
                if options.target not in conversion.FORMATS.get(options.mode, ()):
                    raise ValueError("请选择支持的格式。")
                target = conversion.convert_one(
                    source, dest or source.parent, options, progress, log, control
                )
                task["output"] = str(target.parent)
                result = f"已保存 {target.name}"
            elif kind == "collage":
                paths = [media.clean_path(p) for p in data["paths"]]
                if not dest or dest.suffix.lower() != ".png" or dest in paths:
                    raise ValueError("请选择独立的 PNG 输出文件。")
                task["output"] = str(dest.parent)
                result = media.join_images(paths, data["horizontal"], dest, False, log)
            else:
                source = media.clean_path(data["source"])
                dest = dest or source.parent / (source.stem + "_PNG")
                task["output"] = str(dest)
                import pdf_export
                result = pdf_export.export_pdf(
                    source, dest, int(data["dpi"]), data.get("pages", ""), progress, log, control
                )
            state = "done"
        except Exception as exc:
            state = (
                "cancelled"
                if isinstance(exc, media.TaskCancelled) or control.cancelled.is_set()
                else "failed"
            )
            result = "已取消" if state == "cancelled" else (str(exc) or type(exc).__name__)
            if state == "failed":
                error = failure(task, exc, recent)
        with self.lock:
            self.controls.pop(key, None)
            task.update(status=state, detail=clean(result), finished=stamp())
            if error:
                task["error"] = error
            if state == "done":
                task["progress"] = 100
                if task.get("filename"):
                    task["title"] = task["filename"]
            log(result)
            self.status(task)
            if (
                state == "done"
                and kind in REMOTE
                and not settings["private"]
                and not self.settings["private"]
            ):
                self.history.insert(0, dict(task, payload=data))
                del self.history[500:]
                try:
                    save(self.folder / "history.json", self.history)
                except OSError as exc:
                    log("无法保存历史记录 " + str(exc))
                self.send(dict(event="record", value=self.history[0]))
            if state == "done" and self.settings["autoOpen"] and not self.closing:
                try:
                    os.startfile(task["output"])
                except OSError:
                    log("未能打开目录。")
            self.schedule()
            if not self.active() and not self.closing:
                self.send(dict(event="finished", value=state))

    def shutdown(self):
        with self.lock:
            self.closing = True
            controls = list(self.controls.values())
        for control in controls:
            control.cancel()
