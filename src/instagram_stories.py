"""Download a single Instagram Story. Never choose the first preloaded media URL."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests
from PIL import Image
from playwright.sync_api import Error as BrowserError, sync_playwright

import conversion
import media
from diagnostics import http_status


def parse_link(raw):
    """Keep IDs as strings, including when the URL includes a sharing token."""
    parsed = urlsplit(raw)
    if (media.identify_site(raw) != 'instagram' or not parsed.path.startswith('/stories/')
            or parsed.path.startswith('/stories/highlights/')):
        return None
    match = re.fullmatch(r'/stories/([A-Za-z0-9_.]{1,30})(?:/([0-9]{1,24}))?/?', parsed.path)
    # Never silently treat a broken single-item link as an account-wide request.
    if not match or match[1] in ('.', '..'):
        raise ValueError('Instagram Stories · 请粘贴带有账号和动态编号的完整链接。')
    item = match[2] or parse_qs(parsed.query, keep_blank_values=True).get('story_media_id', [None])[0]
    if item is None:
        return None  # An account's complete Story collection uses the regular extractor.
    if not re.fullmatch(r'[0-9]{1,24}', item):
        raise ValueError('Instagram Stories · 请粘贴包含数字编号的完整限时动态链接。')
    return match[1].lower(), item


def _cdn(url):
    """Only fetch direct HTTPS media. Do not forward account cookies to a CDN."""
    try:
        parsed = urlsplit(url)
        return (parsed.scheme == 'https' and parsed.username is None and parsed.port in (None, 443)
                and (parsed.hostname or '').endswith(('.cdninstagram.com', '.fbcdn.net', '.instagram.com'))
                and not re.search(r'[\s\\]', url))
    except (TypeError, ValueError, AttributeError):
        return False


def _blocked(code, stage):
    reason = {
        401: '需要登录，请在 Cookies 设置中更新 Instagram 登录状态。',
        403: '站点拒绝访问，请确认当前账号能在网页查看这条动态。',
        429: '请求过于频繁，请稍后再试。',
    }.get(code)
    if reason:
        raise ValueError(f'Instagram Stories {stage} · HTTP {code} · {reason}')


def _gallery(url, item, folder, cookie, proxy, timeout, control):
    # Ask for the merged stream and cover separately. Nothing from the
    # subprocess is logged verbatim, including its signed URLs and error text.
    args = media.gallery_command() + [
        '--config-ignore', '--no-colors', '--directory', str(folder),
        '--http-timeout', str(min(12, timeout)), '--retries', '0',
        '-o', 'cache.file=:memory:', '-o', 'extractor.instagram.videos=merged',
        '--print', 'STORY\t{media_id}\t{video_url}\t{display_url}',
    ]
    if proxy:
        args += ['-o', 'extractor.proxy-env=false']
        if proxy != 'direct':
            args += ['--proxy', proxy]
    result = None
    error = ''

    def collect(line):
        nonlocal result, error
        parts = line.split('\t')
        if parts[0] == 'STORY':
            if len(parts) == 4 and parts[1] == item:
                result = parts[2], parts[3]
        elif '[error]' in line.lower() or 'httperror' in line.lower():
            error = line

    with media.private_cookie_copy(cookie) as copy:
        if copy:
            args += ['--cookies', str(copy)]
        try:
            status = media.run_tool(args + ['--', url], collect, control=control,
                                    stall_timeout=min(35, 2 * timeout + 13))
        except subprocess.TimeoutExpired:
            control.check()
            raise RuntimeError('Stories 接口等待超时') from None
    control.check()
    if status or not result:
        code = http_status(error)
        _blocked(code, '接口')
        if not code and re.search(r'auth.*required|login|log in|challenge', error, re.I):
            raise ValueError('Instagram Stories 接口要求登录或验证。请在网页确认访问权限并更新登录状态。')
        detail = f'HTTP {code}' if code else ('网络超时' if 'timeout' in error.lower() else '未返回目标媒体')
        raise RuntimeError(f'Stories 接口 · {detail}')
    video, image = result
    if _cdn(video):
        return '视频', video, image
    if video in ('', 'None', 'null') and _cdn(image):
        return '图片', image, ''
    raise RuntimeError('Stories 接口未提供可用的媒体地址')


def _best(versions):
    if not isinstance(versions, list):
        return ''
    choices = []
    for version in versions:
        if isinstance(version, dict):
            url = version.get('url') or version.get('src')
            width = version.get('width') or version.get('config_width')
            if _cdn(url):
                choices.append((width if isinstance(width, int) else 0, url))
    return max(choices, default=(0, ''))[1]


def _from_json(payload, story):
    """Inspect only objects with an exact media ID. A video poster isn't a photo."""
    user, item = story
    pending = [payload]
    while pending:
        obj = pending.pop()
        if isinstance(obj, list):
            pending.extend(obj)
        if not isinstance(obj, dict):
            continue
        pending.extend(v for v in obj.values() if isinstance(v, (list, dict)))
        key = str(obj.get('pk') or obj.get('media_id') or obj.get('id') or '').split('_')[0]
        if key != item:
            continue
        owner = obj.get('user') or obj.get('owner')
        if isinstance(owner, dict) and owner.get('username') and str(owner['username']).lower() != user:
            continue
        video = _best(obj.get('video_versions') or obj.get('video_resources')) or obj.get('video_url')
        images = obj.get('image_versions2')
        image = _best(images.get('candidates')) if isinstance(images, dict) else ''
        image = image or _best(obj.get('display_resources')) or obj.get('display_url')
        if _cdn(video):
            return '视频', video, image
        if (str(obj.get('media_type')) == '2' or obj.get('is_video') or obj.get('video_dash_manifest')
                or obj.get('video_versions') or obj.get('video_resources') or video):
            continue
        if _cdn(image) and (str(obj.get('media_type')) == '1' or obj.get('is_video') is False
                            or obj.get('__typename') in ('GraphStoryImage', 'GraphImage')):
            return '图片', image, ''


