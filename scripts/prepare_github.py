"""Assemble a local upload folder from a tagged source tree and a verified build."""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import updates


def git(*args):
    return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=ROOT)


def prepare(root, version, ref):
    updates.version_tuple(version)
    commit = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    archive, sidecar, _ = updates.package_names(version)
    installer = f"TuYingBox-Setup-v{version}.exe"
    target = root / "GitHub发布"
    if target.exists():
        raise FileExistsError(target)
    raw = (root / sidecar).read_bytes()
    plan = updates.verify(raw, version)
    if updates.different(root, plan) or raw != updates.local_manifest(root / archive):
        raise ValueError("发布目录、签名清单或压缩包不匹配。")
    with tempfile.TemporaryDirectory(dir=root) as stage:
        dest = Path(stage) / target.name
        src = dest / "上传到 main"
        assets = dest / "上传到 Release"
        src.mkdir(parents=True)
        assets.mkdir()
        with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit))) as files:
            for item in files.infolist():
                if item.is_dir():
                    continue
                path = src / item.filename
                data = files.read(item)
                if (
                    not path.resolve().is_relative_to(src.resolve())
                    or path.suffix.lower() in {".exe", ".zip", ".key", ".pfx", ".pem", ".pyc", ".log"}
                    or path.name.lower() in {"settings.json", "history.json", ".env"}
                    or {p.lower() for p in path.relative_to(src).parts} & {"sessions", "loginview"}
                    or "cookies" in path.name.lower()
                    or b"-----BEGIN " + b"PRIVATE KEY-----" in data
                ):
                    raise ValueError(item.filename)
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
        for name in (archive, installer):
            shutil.copyfile(root / name, assets / name)
            shutil.copyfile(root / (name + ".sha256"), assets / (name + ".sha256"))
            if (
                updates.fingerprint(assets / name)
                != (assets / (name + ".sha256")).read_text("ascii").split()[0]
            ):
                raise ValueError(name)
        (assets / sidecar).write_bytes(raw)
        shutil.copyfile(src / "docs" / f"Release-v{version}.md", dest / "Release发布说明.md")
        for title, suffix in [("上传源码", "upload/main"), ("新建 Release", "releases/new")]:
            (dest / f"GitHub {title}.url").write_text(
                f"[InternetShortcut]\nURL=https://github.com/{updates.REPO}/{suffix}\n",
                encoding="ascii",
                newline="\r\n",
            )
        (dest / "发布步骤.txt").write_text(
            f"维护者本地提交 {commit}\n"
            "1. 将「上传到 main」里面的内容按原有目录结构提交到 main，包含 .gitignore。网页上传不会删除旧文件。\n"
            "从 v1.1.x 迁移时，建议用 Git 同步删除旧版的 src/app.py、conversion_ui.py、display.py、launcher.py、pdf_ui.py。\n"
            f"2. 创建 Release，选择 main 对应的 v{version} 标签。标题可用「图影盒 v{version} · 多轨字幕、三类编辑与启动提速」。\n"
            "3. 复制 Release发布说明.md 的内容。上传「上传到 Release」目录下全部五个文件，保留原始文件名。\n"
            "4. 确认 ZIP 和 update.json 属于同一次构建，再标为 Latest 并发布。不要上传 .build、个人设置和签名私钥。\n",
            encoding="utf-8-sig",
        )
        dest.rename(target)
    print(f"已核验并准备 {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="1.3.0")
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--root", type=Path, help="便携版目录（可指定同版本号的独立修订目录）")
    args = parser.parse_args()
    prepare(args.root or ROOT / "dist" / f"v{args.version}", args.version, args.ref)
