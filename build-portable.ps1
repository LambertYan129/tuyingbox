# Run with pwsh 7 on Windows x64. Compiles into a NEW directory on every invocation.
param(
  [string]$Python='python',
  [Parameter(Mandatory)][string]$ToolsDirectory,
  [string]$Npm='npm.cmd',
  [string]$InnoCompiler,
  [string]$SigningKey,
  [string]$DestinationRoot,
  [switch]$UseCompiled
)
$ErrorActionPreference='Stop'
$env:PYTHONUTF8='1'
$version='1.3.1'
Push-Location $PSScriptRoot
try {
  $tools=(Resolve-Path -LiteralPath $ToolsDirectory).Path
  if (-not $DestinationRoot) { $DestinationRoot="dist/v$version" }
  $target=[IO.Path]::GetFullPath($DestinationRoot,$PSScriptRoot)
  if(Test-Path -LiteralPath $target){ throw "Choose a new release directory. $target already exists." }
  $cache=Join-Path $PSScriptRoot '.build'
  $app=Join-Path $cache ("release-"+[Guid]::NewGuid().ToString('N'))
  $worker=Join-Path $cache 'workers'
  $core=Join-Path $cache 'releasecore/app'
  if(-not $UseCompiled) {
    Push-Location web
    try {
      & $Npm ci --ignore-scripts --no-audit
      if($LASTEXITCODE){throw 'npm ci failed'}
      & $Npm run typecheck
      if($LASTEXITCODE){throw 'TypeScript validation failed'}
      & $Npm run build
      if($LASTEXITCODE){throw 'Web build failed'}
    } finally {Pop-Location}
    & $Python -B -m PyInstaller --noconfirm --workpath .build/pyinstaller --distpath .build/releasecore portable.spec
    if($LASTEXITCODE){throw 'Core build failed'}
    $icon=(Resolve-Path 'assets/app.ico').Path
    & $Python -B -m PyInstaller --noconfirm --onefile --noconsole --name update-worker --icon $icon --workpath .build/uw --specpath .build --distpath $worker src/update_worker.py
    if($LASTEXITCODE){throw 'Worker build failed'}
  }
  New-Item -ItemType Directory $app | Out-Null
  & ./scripts/host.ps1 -Python $Python -Output $app
  Copy-Item -LiteralPath "$core/_internal","$core/media-core.exe","$worker/update-worker.exe" -Destination $app -Recurse
  Copy-Item -LiteralPath web/dist -Destination "$app/web" -Recurse
  New-Item -ItemType Directory "$app/tools" | Out-Null
  foreach($name in 'yt-dlp.exe','ffmpeg.exe','ffprobe.exe','deno.exe'){
    Copy-Item -LiteralPath "$tools/$name" -Destination "$app/tools"
  }
  if(-not (Test-Path -LiteralPath "$tools/chromium/chrome-headless-shell.exe")){throw 'Playwright Chromium headless shell missing.'}
  Copy-Item -Path "$tools/chromium" -Destination "$app/tools" -Recurse -Exclude '*.log','*.dmp'
  Copy-Item -LiteralPath '使用说明.txt','CHANGELOG.md','THIRD_PARTY_NOTICES.md' -Destination $app
  & $Python -B scripts/licenses.py "$app/licenses"
  if($LASTEXITCODE){throw 'License collection failed'}
  if($SigningKey){
    $out=Join-Path $cache ("assets-"+[Guid]::NewGuid().ToString('N'))
    & $Python -B scripts/build_updates.py --root $app --version $version --out $out --key $SigningKey
    if($LASTEXITCODE){throw 'Release signing failed'}
    if($InnoCompiler){
      & $InnoCompiler "/DAppRoot=$app" "/DOutputRoot=$out" installer.iss
      if($LASTEXITCODE){throw 'Installer build failed'}
      $installer="TuYingBox-Setup-v$version.exe"
      $hash=(Get-FileHash -LiteralPath "$out/$installer" -Algorithm SHA256).Hash.ToLowerInvariant()
      "$hash  $installer" | Set-Content -LiteralPath "$out/$installer.sha256" -Encoding ascii
    }
    Copy-Item -Path "$out/*" -Destination $app
  }
  Copy-Item -LiteralPath $app -Destination $target -Recurse
  Write-Output $target
} finally {Pop-Location}
