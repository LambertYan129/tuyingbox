"""The onefile helper runs from .tu-update/stage-*/ after the host exits."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from updates import (MAIN, MANIFEST, UpdateError, different, group, matches, target,
                     verify, version_tuple)


def replace_when_ready(source, destination, deadline):
    destination.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)


def apply_update(root, temp, restart=None):
    """Verify again here. Only signed filenames are placed or retired."""
    request = json.loads((temp / 'request.json').read_bytes())
    old = verify((root / MANIFEST).read_bytes(), request['version'])
    raw = (temp / MANIFEST).read_bytes()
    new = verify(raw)
    component = request['component']
    latest, current = version_tuple(new['version']), version_tuple(old['version'])
    if latest < current or (latest == current and not component):
        raise UpdateError('升级助手拒绝降级。')
    stage = temp / 'new'
    backup = temp / 'backup'
    if any(p.is_junction() or p.is_symlink() for p in (stage, temp, temp.parent)):
        raise UpdateError('升级助手拒绝重定向路径。')
    changed = different(root, new, component)
    for row in changed:
        if not matches(target(stage, row['path']), row):
            raise UpdateError('安装前校验失败，现有版本未被更改。')
    desired = {row['path'].casefold() for row in new['files']}
    obsolete = [row['path'] for row in old['files']
                if row['path'].casefold() not in desired
                and (not component or group(row['path']) == component)
                and matches(target(root, row['path']), row)]
    operations = [(target(root, name), None) for name in obsolete]
    operations.extend((target(root, row['path']), stage / row['path']) for row in changed)
    if not component:
        (stage / MANIFEST).write_bytes(raw)
        operations.append((root / MANIFEST, stage / MANIFEST))

    backup.mkdir()
    journal = []
    deadline = time.monotonic() + 30
    try:
        for live, replacement in operations:
            if live.exists() and not live.is_file():
                raise UpdateError('更新目标不是文件，已停止安装。')
            saved = backup / live.relative_to(root) if live.is_file() else None
            if saved:
                replace_when_ready(live, saved, deadline)
            journal.append((live, saved))
            if replacement:
                replace_when_ready(replacement, live, deadline)
        if different(root, new, component):
            raise UpdateError('安装后校验失败。')
        if restart:
            restart(root)
    except Exception:
        failures = []
        for live, saved in reversed(journal):
            try:
                if saved:
                    replace_when_ready(saved, live, time.monotonic() + 5)
                else:
                    live.unlink(missing_ok=True)
            except OSError:
                failures.append(live.name)
        if failures:
            raise UpdateError(f'恢复未完成，请保留备份目录 {backup}') from None
        raise
    return f'{component or "图影盒"} 更新成功 · v{new["version"]}'


def wait_parent(pid):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if handle:
        try:
            if kernel.WaitForSingleObject(handle, 60000) != 0:
                raise UpdateError('等待图影盒退出超时，请稍后再试。')
        finally:
            kernel.CloseHandle(handle)
    elif ctypes.get_last_error() not in (0, 87):
        raise UpdateError('无法确认旧程序是否已退出。')
    time.sleep(2)


def launch(root):
    process = subprocess.Popen([str(root / MAIN)], cwd=root,
                               env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})
    try:
        status = process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        return
    if status:
        raise UpdateError('新版未能启动。')


def main():
    temp = Path(sys.executable).resolve().parent
    if (not getattr(sys, 'frozen', False) or len(sys.argv) != 2 or temp.parent.name != '.tu-update'
            or not temp.name.startswith('stage-')):
        return 2
    root = temp.parent.parent
    result = temp.parent / 'result.txt'
    try:
        wait_parent(int(sys.argv[1]))

        def restart(directory):
            request = json.loads((temp / 'request.json').read_bytes())
            version = verify((temp / MANIFEST).read_bytes())['version']
            message = f'{request["component"] or "图影盒"} 更新成功 · v{version}'
            result.write_text(message, encoding='utf-8')
            launch(directory)

        apply_update(root, temp, restart)
    except Exception as exc:
        result.write_text(f'升级失败 · {exc}', encoding='utf-8')
        # Leave backups intact if the OS prevented recovery of a locked file.
        if (temp / 'backup').is_dir() and not any(p.is_file() for p in (temp / 'backup').rglob('*')):
            launch(root)
        return 1
    (temp / 'completed').touch()
    for name in ('backup', 'new'):
        shutil.rmtree(temp / name, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
