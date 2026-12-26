param([string]$AppDir = (Join-Path $env:APPDATA "FLStudioAIProducer"))
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
$Runtime = Get-Content (Join-Path $AppDir "runtime.json") -Raw | ConvertFrom-Json
$Config = Join-Path $AppDir "config.json"
$PidFile = Join-Path $AppDir "agent.pid"
$OutLog = Join-Path $AppDir "agent-ui.log"
$ErrLog = Join-Path $AppDir "agent-ui-error.log"
if (-not (Test-Path $Runtime.uv) -or -not (Test-Path $Runtime.python)) { throw "Runtime missing. Run the installer again." }

[xml]$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml" Title="Kitan AI Studio" Height="680" Width="1000" MinHeight="580" MinWidth="820" WindowStartupLocation="CenterScreen" Background="#101117" Foreground="#E8EAF2" FontFamily="Segoe UI">
<Grid Margin="22"><Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/></Grid.RowDefinitions>
<DockPanel Grid.Row="0" Margin="0,0,0,18"><StackPanel><TextBlock Text="KITAN AI STUDIO" FontSize="27" FontWeight="SemiBold"/><TextBlock Text="FL Studio control center" Foreground="#8E93A8" Margin="1,4,0,0"/></StackPanel><Border DockPanel.Dock="Right" Background="#202231" CornerRadius="9" Padding="12,8" VerticalAlignment="Center"><StackPanel><TextBlock Text="LOCAL BRIDGE  •  FL STUDIO 21" FontSize="11" Foreground="#B6B9C9"/><CheckBox x:Name="RemotePowerShell" Content="Разрешить удалённый PowerShell" ToolTip="Даёт ChatGPT возможность запускать скрипты от имени текущего пользователя Windows. Включайте только для доверенной приватной очереди." FontSize="11" Foreground="#E8EAF2" Margin="0,7,0,0"/></StackPanel></Border></DockPanel>
<Grid Grid.Row="1" Margin="0,0,0,16"><Grid.ColumnDefinitions><ColumnDefinition/><ColumnDefinition/></Grid.ColumnDefinitions>
<Border Background="#1A1C27" BorderBrush="#303344" BorderThickness="1" CornerRadius="11" Padding="15" Margin="0,0,7,0"><StackPanel><TextBlock Text="LOCAL AGENT" FontSize="11" Foreground="#8E93A8"/><TextBlock x:Name="AgentStatus" Text="Проверка..." FontSize="20" FontWeight="SemiBold" Margin="0,7,0,0"/><TextBlock x:Name="QueueStatus" Text="Очередь: проверка..." Foreground="#B8BBCB" FontSize="12" Margin="0,7,0,0"/><TextBlock x:Name="ResultStatus" Text="Файл результата: —" Foreground="#8E93A8" FontSize="11" Margin="0,3,0,0"/></StackPanel></Border>
<Border Grid.Column="1" Background="#1A1C27" BorderBrush="#303344" BorderThickness="1" CornerRadius="11" Padding="15" Margin="7,0,0,0"><StackPanel><TextBlock Text="FL STUDIO / MCP" FontSize="11" Foreground="#8E93A8"/><TextBlock x:Name="McpStatus" Text="Проверка..." FontSize="20" FontWeight="SemiBold" Margin="0,7,0,0"/><TextBlock x:Name="Endpoint" Foreground="#8E93A8" FontSize="11" Margin="0,3,0,0"/></StackPanel></Border></Grid>
<Grid Grid.Row="2"><Grid.ColumnDefinitions><ColumnDefinition Width="260"/><ColumnDefinition Width="*"/></Grid.ColumnDefinitions>
<Border Background="#1A1C27" BorderBrush="#303344" BorderThickness="1" CornerRadius="11" Padding="15" Margin="0,0,7,0"><StackPanel><TextBlock Text="УПРАВЛЕНИЕ" FontSize="11" Foreground="#8E93A8" Margin="0,0,0,13"/>
<Button x:Name="Start" Content="Запустить агента" Height="40" Background="#7657D6" Foreground="White" BorderThickness="0" Margin="0,0,0,8"/>
<Button x:Name="Stop" Content="Остановить агента" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,16"/>
<Button x:Name="ApproveDraft" Content="Проверить и применить черновик" Height="42" Background="#7657D6" Foreground="White" BorderThickness="0" Margin="0,0,0,12"/>
<Button x:Name="ExportAudio" Content="Экспортировать дорожки для анализа" Height="40" Background="#7657D6" Foreground="White" BorderThickness="0" Margin="0,0,0,8"/><Button x:Name="AudioFolder" Content="Открыть экспортированные дорожки" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/><Button x:Name="Studio" Content="Открыть FL-MCP Studio" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/>
<Button x:Name="Settings" Content="Настройки подключения" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/>
<Button x:Name="Folder" Content="Папка приложения" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/>
<Button x:Name="Refresh" Content="Обновить статус" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/><TextBlock Text="УДАЛЁННАЯ ДИАГНОСТИКА" FontSize="10" Foreground="#8E93A8" Margin="0,10,0,7"/><Button x:Name="PcCheck" Content="Проверить Windows" Height="34" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,6"/><Button x:Name="FlCheck" Content="Проверить FL Studio" Height="34" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,6"/><Button x:Name="GetLogs" Content="Получить логи агента" Height="34" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,6"/><Button x:Name="PyCheck" Content="Версия Python" Height="34" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8"/><Button x:Name="OpenResult" Content="Открыть файл результата" Height="38" Background="#292C3A" Foreground="White" BorderBrush="#3A3D4D" Margin="0,0,0,8" IsEnabled="False"/>
<Border Background="#222432" CornerRadius="8" Padding="10"><TextBlock Text="Изменения сначала проходят через черновик. Применение требует отдельного подтверждения на этом ПК." TextWrapping="Wrap" FontSize="12" Foreground="#B5B8C8"/></Border></StackPanel></Border>
<Border Grid.Column="1" Background="#1A1C27" BorderBrush="#303344" BorderThickness="1" CornerRadius="11" Padding="15" Margin="7,0,0,0"><Grid><Grid.RowDefinitions><RowDefinition Height="Auto"/><RowDefinition Height="*"/></Grid.RowDefinitions><DockPanel Margin="0,0,0,9"><TextBlock Text="ЖУРНАЛ РАБОТЫ" FontSize="11" Foreground="#8E93A8"/><Button x:Name="Clear" Content="Очистить экран" DockPanel.Dock="Right" Padding="8,3" Background="#292C3A" Foreground="White"/></DockPanel><TextBox x:Name="Log" Grid.Row="1" IsReadOnly="True" AcceptsReturn="True" TextWrapping="Wrap" VerticalScrollBarVisibility="Auto" Background="#11131B" Foreground="#C9CDDA" BorderBrush="#303344" FontFamily="Consolas" FontSize="12" Padding="9"/></Grid></Border></Grid>
<DockPanel Grid.Row="3" Margin="2,13,2,0"><TextBlock Text="Kitan AI Studio" Foreground="#666B80" FontSize="11"/><TextBlock x:Name="Footer" Text="Локальный режим" Foreground="#85899B" FontSize="11" HorizontalAlignment="Right"/></DockPanel>
<TextBlock Grid.RowSpan="4" Text="KITAN" FontSize="96" FontWeight="Bold" Foreground="#08FFFFFF" HorizontalAlignment="Right" VerticalAlignment="Bottom" Margin="0,0,18,18" IsHitTestVisible="False"/>
</Grid></Window>
'@
$Window = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
$ui = @{}
foreach ($n in @("AgentStatus","QueueStatus","ResultStatus","McpStatus","Endpoint","Start","Stop","ExportAudio","AudioFolder","Studio","Settings","Folder","Refresh","OpenResult","Clear","Log","Footer","PcCheck","FlCheck","GetLogs","PyCheck","RemotePowerShell","ApproveDraft")) { $ui[$n] = $Window.FindName($n) }

