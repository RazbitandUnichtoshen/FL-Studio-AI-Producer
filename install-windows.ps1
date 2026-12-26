$ErrorActionPreference = "Stop"
$AppDir = Join-Path $env:APPDATA "FLStudioAIProducer"
$UvCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\uv\uv.exe"),
    (Join-Path $env:USERPROFILE ".local\bin\uv.exe")
)
$FlMcpCommit = "fc76f5b6bb1c9c0f4cc1833585c585b909c1489a"
$FlMcpSource = "fl-mcp[audio] @ https://github.com/Rtur2003/FL-MCP/archive/$FlMcpCommit.zip"
$UvDataDir = Join-Path $env:LOCALAPPDATA "FLStudioAIProducer\uv"
$env:UV_CACHE_DIR = Join-Path $UvDataDir "cache"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $UvDataDir "python"
$env:UV_PYTHON_BIN_DIR = Join-Path $UvDataDir "python-bin"
$env:UV_TOOL_DIR = Join-Path $UvDataDir "tools"
$env:UV_TOOL_BIN_DIR = Join-Path $UvDataDir "bin"

Write-Host "FL Studio AI Producer - Windows setup" -ForegroundColor Cyan
Write-Host "Uses uv-managed Python 3.12; no system Python installation."
Write-Host "Installs the existing FL-MCP bridge with CPU audio tools (no local AI model)."
$UvCommand = Get-Command uv -ErrorAction SilentlyContinue
if ($UvCommand -and $UvCommand.CommandType -eq "Application" -and $UvCommand.Source) { $Uv = $UvCommand.Source }
else { $Uv = $UvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $Uv) {
    $Installer = Join-Path $env:TEMP "uv-installer.ps1"
    Invoke-WebRequest "https://astral.sh/uv/install.ps1" -OutFile $Installer
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Installer
    if ($LASTEXITCODE -ne 0) { throw "uv bootstrap failed with exit code $LASTEXITCODE." }
    $Uv = $UvCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Uv) { throw "uv installation failed. Check the download error above, then rerun the installer." }
Write-Host "Using uv: $Uv"
Write-Host "Managed Python location: $env:UV_PYTHON_INSTALL_DIR"
& $Uv python install 3.12
if ($LASTEXITCODE -ne 0) { throw "Could not install managed Python 3.12. If Windows reports OS error 448, rerun this installer after closing it; this installer build should disable RedirectionGuard for the child process." }
$Python = (& $Uv python find 3.12).Trim()
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $Python)) { throw "uv reported Python 3.12 installed, but its interpreter could not be found." }
Write-Host "Python ready: $Python"
& $Uv tool install --python "$Python" $FlMcpSource
if ($LASTEXITCODE -ne 0) { throw "FL-MCP installation failed. Check the package download and dependency error above." }
$ToolBin = (& $Uv tool dir --bin).Trim()
$FlMcp = Join-Path $ToolBin "fl-mcp.exe"
if (-not (Test-Path $FlMcp)) { throw "FL-MCP was installed, but fl-mcp.exe was not found in $ToolBin. Check the uv tool installation." }

$BridgeSource = Join-Path $PSScriptRoot "bridge\agent.py"
$WindowsControlSource = Join-Path $PSScriptRoot "bridge\windows_control.py"
$GuiSource = Join-Path $PSScriptRoot "desktop\KitanAIStudio.ps1"
if (-not (Test-Path $BridgeSource)) { throw "Run this installer from the extracted FL-Studio-AI-Producer repository folder." }
if (-not (Test-Path $WindowsControlSource)) { throw "Windows control module is missing: $WindowsControlSource" }
if (-not (Test-Path $GuiSource)) { throw "Kitan AI Studio desktop shell is missing: $GuiSource" }
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item $BridgeSource (Join-Path $AppDir "agent.py") -Force
Copy-Item $WindowsControlSource (Join-Path $AppDir "windows_control.py") -Force
Copy-Item $GuiSource (Join-Path $AppDir "KitanAIStudio.ps1") -Force

$ConfigPath = Join-Path $AppDir "config.json"
if (-not (Test-Path $ConfigPath)) {
    Copy-Item (Join-Path $PSScriptRoot "bridge\config.example.json") $ConfigPath
    Write-Host "Created $ConfigPath"
    Write-Host "Add a fine-grained GitHub token with Contents read/write access to the private ChatGPT-Archive repository."
}
$Endpoint = "http://127.0.0.1:8765/mcp"
try {
    $ExistingConfig = Get-Content $ConfigPath -Raw | ConvertFrom-Json
    if ($ExistingConfig.mcp_endpoint) { $Endpoint = [string]$ExistingConfig.mcp_endpoint }
} catch {}
@{ uv = $Uv; python = $Python; flmcp = $FlMcp; mcp_endpoint = $Endpoint } |
    ConvertTo-Json | Set-Content -Path (Join-Path $AppDir "runtime.json") -Encoding UTF8

$Identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $AppDir /inheritance:r /grant:r "$($Identity):F" "$($Identity):(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Could not restrict the FL Studio AI Producer config folder permissions. The GitHub token may be exposed; fix the folder ACL before continuing." }

$Launcher = Join-Path $AppDir "Start-Agent.cmd"
@"
@echo off
setlocal
set "UV=$($Uv.Replace('"',''))"
set "UV_PYTHON=$($Python.Replace('"',''))"
"%UV%" run --python "%UV_PYTHON%" --with "mcp>=2.3,<3" --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py"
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
set "UV_PYTHON=$($Python.Replace('"',''))"
"%UV%" run --python "%UV_PYTHON%" --directory "%APPDATA%\FLStudioAIProducer" "%APPDATA%\FLStudioAIProducer\agent.py" --approve "%~1"
pause
"@ | Set-Content -Encoding ASCII $Approver

$PowerShellExe = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$GuiScript = Join-Path $AppDir "KitanAIStudio.ps1"
$DesktopPath = [Environment]::GetFolderPath("Desktop")
$Shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $DesktopPath "Kitan AI Studio.lnk"))
$Shortcut.TargetPath = $PowerShellExe
$Shortcut.Arguments = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -STA -File "' + $GuiScript + '"'
$Shortcut.WorkingDirectory = $AppDir
$Shortcut.Description = "Kitan AI Studio - FL Studio control center"
$Shortcut.Save()

Write-Host ""
Write-Host "Base installation complete." -ForegroundColor Green
Write-Host "Desktop shortcut created: Kitan AI Studio"
Write-Host "Configure $ConfigPath, then launch Kitan AI Studio from the desktop."
Write-Host "Close FL Studio, then run: $FlMcp onboard --install-midi"
Write-Host "Follow the MIDI setup instructions. Onboard starts the local HTTP MCP service."
Write-Host ('Then run: powershell -NoProfile -ExecutionPolicy Bypass -File "{0}\bridge\Install-FLController.ps1"' -f $PSScriptRoot)
Write-Host "For a reviewed draft_apply task, run: $Approver TASK_ID"
