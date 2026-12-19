## 图影盒 v1.2.0 · Liquid Glass

### 本次修订

- 主题色同步应用到背景、玻璃面板、导航栏和控件。调亮深色模式，修复设置页滚动到上下边缘时的横向晃动。
- Instagram 单条 Stories 支持自动识别图片和视频。接口出现 500 等错误时，尝试网页播放器读取这条动态。
- 在「设置 → Cookies」中登录网站并确认导入，无需安装浏览器插件。仅在本机加密保存，保留 Netscape 文件导入。
- 任务中心提供错误原因、处理建议和「复制脱敏详情」。

已经安装较早的 v1.2.0 时，请退出应用后使用本次安装包，或将完整 ZIP 解压到新目录。同版本号不会弹出升级提示。

### 其他功能

- 全新玻璃界面。默认左侧导航，可切换顶部导航，支持深浅色、透明度、缩放和低性能模式。
- 新增任务中心、下载历史和无痕模式。可暂停、继续、取消、重试，按网站分类并自定义视频文件名。
- 可选择清晰度、编码和容器，提取音频，保存可用的字幕和封面。
- 新增统一设置中心、Cookies 文件检测、网络代理、日志导出、托盘与完成通知。
- 提供 Windows x64 安装版、便携版、签名增量更新、离线 ZIP 更新和独立组件升级。

### 支持网站

视频支持 YouTube、X / Twitter、哔哩哔哩、抖音、Instagram 和 TikTok。图片支持 X / Twitter、Instagram 和抖音图文。Instagram 链接包括帖子、Reel 和可访问的单条 Stories。

### 安装与迁移

- 安装版下载 `TuYingBox-Setup-v1.2.0.exe`，便携版下载 `tuyingbox-v1.2.0-windows-x64.zip` 并完整解压。两者任选其一。
- 需要 Windows 10 / 11 x64 和 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/#download)。
- v1.1.x 用户请先手动安装或解压到新文件夹，再到「设置 → 常规 → 导入设置」选择旧版 settings.json。新版不含加密 NCM 解密转换。
- 从 v1.2.0 起可接收后续签名更新。普通用户无需单独下载更新清单或 SHA-256 校验文件。