$initialConfig = Get-Content $Config -Raw | ConvertFrom-Json
$ui.RemotePowerShell.IsChecked = [bool]$initialConfig.allow_remote_powershell
$ui.RemotePowerShell.Add_Click({
    $enable = [bool]$ui.RemotePowerShell.IsChecked
    if ($enable) {
        $answer = [System.Windows.MessageBox]::Show(
            "Разрешить ChatGPT запускать PowerShell-скрипты на этом компьютере от имени текущего пользователя? Скрипты смогут читать и изменять доступные этому пользователю файлы. Администраторские права автоматически не выдаются.",
            "Kitan AI Studio — удалённое управление", "YesNo", "Warning"
        )
        if ($answer -ne "Yes") { $ui.RemotePowerShell.IsChecked = $false; return }
    }
    try {
        $cfg = Get-Content $Config -Raw | ConvertFrom-Json
        $cfg | Add-Member -NotePropertyName allow_remote_powershell -NotePropertyValue $enable -Force
        [System.IO.File]::WriteAllText(
            $Config, ($cfg | ConvertTo-Json -Depth 20),
            [System.Text.UTF8Encoding]::new($false)
        )
        $ui.Footer.Text = if ($enable) { "Удалённый PowerShell включён" } else { "Удалённый PowerShell выключен" }
        if (Get-Agent) { $ui.Footer.Text += " • перезапусти агента для применения" }
        $ui.Log.AppendText([Environment]::NewLine + "[$(Get-Date -Format HH:mm:ss)] Remote PowerShell: $enable")
    } catch {
        $ui.RemotePowerShell.IsChecked = -not $enable
        [System.Windows.MessageBox]::Show($_.Exception.Message,"Kitan AI Studio") | Out-Null
    }
})

