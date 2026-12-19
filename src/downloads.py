"""Download one queued item. No UI state or global network settings are changed."""
from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import psutil
import requests

import douyin
import instagram_stories
import media
from diagnostics import http_status
import site_sessions


class DownloadControl(media.ToolControl):
    """Suspend only this job's child processes, including a bundled tool's own workers."""

    def __init__(self):
        super().__init__()
        self.paused = threading.Event()
        self._suspended = []

    def check(self):
        while self.paused.is_set() and not self.cancelled.wait(.1):
            pass
        if self.cancelled.is_set():
            raise media.TaskCancelled('下载已取消。')

    def _change_processes(self, action):
        if self.process is None or self.process.poll() is not None:
            return
        try:
            parent = psutil.Process(self.process.pid)
            children = parent.children(recursive=True)
        except psutil.Error:
            if action == 'kill':
                self.process.kill()
            return
        for task in [parent, *children]:
            try:
                if action == 'kill':
                    task.kill()
                else:
                    task.suspend()
                    self._suspended.append(task)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                if action != 'kill':
                    raise
                # A terminating process can still be visible but reject further requests.
                if task == parent:
                    self.process.kill()
                elif task in self._suspended:
                    try:
                        task.resume()
                    except psutil.Error:
                        pass

    def _resume(self):
        for task in reversed(self._suspended):
            try:
                task.resume()
            except psutil.NoSuchProcess:
                pass
        self._suspended.clear()
        self.paused.clear()

    def pause(self):
        with self.lock:
            if not self.cancelled.is_set() and not self.paused.is_set():
                self.paused.set()
                try:
                    self._change_processes('suspend')
                except psutil.Error as exc:
                    self._resume()
                    raise RuntimeError('无法暂停当前下载进程。') from exc

    def resume(self):
        with self.lock:
            self._resume()

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            try:
                self._change_processes('kill')
            finally:
                # TerminateProcess is asynchronous. Resuming a just-killed Windows
                # process races teardown and intermittently produces WinError 5.
                self._suspended.clear()
                self.paused.clear()

    @contextmanager
    def watch(self, process):
        with self.lock:
            self.process = process
            if self.cancelled.is_set():
                self._change_processes('kill')
            elif self.paused.is_set():
                self._change_processes('suspend')
        try:
            yield
        finally:
            with self.lock:
                self.process = None
                self._suspended.clear()


def cookie_status(site, raw):
    """Inspect metadata locally. Never return actual cookie names or values."""
    if not raw or not str(raw).strip():
        return '未配置'
    found = active = 0
    path = None
    try:
        path = media.clean_path(str(raw))
        if not path.is_file():
            return '文件不存在'
        with site_sessions.open_cookie_text(site, path) as stream:
            if stream.readline().strip() not in ('# Netscape HTTP Cookie File', '# HTTP Cookie File'):
                return '格式错误，请导出 Netscape .txt'
            for row in stream:
                if row.startswith('#HttpOnly_'):
                    row = row[len('#HttpOnly_'):]
                if row.startswith('#') or not row.strip():
                    continue
                fields = row.rstrip('\r\n').split('\t', 6)
                if len(fields) != 7 or fields[1] not in ('TRUE', 'FALSE') or fields[3] not in ('TRUE', 'FALSE'):
                    return '格式错误，请重新导出 Netscape .txt'
                expires = int(fields[4] or '0')
                if media.identify_site('https://' + fields[0].lstrip('.')) != site:
                    continue
                found += 1
                if expires == 0 or expires > time.time():
                    active += 1
    except (OSError, RuntimeError):
        return '文件无法读取'
    except (ValueError, UnicodeError):
        if site_sessions.is_managed(site, path):
            return '请重新登录并导入'
        return '格式错误，请重新导出 Netscape .txt'
    if not found:
        return '未找到该站点的 Cookies'
    return '已配置' if active else '疑似已过期'


