"""Subtitle tracks are identified by absolute stream index, never by display order."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

import conversion as cv
import media


BITMAP = {'hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle'}
TEXT = {'ass', 'ssa', 'subrip', 'srt', 'webvtt', 'mov_text', 'text'}
TEXT_EXTS = {'.ass', '.ssa', '.srt', '.vtt'}
FONT_EXTS = ('.ttf', '.otf', '.ttc', '.otc', '.woff', '.woff2')
VIDEO = {'mkv', 'mp4', 'mov', 'webm'}


@dataclass
class Track:
    file: Path
    index: int
    codec: str
    label: str
    language: str
    offset: float
    start: float
    embedded: bool

    @property
    def bitmap(self):
        return self.codec in BITMAP


def _external(raw, work, n):
    path = media.clean_path(raw)
    suffix = path.suffix.lower()
    if suffix in {'.idx', '.sub'}:
        if not all(path.with_suffix(s).is_file() for s in ('.idx', '.sub')):
            raise ValueError('VobSub 需要同目录、同名的 .idx 和 .sub 两个文件。')
        return path.with_suffix('.idx')
    if not path.is_file() or suffix not in TEXT_EXTS | {'.sup', '.mks'}:
        raise ValueError(f'找不到字幕文件或格式不支持 · {path.name}')
    if suffix not in TEXT_EXTS:
        return path
    if path.stat().st_size > 64 * 1024**2:
        raise ValueError('外部文字字幕文件过大，请确认选择的文件类型。')
    staged = work / f'input{n}{suffix}'
    if suffix == '.ass':
        cv.stage_ass(path, staged)
    else:
        data = path.read_bytes()
        encodings = ('utf-16',) if data.startswith((b'\xff\xfe', b'\xfe\xff')) else ('utf-8-sig', 'gb18030')
        for encoding in encodings:
            try:
                staged.write_text(data.decode(encoding), 'utf8', newline='\n')
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError(f'无法读取字幕编码，请保存为 UTF-8 · {path.name}')
    return staged


def _load(source, info, choices, work, control):
    result = []
    for n, item in enumerate(choices):
        path = item.get('path')
        file = _external(path, work, n) if path else source
        data = cv.probe(file, control) if path else info
        index = item.get('index')
        stream = next((s for s in data['streams'] if s['codec_type'] == 'subtitle' and
                       ((path and index is None) or s['index'] == index)), None)
        if stream is None:
            raise ValueError(f'找不到选中的字幕轨，请重新选择 · {Path(path or source).name}')
        codec = stream.get('codec_name', '')
        if codec not in BITMAP | TEXT:
            raise ValueError(f'暂不支持的字幕编码 · {codec}')
        offset = cv.finite_number(item.get('offset', 0))
        if offset is None or abs(offset) > 86400:
            raise ValueError('字幕时间偏移必须在正负 86400 秒内。')
        tags = stream.get('tags', {})
        lang = item.get('lang') or tags.get('language') or ''
        label = item.get('label') or tags.get('title') or lang or (Path(path).stem if path else f"字幕{index}")
        if path and label == Path(path).name:
            label = Path(path).stem
        label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(label))[:48].strip('. ') or f'字幕{n + 1}'
        # Raw .sup inputs start at the *first caption*. FFmpeg normally subtracts
        # this timestamp; add it back so a long opening stays free of captions.
        start = (cv.finite_number(data['format'].get('start_time')) or 0) if path else 0
        result.append(Track(file, stream['index'], codec, label, lang, offset, start, not path))
    return result


def _video(info):
    for stream in info['streams']:
        if stream.get('codec_type') == 'video' and not stream.get('disposition', {}).get('attached_pic'):
            return stream
    raise ValueError('文件中没有可用的视频画面。')


def _audio(info, options):
    tracks = cv.audio_tracks(info)
    selected = options.get('audioTracks')
    if selected is None:
        selected = range(len(tracks))
    args = []
    for i in dict.fromkeys(selected):
        if not isinstance(i, int) or i < 0 or i >= len(tracks):
            raise ValueError('找不到选中的音轨，请检查每个视频的音轨列表。')
        args += ['-map', f"0:{tracks[i]['index']}"]
    return args


def _attachments(info):
    args = []
    for s in info['streams']:
        if s.get('codec_type') != 'attachment':
            continue
        name = s.get('tags', {}).get('filename', '')
        if s.get('codec_name') in ('ttf', 'otf') or name.lower().endswith(FONT_EXTS):
            args += ['-map', f"0:{s['index']}"]
    return args


def _mapping(source, tracks, *, adjust=True, seek=0, isolate=False):
    """Reuse a demuxer when tracks have the same source and time shift."""
    inputs = {(source, None if isolate else 0): 0}
    args, refs = [], []
    for t in tracks:
        shift = round(t.start + (t.offset if adjust else 0) - seek, 6)
        key = t.file, shift
        if key not in inputs:
            inputs[key] = len(inputs)
            args += ['-itsoffset', str(shift), '-i', str(t.file)]
        refs.append(f'{inputs[key]}:{t.index}')
    return args, refs


def _text_bundle(source, info, tracks, work, control):
    """Keep fonts with the selected tracks. Never unpack attachment filenames onto disk."""
    text = [t for t in tracks if not t.bitmap]
    if not text:
        return
    fonts = _attachments(info)
    base = source if fonts or any(t.embedded for t in text) else text[0].file
    args, refs = _mapping(base, text, adjust=False)
    for i, (track, ref) in enumerate(zip(text, refs)):
        codec = 'copy' if track.codec in ('ass', 'ssa') else 'ass'
        args += ['-map', ref, f'-c:s:{i}', codec]
    args += [*fonts, '-c:t', 'copy', '-map_chapters', '-1', '-f', 'matroska']
    cv.ffmpeg_progress(base, work / 'captions.mks', args, None, lambda _: None, control=control)


def _font_option(raw, work, tracks, control=None):
    if not raw or all(t.bitmap for t in tracks):
        return ''
    directory = media.clean_path(raw)
    if not directory.is_dir():
        raise ValueError(f'字体目录不存在 · {directory}')
    if os.name == 'nt' and directory == Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts':
        return ''  # Already available via DirectWrite.
    # libass attempts to read every file in fontsdir into memory, even a 20 GB
    # movie if the selected folder contains both the movie and its fonts.
    stage = work / 'fonts'
    if not stage.exists():
        stage.mkdir()
        for i, font in enumerate(directory.iterdir()):
            if control:
                control.check()
            if font.suffix.lower() in FONT_EXTS and not font.is_symlink() and font.is_file():
                shutil.copyfile(font, stage / f'{i}{font.suffix.lower()}')
    return ':fontsdir=fonts'


def _graph(source, info, tracks, fonts, seek=0, preview=False):
    v = _video(info)
    # Do not drive subtitle decode from the same demuxer as reordered video frames.
    # Decoder heartbeats can overtake MKV clear packets and leave a stale bitmap.
    args, refs = _mapping(source, [t for t in tracks if t.bitmap], seek=seek, isolate=True)
    bitmaps = iter(refs)
    width, height = int(v['width']), int(v['height'])
    filters = [f"[0:{v['index']}]pad=ceil(iw/2)*2:ceil(ih/2)*2[v0]"]
    text_idx = 0
    for i, track in enumerate(tracks):
        if track.bitmap:
            # Convert the subtitle canvas only. Never repeat a stale final overlay.
            move = ',format=yuva444p,scroll=vpos=0.5' if i == 1 else ''
            # FFmpeg emits a transparent heartbeat and the new bitmap at the same
            # millisecond. Advance past that tie when the video frame is exactly on it.
            filters.append(f'[{next(bitmaps)}]scale={width}:{height},setpts=PTS-0.001/TB{move}[b{i}]')
            chain = f'[b{i}]overlay=eof_action=pass:repeatlast=0'
        else:
            delta = seek - track.offset
            align = ''
            if len(tracks) == 2:
                # libass force_style uses SSA alignment numbers (6 = top centre).
                align = ':force_style=Alignment=6' if i else ':force_style=Alignment=2'
            chain = (f'setpts=PTS+({delta:.6f})/TB,subtitles=captions.mks:si={text_idx}'
                     f'{fonts}{align},setpts=PTS-({delta:.6f})/TB')
            text_idx += 1
        filters.append(f'[v{i}]{chain}[v{i + 1}]')
    final = "scale=w='min(1280,iw)':h=-2" if preview else 'null'
    filters.append(f'[v{len(tracks)}]{final}[out]')
    return [*args, '-filter_complex', ';'.join(filters), '-map', '[out]']


def _retained(info, selected, start=0):
    used = {t.index for t in selected if t.embedded}
    result = []
    for stream in info['streams']:
        if stream.get('codec_type') == 'subtitle' and stream['index'] not in used:
            result += ['-map', f"0:{stream['index']}"]
            if stream.get('codec_name') in ('mov_text', 'text'):
                result += [f'-c:s:{start}', 'srt']
            start += 1
    return result


def _trim_start(t, i):
    # Advancing captions past zero must not push *video and audio* forwards.
    # Bitmap end markers do not carry durations; preserve their packet order.
    if t.offset >= 0:
        return []
    timing = r'setts=ts=max(0\,TS):duration=max(0\,DURATION+min(0\,PTS))'
    if not t.bitmap:
        timing = r'noise=amount=0:drop=lte(pts+duration\,0),' + timing
    return [f'-bsf:s:{i}', timing]


def _soft(source, info, tracks, o, target, report, control):
    mkv = target.suffix == '.mkv'
    if not mkv and any(t.bitmap for t in tracks):
        raise ValueError('图形字幕软封装请选择 MKV，或将字幕压制到画面。')
    args, refs = _mapping(source, tracks)
    args += ['-map', f"0:{_video(info)['index']}", *_audio(info, o), '-c', 'copy']
    for i, (t, ref) in enumerate(zip(tracks, refs)):
        codec = 'webvtt' if target.suffix == '.webm' else 'mov_text'
        if mkv:
            codec = 'srt' if t.codec in ('mov_text', 'text') else 'copy'
        args += ['-map', ref, f'-c:s:{i}', codec, *_trim_start(t, i)]
        if not t.embedded:
            args += [f'-metadata:s:s:{i}', 'title=' + t.label]
        if t.language and not t.embedded:
            language = {'zh': 'chi', 'chs': 'chi', 'cht': 'chi', 'ja': 'jpn',
                        'ko': 'kor', 'en': 'eng'}.get(t.language, t.language)
            args += [f'-metadata:s:s:{i}', 'language=' + str(language)]
    if o.get('keepSubs'):
        args += _retained(info, tracks, len(tracks))
    if mkv:
        args += _attachments(info)
    args += ['-map_metadata', '0', '-map_chapters', '0']
    try:
        cv.ffmpeg_progress(source, target, args, cv.source_duration(info), report, control=control)
    except RuntimeError as exc:
        if not mkv:
            raise RuntimeError(f'原始音视频轨可能与目标容器不兼容，请尝试 MKV。{exc}') from exc
        raise


def _extract(track, work, n, control):
    ext, codec = {
        'ass': ('ass', 'copy'), 'ssa': ('ass', 'copy'), 'webvtt': ('vtt', 'copy'),
        'hdmv_pgs_subtitle': ('sup', 'copy'), 'dvd_subtitle': ('mks', 'copy'),
        'dvb_subtitle': ('mks', 'copy'),
    }.get(track.codec, ('srt', 'srt'))
    target = work / f'track{n}.{ext}'
    args = ['-map', f'0:{track.index}', '-c:s', codec, *_trim_start(track, 0), '-map_chapters', '-1']
    if ext == 'mks':
        args += ['-f', 'matroska']
    cv.ffmpeg_progress(track.file, target, args, None, lambda _: None,
                       input_options=['-itsoffset', str(track.start + track.offset)], control=control)
    return target


def _burn(source, info, tracks, o, out, report, log, control):
    import encoders

    _text_bundle(source, info, tracks, out.parent, control)
    fonts = _font_option(o.get('fontsDir'), out.parent, tracks, control)
    args = _graph(source, info, tracks, fonts)
    args += _audio(info, o)
    if o.get('keepSubs'):
        args += ['-c:s', 'copy', '-c:t', 'copy', *_retained(info, tracks), *_attachments(info)]
    args += ['-map_metadata', '0', '-map_chapters', '0']
    if out.suffix == '.mkv':
        args += ['-c:a', 'copy']
    else:
        args += ['-c:a', 'libopus' if out.suffix == '.webm' else 'aac',
                 '-b:a', cv.QUALITY[o.get('quality', '标准')][2]]
    if out.suffix in ('.mp4', '.mov'):
        args += ['-movflags', '+faststart']

    def render(codec_args):
        out.unlink(missing_ok=True)
        cv.ffmpeg_progress(source, out, [*args, *codec_args], cv.source_duration(info), report,
                           input_options=['-threads:v', '4'], cwd=out.parent, control=control)

    encoders.encode(o, render, log, control)


def _choices(o):
    action = o.get('subAction', 'burn')
    choices = o.get('subs') or []
    if not choices:
        raise ValueError('请先选择内封或外挂字幕。')
    if action not in {'burn', 'dual', 'separate', 'soft', 'extract'}:
        raise ValueError('请选择字幕处理方式。')
    if action == 'burn' and len(choices) != 1:
        raise ValueError('单轨压制只能选一条字幕，多条请使用双轨或分别压制。')
    if action == 'dual' and len(choices) != 2:
        raise ValueError('双轨压制需要两条字幕。')
    return action, choices


def run(source: Path, folder: Path, o: dict, progress, log, control=None) -> list[Path]:
    action, choices = _choices(o)
    ext = str(o.get('target', 'MKV' if action == 'soft' else 'MP4')).lower()
    if action != 'extract' and ext not in VIDEO:
        raise ValueError('请选择有效的视频格式。')
    if action != 'extract' and o.get('keepSubs') and ext != 'mkv':
        raise ValueError('保留其他内封字幕时，请选择 MKV。')
    source, folder = source.resolve(), folder.resolve()
    info = cv.probe(source, control)
    folder.mkdir(parents=True, exist_ok=True)
    custom = str(o.get("suffix") or "").strip()
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', custom) or len(custom) > 80:
        raise ValueError("输出后缀含文件名禁用字符或长度超过 80 字。")
    results = []
    with TemporaryDirectory(prefix='.tuyingbox-', dir=folder) as tmp:
        work = Path(tmp)
        tracks = _load(source, info, choices, work, control)
        sets = [[t] for t in tracks] if action in ('separate', 'extract') else [tracks]
        for i, subset in enumerate(sets):
            if control:
                control.check()
            name = source.stem
            log('字幕 · ' + ' / '.join(t.label for t in subset))
            out = work / f'video{i}.{ext}'

            def report(percent):
                progress((i * 100 + percent) / len(sets))

            if action == 'extract':
                out = _extract(subset[0], work, i, control)
                name += '_' + subset[0].label
            elif action == 'soft':
                _soft(source, info, subset, o, out, report, control)
                name += '_字幕封装'
            else:
                _burn(source, info, subset, o, out, report, log, control)
                name += '_字幕压制'
                if action == 'separate':
                    name += '_' + subset[0].label
                (work / 'captions.mks').unlink(missing_ok=True)
            if control:
                control.check()
            if custom:
                name = source.stem + custom
                if len(sets) > 1:
                    name += '_' + subset[0].label
            saved = cv.publish(out, folder, name, out.suffix)
            results.append(saved)
            log(f'已保存 {saved}')
            report(100)
    return results


def preview(source: Path, o: dict, time: float, control=None) -> bytes:
    action, choices = _choices(o)
    source = source.resolve()
    info = cv.probe(source, control)
    seek = cv.finite_number(time)
    duration = cv.source_duration(info)
    if seek is None or seek < 0 or (duration and seek >= duration):
        raise ValueError('请选择视频时长范围内的预览位置。')
    with TemporaryDirectory(prefix='tuyingbox-preview-') as tmp:
        work = Path(tmp)
        tracks = _load(source, info, choices[:2 if action == 'dual' else 1], work, control)
        _text_bundle(source, info, tracks, work, control)
        fonts = _font_option(o.get('fontsDir'), work, tracks, control)
        args = _graph(source, info, tracks, fonts, seek=seek, preview=True)
        output = work / 'preview.png'
        cv.ffmpeg_progress(source, output, [*args, '-frames:v', '1', '-threads:v', '1'], None,
                           lambda _: None, input_options=['-ss', str(seek)], cwd=work, control=control)
        if not output.exists():
            raise ValueError('此处没有可预览的视频帧，请稍微提前预览时间。')
        return output.read_bytes()
