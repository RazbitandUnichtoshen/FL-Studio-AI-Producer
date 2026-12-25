$ErrorActionPreference = "Stop"
$AppDir = Join-Path $env:APPDATA "FLStudioAIProducer"
$UvDir = Join-Path $env:LOCALAPPDATA "Programs\uv"
$UvExe = Join-Path $UvDir "uv.exe"

Write-Host "FL Studio AI Producer - Windows setup" -ForegroundColor Cyan
Write-Host "This setup uses uv-managed Python 3.12. It does not install Python system-wide."

if (-not (Get-Command uv -ErrorAction SilentlyContinue) -and -not (Test-Path $UvExe)) {
    New-Item -ItemType Directory -Force -Path $UvDir | Out-Null
    $Installer = Join-Path $env:TEMP "uv-installer.ps1"
    Invoke-WebRequest "https://astral.sh/uv/install.ps1" -OutFile $Installer
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Installer
}
if (Get-Command uv -ErrorAction SilentlyContinue) {
    $Uv = (Get-Command uv).Source
} elseif (Test-Path $UvExe) {
    $Uv = $UvExe
} else {
    throw "uv installation failed. Reopen PowerShell and run this installer again."
}

& $Uv python install 3.12
& $Uv tool install --python 3.12 "fl-mcp @ https://github.com/Rtur2003/FL-MCP/archive/main.zip"

New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
$BridgeSource = Join-Path $PSScriptRoot "bridge\agent.py"
if (-not (Test-Path $BridgeSource)) {
    throw "Run this installer from the extracted FL-Studio-AI-Producer repository folder."
}
Copy-Item $BridgeSource (Join-Path $AppDir "agent.py") -Force

$ConfigPath = Join-Path $AppDir "config.json"
if (-not (Test-Path $ConfigPath)) {
    $Example = Join-Path $PSScriptRoot "bridge\config.example.json"
    Copy-Item $Example $ConfigPath
    Write-Host ""
    Write-Host "Created $ConfigPath"
    Write-Host "Open it and add a fine-grained GitHub token with Contents read/write access."
}

$Launcher = Join-Path $AppDir "Start-Agent.cmd"
@"
@echo off
setlocal
where uv >nul 2>nul
if errorlevel 1 (
  set "UV=%LOCALAPPDATA%\Programs\uv\uv.exe"
) else (
  for /f "delims=" %%i in ('where uv') do set "UV=%%i"
)
"%"UV"%" run --python 3.12 --with mcp --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py"
pause
"@ | Set-Content -Encoding ASCII $Launcher

Write-Host ""
Write-Host "Base installation complete." -ForegroundColor Green
Write-Host "Next: configure $ConfigPath, then run fl-mcp onboard --install-midi."
Write-Host "After FL Studio setup, start the bridge with: $Launcher"