def _payload(text, story):
    if story[1] not in text:
        return None
    try:
        return _from_json(json.loads(text.removeprefix('for (;;);')), story)
    except (ValueError, RecursionError):
        pass
    # GraphQL may send several JSON objects in the same response.
    for line in text.splitlines():
        if story[1] not in line:
            continue
        try:
            data = json.loads(line.removeprefix('for (;;);'))
        except (ValueError, RecursionError):
            continue
        if match := _from_json(data, story):
            return match


def _cookies(path):
    if not path:
        return []
    result = []
    with path.open(encoding='utf-8-sig') as stream:
        for row in stream:
            fields = row.removeprefix('#HttpOnly_').rstrip('\r\n').split('\t', 6)
            if len(fields) != 7:
                continue
            domain, _, scope, secure, expiry, name, value = fields
            if media.identify_site('https://' + domain.lstrip('.')) != 'instagram':
                continue
            if expiry and int(expiry) and int(expiry) <= time.time():
                continue
            result.append(dict(name=name, value=value, domain=domain, path=scope or '/',
                               secure=secure == 'TRUE', httpOnly=row.startswith('#HttpOnly_')))
    return result


# Direct MP4 playback may expose a native player instead of JSON. Accept only
# the unique *playing*, visible centre player on the requested Story URL.
_PLAYER = """() => {
    const active = [...document.querySelectorAll('video')].filter(v => {
        const box = v.getBoundingClientRect(), style = getComputedStyle(v);
        return !v.paused && !v.ended && v.videoWidth && v.currentTime > 0 &&
            style.visibility === 'visible' && Number(style.opacity) > 0 &&
            box.left < innerWidth / 2 && box.right > innerWidth / 2 &&
            box.top < innerHeight / 2 && box.bottom > innerHeight / 2;
    });
    if (active.length === 1) {
        const v = active[0];
        return [location.href, v.currentSrc, v.closest('[data-media-id]')?.dataset.mediaId];
    }
}"""


