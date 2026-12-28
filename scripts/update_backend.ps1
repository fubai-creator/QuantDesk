# QuantDesk V3.8.1 - update ONLY the deployed backend EXE and KEEP the current public URL.
#
# Why: a Cloudflare Quick Tunnel URL stays valid as long as the cloudflared process lives.
# Previously the remote launcher restarted both backend + tunnel on every deploy, which changed
# the URL and forced every phone to reconnect. This script stops/copies/starts only QuantDesk.exe
# and leaves cloudflared untouched. It also starts a small watchdog that restarts the backend if
# it crashes (again without touching the tunnel).
#
# Usage (from repo root):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\update_backend.ps1 -NoToken
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\update_backend.ps1 -UseToken
#
# -NoToken : temporarily disable the shared access-token layer (accounts/sessions still required
#           ; self-registration should be off via the admin console). Persisted in
#            data\quant\no_access_token.flag so start_remote.ps1 also honours it.
# -UseToken: remove the flag and require access_token.txt again.
# -SkipCopy: only restart the existing EXE (no copy from dist).
# The public URL and the tunnel are NOT touched. If cloudflared is already dead, this script will
# warn; run start-quantdesk-remote.cmd to create a new tunnel (new URL).
param(
  [switch]$NoToken,
  [switch]$UseToken,
  [switch]$SkipCopy,
  [int]$Port = 8765
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pub = Join-Path $env:PUBLIC "QuantDesk"
$src = Join-Path $root "dist\QuantDesk.exe"
$exe = Join-Path $pub "QuantDesk.exe"
$dataDir = Join-Path $pub "data\quant"
$logDir = Join-Path $dataDir "logs"
$flag = Join-Path $dataDir "no_access_token.flag"
$urlFile = Join-Path $dataDir "remote_url.txt"
$tokenFile = Join-Path $pub "access_token.txt"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
if (-not (Test-Path -LiteralPath $exe)) { throw "找不到 $exe；请先运行 start-quantdesk-remote.cmd 初始化公网实例。" }
if ($NoToken) { Set-Content -LiteralPath $flag -Value ("access token temporarily disabled " + (Get-Date -Format "s")) -Encoding ASCII; Write-Host "[MODE] 访问口令层：临时关闭（仍强制账号登录）" }
elseif ($UseToken) { Remove-Item -LiteralPath $flag -ErrorAction SilentlyContinue; Write-Host "[MODE] 访问口令层：启用" }
$noToken = Test-Path -LiteralPath $flag
$url = ""
if (Test-Path -LiteralPath $urlFile) { $url = (Get-Content -LiteralPath $urlFile -Raw).Trim() }
$cf = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "cloudflared.exe" -and ($_.CommandLine -match ("--url\s+http://127\.0\.0\.1:" + $Port) -or $_.CommandLine -match "cloudflared-named\.yml") } | Select-Object -First 1
if (-not $cf) { Write-Host "[WARN] cloudflared 隧道进程不在运行：旧公网地址会失效。更新完成后请运行 start-quantdesk-remote.cmd（会生成新地址）。" -ForegroundColor Yellow }
else { Write-Host ("[TUNNEL] 保留现有隧道 PID=" + $cf.ProcessId + "；URL 不变：" + $url) }

if (-not $SkipCopy) {
  if (-not (Test-Path -LiteralPath $src)) { throw "找不到 $src；请先运行 scripts\build_exe.ps1" }
  $tmp = Join-Path $pub "QuantDesk.update.exe"
  Copy-Item -LiteralPath $src -Destination $tmp -Force
  Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "QuantDesk.exe" } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch { } }
  Start-Sleep -Milliseconds 900
  Move-Item -LiteralPath $tmp -Destination $exe -Force
  Write-Host "[OK] 后端 EXE 已更新（仅替换 QuantDesk.exe，未触碰 cloudflared）"
}
else {
  Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "QuantDesk.exe" } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch { } }
  Start-Sleep -Milliseconds 900
}

if ($noToken) { Remove-Item Env:QUANTDESK_ACCESS_TOKEN -ErrorAction SilentlyContinue }
else {
  $tok = (Get-Content -LiteralPath $tokenFile -Raw).Trim()
  if ($tok.Length -lt 16) { throw "access_token.txt 缺失或过短：无法启用口令层（可改用 -NoToken）" }
  $env:QUANTDESK_ACCESS_TOKEN = $tok
}
Remove-Item Env:QUANTDESK_DATA_DIR -ErrorAction SilentlyContinue
$out = Join-Path $logDir "remote-server.out.log"
$err = Join-Path $logDir "remote-server.err.log"
Start-Process -FilePath $exe -ArgumentList "--no-browser", "--port", $Port -WorkingDirectory $pub -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden | Out-Null
$headers = if ($noToken) { @{} } else { @{ Authorization = "Bearer " + $env:QUANTDESK_ACCESS_TOKEN } }
$ready = $false
$h = $null
for ($i = 0; $i -lt 45; $i++) {
  Start-Sleep -Milliseconds 700
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -Headers $headers -TimeoutSec 2; if ($h.ok) { $ready = $true; break } } catch { }
}
if (-not $ready) {
  Write-Host "[FAIL] 后端未就绪，日志：$err" -ForegroundColor Red
  if (Test-Path $err) { Get-Content -LiteralPath $err -Tail 20 | Write-Host }
  exit 1
}
Write-Host ("[OK] 后端就绪：version=" + $h.version + " schema=" + $h.db.schema + " market_loaded=" + $h.market_loaded + " token_required=" + (-not $noToken))
if ($url) {
  $edge = $false
  for ($i = 0; $i -lt 8; $i++) {
    try { $ph = Invoke-RestMethod -Uri "$url/api/health" -Headers $headers -TimeoutSec 4; if ($ph.ok) { $edge = $true; break } } catch { Start-Sleep -Milliseconds 900 }
  }
  Write-Host ("[URL] " + $url + " （公网可达=" + $edge + "；地址未变）")
}
$watch = Join-Path $PSScriptRoot "watch_backend.ps1"
if (Test-Path -LiteralPath $watch) {
  Get-CimInstance Win32_Process | Where-Object { $_.Name -match "powershell|pwsh" -and $_.CommandLine -match "watch_backend\.ps1" } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch { } }
  Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $watch -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir "watchdog.out.log") -RedirectStandardError (Join-Path $logDir "watchdog.err.log") | Out-Null
  Write-Host "[OK] 已启动后端看门狗（仅在后端掉线时重启后端，不重启隧道/不改地址）"
}
Write-Host "[TIP] 以后改版只需：scripts\update_backend.ps1 -NoToken（或 -UseToken）；不要运行 start-quantdesk-remote.cmd，除非隧道已断。"
