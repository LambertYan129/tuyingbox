# 图影盒 v1.3.1

适用于 Windows 10 / 11 x64 的媒体工具。下载图片和视频，处理多轨字幕、剪辑音视频、批量编辑图片并高清导出 PDF。

[下载最新正式版](https://github.com/LambertYan129/tuyingbox/releases/latest) · [版本记录](CHANGELOG.md) · [使用说明](使用说明.txt)

![图影盒的左侧玻璃导航和视频下载页面](docs/screenshots/download.png)

## 下载和安装

从 [Releases](https://github.com/LambertYan129/tuyingbox/releases) 的 Assets 选择一个文件。

| 文件 | 适用场景 |
| --- | --- |
| `TuYingBox-Setup-v1.3.1.exe` | 中文安装向导，支持选择目录、创建快捷方式和卸载 |
| `tuyingbox-v1.3.1-windows-x64.zip` | 便携使用，完整解压后双击 `图影盒.exe`。也可作为后续同系列版本的离线更新包 |

系统需提供 [Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/#download)。无需手动安装 Python 或配置 FFmpeg。程序默认下载到当前用户的 `Downloads\图影盒`，可以在设置中修改。选择目录时，可在窗口的地址栏直接粘贴路径并按回车，再点击「选择文件夹」。

**从 v1.2.0 或 v1.3.0 升级** 在「设置 → 更新」中检查正式版，或选择未经重新打包的便携 ZIP 离线安装。升级前请结束当前任务。旧版「格式转换」入口会按原来的默认任务转到相应编辑页。

**从 v1.1.x 升级** 请将安装版或便携版放到新目录，在「设置 → 常规 → 导入设置」选择旧版 settings.json。程序只读取已知字段，请确认原有 Cookies 文件路径仍可用。v1.3.1 不包含加密 NCM 解密转换。

## 支持的网站

| 网站 | 图片 | 视频 |
| --- | --- | --- |
| YouTube | — | 视频、播放列表，自动配置 Deno |
| X / Twitter | 账号批量、帖子、起始日期和数量 | 支持 |
| 哔哩哔哩 | — | 支持 |
| 抖音 | 网页图文 | 支持 |
| Instagram | 帖子、Reel、单条 Stories，自动识别图片与视频 | 可仅保存视频，含单条 Stories |
| TikTok | — | 视频原始链接和分享短链 |

- 下载页面可选清晰度、编码偏好、音频、字幕和封面。站点可用格式、内容权限和网络环境会影响结果。详见[下载与网络说明](docs/downloads.md)。
- Instagram 限时动态请粘贴含编号的完整链接，例如 <https://www.instagram.com/stories/example/123456789/>。不确定是照片还是视频时使用「下载图片 → Instagram」。接口出现 500 等错误时会尝试网页播放器，只匹配指定动态。内容需要在当前账号下仍可查看。
- 在「设置 → Cookies」选择网站并点击「登录并导入」，在独立窗口登录后点击「保存登录状态」。图影盒仅保存当前站点的 Cookies，使用当前 Windows 用户加密，不读取外部浏览器资料。部分网站可能限制内嵌登录，仍可手动选择 Netscape 格式的 .txt，不支持 JSON 或 Header String。
- 任务失败时，在任务中心展开「错误详情」查看阶段、HTTP 状态和处理建议。「复制脱敏详情」仅复制诊断信息。请勿分享 Cookies、个人设置或含隐私的原始日志。
- 任务中心支持进度、暂停和继续下载、取消、重试和打开目录。可按站点分类，设置命名模板、下载并发、重复文件策略、代理及完成通知。无痕模式停止保存新历史。

## 本地编辑

| 工作区 | 可用操作 |
| --- | --- |
| 图片编辑 | 横竖拼图与实时预览、批量转换、压缩、缩放、指定宽高、旋转、裁剪、文字水印、移除 EXIF |
| 音频编辑 | 格式转换、按音轨提取原始音频、截取、排序合并、调整音量、码率、采样率和保音高变速 |
| 视频编辑 | 无损封装、重新编码、选音轨、字幕处理、保音高变速、片段和画面裁剪、合并、压缩、帧率与尺寸设置 |
| PDF 转 PNG | 原页面渲染，按页码选择，150 至 1200 DPI，默认 600 DPI。扫描件清晰度仍取决于原始图像 |

- 可递归扫描目录、拖入文件、Ctrl+A 全选和 Delete 移除列表项。提交处理整个列表。合并时可拖动排序。常用参数可保存为预设，支持自定义后缀，重名时自动编号。
- 音视频变速可指定 0.25 至 4 倍或目标时长。视频更改时间轴和合并时不保留原软字幕，批量选择音轨按序号应用。
- 点击「媒体信息」查看音轨、字幕、分辨率、帧率、HDR 标记、附件和章节。H.264 编码可用 CPU 或试编码通过的 NVENC、Quick Sync、AMF，硬件失败自动尝试 CPU。WebM 使用 CPU 编码。

## 视频编辑 → 字幕处理

![逐文件选择 MKV 内封简中或外挂字幕](docs/screenshots/subtitles.png)

1. 添加视频或整季文件夹。程序列出内封字幕，并查找同目录下文件名或集数匹配的外挂字幕。也可以拖入字幕或指定一个独立字幕目录。
2. 支持 ASS、SSA、SRT、VTT、内封 MOV_TEXT、PGS / SUP、VobSub（IDX + SUB）和 MKS 字幕文件。可按来源、语言和标题关键词批量匹配，有歧义时逐文件确认。支持内封字体和外部字体目录。
3. 将字幕烧入画面时，可单轨、双轨同屏或按轨分别输出。双轨先选下方，再选上方。可调时间偏移，并在有台词的时间点生成预览。位图字幕和带固定位置的特效字幕可能重叠。
4. 想在播放器中切换语言，可选「软字幕封装」输出 MKV。也可以单独提取字幕，PGS 导出 SUP，VobSub 导出 MKS。已经写入画面的字幕无法单独提取。

![顶部导航下的图片编辑工作区](docs/screenshots/collage.png)

## 外观和更新

在「设置 → 外观」中选择松绿、海蓝、琥珀、莓红或自定义颜色。主题色会同步应用到背景、玻璃面板、导航栏和控件。深色模式使用较亮的深灰底色，并保留主题色调。

![海蓝主题的深色外观设置](docs/screenshots/appearance.png)

- 默认采用左侧导航，点击右上角布局按钮可切换到顶部。设置中心可调主题、背景模糊、透明度、界面缩放、动画与低性能模式。玻璃折射基于 [Liquid Glass UI](https://github.com/bilalgursen/liquid-glass)。
- 运行时每 6 小时最多自动检查一次 GitHub 正式发布，也可关闭或手动检查。用户确认后才下载。升级前请保存工作并完成现有任务。
- 支持文件级增量、完整包回退、签名验证和离线更新。独立组件升级来自本项目发布的已签名版本。详见[更新说明](docs/updates.md)、[安装与卸载](docs/installer.md)。

## 从源码构建

在 Windows x64 上准备 Python 3.14、Node.js 24 与 npm、PowerShell 7、.NET Framework 4.8 和 WebView2。安装依赖后准备一个工具目录，放入 yt-dlp.exe、ffmpeg.exe、ffprobe.exe、deno.exe 和 Playwright 对应的 chromium 子目录，内含 chrome-headless-shell.exe 及配套资源。版本与许可见[第三方声明](THIRD_PARTY_NOTICES.md)。

```powershell
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests -v
./build-portable.ps1 -ToolsDirectory 'D:\TuYingBox-Tools'
```

脚本默认在 `dist/v1.3.1` 创建本地便携程序，目标目录须为空且尚未创建。首次构建需联网获取前端依赖与许可。发布者还需要 Inno Setup 及独立管理的签名密钥，详见[维护者构建说明](docs/updates.md)。自建版本应使用自己的更新仓库和签名密钥。

请只处理有权使用的内容，并遵守适用法律和网站条款。