function Get-Agent {
    if (-not (Test-Path $PidFile)) { return $null }
    $id = 0
    if (-not [int]::TryParse((Get-Content $PidFile -Raw).Trim(),[ref]$id)) { return $null }
    try { $p = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction Stop; if ($p -and $p.ExecutablePath -and ([IO.Path]::GetFullPath($p.ExecutablePath) -ieq [IO.Path]::GetFullPath($Runtime.uv))) { return $p } } catch {}
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    return $null
}
function Get-Endpoint {
    try { $cfg=Get-Content $Config -Raw | ConvertFrom-Json; if ($cfg.mcp_endpoint) { return [string]$cfg.mcp_endpoint } } catch {}
    return [string]$Runtime.mcp_endpoint
}
function Test-Mcp {
    try { $u=[Uri](Get-Endpoint); $c=New-Object Net.Sockets.TcpClient; $a=$c.BeginConnect($u.Host,$u.Port,$null,$null); $ok=$a.AsyncWaitHandle.WaitOne(250); if ($ok -and $c.Connected) { $c.EndConnect($a); $c.Close(); return $true }; $c.Close() } catch {}
    return $false
}
function Refresh-UI {
    $p=Get-Agent
    if ($p) { $ui.AgentStatus.Text="Работает • PID $($p.ProcessId)"; $ui.Start.IsEnabled=$false; $ui.Stop.IsEnabled=$true } else { $ui.AgentStatus.Text="Остановлен"; $ui.Start.IsEnabled=$true; $ui.Stop.IsEnabled=$false }
    if (Test-Mcp) { $ui.McpStatus.Text="Порт открыт" } else { $ui.McpStatus.Text="Порт недоступен" }
    $ui.Endpoint.Text=Get-Endpoint
    $lines=@()
    foreach ($f in @($OutLog,$ErrLog)) { if (Test-Path $f) { $lines+=Get-Content $f -Encoding UTF8 -Tail 100 -ErrorAction SilentlyContinue } }
    $ui.Log.Text=$lines -join [Environment]::NewLine
    $ui.Log.ScrollToEnd()
}
$ui.Start.Add_Click({
    if (Get-Agent) { Refresh-UI; return }
    try { $env:PYTHONUNBUFFERED="1"; $agent=Join-Path $AppDir "agent.py"; $agentArguments='run --python "'+$Runtime.python+'" --with "mcp>=2.3,<3" --directory "'+$AppDir+'" "'+$agent+'"'; $p=Start-Process -FilePath $Runtime.uv -ArgumentList $agentArguments -WorkingDirectory $AppDir -WindowStyle Hidden -PassThru -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog; Set-Content $PidFile $p.Id -Encoding ASCII; Start-Sleep -Milliseconds 400; Refresh-UI } catch { [System.Windows.MessageBox]::Show($_.Exception.Message,"Kitan AI Studio") | Out-Null }
})
$ui.Stop.Add_Click({
    $p=Get-Agent
    if ($p) { $answer=[System.Windows.MessageBox]::Show("Остановить локального агента?","Kitan AI Studio","YesNo","Warning"); if ($answer -eq "Yes") { & "$env:SystemRoot\System32\taskkill.exe" /PID $p.ProcessId /T /F | Out-Null; Remove-Item $PidFile -Force -ErrorAction SilentlyContinue } }
    Refresh-UI
})
$ui.ExportAudio.Add_Click({ Submit-AudioExport })
$ui.AudioFolder.Add_Click({ Submit-WindowsAction "open_audio_exports" })
$ui.Studio.Add_Click({ if (Test-Path $Runtime.flmcp) { Start-Process -FilePath $Runtime.flmcp -ArgumentList "app --native" } else { [System.Windows.MessageBox]::Show("FL-MCP CLI не найден.","Kitan AI Studio") | Out-Null } })
$ui.Settings.Add_Click({ Start-Process notepad.exe -ArgumentList ('"'+$Config+'"') })
$ui.Folder.Add_Click({ Start-Process explorer.exe -ArgumentList ('"'+$AppDir+'"') })

