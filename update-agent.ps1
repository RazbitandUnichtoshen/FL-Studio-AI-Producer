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
    throw "Сначала останови агента кнопкой «Остановить» в Kitan AI Studio, затем запусти обновление ещё раз."
}

$runtime = Get-Content $RuntimePath -Raw | ConvertFrom-Json
$Python = [string]$runtime.python
if (-not $Python -or -not (Test-Path $Python)) { throw "Managed Python 3.12 was not found in runtime.json." }

Write-Host "Скачиваю обновлённый агент..."
Invoke-WebRequest -Uri $AgentUrl -OutFile $TempPath -UseBasicParsing
$source = Get-Content $TempPath -Raw -Encoding UTF8
if ($source -notmatch 'def validate_approved_call' -or $source -notmatch 'elif operation == "approved_call"') {
    Remove-Item $TempPath -Force -ErrorAction SilentlyContinue
    throw "Полученный agent.py не содержит ожидаемых функций; установленная версия не изменена."
}

Write-Host "Проверяю синтаксис Python..."
& $Python -m py_compile $TempPath
if ($LASTEXITCODE -ne 0) {
    Remove-Item $TempPath -Force -ErrorAction SilentlyContinue
    throw "Проверка синтаксиса не пройдена; установленная версия не изменена."
}

$Backup = "$AgentPath.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
Copy-Item $AgentPath $Backup -Force
try {
    Move-Item $TempPath $AgentPath -Force
} catch {
    Copy-Item $Backup $AgentPath -Force
    throw
}

Write-Host "Агент обновлён." -ForegroundColor Green
Write-Host "Резервная копия: $Backup"
Write-Host "Теперь запусти агента снова в Kitan AI Studio. config.json и настройки FL-MCP не затронуты."
