# Windows 安装版

安装版按当前用户安装到 `%LOCALAPPDATA%\Programs\TuYingBox`，支持改为其他独立空文件夹。首次安装请勿选择旧便携版或个人数据所在目录。后续可按原路径覆盖安装。安装前请先退出托盘里的图影盒。

- 安装器创建开始菜单快捷方式，可选桌面快捷方式。安装目录通过 `installed.flag` 标识。
- 未检测到 Microsoft Edge WebView2 Runtime 时，安装器会询问是否打开[微软官方下载页](https://developer.microsoft.com/microsoft-edge/webview2/#download)。安装 Evergreen Runtime 后即可启动图影盒。
- 卸载时，安装器只移除指向当前安装目录的图影盒开机启动项，保留 `%LOCALAPPDATA%\TuYingBox` 中的个人配置和历史。下载的媒体和用户自行新增的文件也会保留。

## 维护者构建

先按照[更新包构建说明](updates.md)生成程序目录中的签名清单。使用 Inno Setup 6.5 或后续兼容版本，传入完整的应用目录和单独的输出目录。目录参数使用绝对路径。

```powershell
$app = (Resolve-Path -LiteralPath '你的干净应用目录').Path
$out = (Resolve-Path -LiteralPath '你的安装包输出目录').Path
& ISCC.exe "/DAppRoot=$app" "/DOutputRoot=$out" installer.iss
```

输出文件为 `TuYingBox-Setup-v1.3.1.exe`。固定的 AppId 为 `TuYingBox`，后续版本保持一致。更新版本时同步修改 `installer.iss` 的 AppVer、启动器文件版本及应用内版本号。

简体中文语言文件 [ChineseSimplified.isl](https://github.com/jrsoftware/issrc/blob/main/Files/Languages/ChineseSimplified.isl) 来自 [Inno Setup 官方翻译列表](https://jrsoftware.org/inno-setup/translations)，文件内保留原维护者信息。
