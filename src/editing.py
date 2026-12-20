"""Local edits run in a private folder; publish only complete, nonempty results."""

from __future__ import annotations

from fractions import Fraction
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import conversion as cv
import encoders
from edit_values import crop_rect, number
import media
import photo_edits


_AUDIO = {"mp3": "libmp3lame", "m4a": "aac", "aac": "aac", "wav": "pcm_s16le",
          "ogg": "libvorbis", "flac": "flac", "opus": "libopus"}


def _track(info, o):
    tracks = cv.audio_tracks(info)
    if not tracks:
        raise ValueError("文件没有音轨。")
    n = number(o.get("track"), "音轨序号", 0, 65535, 0, integer=True)
    if n >= len(tracks):
        raise ValueError(f"未找到第 {n + 1} 条音轨，此文件仅有 {len(tracks)} 条。")
    return tracks[n]


def _video(info):
    for s in info["streams"]:
        if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"):
            return s
    raise ValueError("找不到视频轨道。")


def _audio_ids(infos, o):
    count = max(len(cv.audio_tracks(info)) for info in infos)
    ids = o.get("audioTracks")
    if ids is None or ids == "" or ids == "all":
        return list(range(count))
    if not isinstance(ids, list):
        raise ValueError("请重新选择要保留的音轨。")
    chosen = [number(v, "音轨序号", 0, 65535, integer=True) for v in ids]
    if any(n is None or n >= count for n in chosen):
        raise ValueError(f"未找到选择的音轨，文件最多有 {count} 条音轨。")
    return list(dict.fromkeys(chosen))


def _seconds(raw, fallback):
    if raw is None or not str(raw).strip():
        return fallback
    values = [cv.finite_number(s) for s in str(raw).split(":")]
    if (len(values) > 3 or any(v is None or v < 0 for v in values) or
            any(not v.is_integer() for v in values[:-1]) or any(v >= 60 for v in values[1:])):
        raise ValueError("截取时间请输入秒数、分:秒或时:分:秒。")
    total = sum(value * 60 ** i for i, value in enumerate(reversed(values)))
    if not math.isfinite(total) or total > 1e9:
        raise ValueError("截取时间过长。")
    return total


def _interval(o, duration):
    start, end = _seconds(o.get("start"), 0), _seconds(o.get("end"), None)
    if end is not None and end <= start:
        raise ValueError("截取结束时间必须晚于开始时间。")
    if duration and (start >= duration or end and end > duration + 0.05):
        raise ValueError(f"截取时间超出文件时长（约 {duration:.3f} 秒）。")
    seek = ["-ss", f"{start:.9f}"] if start else []
    if end is not None:
        seek += ["-t", f"{end - start:.9f}"]
    return seek, (end or duration) - start if end or duration else None


def _speed(o, duration):
    text = str(o.get("speed") if o.get("speed") not in (None, "") else 1)
    fixed = bool(o.get("by_duration"))
    if (not fixed and cv.finite_number(text) == 1) or o["mode"] not in ("speed", "audio"):
        return 1.0, duration, ""
    value = cv.parse_speed_value(text, fixed)
    if duration is None and not fixed:
        ratio, result = value, None
    elif not duration or (fixed and not duration / 4 - 1e-8 <= value <= duration * 4 + 1e-8):
        raise ValueError("请检查源文件时长。目标时长应在原时长的 0.25 到 4 倍之间。")
    else:
        ratio, result = cv.speed_plan(duration, cv.Options("speed", "", speed=text, by_duration=fixed))
    return ratio, result, f"_变速_{value:.12g}{'s' if fixed else 'x'}"


def _volume(o):
    volume = number(o.get("volume"), "音量百分比", 0, 500, 100)
    return [f"volume={volume / 100:.8f}"] if volume != 100 else []


def _quality_rate(o):
    return cv.QUALITY.get(o.get("quality"), cv.QUALITY["标准"])[2]