function Update-Queue {
    $script:LatestResultUrl = $null
    $ui.OpenResult.IsEnabled = $false
    try {
        $cfg = Get-Content $Config -Raw | ConvertFrom-Json
        if (-not $cfg.github_token -or $cfg.github_token -like "PASTE_*") { throw "Token not configured" }
        $repo = [string]$cfg.repository
        $branch = [Uri]::EscapeDataString([string]$cfg.branch)
        $root = ([string]$cfg.queue_root).Trim("/")
        $headers = @{ Authorization = "Bearer $($cfg.github_token)"; Accept = "application/vnd.github+json"; "X-GitHub-Api-Version" = "2022-11-28"; "User-Agent" = "Kitan-AI-Studio" }
        $base = "https://api.github.com/repos/$repo/contents/$root"
        $pending = Invoke-RestMethod -Method Get -Uri "$base/tasks/pending?ref=$branch" -Headers $headers -TimeoutSec 5
        $pendingFiles = @($pending | Where-Object { $_.type -eq "file" -and $_.name -like "*.json" })
        $ui.QueueStatus.Text = "Ожидают: $($pendingFiles.Count)"
        try {
            $results = Invoke-RestMethod -Method Get -Uri "$base/results?ref=$branch" -Headers $headers -TimeoutSec 5
            $latest = @($results | Where-Object { $_.type -eq "file" -and $_.name -like "*.json" } | Sort-Object name -Descending | Select-Object -First 1)
            if ($latest.Count -gt 0) { $ui.ResultStatus.Text = "Файл результата: $($latest[0].name)"; $script:LatestResultUrl = [string]$latest[0].html_url; $ui.OpenResult.IsEnabled = [bool]$script:LatestResultUrl }
            else { $ui.ResultStatus.Text = "Файлы результатов: нет" }
        } catch { $ui.ResultStatus.Text = "Файлы результатов: недоступны" }
    } catch {
        if ($_.Exception.Message -like "*Token not configured*") { $ui.QueueStatus.Text = "Очередь: настрой токен"; $ui.ResultStatus.Text = "Файлы результатов: —" }
        else { $ui.QueueStatus.Text = "Очередь: ошибка GitHub"; $ui.ResultStatus.Text = "Проверь токен и доступ к приватному архиву" }
    }
}

