$ErrorActionPreference = "Stop"
$Source = Join-Path $PSScriptRoot "device_FLMCP.py"
if (-not (Test-Path $Source)) { throw "Bundled FL Studio 21 controller not found: $Source" }

$Relative = "Image-Line\FL Studio\Settings\Hardware\FLMCP"
$Candidates = @()
foreach ($root in @($env:OneDrive, $env:OneDriveCommercial, $env:OneDriveConsumer, $env:USERPROFILE)) {
    if ($root) {
        $Candidates += (Join-Path $root ("Документы\" + $Relative))
        $Candidates += (Join-Path $root ("Documents\" + $Relative))
    }
}
$TargetDir = $Candidates | Where-Object { Test-Path (Join-Path $_ "device_FLMCP.py") } | Select-Object -First 1
if (-not $TargetDir) {
    throw "Could not find the installed FLMCP controller. Open FL Studio > Options > File settings and locate the User data folder; expected Settings\Hardware\FLMCP."
}
$Target = Join-Path $TargetDir "device_FLMCP.py"
$Backup = "$Target.backup-$(Get-Date -Format yyyyMMdd-HHmmss)"
Copy-Item $Target $Backup -Force
Copy-Item $Source $Target -Force
Write-Host "Installed FL Studio 21-compatible controller." -ForegroundColor Green
Write-Host "Backup: $Backup"
Write-Host "In FL Studio MIDI Settings, reselect another controller type, then select FL MCP again to reload the script."
