"""Prepare per-file editing jobs, probe on demand, and find subtitle candidates."""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

import conversion
import media


@lru_cache(maxsize=80)
def _probe(path, modified, size):
    return conversion.probe(path)


def probe(path):
    st = path.stat()
    return _probe(path, st.st_mtime_ns, st.st_size)


SUBTITLE_TYPES = {".ass": "ASS", ".ssa": "SSA", ".srt": "SRT", ".vtt": "WebVTT",
                  ".sup": "PGS", ".idx": "VobSub", ".mks": "MKS"}
CODECS = {"hdmv_pgs_subtitle": "PGS", "dvd_subtitle": "VobSub", "dvb_subtitle": "DVB",
          "subrip": "SRT", "webvtt": "WebVTT", "mov_text": "MOV_TEXT"}
LANG = {
    "chs": ("简体", "简中", "簡中", "简日", "chs", "zh-hans", "zh-cn", "sc", "gb", "gbk"),
    "cht": ("繁体", "繁體", "繁中", "繁日", "cht", "tc", "big5", "zh-hant", "zh-tw", "zh-hk"),
    "zh": ("中文", "汉语", "漢語", "中国語", "zho", "chi", "zh", "chinese", "cmn"),
    "ja": ("日语", "日語", "日文", "日本語", "ja", "jpn", "jp", "japanese"),
    "en": ("英语", "英語", "英文", "en", "eng", "english"),
    "ko": ("韩语", "韓語", "ko", "kor", "korean"),
}


def language(title, tag=""):
    value = (title + " " + tag).lower().replace("_", "-")
    for key, hints in LANG.items():
        for hint in hints:
            if (re.search(r"(?<![a-z])" + hint + "(?![a-z])", value)
                    if hint.isascii() else hint in value):
                return key
    return tag.lower() if tag and tag.lower() not in ("und", "unknown") else ""


def episode(name):
    # Ignore release group, resolution and codec numbers. Reject different seasons.
    title = name.casefold()
    match = re.search(r"s(\d{1,2})[ ._-]*e(\d{1,4})(?!\d)", title)
    if match:
        return int(match[1]), int(match[2])
    match = re.search(r"(?:ep?\.?\s*|第\s*)(\d{1,4})(?!\d)", title)
    if match:
        return None, int(match[1])
    nums = re.findall(r"(?:^|[\s._\-\[\(【])(\d{1,3})(?=$|[\s._\-\]\)】])", title)
    nums = [n for n in nums if n not in ("480", "720", "264", "265")]
    return (None, int(nums[-1])) if nums else None


def affinity(video, sub):
    a, b = video.stem.casefold(), sub.stem.casefold()
    if a == b:
        return "exact"
    if b.startswith(a) and b[len(a)] in "._-[ (【":
        return "name"
    x, y = episode(a), episode(b)
    if x and y and x[1] == y[1] and (x[0] is None or y[0] is None or x[0] == y[0]):
        return "episode"
    return ""


def external_tracks(path, match):
    suffix = path.suffix.lower()
    if suffix not in SUBTITLE_TYPES or not path.is_file():
        return []
    streams = [{}]
    if suffix in (".idx", ".mks"):
        if suffix == ".idx" and not path.with_suffix(".sub").exists():
            raise ValueError(f"{path.name} 缺少配套的 .sub 文件。")
        streams = [s for s in probe(path)["streams"] if s.get("codec_type") == "subtitle"]
        if not streams:
            raise ValueError(f"{path.name} 中没有可用字幕。")
    result = []
    for stream in streams:
        tag = stream.get("tags", {}).get("language", "")
        track = dict(path=str(path), label=path.name, lang=language(path.stem, tag),
                     codec=SUBTITLE_TYPES[suffix], match=match)
        if stream:
            codec=stream.get("codec_name", "")
            track.update(codec=CODECS.get(codec, codec.upper()) or SUBTITLE_TYPES[suffix],
                         index=stream["index"], label=f"{path.name} · {tag or stream['index'] + 1}")
        result.append(track)
    return result


