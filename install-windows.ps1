$ErrorActionPreference = "Stop"
$AppDir = Join-Path $env:APPDATA "FLStudioAIProducer"
$UvCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\uv\uv.exe"),
    (Join-Path $env:USERPROFILE ".local\bin\uv.exe")
)

Write-Host "FL Studio AI Producer - Windows setup" -ForegroundColor Cyan
Write-Host "Uses an isolated Python 3.12 managed by uv; no system Python installation."

$UvCommand = Get-Command uv -ErrorAction SilentlyContinue
if ($UvCommand) {
    $Uv = $UvCommand.Source
} else {
    $Uv = $UvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Uv) {
    $Installer = Join-Path $env:TEMP "uv-installer.ps1"
    Invoke-WebRequest "https://astral.sh/uv/install.ps1" -OutFile $Installer
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Installer
    $Uv = $UvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Uv) { throw "uv installation failed. Reopen PowerShell and run this installer again." }

& $Uv python install 3.12
if ($LASTEXITCODE -ne 0) { throw "Could not install managed Python 3.12." }
& $Uv tool install --python 3.12 "fl-mcp @ https://github.com/Rtur2003/FL-MCP/archive/main.zip"
if ($LASTEXITCODE -ne 0) { throw "FL-MCP installation failed." }

$BridgeSource = Join-Path $PSScriptRoot "bridge\agent.py"
if (-not (Test-Path $BridgeSource)) {
    throw "Run this installer from the extracted FL-Studio-AI-Producer repository folder."
}
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item $BridgeSource (Join-Path $AppDir "agent.py") -Force

$ConfigPath = Join-Path $AppDir "config.json"
if (-not (Test-Path $ConfigPath)) {
    Copy-Item (Join-Path $PSScriptRoot "bridge\config.example.json") $ConfigPath
    Write-Host "Created $ConfigPath"
    Write-Host "Add a fine-grained GitHub token with Contents read/write access."
}

# Keep the token/config private to the current Windows account.
$Identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $AppDir /inheritance:r /grant:r "$($Identity):(OI)(CI)F" | Out-Null

$Launcher = Join-Path $AppDir "Start-Agent.cmd"
@"
@echo off
setlocal
set "UV=$Uv"
"%UV%" run --python 3.12 --with mcp --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py"
pause
"@ | Set-Content -Encoding ASCII $Launcher

Write-Host ""
Write-Host "Base installation complete." -ForegroundColor Green
Write-Host "Next, configure $ConfigPath."
Write-Host "Then run: uv tool run fl-mcp onboard --install-midi"
Write-Host "After FL-MCP is connected to FL Studio, start: $Launcher"
