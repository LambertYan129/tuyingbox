# 图影盒 v1.2.0 第三方组件说明

安装版与便携版随附的第三方组件各自采用上游许可。程序目录的 `licenses` 保存相关许可文本与声明。下表提供关键依赖的项目地址和版本线索。

## 桌面界面

| 组件 | 项目与说明 |
| --- | --- |
| Microsoft Edge WebView2 | [WebView2 SDK 1.0.3856.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49) 的 Core、WinForms 与 x64 Loader DLL。许可与声明位于 `licenses/WebView2`。渲染使用系统的 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。 |
| Liquid Glass | [bilalgursen/liquid-glass](https://github.com/bilalgursen/liquid-glass) 的玻璃控件与渲染代码，已适配图影盒界面。作者 Bilal Abdullah Gürşen，MIT 许可。见 `web/src/glass/LICENSE` 及 `licenses/web/liquid-glass/LICENSE`。 |
| React | [React、React DOM、Scheduler](https://github.com/facebook/react) |
| UI SDK | [@ui-sdk/core](https://www.npmjs.com/package/@ui-sdk/core) 与 [@ui-sdk/react](https://www.npmjs.com/package/@ui-sdk/react) |
| Lucide | [lucide-react 图标](https://github.com/lucide-icons/lucide)，含 Feather 来源的部分图标。 |
| Tailwind CSS | [Tailwind CSS](https://github.com/tailwindlabs/tailwindcss) |

前端的依赖版本由 `web/package-lock.json` 记录，许可文本按组件和版本存放在 `licenses/web`。构建时从 [pywebview](https://github.com/r0x0r/pywebview) 安装目录取得 WebView2 SDK 的三个 DLL，对照同版本 Microsoft NuGet 包进行二进制比对。桌面宿主使用 C# 和 Windows Forms。

## 下载、音视频与图像处理

| 组件 | 项目与说明 |
| --- | --- |
| FFmpeg / FFprobe | [FFmpeg 8.0.1 对应源码](https://github.com/FFmpeg/FFmpeg/tree/n8.0.1) · [Gyan Windows essentials 构建](https://www.gyan.dev/ffmpeg/builds/) · [上游许可说明](https://ffmpeg.org/legal.html)。随包许可见 `licenses/FFmpeg.txt`。 |
| yt-dlp | [2026.12.12 发布版](https://github.com/yt-dlp/yt-dlp/releases/tag/2026.12.12) · [上游二进制许可说明](https://github.com/yt-dlp/yt-dlp#licensing)。随附的 Windows 可执行文件包含第三方代码，完整声明见 `licenses/yt-dlp/THIRD_PARTY_LICENSES.txt`。 |
| Deno | [Deno 2.9.4](https://github.com/denoland/deno/tree/v2.9.4)，许可见 `licenses/deno/LICENSE.md`。 |
| gallery-dl | [gallery-dl 源码](https://codeberg.org/mikf/gallery-dl) |
| pywin32 | [Windows API for Python](https://github.com/mhammond/pywin32)，用于读取本应用保存的当前用户登录状态。 |
| Playwright 与浏览器组件 | [Playwright for Python](https://github.com/microsoft/playwright-python) · [Chromium 项目](https://chromium.googlesource.com/chromium/src/)。浏览器文件自带 `tools/chromium/ABOUT` 和 `tools/chromium/LICENSE.headless_shell`，驱动声明见 `licenses/playwright-driver`。 |
| PDFium | [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) · [PDFium](https://pdfium.googlesource.com/pdfium/)。构建许可材料见 `licenses/pypdfium2`。 |
| Pillow | [Pillow](https://github.com/python-pillow/Pillow) |

## 运行环境与构建工具

- [CPython](https://github.com/python/cpython)、[PyInstaller](https://github.com/pyinstaller/pyinstaller)、[Inno Setup](https://jrsoftware.org/isinfo.php)。
- 网络组件包括 [Requests](https://github.com/psf/requests)、[PySocks](https://github.com/Anorov/PySocks)、[urllib3](https://github.com/urllib3/urllib3)、certifi、charset-normalizer 和 idna。
- 任务和更新组件包括 [psutil](https://github.com/giampaolo/psutil)、[cryptography](https://github.com/pyca/cryptography)、cffi、pycparser、greenlet、pyee 和 typing_extensions。

## 重新构建

安装构建依赖并在 `web` 目录执行 `npm ci` 后，回到项目根目录运行 `python scripts/licenses.py .build/licenses`。首次运行会将固定版本的上游材料缓存至 `.build/license-cache` 并核对 SHA-256。构建脚本需要把输出目录的内容随程序放入 `licenses`。

更新任何第三方组件后，请核对版本、上游许可、二进制对应的源码和所需声明，更新脚本中的校验值，再生成分发材料。
