"""Signed releases, offline packages and file-level HTTP Range updates."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib




PUBLIC_KEY = bytes.fromhex('7e63bc711a673ba093e226046618980a370a7cc6a93177e2245c1f7362fabfa7')
REPO = 'LambertYan129/tuyingbox'
RELEASES = f'https://github.com/{REPO}/releases'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
MANIFEST = 'update-manifest.json'
WORKER = 'update-worker.exe'
MAIN = '图影盒.exe'
LIMIT = 4 * 1024 * 1024
BLOCK = 256 * 1024
COMPONENTS = {'yt-dlp': ('tools/yt-dlp.exe',), 'FFmpeg': ('tools/ffmpeg.exe', 'tools/ffprobe.exe'),
              'Deno': ('tools/deno.exe',), 'Chromium': ('tools/chromium/',)}
PRIVATE = {'installed.flag', MANIFEST, 'settings.json', 'history.json', '.tu-update', 'error.log',
           '.build', '.git', '.env', 'cookies.json', 'downloads', 'download', 'logs'}


class UpdateError(RuntimeError):
    pass


class Cancelled(UpdateError):
    pass


def version_tuple(label):
    if not isinstance(label, str) or not re.fullmatch(r'v?\d{1,5}\.\d{1,5}\.\d{1,5}', label, re.ASCII):
        raise UpdateError('版本号无效。')
    return tuple(map(int, label.lstrip('v').split('.')))


def package_names(version):
    base = f'tuyingbox-v{version}'
    return (f'{base}-windows-x64.zip', f'{base}-update.json', f'图影盒v{version}-便携版/')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def safe_path(name):
    parts = name.split('/')
    if (any(c in name for c in '\\:*?"<>|') or any(ord(c) < 32 for c in name)
            or parts[-1].casefold() in ('settings.json', 'history.json', 'update-private.pem')
            or parts[0].casefold() in PRIVATE or PureWindowsPath(name).is_absolute()
            or any(not p or p.endswith((' ', '.')) or os.path.isreserved(p) for p in parts)):
        raise UpdateError('更新包包含无效的文件路径。')


def target(root, name):
    safe_path(name)
    candidate = root / name
    for part in [candidate, *candidate.parents]:
        if part == root:
            break
        if part.is_symlink() or part.is_junction():
            raise UpdateError('更新目录内包含链接，请改用完整安装包。')
    return candidate


def verify(raw, expected=None):
    """Only trust paths, lengths and offsets after authenticating the signed plan."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if len(raw) > LIMIT:
        raise UpdateError('更新清单过大。')
    try:
        envelope = json.loads(raw)
        plan = envelope['manifest']
        Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(
            bytes.fromhex(envelope['signature']), canonical(plan))
        if plan['format'] != 'tuyingbox-windows-x64/1':
            raise UpdateError('不支持该产品或更新包版本。')
        version_tuple(plan['version'])
        if expected and plan['version'] != expected:
            raise UpdateError('更新清单与发布版本不一致。')
        seen = set()
        end = total = 0
        for row in plan['files']:
            name = row['path']
            safe_path(name)
            if name.casefold() in seen or not re.fullmatch('[0-9a-f]{64}', row['sha256']):
                raise UpdateError('更新文件清单异常。')
            seen.add(name.casefold())
            if (row['offset'] < end or row['size'] < 0 or row['compressed'] <= 0
                    or row['offset'] + row['compressed'] > 2**31):
                raise UpdateError('文件位置无效。')
            end = row['offset'] + row['compressed']
            total += row['size']
        if not {MAIN, WORKER}.issubset(seen) or total > 8 * 1024**3:
            raise UpdateError('更新包缺少必需文件或体积超限。')
        return plan
    except (KeyError, ValueError, TypeError, InvalidSignature, RecursionError, AttributeError) as exc:
        raise UpdateError('更新清单签名或格式校验失败，请从官方发布页获取完整包。') from exc