def _read_player(page, story, url, timeout, control, progress):
    match = None
    code = None

    def response_done(request):
        nonlocal match, code
        if (match or request.resource_type not in ('xhr', 'fetch')
                or media.identify_site(request.url) != 'instagram'):
            return
        try:
            response = request.response()
            if not response:
                return
            if not response.ok:
                if '/reels_media/' in request.url:
                    code = response.status
            elif 'json' in response.headers.get('content-type', ''):
                match = _payload(response.text(), story)
        except (BrowserError, UnicodeError):
            pass

    page.on('requestfinished', response_done)
    deadline = time.monotonic() + min(20, timeout)
    response = page.goto(url, wait_until='domcontentloaded', timeout=min(15, timeout) * 1000)
    if response and not response.ok:
        _blocked(response.status, '网页')
        raise RuntimeError(f'Stories 网页 · HTTP {response.status} · 请确认链接仍可打开。')
    initial = True
    while time.monotonic() < deadline:
        control.check()
        if media.identify_site(page.url) != 'instagram' or re.match(
                r'^/(?:accounts/login|challenge|accounts/suspended|checkpoint)', urlsplit(page.url).path):
            raise ValueError('Stories 网页要求登录或验证，请确认账号可查看该动态并更新 Instagram Cookies。')
        _blocked(code, '网页')
        if match:
            return match
        if initial:
            initial = False
            scripts = page.eval_on_selector_all('script[type="application/json"]',
                '(els, id) => els.map(el => el.textContent).filter(s => s.includes(id))', story[1])
            for script in scripts:
                if found := _payload(script, story):
                    return found
        player = page.evaluate(_PLAYER)
        if player and parse_link(player[0]) == story and _cdn(player[1]):
            if not player[2] or str(player[2]).split('_')[0] == story[1]:
                return '视频', player[1], ''
        if page.locator('input[name=password]').count():
            raise ValueError('Stories 网页要求登录，请在 Cookies 设置中更新 Instagram 登录状态。')
        progress(20, f'等待 Stories 网页播放器 · 剩余 {max(1, int(deadline - time.monotonic()))} 秒')
        page.wait_for_timeout(400)
    detail = f'HTTP {code} · ' if code else ''
    raise RuntimeError(f'Stories 网页 · {detail}未匹配到指定编号，动态可能已过期或当前账号不可见。'
                       '请用同一账号在网页确认原链接仍可打开。')


def _browser(story, url, cookie, proxy, timeout, control, progress):
    launch = {'headless': True, 'timeout': min(10, timeout) * 1000}
    bundled = media.app_directory() / 'tools/chromium/chrome-headless-shell.exe'
    if bundled.is_file():
        launch['executable_path'] = str(bundled)
    if proxy == 'direct':
        launch['args'] = ['--no-proxy-server']
    elif proxy:
        launch['proxy'] = {'server': proxy}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**launch)
            try:
                context = browser.new_context(locale='zh-CN')
                context.add_cookies(_cookies(cookie))
                return _read_player(context.new_page(), story, url, timeout, control, progress)
            finally:
                browser.close()
    except BrowserError as exc:
        control.check()
        if 'Timeout' in str(exc):
            raise RuntimeError('Stories 网页播放器加载超时，请检查网络或代理。') from None
        raise RuntimeError('Stories 网页播放器启动或加载失败，请检查 Chromium 组件及网络。') from None


def _save(url, path, proxy, timeout, control, progress, log, retries):
    if not _cdn(url):
        raise ValueError('Stories 媒体下载 · 网页没有提供可验证的原始媒体地址。')
    with requests.Session() as session:
        if proxy:
            session.trust_env = False
            if proxy != 'direct':
                session.proxies.update(http=proxy, https=proxy)
        for attempt in range(min(1, retries) + 1):
            control.check()
            try:
                with session.get(url, stream=True, timeout=min(15, timeout), allow_redirects=False,
                                 headers={'Referer': 'https://www.instagram.com/',
                                          'User-Agent': 'Mozilla/5.0'}) as response:
                    code = response.status_code
                    _blocked(code, '媒体下载')
                    if code != 200:
                        raise RuntimeError(f'Stories 媒体下载 · HTTP {code} · 媒体地址可能已经失效，请重新打开原链接。')
                    length = response.headers.get('Content-Length', '')
                    total = int(length) if length.isdecimal() else 0
                    with path.open('wb') as stream:
                        for data in response.iter_content(128 * 1024):
                            control.check()
                            stream.write(data)
                            if progress:
                                n = stream.tell()
                                progress(30 + min(60, 60 * n / total) if total else 30,
                                         f'Stories 媒体下载 · {n / 1048576:.2f} MB')
                    if not path.stat().st_size:
                        raise RuntimeError('Stories 媒体下载 · 收到空文件，请稍后重试。')
                    return
            except requests.RequestException:
                control.check()
                if attempt >= min(1, retries):
                    raise RuntimeError('Stories 媒体下载 · 网络连接失败或超时，请检查网络及代理。') from None
                log('Stories 媒体下载 · 连接中断，1 秒后重试（1/1）。')
                control.cancelled.wait(1)