def _proxy(value):
    proxy = (value or '').strip()
    if proxy in ('', 'system', 'direct'):
        return '' if proxy == 'system' else proxy
    try:
        spec = urlsplit(proxy)
        if (spec.scheme in ('http', 'https', 'socks5') and spec.hostname and spec.port
                and spec.username is None and not spec.query and not spec.fragment
                and spec.path in ('', '/') and not re.search(r'\s', proxy)):
            return proxy.rstrip('/')
    except ValueError:
        pass
    raise ValueError('代理请填写协议、主机及端口，例如 http://127.0.0.1:7890。不要包含密码。')


def _number(value, low, high, field):
    try:
        number = int(value)
        if low <= number <= high:
            return number
    except (ValueError, TypeError, OverflowError):
        pass
    raise ValueError(f'{field}应为 {low}–{high} 的整数。')


def test_network(site, proxy='', timeout=10):
    """Reach a fixed public site without carrying any user Cookies."""
    if site not in media.SITES:
        raise ValueError('请选择要检测的网站。')
    proxy = _proxy(proxy)
    timeout = _number(timeout, 1, 180, '超时时间')
    label, domains = media.SITES[site]
    started = time.monotonic()
    try:
        with requests.Session() as session:
            if proxy:
                session.trust_env = False
                if proxy != 'direct':
                    session.proxies.update(http=proxy, https=proxy)
            with session.get(f'https://{domains[0]}/', timeout=timeout, stream=True,
                             allow_redirects=False) as response:
                ms = int((time.monotonic() - started) * 1000)
                status = '已连接' if response.status_code < 400 else '站点限制访问'
                return f'{label} · {status} · HTTP {response.status_code} · {ms} ms'
    except requests.RequestException as exc:
        raise RuntimeError(f'{label} · {diagnose(str(exc)) or "连接失败，请检查网络和代理。"}') from None


def diagnose(text):
    text = text.lower()
    for patterns, message in [
        (('cookies are no longer valid', 'fresh cookies', 'cookies have expired', 'cookie expired'),
         '该站点的 Cookies 可能失效，请在「设置 → Cookies」中重新登录并导入，或更换 Netscape 文件。'),
        (('log in', 'login required', 'sign in', 'http error 401', '401 unauthorized'),
         '站点要求登录，请检查账号访问权限及对应的 Cookies。'),
        (('requested format is not available', 'no video formats', 'only images are available'),
         '没有可用的媒体格式，请选择自动格式、检查 Cookies 或更新下载引擎。'),
        (('too many requests',), '站点限制了请求频率，请降低并发数并稍后重试。'),
        (('no space left', 'not enough space'), '存储空间不足，请清理磁盘或更改保存目录。'),
        (('permission denied', 'access is denied'), '无法写入目标位置，请检查目录权限和文件占用。'),
        (('proxyerror', 'proxy error', 'proxy connection', 'socks', 'connect to proxy'),
         '无法连接到代理，请检查代理地址、端口及代理软件。'),
        (('timed out', 'timeout', 'connection reset', 'connection refused', 'name resolution',
          'getaddrinfo failed', 'network is unreachable'), '网络连接失败或超时，请检查网络及代理后重试。'),
        (('unsupported url', 'invalid url'), '下载引擎无法识别该链接，请粘贴作品的完整链接。'),
        (('private video', 'video unavailable', 'removed by'), '该作品已下架、设为私密或当前账号无权查看。'),
    ]:
        if any(pattern in text for pattern in patterns):
            return message
    status = http_status(text)
    if status in (403, 567):
        return f'HTTP {status} · 站点拒绝了下载请求，请检查 Cookies、链接访问权限和网络设置。'
    if status == 429:
        return 'HTTP 429 · 站点限制了请求频率，请降低并发数并稍后重试。'
    if status and status >= 500:
        return f'HTTP {status} · 站点服务返回错误，请稍后重试。'
    return ''


def _redact(line):
    # Share links and signed CDN URLs can contain private query strings.
    line = re.sub(r'(?i)(?:https?|socks5)://[^\s/]*@', '[代理] ', str(line))
    line = re.sub(r'(?i)(https?://[^\s?#]+)[?#][^\s]+', r'\1', line)
    return re.sub(r'(?i)\b(cookie|authorization):\s*.*', r'\1: [已隐藏]', line)