def _audio_args(o, ext, log, mono):
    codec = _AUDIO[ext]
    args = ["-c:a", codec]
    if codec not in ("flac", "pcm_s16le"):
        max_rate = {"mp3": 320, "opus": 256 if mono else 510}.get(ext, 512)
        rate = number(o.get("bitrate") or None, "音频码率（kbps）", 8, max_rate, integer=True)
        if codec == "libvorbis" and rate is None:
            # Vorbis rejects some preset bitrates on mono or low sample-rate inputs.
            level = {"高画质 / 高音质": "8", "小体积": "3"}.get(o.get("quality"), "6")
            args.extend(["-q:a", level])
        else:
            args.extend(["-b:a", f"{rate}k" if rate else _quality_rate(o)])
    sample = number(o.get("sampleRate") or None, "采样率（Hz）", 8000, 192000, integer=True)
    if codec == "libopus" and sample and sample != 48000:
        log("Opus 输出采用 48000 Hz。")
        sample = 48000
    if sample:
        args.extend(["-ar", str(sample)])
    return args


def _audio(source, info, work, o, progress, log, control):
    track = _track(info, o)
    duration = cv.source_duration(info, track)
    mapping = ["-map", f"0:{track['index']}", "-map_metadata", "0", "-map_chapters", "-1"]
    if o["mode"] == "extract" and o.get("lossless"):
        codec = track["codec_name"]
        ext = {"aac": "m4a", "alac": "m4a", "mp3": "mp3", "flac": "flac",
               "opus": "opus", "vorbis": "ogg", "ac3": "ac3", "eac3": "eac3",
               "dts": "dts"}.get(codec, "mka")
        target = work / f"audio.{ext}"
        log(f"无损提取 · {codec} · 不重新编码")
        cv.ffmpeg_progress(source, target, [*mapping, "-c:a", "copy"], duration, progress, control=control)
        return target, "_原始音轨"
    ext = o["target"].lower()
    target = work / f"audio.{ext}"
    seek, span = _interval(o, duration)
    ratio, length, suffix = _speed(o, span)
    args = [*mapping, *_audio_args(o, ext, log, track.get("channels") == 1)]
    if ext in ("mp3", "m4a", "flac"):
        cover = next((s for s in info["streams"] if s.get("disposition", {}).get("attached_pic")), None)
        if cover:
            args += ["-map", f"0:{cover['index']}", "-c:v", "mjpeg", "-disposition:v", "attached_pic"]
    if ext not in ("wav", "flac") and track.get("channels", 2) > 2:
        args += ["-ac", "2"]
        log("已将多声道音频混合为立体声。")
    filters = _volume(o)
    if ratio != 1:
        filters += [cv.tempo_filter(ratio), "asetpts=PTS-STARTPTS"]
        if length:
            filters += [f"apad=whole_dur={length:.9f}", f"atrim=end={length:.9f}"]
        log(f"保持音高变速 · {ratio:.4g}×")
    if filters:
        args += ["-af", ",".join(filters)]
    cv.ffmpeg_progress(source, target, args, length, progress, control=control, input_options=seek)
    return target, suffix or ("_截取" if seek else "")


def _shape(video):
    w, h = video["width"], video["height"]
    for entry in video.get("side_data_list", []):
        if abs(entry.get("rotation", 0)) % 180 == 90:
            return h, w
    return w, h


def _size(o):
    result = []
    for key, label in (("width", "视频宽度"), ("height", "视频高度")):
        value = number(o.get(key) or None, label, 2, 16384, 0, integer=True)
        if value % 2:
            raise ValueError("视频输出宽高需为偶数。")
        result.append(value)
    return tuple(result)


def _fps(o):
    return number(o.get("fps") or None, "帧率", 1, 240)


def _geometry(video, o):
    rect = crop_rect(o.get("crop"), *_shape(video))
    w, h = _size(o)
    filters = []
    if rect:
        x, y, cw, ch = rect
        filters.append(f"crop={cw}:{ch}:{x}:{y}:exact=1")
    if w or h:
        filters += [f"scale={w or -2}:{h or -2}:flags=lanczos", "setsar=1"]
    return filters


