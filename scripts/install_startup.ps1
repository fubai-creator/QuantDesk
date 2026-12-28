# QuantDesk V3.9 - install/refresh Windows logon auto-start for the fixed-domain stack.
# Copies the runtime scripts to the ASCII Public folder and registers a hidden logon task
# (falling back to a Startup-folder shortcut when Task Scheduler is unavailable/denied).
# Idempotent. Run: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_startup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pub = Join-Path $env:PUBLIC "QuantDesk"
$taskName = "QuantDesk Named Tunnel Stack"
if (-not (Test-Path -LiteralPath $pub)) { throw "找不到 $pub；请先运行 start-quantdesk-remote.cmd 初始化公网实例。" }
New-Item -ItemType Directory -Force -Path $pub | Out-Null
# Runtime copies in the pure-ASCII Public folder (independent of the Chinese project path).
Copy-Item -LiteralPath (Join-Path $root "scripts\start_named_stack.ps1") -Destination (Join-Path $pub "start_named_stack.ps1") -Force
Copy-Item -LiteralPath (Join-Path $root "scripts\watch_backend.ps1") -Destination (Join-Path $pub "watch_backend.ps1") -Force
$startScript = Join-Path $pub "start_named_stack.ps1"
Write-Host "[COPY] 已部署启动脚本: $startScript"
Write-Host "[COPY] 已部署看门狗脚本: $(Join-Path $pub 'watch_backend.ps1')"

$taskCmd = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\Users\Public\QuantDesk\start_named_stack.ps1"'
$taskOk = $false
try {
  $out = & schtasks.exe /Create /TN $taskName /TR $taskCmd /SC ONLOGON /RL LIMITED /F 2>&1 | Out-String
  Write-Host ("[TASK] " + ($out.Trim() -replace "`r?`n", " | "))
  if ($LASTEXITCODE -eq 0) { $taskOk = $true }
} catch { Write-Host ("[TASK] schtasks failed: " + $_.Exception.Message) }

if (-not $taskOk) {
  # Fallback: shortcut in the current user's Startup folder (no admin required).
  try {
    $startupDir = [Environment]::GetFolderPath("Startup")
    New-Item -ItemType Directory -Force -Path $startupDir | Out-Null
    $lnk = Join-Path $startupDir "QuantDesk Named Tunnel.lnk"
    $ws = New-Object -ComObject WScript.Shell
    $sc = $ws.CreateShortcut($lnk)
    $sc.TargetPath = "powershell.exe"
    $sc.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\Users\Public\QuantDesk\start_named_stack.ps1"'
    $sc.WorkingDirectory = $pub
    $sc.WindowStyle = 7
    $sc.Description = "QuantDesk V3.9 fixed-domain stack (backend + Named Tunnel + watchdog)"
    $sc.Save()
    Write-Host "[OK] 已创建启动文件夹快捷方式: $lnk"
    $taskOk = $true
  } catch {
    Write-Host ("[FAIL] 无法创建计划任务或启动快捷方式: " + $_.Exception.Message)
    exit 1
  }
} else {
  Write-Host "[OK] 已注册登录时计划任务: $taskName（当前用户登录后隐藏运行）"
  # Remove a previously-created fallback shortcut to avoid duplicate triggers (mutex makes duplicates harmless anyway).
  try {
    $old = Join-Path ([Environment]::GetFolderPath("Startup")) "QuantDesk Named Tunnel.lnk"
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force; Write-Host "[CLEAN] 已移除旧的启动文件夹快捷方式" }
  } catch { }
}
# Summary
Write-Host ""
Write-Host "===== 开机自启配置完成 =====" -ForegroundColor Cyan
Write-Host "触发方式 : Windows 用户登录时自动运行（隐藏窗口）"
Write-Host "执行脚本 : $startScript"
Write-Host "守护对象 : QuantDesk 后端(8765) + Cloudflare Named Tunnel(quantdesk → https://quantai.dpdns.org) + 看门狗"
Write-Host "日志     : C:\Users\Public\QuantDesk\data\quant\logs\startup.log"
Write-Host "固定网址 : https://quantai.dpdns.org"
Write-Host "手动测试 : powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_named_stack.ps1"
Write-Host "卸载自启 : schtasks /Delete /TN `"$taskName`" /F （或删除启动文件夹快捷方式）"
