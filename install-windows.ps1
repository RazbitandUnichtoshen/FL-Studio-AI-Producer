$ErrorActionPreference = "Stop"
$AppDir = Join-Path $env:APPDATA "FLStudioAIProducer"
$UvCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\uv\uv.exe"),
    (Join-Path $env:USERPROFILE ".local\bin\uv.exe")
)
$FlMcpSource = "fl-mcp[audio] @ https://github.com/Rtur2003/FL-MCP/archive/main.zip"

Write-Host "FL Studio AI Producer - Windows setup" -ForegroundColor Cyan
Write-Host "Uses uv-managed Python 3.12; no system Python installation."
Write-Host "Installs the existing FL-MCP bridge with CPU audio tools (no local AI model)."
Write-Host "Uses the Windows certificate store for secure downloads."

# Use Windows native certificate validation, including trusted certificates
# installed by enterprise networks or local security software.
$env:UV_SYSTEM_CERTS = "true"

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
    if ($LASTEXITCODE -ne 0) { throw "uv bootstrap failed with exit code $LASTEXITCODE." }
    $Uv = $UvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Uv) { throw "uv installation failed. Reopen PowerShell and run this installer again." }

& $Uv python install 3.12
if ($LASTEXITCODE -ne 0) { throw "Could not install managed Python 3.12." }

& $Uv tool install --python 3.12 $FlMcpSource
if ($LASTEXITCODE -ne 0) { throw "FL-MCP installation failed." }

$ToolBin = (& $Uv tool dir --bin).Trim()
$FlMcp = Join-Path $ToolBin "fl-mcp.exe"
if (-not (Test-Path $FlMcp)) {
    throw "FL-MCP was installed, but fl-mcp.exe was not found in $ToolBin. Check the uv tool installation."
}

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
    Write-Host "Add a fine-grained GitHub token with Contents read/write access to the private ChatGPT-Archive repository."
}

# Keep the token/config private to the current Windows account.
$Identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $AppDir /inheritance:r /grant:r "$($Identity):(OI)(CI)F" | Out-Null

$Launcher = Join-Path $AppDir "Start-Agent.cmd"
@"
@echo off
setlocal
set "UV=$($Uv.Replace('"',''))"
set "UV_SYSTEM_CERTS=true"
"%UV%" run --python 3.12 --with "mcp>=2.3,<3" --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py"
pause
"@ | Set-Content -Encoding ASCII $Launcher

$Approver = Join-Path $AppDir "Approve-Draft.cmd"
@"
@echo off
setlocal
if "%~1"=="" (
  echo Usage: Approve-Draft.cmd TASK_ID
  echo Review the staged changes in FL-MCP Studio before approving.
  pause
  exit /b 2
)
set "UV=$($Uv.Replace('"',''))"
"%UV%" run --python 3.12 --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py" --approve "%~1"
pause
"@ | Set-Content -Encoding ASCII $Approver

Write-Host ""
Write-Host "Base installation complete." -ForegroundColor Green
Write-Host "Next, configure $ConfigPath."
Write-Host "Close FL Studio, then run: $FlMcp onboard --install-midi"
Write-Host "Follow the MIDI setup instructions. Onboard starts the local HTTP MCP service."
Write-Host "After FL-MCP is connected to FL Studio, start: $Launcher"
Write-Host "For a reviewed draft_apply task, run: $Approver TASK_ID"