def _subtitles(info, ext, timeline, copy, log):
    """Keep compatible subtitles on simple remuxes and make dropped streams explicit."""
    subs = [s for s in info["streams"] if s["codec_type"] == "subtitle"]
    if not subs:
        return []
    if timeline:
        log(f"时间轴发生变化，输出不含原始 {len(subs)} 条软字幕。")
        return []
    if ext == "mkv":
        return ["-map", "0:s", "-c:s", "copy", "-map", "0:t?", "-c:t", "copy"]
    codec = "webvtt" if ext == "webm" else "mov_text"
    names = {codec} if copy else {"mov_text", "webvtt", "ass", "ssa", "subrip", "text"}
    kept = [s for s in subs if s["codec_name"] in names]
    if len(kept) < len(subs):
        log(f"有 {len(subs) - len(kept)} 条软字幕与目标格式不兼容，不会写入。保留全部字幕请输出 MKV。")
    if not kept:
        return []
    if not copy and any(s["codec_name"] != codec for s in kept):
        log(f"文字字幕将转换为 {codec}，部分样式可能无法保留。")
    return [item for s in kept for item in ("-map", f"0:{s['index']}")] + ["-c:s", "copy" if copy else codec]


def _mp4_flags(ext):
    return ["-movflags", "+faststart"] if ext in ("mp4", "mov") else []


def _video_audio(o, ext):
    return ["-c:a", "libopus" if ext == "webm" else "aac", "-b:a", _quality_rate(o)]


def _video_edit(source, info, work, o, progress, log, control):
    video, tracks = _video(info), cv.audio_tracks(info)
    selected = _audio_ids([info], o)
    ext = o["target"].lower()
    target = work / f"video.{ext}"
    seek, span = _interval(o, cv.source_duration(info))
    ratio, length, suffix = _speed(o, span)
    vf = _geometry(video, o)
    rate = _fps(o)
    volume = _volume(o)
    changing = bool(seek or ratio != 1)
    mapping = ["-map", f"0:{video['index']}"]
    for n in selected:
        mapping += ["-map", f"0:a:{n}"]
    mapping += ["-map_metadata", "0", "-map_chapters", "-1" if changing else "0"]
    encoding = o.get("encoding") or "自动"
    edit = changing or vf or rate or volume or cv.finite_number(o.get("videoBitrate"))
    if edit and encoding == "仅无损封装":
        raise ValueError("裁剪、截取、变速、修改画面或码率需要重新编码，请更改编码方式。")
    if not edit and encoding != "重新编码":
        copy = encoding == "仅无损封装"
        # Preserve all actual video streams on remux. Artwork is not a video stream.
        args = ["-map", "0:V", *mapping[2:], "-c", "copy", *_subtitles(info, ext, False, copy, log),
                *_mp4_flags(ext)]
        try:
            cv.ffmpeg_progress(source, target, args, span, progress, control=control)
        except RuntimeError as exc:
            if copy:
                raise
            log(f"原始音视频无法直接封装，将尝试重新编码。{exc}")
        else:
            log("原始视频和音轨已直接封装。")
            return target, suffix

    stream_flags = _subtitles(info, ext, changing, False, log)
    vf.append("pad=ceil(iw/2)*2:ceil(ih/2)*2")
    audio_filters = []
    if ratio != 1:
        start = cv.finite_number(info.get("format", {}).get("start_time")) or 0

        def offset(stream):
            value = cv.finite_number(stream.get("start_time"))
            return 0 if seek or value is None else (value - start) / ratio

        vf += ["settb=AVTB", f"setpts=(PTS-STARTPTS)/{ratio:.12g}+{offset(video):.12g}/TB",
               f"fps={rate or cv.speed_frame_rate(video, ratio):.8f}"]
        if length:
            vf += [f"tpad=stop_mode=clone:stop_duration={length:.9f}", f"trim=end={length:.9f}"]
        for out, track in enumerate(selected):
            af = [*volume, cv.tempo_filter(ratio), f"asetpts=PTS-STARTPTS+{offset(tracks[track]):.12g}/TB"]
            if length:
                af += [f"apad=whole_dur={length:.9f}", f"atrim=end={length:.9f}"]
            audio_filters += [f"-filter:a:{out}", ",".join(af)]
        log(f"保持音高变速 · {ratio:.4g}×")
    else:
        if rate:
            vf.append(f"fps={rate:.8f}")
        if selected and volume:
            audio_filters += ["-af", ",".join(volume)]

    def invoke(codecs):
        target.unlink(missing_ok=True)
        args = [*mapping, *stream_flags, *codecs, "-vf", ",".join(vf), *_video_audio(o, ext),
                *audio_filters, *_mp4_flags(ext)]
        cv.ffmpeg_progress(source, target, args, length, progress, control=control,
                           input_options=["-threads:v", "4", *seek])

    encoders.encode(o, invoke, log, control)
    return target, suffix or ("_截取" if seek else "")