def subtitle_list(payload):
    path = media.clean_path(payload["path"])
    info = probe(path)
    tracks, fonts, warnings = [], [], []
    for stream in info.get("streams", ()):
        tags = {k.lower(): v for k, v in stream.get("tags", {}).items()}
        if stream["codec_type"] == "attachment":
            name = tags.get("filename", "")
            if Path(name).suffix.lower() in (".ttf", ".otf", ".ttc", ".woff", ".woff2"):
                fonts.append(name)
        if stream["codec_type"] != "subtitle":
            continue
        lang = tags.get("language", "")
        title = tags.get("title") or ""
        codec = stream.get("codec_name", "unknown")
        d = stream.get("disposition", {})
        tracks.append(dict(index=stream["index"], label=title or f"字幕 {len(tracks)+1}",
                           lang=language(title, lang), codec=CODECS.get(codec, codec.upper()),
                           default=bool(d.get("default")), forced=bool(d.get("forced")), match="embedded"))
    dirs = [path.parent]
    if payload.get("folder"):
        dirs.append(media.clean_path(payload["folder"]))
    candidates = {}
    for folder in dict.fromkeys(dirs):
        try:
            for item in sorted(folder.iterdir(), key=lambda f: f.name.casefold()):
                if item.suffix.lower() in SUBTITLE_TYPES:
                    match = affinity(path, item)
                    if match:
                        candidates[item] = match
        except OSError as exc:
            warnings.append(f"无法扫描字幕目录 {folder.name} · {exc}")
    for raw in payload.get("extra", []):
        other = media.clean_path(raw)
        if other.suffix.lower() == ".sub":
            other = other.with_suffix(".idx")
        candidates[other] = affinity(path, other) or "manual"
    for item, match in candidates.items():
        try:
            if item.suffix.lower() not in SUBTITLE_TYPES or not item.is_file():
                warnings.append(f"找不到可用字幕 {item.name}，VobSub 请同时提供 IDX 和 SUB。")
            else:
                tracks.extend(external_tracks(item, match))
        except (ValueError, OSError) as err:
            warnings.append(str(err))
    return dict(tracks=tracks, fonts=fonts, warnings=warnings, duration=conversion.source_duration(info) or 0)


def split_tasks(data):
    paths = list(dict.fromkeys(data.get("paths", [])))
    opts = data["options"].copy()
    mode = opts["mode"]
    if mode not in conversion.FORMATS:
        raise ValueError("请选择编辑项目。")
    if mode == "subtitle" and opts.get("subAction") == "soft":
        opts["target"] = "MKV"
    if mode == "subtitle" and opts.get("subAction") == "extract":
        opts["target"] = "MKV"  # actual suffix follows the selected subtitle stream
    if opts.get("target") not in conversion.FORMATS[mode]:
        raise ValueError("请选择可用的输出格式。")
    selection = opts.pop("subMap", {})
    opts.pop("externalFiles", None)
    if opts.get("merge") and mode in ("audio", "video"):
        if len(paths) < 2:
            raise ValueError("合并需要至少两个不同的文件。")
        return [dict(data, paths=paths, options=opts)]
    opts.pop("merge", None)
    result = []
    for path in paths:
        options = opts.copy()
        if mode == "subtitle":
            tracks = selection.get(path) or []
            action = options.get("subAction", "burn")
            count = {"burn": 1, "dual": 2, "separate": None, "soft": None, "extract": None}
            if action not in count or not tracks or count[action] and len(tracks) != count[action]:
                raise ValueError(f"请确认 {Path(path).name} 的字幕选择。")
            for track in tracks:
                if not math.isfinite(float(track.get("offset", 0))):
                    raise ValueError("字幕偏移量无效。")
            if options.get("keepSubs") and options["target"] != "MKV":
                raise ValueError("保留其他字幕轨时请选择 MKV。")
            options.update(subs=tracks, subAction=action)
        result.append(dict(data, paths=[path], options=options))
    return result


def execute(payload, dest, progress, log, control):
    sources = [media.clean_path(name) for name in payload["paths"]]
    folder = dest or sources[0].parent
    folder.mkdir(parents=True, exist_ok=True)
    options = payload["options"]
    if options["mode"] == "subtitle":
        import subtitles
        return subtitles.run(sources[0], folder, options, progress, log, control)
    import editing
    return editing.run(sources, folder, options, progress, log, control)