def fingerprint(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def matches(path, row):
    return path.is_file() and path.stat().st_size == row['size'] and fingerprint(path) == row['sha256']


def group(name):
    for component, patterns in COMPONENTS.items():
        if any((name.startswith(p) if p.endswith('/') else name == p) for p in patterns):
            return component
    return ''


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled('已取消更新。')


def different(root, plan, component='', cancel=None):
    if component and component not in COMPONENTS:
        raise UpdateError('未知更新组件。')
    result = []
    for row in plan['files']:
        check_cancel(cancel)
        if component and component != group(row['path']):
            continue
        if not matches(target(root, row['path']), row):
            result.append(row)
    return result


def get(url, headers=None):
    import requests
    resp = requests.get(url, headers={'Accept-Encoding': 'identity', **(headers or {})},
                        timeout=(8, 25), stream=True)
    try:
        if not resp.url.startswith('https://'):
            raise UpdateError('更新源必须使用 HTTPS。')
        resp.raise_for_status()
    except Exception:
        resp.close()
        raise
    return resp


def read_small(url):
    with get(url) as response:
        data = bytearray()
        for block in response.iter_content(BLOCK):
            data.extend(block)
            if len(data) > LIMIT:
                raise UpdateError('更新信息超出大小限制。')
        return bytes(data)


def local_manifest(path):
    try:
        with zipfile.ZipFile(path) as z:
            candidates = [i for i in z.infolist() if i.filename.endswith('/' + MANIFEST)]
            if len(candidates) != 1 or candidates[0].file_size > LIMIT:
                raise UpdateError('请选择含签名清单的图影盒便携 ZIP 包。')
            return z.read(candidates[0])
    except zipfile.BadZipFile as exc:
        raise UpdateError('更新包损坏或不是 ZIP 格式。') from exc


def extract(stream, row, destination, cancel):
    """Read one raw DEFLATE span. Never extract filenames from an archive."""
    remaining = row['compressed']
    decompressor = zlib.decompressobj(-15)
    destination.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    digest = hashlib.sha256()
    with destination.open('xb') as out:
        while remaining:
            check_cancel(cancel)
            buf = stream.read(min(remaining, BLOCK))
            if not buf:
                raise UpdateError('更新文件不完整。')
            remaining -= len(buf)
            while buf:
                chunk = decompressor.decompress(buf, BLOCK)
                buf = decompressor.unconsumed_tail
                count += len(chunk)
                if count > row['size']:
                    raise UpdateError('解压内容超过预期大小。')
                digest.update(chunk)
                out.write(chunk)
    if (not decompressor.eof or decompressor.unused_data or count != row['size']
            or digest.hexdigest() != row['sha256']):
        raise UpdateError('文件校验失败，原有版本保持不变。')


def ranges(rows):
    """Join nearby changed files to keep request counts low even after a UI rebuild."""
    groups = []
    for row in rows:
        start = row['offset']
        end = start + row['compressed']
        if groups and start - groups[-1][1] <= 4096:
            groups[-1][1] = end
            groups[-1][2].append(row)
        else:
            groups.append([start, end, [row]])
    return groups


def local_payload(source, stage, rows, progress, cancel):
    with source.open('rb') as f:
        for i, row in enumerate(rows):
            f.seek(row['offset'])
            extract(f, row, stage / row['path'], cancel)
            progress(100 * (i + 1) / len(rows), '正在校验更新文件')


def online_payload(url, stage, rows, progress, cancel):
    groups = ranges(rows)
    total = sum(end - start for start, end, _ in groups)
    done = 0
    for i, (start, end, group_rows) in enumerate(groups):
        check_cancel(cancel)
        with get(url, {'Range': f'bytes={start}-{end-1}'}) as resp:
            if resp.status_code != 206 or not resp.headers.get('Content-Range', '').startswith(
                    f'bytes {start}-{end-1}/'):
                raise UpdateError('下载源不支持分段请求。')
            with tempfile.TemporaryFile(dir=stage.parent) as part:
                length = 0
                for block in resp.iter_content(BLOCK):
                    check_cancel(cancel)
                    length += len(block)
                    done += len(block)
                    if length > end - start:
                        raise UpdateError('下载大小不符。')
                    part.write(block)
                    progress(100 * done / total, f'正在下载增量更新 {i+1}/{len(groups)}')
                if length != end - start:
                    raise UpdateError('下载未完成。')
                for row in group_rows:
                    part.seek(row['offset'] - start)
                    extract(part, row, stage / row['path'], cancel)
    return done


def full_payload(url, size, stage, rows, progress, cancel):
    path = stage.parent / 'fallback.zip'
    with get(url) as resp, path.open('xb') as out:
        done = 0
        for block in resp.iter_content(BLOCK):
            check_cancel(cancel)
            done += len(block)
            if done > size:
                raise UpdateError('下载大小超出预期。')
            out.write(block)
            progress(80 * done / size, '正在下载完整更新包')
        if done != size:
            raise UpdateError('完整更新包下载未完成。')
    local_payload(path, stage, rows, lambda p, msg: progress(80 + p * 0.2, msg), cancel)
    path.unlink()
    return done


class Updater:
    def __init__(self, app_dir, version='1.3.1'):
        self.root = Path(app_dir).resolve()
        self.version = version.lstrip('v')
        version_tuple(self.version)
        self.base = self.root / '.tu-update'
        self.pending = None

    def _release(self):
        release = json.loads(read_small(API))
        label = release['tag_name']
        available = version_tuple(label) > version_tuple(self.version)
        version = label.lstrip('v')
        info = {'version': version, 'notes': str(release.get('body') or '')[:20000],
                'url': f'{RELEASES}/tag/{label}', 'available': available,
                'components': [], 'size': 0, 'download_size': 0}
        if release.get('draft') or release.get('prerelease') or version_tuple(version) < version_tuple(self.version):
            info['available'] = False
            return info, None
        archive, signature, _ = package_names(version)
        assets = {asset['name']: asset['size'] for asset in release['assets']}
        if archive not in assets or signature not in assets:
            info['available'] = False
            info['notice'] = '该发布没有可验证的更新包。'
            return info, None
        info['size'] = assets[archive]
        if not 0 < info['size'] <= 2**31:
            raise UpdateError('更新包大小异常。')
        prefix = f'{RELEASES}/download/{label}/'
        info['download_url'] = prefix + archive
        return info, read_small(prefix + signature)

    def check(self):
        info, raw = self._release()
        if raw:
            plan = verify(raw, info['version'])
            changed = different(self.root, plan)
            info['download_size'] = sum(b - a for a, b, _ in ranges(changed))
            info['components'] = sorted(set(group(row['path']) for row in changed) - {''})
        return info

    def _base(self):
        if self.base.is_symlink() or self.base.is_junction():
            raise UpdateError('请移除更新缓存目录的链接。')
        self.base.mkdir(exist_ok=True)
        return self.base

    def prepare(self, source='', component='', progress=None, cancel=None):
        import requests
        progress = progress or (lambda *_: None)
        self.discard()
        progress(0, '读取更新信息')
        check_cancel(cancel)
        if source:
            source = Path(source).resolve()
            if source.suffix.lower() not in ('.zip', '.tyb') or not source.is_file():
                raise UpdateError('请选择图影盒的完整便携 ZIP。')
            raw = local_manifest(source)
            plan = verify(raw)
            info = {'version': plan['version'], 'size': source.stat().st_size}
        else:
            info, raw = self._release()
            if not raw:
                raise UpdateError('目前没有可验证的新版。')
            plan = verify(raw, info['version'])
        desired = version_tuple(plan['version'])
        current = version_tuple(self.version)
        if desired < current or (desired == current and not component):
            raise UpdateError('请选择更高版本的正式更新包。')
        changed = different(self.root, plan, component, cancel)
        if component and not changed:
            raise UpdateError('所选组件已是当前版本。')
        expected = sum(row['size'] for row in changed)
        if shutil.disk_usage(self.root).free < expected + (0 if source else info['size']) + 16 * 1024**2:
            raise UpdateError('磁盘空间不足，无法安全更新。')
        temp = Path(tempfile.mkdtemp(prefix='stage-', dir=self._base()))
        stage = temp / 'new'
        stage.mkdir()
        try:
            if source:
                local_payload(source, stage, changed, progress, cancel)
                downloaded = 0
            else:
                try:
                    downloaded = online_payload(info['download_url'], stage, changed, progress, cancel)
                except Cancelled:
                    raise
                except (requests.RequestException, UpdateError, zlib.error):
                    check_cancel(cancel)
                    progress(0, '增量下载失败，改用完整更新包')
                    shutil.rmtree(stage)
                    stage.mkdir()
                    downloaded = full_payload(info['download_url'], info['size'], stage, changed, progress, cancel)
            check_cancel(cancel)
            (temp / MANIFEST).write_bytes(raw)
            (temp / 'request.json').write_bytes(canonical({'version': self.version, 'component': component}))
            self.pending = temp
            info.update(download_size=downloaded, files=len(changed), component=component)
            progress(100, '已校验更新文件，等待安装')
            return info
        except Exception:
            self.pending = None
            shutil.rmtree(temp, ignore_errors=True)
            raise

    def install(self):
        if not self.pending:
            raise UpdateError('尚未准备更新。')
        if not getattr(sys, 'frozen', False):
            raise UpdateError('请使用已打包的图影盒安装更新。')
        plan = verify((self.root / MANIFEST).read_bytes(), self.version)
        helper = next(row for row in plan['files'] if row['path'] == WORKER)
        worker = self.pending / WORKER
        shutil.copyfile(self.root / WORKER, worker)
        if not matches(worker, helper):
            raise UpdateError('本地升级助手校验失败，请重新安装。')
        subprocess.Popen([str(worker), str(os.getpid())], cwd=self.pending,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                         env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
        self.pending = None

    def discard(self):
        if self.pending:
            shutil.rmtree(self.pending, ignore_errors=True)
            self.pending = None

    def last_result(self):
        if self.base.is_symlink() or self.base.is_junction():
            return ''
        path = self.base / 'result.txt'
        if not path.is_file() or path.is_symlink():
            return ''
        result = path.read_text(encoding='utf-8')[:1024]
        path.unlink(missing_ok=True)
        # Remove completed transfer directories only, never a failed recovery backup.
        for done in self.base.glob('stage-*/completed'):
            if done.parent.is_junction() or done.parent.is_symlink() or not done.is_file():
                continue
            if time.time() - done.stat().st_mtime > 60:
                shutil.rmtree(done.parent, ignore_errors=True)
        return result
