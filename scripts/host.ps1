param([string]$Output,[string]$Python="python")
$ErrorActionPreference='Stop'
$lib=& $Python -c "import webview,pathlib; print(pathlib.Path(webview.__file__).parent/'lib')"
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
New-Item -ItemType Directory -Path $Output -Force | Out-Null
Copy-Item -LiteralPath "$lib\Microsoft.Web.WebView2.Core.dll","$lib\Microsoft.Web.WebView2.WinForms.dll","$lib/runtimes/win-x64/native/WebView2Loader.dll" -Destination $Output -Force
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /win32icon:assets\app.ico /win32manifest:app.manifest /codepage:65001 /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll /r:System.Drawing.dll /r:System.Security.dll "/r:$lib\Microsoft.Web.WebView2.Core.dll" "/r:$lib\Microsoft.Web.WebView2.WinForms.dll" "/out:$Output\图影盒.exe" native\Desktop.cs native\FolderPicker.cs native\SiteLogin.cs
if($LASTEXITCODE){throw 'Windows host build failed.'}