_TEMPLATE = {
    '标题': '%(title).150B', 'ID': '%(id).40B', '作者': '%(uploader,channel).60B',
    '上传日期': '%(upload_date)s', '网站': '%(extractor_key)s', '分辨率': '%(resolution)s',
    'title': '%(title).150B', 'id': '%(id).40B', 'author': '%(uploader,channel).60B',
    'date': '%(upload_date)s', 'site': '%(extractor_key)s', 'resolution': '%(resolution)s',
}


def filename_template(raw):
    value = str(raw or '').strip() or '{标题} [{ID}]'
    if len(value) > 140 or re.search(r'[\x00-\x1f%<>:"/\\|?*]', value):
        raise ValueError('命名模板请勿包含路径或特殊字符，最长 140 个字符。')
    pattern = re.compile(r'\{([^{}]+)\}')
    keys = pattern.findall(value)
    literal = pattern.sub('', value)
    if not keys or any(key not in _TEMPLATE for key in keys) or '{' in literal or '}' in literal:
        raise ValueError('命名模板请使用 {上传日期}、{作者}、{标题}、{ID}、{网站} 或 {分辨率}。')
    return pattern.sub(lambda m: _TEMPLATE[m.group(1)], value) + '.%(ext)s'


def _choice(options, name, choices):
    selected = str(options.get(name) or choices[0]).lower()
    if selected not in choices:
        raise ValueError(f'下载选项 {name} 无效。')
    return selected


def video_args(url, site, destination, cookie, options):
    """Use only allow-listed CLI options. Format preference does not force transcoding."""
    quality = _choice(options, 'quality', ('best', '2160', '1440', '1080', '720', '480'))
    fmt = _choice(options, 'format', ('auto', 'mp4', 'mkv', 'webm'))
    codec = _choice(options, 'codec', ('auto', 'h264', 'h265', 'av1'))
    audio = _choice(options, 'audio', ('video', 'original', 'mp3', 'flac', 'wav'))
    subs = _choice(options, 'subtitles', ('none', 'manual', 'auto', 'both'))
    proxy = _proxy(options.get('proxy'))
    timeout = _number(options.get('timeout', 25), 1, 180, '超时时间')
    args = media.build_video_command(
        url, site, destination, media.require_tool('ffmpeg'), media.require_tool('yt-dlp'),
        media.tool('deno') if site == 'youtube' else None, cookie, bool(options.get('playlist'))
    )[:-2]

    def replace(option, value):
        args[args.index(option) + 1] = str(value)

    replace('--output', filename_template(options.get('template')))
    replace('--socket-timeout', timeout)
    # Retry whole links in run(), not an unbounded product of nested retries.
    replace('--retries', '0')
    replace('--fragment-retries', '1')
    args += ['--extractor-retries', '0', '--trim-filenames', '220', '--progress',
             '--progress-delta', '0.3', '--no-simulate', '--abort-on-unavailable-fragments']
    if proxy:
        args += ['--proxy', '' if proxy == 'direct' else proxy]
    if audio == 'video':
        sort = []
        if quality != 'best':
            sort.append('res:' + quality)
        if codec != 'auto':
            sort.append('vcodec:' + codec)
        if fmt != 'auto':
            replace('--merge-output-format', fmt)
            args += ['--remux-video', fmt]
            if fmt == 'webm':
                sort.extend(['vext:webm', 'aext:webm'])
            elif fmt == 'mp4':
                sort.extend(['vext:mp4', 'aext:m4a'])
        if sort:
            args += ['--format-sort-force', '--format-sort', ','.join(sort)]
    else:
        replace('--format', 'bestaudio/best')
        args += ['--extract-audio', '--audio-format', 'best' if audio == 'original' else audio]
        if audio == 'mp3':
            args += ['--audio-quality', '0']
    if subs != 'none':
        languages = str(options.get('languages') or 'zh.*,en.*').replace(' ', '')
        if len(languages) > 160 or not all(re.fullmatch(r'[a-zA-Z0-9_-]+(?:\.\*)?', lang)
                                          for lang in languages.split(',')):
            raise ValueError('字幕语言请使用逗号分隔的语言代码，例如 zh.*,en.*,ja。')
        args += ['--sub-langs', languages]
        if subs in ('manual', 'both'):
            args.append('--write-subs')
        if subs in ('auto', 'both'):
            args.append('--write-auto-subs')
    if options.get('thumbnail'):
        args.append('--write-thumbnail')
    return [*args, '--', url]


