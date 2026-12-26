$ErrorActionPreference = "Stop"

$AppDir = Join-Path $env:APPDATA "FLStudioAIProducer"
$AgentPath = Join-Path $AppDir "agent.py"
$TempPath = Join-Path $AppDir "agent.py.update"
$RuntimePath = Join-Path $AppDir "runtime.json"
$AgentUrl = "https://raw.githubusercontent.com/RazbitandUnichtoshen/FL-Studio-AI-Producer/main/bridge/agent.py"

if (-not (Test-Path $AppDir)) { throw "Kitan AI Studio is not installed: $AppDir" }
if (-not (Test-Path $RuntimePath)) { throw "Runtime settings not found: $RuntimePath" }
if (-not (Test-Path $AgentPath)) { throw "Installed agent not found: $AgentPath" }

$running = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and $_.CommandLine -match 'FLStudioAIProducer[\\/]agent\.py' }
if ($running) {
    throw "Stop the agent in Kitan AI Studio, then run this updater again."
}

$runtime = Get-Content $RuntimePath -Raw | ConvertFrom-Json
$Python = [string]$runtime.python
if (-not $Python -or -not (Test-Path $Python)) { throw "Managed Python 3.12 was not found in runtime.json." }

Write-Host "Downloading the updated agent..."
Invoke-WebRequest -Uri $AgentUrl -OutFile $TempPath -UseBasicParsing
$source = Get-Content $TempPath -Raw -Encoding UTF8
if ($source -notmatch 'def validate_approved_call' -or $source -notmatch 'def validate_project_template' -or $source -notmatch 'elif operation == "approved_call"' -or $source -notmatch '"draft_end": \{"action": "draft", "value": 0\}') {
    Remove-Item $TempPath -Force -ErrorAction SilentlyContinue
    throw "The downloaded agent.py is missing required functions. The installed version was not changed."
}

Write-Host "Checking Python syntax..."
& $Python -m py_compile $TempPath
if ($LASTEXITCODE -ne 0) {
    Remove-Item $TempPath -Force -ErrorAction SilentlyContinue
    throw "Python syntax check failed. The installed version was not changed."
}

$Backup = "$AgentPath.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
Copy-Item $AgentPath $Backup -Force
try {
    Move-Item $TempPath $AgentPath -Force
} catch {
    Copy-Item $Backup $AgentPath -Force
    throw
}

Write-Host "Agent updated successfully." -ForegroundColor Green
Write-Host "Backup: $Backup"
Write-Host "Start the agent again in Kitan AI Studio. config.json and FL-MCP settings were not changed."
