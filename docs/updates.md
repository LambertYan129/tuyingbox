# 在线更新与本地升级

图影盒的安装版和便携版共用同一个签名更新包。首次从 v1.1.x 安装 v1.3.1 时，请使用新版安装程序，或把新版 ZIP 解压到一个新目录。从 v1.2.0 开始，可以在「设置 → 更新」中升级到更高版本。

## 用户操作

- 在线更新读取 [GitHub 最新正式版](https://docs.github.com/en/rest/releases/releases#get-the-latest-release) 的版本、说明和附件。读不到签名清单时，程序不会执行下载的内容。
- 从本地升级时直接选择完整的新版 `tuyingbox-vX.Y.Z-windows-x64.zip`。无需解压、联网或单独选择校验文件。GitHub 自动生成的源码 ZIP 不适用。
- 手动更新组件可以单独更换 yt-dlp、FFmpeg 和 FFprobe、Deno 或 Chromium。组件版本取自图影盒正式发布的签名包。更换单一组件后，图影盒版本号保持不变。组件已一致时无需下载。
- 开始安装前先完成现有任务并保存编辑。升级助手等待旧进程退出，重新核对文件后替换，再启动新版本。已知的替换错误、文件校验失败或新程序启动后 4 秒内异常退出会触发回滚。启动后更晚出现的问题不在检测范围内。
- 如果断电或文件被占用导致自动恢复未完成，请保留程序旁的 `.tu-update` 备份目录，再用完整安装版或全新解压目录修复。只使用自己可写的程序目录。

## 增量传输

签名清单记录每个文件的相对路径、SHA-256、ZIP 内的压缩区段和目标大小。客户端用内置公钥和 [Ed25519 验签接口](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ed25519/) 验证清单后，比较本地文件内容。相邻区段可合并为一次请求。服务器不支持 HTTP Range 或增量下载失败时，自动尝试下载完整包。两条路径都会按同一清单校验目标文件。下载量取决于实际变动和服务器响应。

## 维护者发布

1. 使用干净构建目录，包含 `图影盒.exe`、`media-core.exe`、`update-worker.exe`、工具和运行文件。构建目录里不得包含个人设置、历史、日志或发布私钥。
2. 在项目根目录用下面的命令生成 ZIP 和清单。将 `$app` 指向应用根目录，将 `$out` 指向独立输出目录。把 `$key` 指向与客户端内置公钥相配的 Ed25519 PEM 私钥。
3. 脚本将 `update-manifest.json` 写回应用根目录，再用同一目录[构建安装程序](installer.md)。生成后不要修改包内文件或重新压缩 ZIP，否则清单的区段偏移会失效。
4. 用与版本号对应的 GitHub 标签，例如 `v1.3.1`。一起上传安装 EXE、`tuyingbox-v1.3.1-windows-x64.zip`、安装版和便携版对应的两份 `.sha256` 和 `tuyingbox-v1.3.1-update.json`。保持附件原名。
5. 用上一版分别测试联网更新、离线升级和独立组件。不要把私钥、缓存目录或个人设置提交到仓库。对发布私钥另作离线备份。私钥遗失后，旧程序无法信任新的签名。

```powershell
python -m PyInstaller --noconfirm --onefile --noconsole --name update-worker --icon (Resolve-Path 'assets/app.ico').Path --workpath .build/uw --specpath .build --distpath .build/workers src/update_worker.py
Copy-Item -LiteralPath .build/workers/update-worker.exe -Destination $app
python scripts/build_updates.py --root $app --version 1.3.1 --out $out --key $key
```

更新清单的签名与 Windows 可执行文件的 Authenticode 签名是两项独立机制。首次安装请从作者的正式发布页获取文件。