def _photo(source):
    try:
        with Image.open(source) as image:
            ext = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'AVIF': 'avif'}.get(image.format)
            image.verify()
            if ext:
                return source.rename(source.with_suffix('.' + ext))
    except (OSError, SyntaxError, ValueError):
        pass
    raise RuntimeError('Stories 媒体下载 · 返回的图片格式无效或内容损坏。')


def _video(source, options, control, log, progress):
    with source.open('rb') as stream:
        if stream.read(8)[4:8] != b'ftyp':
            raise RuntimeError('Stories 媒体下载 · 未收到有效的 MP4 视频。')
    try:
        info = conversion.probe(source, control)
    except ValueError:
        raise RuntimeError('Stories 媒体下载 · 视频文件不完整或无法读取，请稍后重试。') from None
    if not any(s.get('codec_type') == 'video' for s in info.get('streams', [])):
        raise RuntimeError('Stories 媒体下载 · 文件缺少视频轨道。')
    audio = options.get('audio', 'video')
    fmt = options.get('format', 'auto')
    tracks = conversion.audio_tracks(info)
    log('Stories 视频 · ' + ('含音轨，保留原始音频。' if tracks else '原始文件未包含音轨。'))

    def advance(n):
        progress(90 + n * .09, '处理 Stories 媒体')

    if audio in ('mp3', 'wav', 'flac', 'original'):
        if not tracks:
            raise ValueError('Stories 视频没有音轨，无法提取音频。')
        if audio == 'original':
            ext = 'm4a' if tracks[0].get('codec_name') == 'aac' else 'mka'
            args = ['-map', '0:a:0', '-c:a', 'copy']
            conversion.ffmpeg_progress(source, source.with_suffix('.' + ext), args,
                                       conversion.source_duration(info), advance, control=control)
        else:
            conversion.convert_audio(source, source.with_suffix('.' + audio),
                                     conversion.Options('extract', audio), info, advance, control)
    elif fmt in ('mkv', 'webm'):
        conversion.convert_video(source, source.with_suffix('.' + fmt), conversion.Options('video', fmt),
                                 info, advance, log, control)
    elif audio == 'video' and fmt in ('auto', 'mp4'):
        return
    else:
        raise ValueError('Stories 视频下载格式无效，请重新选择。')
    source.unlink()


def download(story, work, cookie, options, control, log, progress, proxy, timeout, retries):
    user, item = story
    url = f'https://www.instagram.com/stories/{user}/{item}/'
    log(f'Instagram Stories · 识别单条限时动态，正在查询媒体类型（最多等待 {min(35, 2 * timeout + 13)} 秒）。')
    progress(3, '查询 Stories 接口，可在任务中心取消')
    try:
        result = _gallery(url, item, work, cookie, proxy, timeout, control)
    except RuntimeError as error:
        control.check()
        log(f'{error}，改用 Stories 网页播放器（仅匹配指定动态）。')
        progress(12, '正在打开 Stories 网页播放器')
        result = _browser(story, url, cookie, proxy, timeout, control, progress)
    control.check()
    kind, address, cover = result
    log(f'Instagram Stories · 识别结果为{kind}。')
    if kind == '图片' and options is not None:
        raise ValueError('这条 Instagram Stories 是图片，没有视频。请在「下载图片」中选择 Instagram。')
    progress(30, f'下载 Stories {kind}')
    base = work / f'{user}_Story_{item}'
    path = Path(str(base) + ('.mp4' if kind == '视频' else '.part'))
    _save(address, path, proxy, timeout, control, progress, log, retries)
    control.check()
    if kind == '图片':
        _photo(path)
    else:
        options = options or {}
        _video(path, options, control, log, progress)
        if options.get('subtitles', 'none') != 'none':
            log('Stories 网页未提供独立字幕轨，已跳过字幕。')
        if options.get('thumbnail'):
            thumb = Path(str(base) + '_封面.part')
            try:
                _save(cover, thumb, proxy, timeout, control, None, log, 0)
                _photo(thumb)
            except (RuntimeError, ValueError) as exc:
                log(f'封面已跳过 · {exc}')
    control.check()
    return f'Instagram Stories · {kind}处理完成。'