def _merge_audio(infos, o, log):
    tracks = [_track(info, o) for info in infos]
    ext = o["target"].lower()
    mono = all(s.get("channels") == 1 for s in tracks)
    codec = _audio_args(o, ext, log, mono)
    sample = str(o.get("sampleRate") or tracks[0].get("sample_rate") or 48000)
    if ext == "opus":
        sample = "48000"
    sample = number(sample, "采样率（Hz）", 8000, 192000, 48000, integer=True)
    layout = "mono" if mono else "stereo"
    if any(s.get("channels", 2) > 2 for s in tracks):
        log("合并时将多声道音频混合为立体声。")
    graph = [
        f"[{idx}:{s['index']}]aresample={sample},aformat=channel_layouts={layout},asetpts=PTS-STARTPTS[a{idx}]"
        for idx, s in enumerate(tracks)
    ]
    inputs = "".join(f"[a{i}]" for i in range(len(infos)))
    graph += [f"{inputs}concat=n={len(infos)}:v=0:a=1[out]"]
    return graph, ["-map", "[out]", *codec]


def _merge_video(infos, durations, o, log):
    videos = [_video(info) for info in infos]
    audio_ids = _audio_ids(infos, o)
    w, h = _shape(videos[0])
    width, height = _size(o)
    if not width:
        width = round(height * w / h) if height else w
    if not height:
        height = round(width * h / w)
    width, height = max(2, width + width % 2), max(2, height + height % 2)
    if max(width, height) > 16384:
        raise ValueError("合并后视频尺寸过大，请指定较小的分辨率。")
    fps = _fps(o)
    if not fps:
        try:
            fps = float(Fraction(videos[0]["avg_frame_rate"]))
        except (KeyError, ValueError, ZeroDivisionError):
            fps = 0
        if not 1 <= fps <= 240:
            fps = 30
    log(f"合并视频 · {width}×{height} · {fps:.3f} 帧/秒 · {len(audio_ids)} 条立体声音轨")
    if any(s["codec_type"] == "subtitle" for info in infos for s in info["streams"]):
        log("合并会重新生成时间轴，输出不含原始软字幕。")
    graph, inputs, audio_tags = [], [], []
    for idx, (info, video, duration) in enumerate(zip(infos, videos, durations)):
        if not duration:
            raise ValueError(f"读取不到第 {idx + 1} 段视频的时长。")
        graph.append(
            f"[{idx}:{video['index']}]setpts=PTS-STARTPTS,"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:.9g},format=yuv420p,"
            f"tpad=stop_mode=clone:stop_duration={duration:.9f},trim=end={duration:.9f}[v{idx}]"
        )
        inputs.append(f"[v{idx}]")
        tracks = cv.audio_tracks(info)
        for track in audio_ids:
            label = f"[a{idx}_{track}]"
            if track >= len(tracks):
                log(f"第 {idx + 1} 段缺少音轨 {track + 1}，已补入等长静音。")
                audio = "anullsrc=r=48000:cl=stereo"
            else:
                stream = tracks[track]
                audio = (f"[{idx}:{stream['index']}]aresample=48000,"
                         "aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS")
                delay = round(((cv.finite_number(stream.get("start_time")) or 0)
                               - (cv.finite_number(video.get("start_time")) or 0)) * 1000)
                if delay > 0:
                    audio += f",adelay={delay}:all=1"
                elif delay < 0:
                    audio += f",atrim=start={-delay / 1000:.3f},asetpts=PTS-STARTPTS"
                audio += f",apad=whole_dur={duration:.9f}"
            graph.append(f"{audio},atrim=end={duration:.9f}{label}")
            inputs.append(label)
    mappings = ["-map", "[out]"]
    for idx, track in enumerate(audio_ids):
        label = f"[audio{track}]"
        audio_tags.append(label)
        mappings += ["-map", label]
        for source_index, info in enumerate(infos):
            if track < len(cv.audio_tracks(info)):
                mappings += [f"-map_metadata:s:a:{idx}", f"{source_index}:s:a:{track}"]
                break
    graph.append(f"{''.join(inputs)}concat=n={len(infos)}:v=1:a={len(audio_ids)}[out]{''.join(audio_tags)}")
    ext = o["target"].lower()
    return graph, [*mappings, *_video_audio(o, ext), *_mp4_flags(ext)]


