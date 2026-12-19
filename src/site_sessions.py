"""App-owned, per-site login state. Browser profiles never enter the download worker."""

from __future__ import annotations

from contextlib import contextmanager
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from media import SITES, identify_site


def managed_path(site):
    if site not in SITES:
        raise ValueError("请选择支持的网站。")
    return Path(os.environ["LOCALAPPDATA"]) / "TuYingBox" / "Sessions" / (site + ".dat")


def is_managed(site, path):
    return (os.name == "nt" and path is not None and path.suffix.lower() == ".dat"
            and path == managed_path(site))


def _read_session(site, path):
    if not is_managed(site, path) or path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError("请重新登录该网站并导入。")
    import pywintypes
    import win32crypt

    try:
        # Match the site-specific entropy used by SiteLogin.Store. No prompts.
        _, clear = win32crypt.CryptUnprotectData(
            path.read_bytes(), ("TuYingBox:session:v1:" + site).encode(), None, None, 1)
        text = clear.decode("utf-8")
    except (OSError, UnicodeError, pywintypes.error):
        raise ValueError("当前 Windows 用户无法读取此登录状态，请在设置中重新登录并导入。") from None
    lines = text.splitlines()
    if len(lines) < 2 or lines[0] != "# Netscape HTTP Cookie File":
        raise ValueError("本机登录状态不完整，请重新登录并导入。")
    for line in lines[1:]:
        fields = line.removeprefix("#HttpOnly_").split("\t")
        if len(fields) != 7 or identify_site("https://" + fields[0].lstrip(".")) != site:
            raise ValueError("登录状态与目标站点不匹配，请重新登录并导入。")
    return text


def open_cookie_text(site, path):
    if is_managed(site, path):
        return StringIO(_read_session(site, path))
    return path.open("r", encoding="utf-8-sig")


@contextmanager
def download_cookie(site, path):
    if not is_managed(site, path):
        yield path
        return
    # CLI downloaders require a real Netscape file. Never write it to the
    # portable folder, the download destination or the release archive.
    with TemporaryDirectory(prefix="tuying-session-") as temp:
        copy = Path(temp) / "session.txt"
        copy.write_text(_read_session(site, path), encoding="utf-8", newline="\n")
        yield copy