function Submit-WindowsAction([string]$Action) {
    try {
        $cfg = Get-Content $Config -Raw | ConvertFrom-Json
        if (-not $cfg.github_token -or $cfg.github_token -like "PASTE_*") { throw "GitHub token is not configured." }
        $repo = [string]$cfg.repository
        $branch = [Uri]::EscapeDataString([string]$cfg.branch)
        $root = ([string]$cfg.queue_root).Trim("/")
        $taskId = "win-" + [Guid]::NewGuid().ToString("N").Substring(0,16)
        $task = @{ schema_version=1; task_id=$taskId; operation="windows_action"; action=$Action }
        $json = $task | ConvertTo-Json -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($json)
        $body = @{ message="Kitan AI Studio: request $Action"; content=[Convert]::ToBase64String($bytes); branch=[string]$cfg.branch } | ConvertTo-Json -Compress
        $headers = @{ Authorization="Bearer $($cfg.github_token)"; Accept="application/vnd.github+json"; "X-GitHub-Api-Version"="2022-11-28"; "User-Agent"="Kitan-AI-Studio" }
        $path = ([Uri]::EscapeDataString("$root/tasks/pending/$taskId.json") -replace "%2F","/")
        Invoke-RestMethod -Method Put -Uri "https://api.github.com/repos/$repo/contents/$path" -Headers $headers -Body $body -ContentType "application/json" -TimeoutSec 10 | Out-Null
        $ui.Footer.Text = "Задача отправлена: $taskId"
        $ui.Log.AppendText([Environment]::NewLine + "[$(Get-Date -Format HH:mm:ss)] Отправлена диагностика: $Action")
    } catch {
        [System.Windows.MessageBox]::Show($_.Exception.Message,"Kitan AI Studio") | Out-Null
    }
}
function Submit-AudioExport {
    try {
        $cfg = Get-Content $Config -Raw | ConvertFrom-Json
        if (-not $cfg.github_token -or $cfg.github_token -like "PASTE_*") { throw "GitHub token is not configured." }
        if (-not (Get-Agent)) { throw "Сначала запусти локального агента." }
        if (-not (Test-Mcp)) { throw "FL-MCP недоступен. Открой FL Studio и проверь подключение." }
        $repo = [string]$cfg.repository
        $branch = [Uri]::EscapeDataString([string]$cfg.branch)
        $root = ([string]$cfg.queue_root).Trim("/")
        $taskId = "audio-export-" + [Guid]::NewGuid().ToString("N").Substring(0,16)
        $task = @{ schema_version=1; task_id=$taskId; operation="audio_export" }
        $bytes = [Text.Encoding]::UTF8.GetBytes(($task | ConvertTo-Json -Compress))
        $body = @{ message="Kitan AI Studio: export mixer stems"; content=[Convert]::ToBase64String($bytes); branch=[string]$cfg.branch } | ConvertTo-Json -Compress
        $headers = @{ Authorization="Bearer $($cfg.github_token)"; Accept="application/vnd.github+json"; "X-GitHub-Api-Version"="2022-11-28"; "User-Agent"="Kitan-AI-Studio" }
        $path = ([Uri]::EscapeDataString("$root/tasks/pending/$taskId.json") -replace "%2F","/")
        Invoke-RestMethod -Method Put -Uri "https://api.github.com/repos/$repo/contents/$path" -Headers $headers -Body $body -ContentType "application/json" -TimeoutSec 10 | Out-Null
        $ui.Footer.Text = "Экспорт дорожек поставлен в очередь: $taskId"
        $ui.Log.AppendText([Environment]::NewLine + "[$(Get-Date -Format HH:mm:ss)] Запрошен экспорт дорожек: $taskId")
    } catch {
        [System.Windows.MessageBox]::Show($_.Exception.Message,"Kitan AI Studio") | Out-Null
    }
}
function Approve-MidiDraft {
    try {
        $cfg = Get-Content $Config -Raw | ConvertFrom-Json
        if (-not $cfg.github_token -or $cfg.github_token -like "PASTE_*") { throw "GitHub token is not configured." }
        if (-not (Get-Agent)) { throw "Сначала запусти локального агента." }
        if (-not (Test-Mcp)) { throw "FL-MCP недоступен. Открой FL Studio и FL-MCP Studio." }

        $repo = [string]$cfg.repository
        $branch = [Uri]::EscapeDataString([string]$cfg.branch)
        $root = ([string]$cfg.queue_root).Trim("/")
        $headers = @{ Authorization = "Bearer $($cfg.github_token)"; Accept = "application/vnd.github+json"; "X-GitHub-Api-Version" = "2022-11-28"; "User-Agent" = "Kitan-AI-Studio" }
        $base = "https://api.github.com/repos/$repo/contents/$root"

        # Inspect the live FL-MCP draft first. Do not infer it from old tasks.
        $reviewId = "kitan-draft-review-" + [Guid]::NewGuid().ToString("N").Substring(0,12)
        $reviewTask = @{ schema_version=1; task_id=$reviewId; operation="draft_review" }
        $reviewBytes = [Text.Encoding]::UTF8.GetBytes(($reviewTask | ConvertTo-Json -Compress))
        $reviewBody = @{ message="Kitan AI Studio: inspect current draft"; content=[Convert]::ToBase64String($reviewBytes); branch=[string]$cfg.branch } | ConvertTo-Json -Compress
        $reviewPath = ([Uri]::EscapeDataString("$root/tasks/pending/$reviewId.json") -replace "%2F","/")
        Invoke-RestMethod -Method Put -Uri "https://api.github.com/repos/$repo/contents/$reviewPath" -Headers $headers -Body $reviewBody -ContentType "application/json" -TimeoutSec 15 | Out-Null
        $ui.Footer.Text = "Проверяю текущий черновик FL-MCP…"
        $reviewResult = $null
        for ($i=0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 2
            try {
                $reviewFile = Invoke-RestMethod -Method Get -Uri "$base/results/$reviewId.json?ref=$branch" -Headers $headers -TimeoutSec 5
                $reviewJson = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String(($reviewFile.content -replace '\s','')))
                $reviewResult = $reviewJson | ConvertFrom-Json
                break
            } catch {}
        }
        if (-not $reviewResult) { throw "FL-MCP не вернул проверку за 60 секунд. Ничего не применено." }
        if ($reviewResult.status -ne "completed" -or $reviewResult.result.isError) { throw "Не удалось проверить черновик. Ничего не применено." }
        $draft = ([string]$reviewResult.result.content[0].text) | ConvertFrom-Json
        $staged = @($draft.pending)
        if ($staged.Count -eq 0) { throw "В FL-MCP сейчас нет подготовленных изменений. Ничего не применено." }

        $descriptions = @()
        foreach ($item in $staged) {
            $call = [string]$item.call
            if ($call -match 'fl_steps\s+channel=(\d+)\s+grid=([^\s]+)') {
                $channel = [int]$Matches[1]
                $grid = [string]$Matches[2]
                $channelName = switch ($channel) { 0 { "Kick" } 1 { "Clap" } 2 { "HiHat" } 3 { "Snare" } default { "Канал $channel" } }
                $descriptions += "$channelName • шаги: $grid"
            } else { $descriptions += $call }
        }
        $summary = ($descriptions -join [Environment]::NewLine)
        $message = "FL-MCP проверил текущий черновик. Будут применены только эти изменения:" + [Environment]::NewLine + [Environment]::NewLine + $summary + [Environment]::NewLine + [Environment]::NewLine + "Операций: $($staged.Count)" + [Environment]::NewLine + [Environment]::NewLine + "Создать undo checkpoint и применить их в открытом проекте FL Studio?"
        $answer = [System.Windows.MessageBox]::Show($message,"Kitan AI Studio — проверка черновика","YesNo","Warning")
        if ($answer -ne "Yes") { $ui.Footer.Text = "Применение отменено пользователем"; return }

        $taskId = "kitan-draft-apply-" + [Guid]::NewGuid().ToString("N").Substring(0,12)
        $task = @{ schema_version=1; task_id=$taskId; operation="draft_apply" }
        $bytes = [Text.Encoding]::UTF8.GetBytes(($task | ConvertTo-Json -Compress))
        $body = @{ message="Kitan AI Studio: approve reviewed draft"; content=[Convert]::ToBase64String($bytes); branch=[string]$cfg.branch } | ConvertTo-Json -Compress
        $path = ([Uri]::EscapeDataString("$root/tasks/pending/$taskId.json") -replace "%2F","/")
        Invoke-RestMethod -Method Put -Uri "https://api.github.com/repos/$repo/contents/$path" -Headers $headers -Body $body -ContentType "application/json" -TimeoutSec 15 | Out-Null

        $agent = Join-Path $AppDir "agent.py"
        $approvalOutput = (& $Runtime.uv run --python $Runtime.python --with "mcp>=2.3,<3" --directory $AppDir $agent --approve $taskId 2>&1 | Out-String)
        if ($LASTEXITCODE -ne 0) { throw "Локальное подтверждение не создано: $approvalOutput. Без него задача не применится." }
        $ui.Footer.Text = "Подтверждение создано • ожидаю применение"
        $ui.Log.AppendText([Environment]::NewLine + "[$(Get-Date -Format HH:mm:ss)] Подтверждён проверенный черновик: $taskId; операций: $($staged.Count)")
        [System.Windows.MessageBox]::Show("Проверенный черновик отправлен агенту. В FL Studio применятся только показанные выше изменения. Результат появится в журнале.","Kitan AI Studio") | Out-Null
    } catch {
        [System.Windows.MessageBox]::Show($_.Exception.Message,"Kitan AI Studio") | Out-Null
        $ui.Footer.Text = "Применение не запущено: ошибка проверки"
    }
}
$ui.ApproveDraft.Add_Click({ Approve-MidiDraft })
$ui.PcCheck.Add_Click({ Submit-WindowsAction "system_status" })
$ui.FlCheck.Add_Click({ Submit-WindowsAction "flstudio_process" })
$ui.GetLogs.Add_Click({ Submit-WindowsAction "agent_logs" })
$ui.PyCheck.Add_Click({ Submit-WindowsAction "python_version" })
$ui.Refresh.Add_Click({ Refresh-UI; Update-Queue; $ui.Footer.Text="Обновлено: $(Get-Date -Format HH:mm:ss)" })
$ui.OpenResult.Add_Click({ if ($script:LatestResultUrl) { Start-Process $script:LatestResultUrl } })
$ui.Clear.Add_Click({ $ui.Log.Clear() })
$timer=New-Object Windows.Threading.DispatcherTimer
$timer.Interval=[TimeSpan]::FromSeconds(2)
$script:NextQueuePoll = Get-Date
$timer.Add_Tick({ Refresh-UI; if ((Get-Date) -ge $script:NextQueuePoll) { Update-Queue; $script:NextQueuePoll = (Get-Date).AddSeconds(20) } })
$timer.Start()
Refresh-UI
Update-Queue
$script:NextQueuePoll = (Get-Date).AddSeconds(20)
$null=$Window.ShowDialog()
$timer.Stop()