def _gallery(raw, site, folder, cookie, options, control, report, proxy, timeout, videos_only=False):
    extra = ['--http-timeout', str(timeout), '--retries', '0', '--no-colors']
    if proxy:
        extra += ['-o', 'extractor.proxy-env=false']
        if proxy != 'direct':
            extra += ['--proxy', proxy]
    return media.download_gallery(site, raw, folder, cookie, str(options.get('since') or '').strip(),
                                  str(options.get('limit') or '').strip(), report,
                                  videos_only=videos_only, control=control, extra_args=extra)


def _publish(source, target, numbered):
    """Atomically claim an unused name, including when multiple jobs finish at once."""
    target.parent.mkdir(exist_ok=True, parents=True)
    choice = target
    index = 1
    while True:
        try:
            if os.name == 'nt':
                source.rename(choice)  # On Windows rename fails if the target exists.
            else:
                os.link(source, choice)
                source.unlink()
            return choice
        except FileExistsError:
            if not numbered:
                return None
            index += 1
            choice = target.with_name(f'{target.stem} ({index}){target.suffix}')


def _attempt(kind, raw, site, folder, cookie, options, control, report, progress, proxy, timeout):
    if kind == 'image':
        if site == 'douyin':
            return douyin.download_note(raw, folder, cookie, report, control=control, proxy=proxy,
                                       timeout=timeout, progress=progress)
        return _gallery(raw, site, folder, cookie, options, control, report, proxy, timeout)
    basic = (options.get('audio', 'video') == 'video' and options.get('format', 'auto') == 'auto'
             and options.get('subtitles', 'none') == 'none' and not options.get('thumbnail'))
    if site == 'instagram' and basic:
        report('Instagram · 下载站点已合并的原始视频，使用帖子编号和图序命名。')
        return _gallery(raw, site, folder, cookie, options, control, report, proxy, timeout, True)
    if site == 'youtube':
        report('YouTube · 已配置 Deno' if media.tool('deno') else '未找到 Deno，可用格式可能减少。')
    with media.private_cookie_copy(cookie) as temp:
        args = video_args(raw, site, folder, temp, options)
        if site == 'bilibili':
            status = media.download_bilibili(args, report, control=control)
        else:
            status = media.run_tool(args, report, control=control)
    control.check()
    if status and site == 'douyin' and basic:
        douyin.download_video_from_page(raw, folder, cookie, media.require_tool('ffmpeg'), report,
                                        control=control, proxy=proxy, timeout=timeout)
    elif status:
        raise RuntimeError(f'yt-dlp 退出代码 {status}，请查看任务日志。')
    return '视频下载完成。' if options.get('audio', 'video') == 'video' else '音频下载完成。'


def run(kind, raw, destination, cookies, options, control, log, progress):
    """One scheduler job. Call progress(percent, detail) for each media stream."""
    control.check()
    if kind == 'video':
        raw, site = media.site_url(raw, media.VIDEO_SITES)
    elif kind == 'image':
        site = _choice(options, 'site', ('twitter', 'instagram', 'douyin'))
        if site == 'twitter':
            media.twitter_target(raw)
        else:
            raw, _ = media.site_url(raw, (site,))
    else:
        raise ValueError('请选择图片下载或视频下载。')
    proxy = _proxy(options.get('proxy'))
    timeout = _number(options.get('timeout', 25), 1, 180, '超时时间')
    retries = _number(options.get('retries', 2), 0, 10, '重试次数')
    label = media.SITES[site][0]
    cookie = media.cookie_path(str(cookies.get(site) or ''), site)
    if cookie:
        current = cookie_status(site, cookie)
        if current != '已配置':
            log(f'{label} · Cookies {current}')
            if current.startswith('格式错误'):
                raise ValueError(current)
    with site_sessions.download_cookie(site, cookie) as active_cookie:
        return _save_download(kind, raw, site, destination, active_cookie, options, control, log,
                              progress, proxy, timeout, retries, label)


