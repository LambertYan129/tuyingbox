"""Collect third-party notices for a clean TuYingBox distribution.

Run with the same Python environment and npm install used to build the app.
The first run caches pinned upstream notices in .build/license-cache.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
import zipfile
from importlib import metadata, util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / '.build' / 'license-cache'
WEBVIEW2 = '1.0.3856.49'
EXTERNAL = {
    'webview2.nupkg': (
        f'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{WEBVIEW2}/'
        f'microsoft.web.webview2.{WEBVIEW2}.nupkg',
        'bc0f76eb911b569838dc4aa8f8d325269b966bedb592863d26211aef3a099f1a'),
    'yt-dlp-LICENSE': (
        'https://raw.githubusercontent.com/yt-dlp/yt-dlp/2026.12.12/LICENSE',
        '7e12e5df4bae12cb21581ba157ced20e1986a0508dd10d0e8a4ab9a4cf94e85c'),
    'yt-dlp-THIRD_PARTY_LICENSES.txt': (
        'https://raw.githubusercontent.com/yt-dlp/yt-dlp/2026.12.12/THIRD_PARTY_LICENSES.txt',
        '510233b06ab5222b087d3384ac82ee3f369fde9991fb71e08175d88b72383584'),
    'deno-LICENSE.md': (
        'https://raw.githubusercontent.com/denoland/deno/v2.9.4/LICENSE.md',
        'f62497fffecc0852960c8d3e6934b9db86d16396e9b604072e923892cae3a588'),
    'FFmpeg.txt': (
        'https://raw.githubusercontent.com/FFmpeg/FFmpeg/n8.0.1/COPYING.GPLv3',
        '8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903'),
}
PYTHON = (
    'gallery_dl', 'Pillow', 'pypdfium2', 'playwright', 'greenlet', 'pyee', 'typing_extensions',
    'requests', 'charset_normalizer', 'certifi', 'idna', 'urllib3', 'PySocks',
    'psutil', 'cryptography', 'cffi', 'pycparser', 'PyInstaller', 'pywin32',
)


def external(name):
    path = CACHE / name
    url, digest = EXTERNAL[name]
    if path.is_file():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=45) as response:
            data = response.read(16 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError(f'Unexpected license artifact {name}. Check source and version.')
    if not path.is_file():
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


def write(path, data):
    if not data:
        raise ValueError(f'Empty notice {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def python_licenses(out):
    # Support standalone builds and the original local build caches, without
    # requiring any of the latter on a developer's fresh checkout.
    for package_path in (ROOT / '.build/pylibs', ROOT.parent / '图影盒v1.1/.build/deps-114/python',
                         ROOT.parent / '图影盒v1.0/.build/packager'):
        if package_path.is_dir():
            sys.path.append(str(package_path))
    write(out / 'Python.txt', (Path(sys.base_prefix) / 'LICENSE.txt').read_bytes())
    for name in PYTHON:
        package = metadata.distribution(name)
        count = 0
        for record in package.files or ():
            parts = record.parts
            if len(parts) < 2 or not parts[0].endswith('.dist-info'):
                continue
            if not parts[1].lower().startswith(('license', 'licence', 'copying', 'notice')):
                continue
            target = out / ('pypdfium2' if name == 'pypdfium2' else parts[0])
            child = Path(*parts[2:]) if parts[1] == 'licenses' else Path(*parts[1:])
            if '..' in child.parts or child.anchor:
                raise ValueError(record)
            write(target / child, record.locate().read_bytes())
            count += 1
        if not count:
            raise FileNotFoundError(f'No notice found for {name} {package.version}')
    driver = Path(util.find_spec('playwright').origin).parent / 'driver'
    for name in ('LICENSE', 'package/LICENSE', 'package/NOTICE', 'package/ThirdPartyNotices.txt'):
        write(out / 'playwright-driver' / name, (driver / name).read_bytes())


def frontend_licenses(out):
    web = ROOT / 'web'
    lock = json.loads((web / 'package-lock.json').read_text('utf-8'))
    for path, package in lock['packages'].items():
        if not path or package.get('optional') or (package.get('dev') and path != 'node_modules/tailwindcss'):
            continue
        folder = (web / path).resolve()
        if not folder.is_relative_to((web / 'node_modules').resolve()):
            raise ValueError(f'Unexpected module path {path}')
        info = json.loads((folder / 'package.json').read_text('utf-8'))
        if info['version'] != package['version']:
            raise ValueError(f'Version mismatch: {path}. Run npm ci before packaging.')
        target = out / 'web' / f"{folder.relative_to(web / 'node_modules')}-{package['version']}"
        write(target / 'LICENSE', (folder / 'LICENSE').read_bytes())
        if (folder / 'NOTICE').is_file():
            write(target / 'NOTICE', (folder / 'NOTICE').read_bytes())
    write(out / 'web/liquid-glass/LICENSE', (web / 'src/glass/LICENSE').read_bytes())


def tools_licenses(out):
    for key, destination in (
            ('FFmpeg.txt', 'FFmpeg.txt'), ('deno-LICENSE.md', 'deno/LICENSE.md'),
            ('yt-dlp-LICENSE', 'yt-dlp/LICENSE'), ('yt-dlp-THIRD_PARTY_LICENSES.txt', 'yt-dlp/THIRD_PARTY_LICENSES.txt')):
        write(out / destination, external(key).read_bytes())
    with zipfile.ZipFile(external('webview2.nupkg')) as sdk:
        source = Path(util.find_spec('webview').origin).parent / 'lib'
        for binary in ('Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll',
                       'runtimes/win-x64/native/WebView2Loader.dll'):
            member = binary if '/' in binary else 'lib/net462/' + binary
            if (source / binary).read_bytes() != sdk.read(member):
                raise RuntimeError(f'{binary} differs from the WebView2 SDK {WEBVIEW2}.')
        for notice in ('LICENSE.txt', 'NOTICE.txt'):
            write(out / 'WebView2' / notice, sdk.read(notice))
    inno = ROOT / '.build/inno/license.txt'
    if inno.exists():
        write(out / 'InnoSetup.txt', inno.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Destination licenses folder, e.g. .build/licenses')
    args = parser.parse_args()
    out = args.output.resolve()
    python_licenses(out)
    frontend_licenses(out)
    tools_licenses(out)
    files = [f for f in out.rglob('*') if f.is_file()]
    print(f'Assembled {len(files)} notices and licenses, {sum(f.stat().st_size for f in files):,} bytes.')


if __name__ == '__main__':
    main()