def _merge(sources, infos, work, o, progress, log, control):
    video = o["mode"] == "video"
    if len(sources) < 2:
        raise ValueError("请至少选择两个文件进行合并。")
    if video and o.get("encoding") == "仅无损封装":
        raise ValueError("合并需要统一各段的画面参数，请改用自动或重新编码。")
    durations = [cv.source_duration(info, _video(info) if video else _track(info, o)) for info in infos]
    length = sum(durations) if all(durations) else None
    target = work / ("merged." + o["target"].lower())
    if video:
        graph, mappings = _merge_video(infos, durations, o, log)
    else:
        graph, mappings = _merge_audio(infos, o, log)
    # Keep the filter graph out of the Windows command line even for large batches.
    script = work / "merge.txt"
    script.write_text(";\n".join(graph), encoding="utf-8")
    other_inputs = [v for path in sources[1:] for v in ("-threads", "2", "-i", str(path))]

    def invoke(codecs):
        target.unlink(missing_ok=True)
        args = [*other_inputs, "-filter_complex_threads", "4", "-/filter_complex", str(script),
                *mappings, "-map_metadata", "0", "-map_chapters", "-1", *codecs]
        cv.ffmpeg_progress(sources[0], target, args, length, progress, control=control, input_options=["-threads", "2"])

    if video:
        encoders.encode(o, invoke, log, control)
    else:
        invoke([])
    return target, "_合并"


def run(sources: list[Path], folder: Path, o: dict, progress, log, control=None) -> list[Path]:
    control = control or media.ToolControl()
    control.check()
    mode = o.get("mode")
    if mode not in ("image", "audio", "extract", "speed", "video"):
        raise ValueError("请选择图片、音频或视频编辑任务。")
    if not (mode == "extract" and o.get("lossless")) and o.get("target") not in cv.FORMATS[mode]:
        raise ValueError("请选择支持的输出格式。")
    merge = mode in ("video", "audio") and o.get("merge")
    if not sources or not merge and len(sources) != 1:
        raise ValueError("请检查输入列表，每个非合并任务需要一个源文件。")
    for source in sources:
        if source.suffix.lower()[1:] not in cv.INPUTS[mode].split() or not source.is_file():
            raise ValueError(f"源文件不存在或格式与任务不匹配 · {source.name}")
    custom = str(o.get("suffix") or "").strip()
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', custom) or len(custom) > 80:
        raise ValueError("输出后缀含文件名禁用字符或长度超过 80 字。")
    source = sources[0]
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".tuyingbox-", dir=folder) as directory:
        work = Path(directory)
        if mode == "image":
            target = work / ("image." + o["target"].split("（", 1)[0].lower())
            photo_edits.convert(source, target, o, progress, log, control)
            suffix = ""
        else:
            try:
                if merge:
                    infos = [cv.probe(p, control) for p in sources]
                    target, suffix = _merge(sources, infos, work, o, progress, log, control)
                else:
                    handler = _audio if mode in ("audio", "extract") else _video_edit
                    target, suffix = handler(source, cv.probe(source, control), work, o, progress, log, control)
            except RuntimeError as exc:
                if o.get("bitrate") and "libvorbis" in str(exc):
                    raise RuntimeError("OGG 码率与采样率或声道可能不兼容，请尝试留空码率并选择质量预设。" + str(exc)) from exc
                raise
        control.check()
        return [cv.publish(target, folder, source.stem + (custom or suffix), target.suffix)]