def _save_download(kind, raw, site, destination, cookie, options, control, log,
                   progress, proxy, timeout, retries, label):
    story = instagram_stories.parse_link(raw) if site == 'instagram' else None
    folder = Path(destination)
    if options.get('bySite'):
        folder /= label.replace(' / ', '_')
    folder.mkdir(parents=True, exist_ok=True)
    log(f'{label} · 下载至 {folder}')
    numbered = _choice(options, 'duplicate', ('skip', 'number')) == 'number'
    # Audio extraction/remux can delete the source after processing. Never let
    # the postprocessor use an existing video in the destination as its source.
    stage = bool(story) or numbered or (kind == 'video' and (options.get('audio', 'video') != 'video'
                                              or options.get('format', 'auto') != 'auto'))
    staging = TemporaryDirectory(prefix='.tuying-', dir=folder) if stage else nullcontext(folder)
    with staging as directory:
        work = Path(directory)

        def report_path(line):
            log(str(line).replace(str(work), str(folder)) if stage else line)

        if story:
            # Stories have a bounded API → web fallback. Retrying the entire
            # chain can repeatedly open the same Story and mask the real error.
            summary = instagram_stories.download(
                story, work, cookie, options if kind == 'video' else None, control,
                report_path, progress, proxy, timeout, retries)
        else:
            summary = _with_retries(kind, raw, site, work, cookie, options, control, report_path, progress,
                                    proxy, timeout, retries)
        if stage:
            for source in work.rglob('*'):
                control.check()
                if source.is_file() and source.suffix.lower() not in ('.part', '.ytdl'):
                    target = _publish(source, folder / source.relative_to(work), numbered)
                    log(f'已保存 {target}' if target else f'文件已存在，跳过 {source.name}')
            summary = summary.replace(str(work), str(folder))
    progress(100, '已完成')
    return summary


def _with_retries(kind, raw, site, folder, cookie, options, control, log, progress, proxy, timeout, retries):
    label = media.SITES[site][0]
    recent = deque(maxlen=25)
    completed = 0

    def report(line):
        nonlocal completed
        control.check()
        line = _redact(line)
        match = re.match(r'\[download\]\s+(\d+(?:\.\d+)?)%\s*(.*)', line)
        if match:
            detail = match[2].removeprefix('of ').replace(' at ', ' · ').replace(' ETA ', ' · 剩余 ')
            progress(min(99.0, float(match[1])), ' '.join(detail.split()))
            if float(match[1]) < 100:
                return
        elif site in ('twitter', 'instagram') and re.search(r'\.(?:jpe?g|webp|png|mp4|mov|m4v|webm)$', line, re.I):
            completed += 1
            if site == 'twitter' and kind == 'image':
                maximum = int(options.get('limit') or 50)
                progress(min(99.0, completed * 100 / maximum), f'{completed} / 最多 {maximum} 张')
            else:
                progress(0, f'已处理 {completed} 个文件')
        if 'cookies are no longer valid' in line.lower() and not any(
                'cookies are no longer valid' in item.lower() for item in recent):
            log(f'{label} · {diagnose(line)}')
        recent.append(line)
        log(line)

    for attempt in range(retries + 1):
        control.check()
        recent.clear()
        completed = 0
        try:
            summary = _attempt(kind, raw, site, folder, cookie, options, control, report, progress, proxy, timeout)
            control.check()
            return summary
        except (RuntimeError, requests.RequestException, douyin.BrowserError) as exc:
            control.check()
            reason = _redact(exc)
            trace = '\n'.join(recent) + '\n' + reason
            message = diagnose(trace) or reason or '下载失败，请查看日志。'
            if attempt >= retries or http_status(trace) in (401, 429) or any(s in trace.lower() for s in (
                    'too many requests', 'login required', 'fresh cookies',
                    'unsupported url', 'requested format is not available', 'private video')):
                raise RuntimeError(f'{label} · {message}') from None
            delay = min(2**attempt, 10)
            log(f'{message} {delay} 秒后重试（{attempt + 1}/{retries}）。')
            control.cancelled.wait(delay)
