# QuantDesk V3.9 - switch from the temporary Cloudflare Quick Tunnel to a permanent
# Cloudflare Named Tunnel on your own domain (e.g. https://quantai.dpdns.org).
#
# PREREQUISITES (one-time, done by the user in the browser):
#   1) The domain (e.g. quantai.dpdns.org) is added to a free Cloudflare account and its
#      DigitalPlat (or registrar) NS records point to the two Cloudflare nameservers.
#   2) Cloudflare shows the zone as "Active".
#   3) You can log in to that Cloudflare account on this PC (browser opens once below).
#
# What this script does:
#   * cloudflared tunnel login (one browser authorization, chooses the zone)
#   * creates/reuses a named tunnel "quantdesk", copies its credentials to an ASCII path
#   * writes cloudflared-named.yml (hostname -> http://127.0.0.1:8765)
#   * creates the DNS CNAME (cloudflared tunnel route dns) for the hostname
#   * stops the quick-tunnel/monitor and starts the named tunnel
#   * updates remote_url.txt / remote_provider.txt and verifies https://<hostname>/api/health
#   * the backend watchdog (watch_backend.ps1) now also restarts the named tunnel if it dies
#     (fixed URL), and update_backend.ps1 keeps the URL when updating the backend.
#
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_named_tunnel.ps1
#   ... -Hostname quantai.dpdns.org -TunnelName quantdesk -Port 8765 -SkipLogin
param(
  [string]$Hostname = "quantai.dpdns.org",
  [string]$TunnelName = "quantdesk",
  [int]$Port = 8765,
  [switch]$SkipLogin
)
$ErrorActionPreference = "Stop"
$pub = Join-Path $env:PUBLIC "QuantDesk"
$dataDir = Join-Path $pub "data\quant"
$logDir = Join-Path $dataDir "logs"
$cf = Join-Path $pub "cloudflared.exe"
$namedCfg = Join-Path $pub "cloudflared-named.yml"
$cfHome = Join-Path $env:USERPROFILE ".cloudflared"
$cert = Join-Path $cfHome "cert.pem"
$urlFile = Join-Path $dataDir "remote_url.txt"
$providerFile = Join-Path $dataDir "remote_provider.txt"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
if (-not (Test-Path -LiteralPath $cf)) { throw "找不到 $cf；请先运行 start-quantdesk-remote.cmd 初始化 Public 目录。" }

# 1) Backend must be running (local health works with or without access token).
$backendOk = $false
try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 4; if ($h.ok) { $backendOk = $true; Write-Host ("[OK] 本机后端在线：version=" + $h.version + " schema=" + $h.db.schema) } } catch { }
if (-not $backendOk) { throw "本机后端未在 $Port 端口就绪。请先运行 scripts\update_backend.ps1 -NoToken（或 -UseToken）启动后端，再重新运行本脚本。" }

# 2) Cloudflare login (one-time; writes cert.pem and lets you pick the zone).
if (-not (Test-Path -LiteralPath $cert)) {
  if ($SkipLogin) { throw "未找到 Cloudflare 授权证书 $cert。请先直接运行：`"$cf`" tunnel login 并在浏览器选择域 $Hostname 所属 zone，然后重跑本脚本。" }
  Write-Host "[LOGIN] 即将打开 Cloudflare 登录页：请登录账号 → 选择域 $Hostname 所属的 zone → 点击 Authorize。" -ForegroundColor Cyan
  Write-Host "        如果浏览器没有自动弹出，请复制终端里的链接到浏览器打开。" -ForegroundColor Cyan
  & $cf tunnel login
  if (-not (Test-Path -LiteralPath $cert)) { throw "Cloudflare 授权未完成（未生成 $cert）。请重试或在浏览器完成授权。" }
  Write-Host "[OK] Cloudflare 授权证书已生成：$cert"
}

# 3) Create or reuse the named tunnel.
$tunnels = @()
try {
  $listRaw = & $cf tunnel list --output json 2>$null
  if ($listRaw) { $tunnels = @($listRaw | ConvertFrom-Json) }
} catch { $tunnels = @() }
$existing = $tunnels | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
if ($existing) {
  $tunnelId = [string]$existing.id
  Write-Host "[TUNNEL] 复用已有隧道 $TunnelName ($tunnelId)"
} else {
  Write-Host "[TUNNEL] 正在创建命名隧道 $TunnelName ..."
  $createdRaw = & $cf tunnel create --output json $TunnelName 2>&1
  $created = $null
  try { $created = ($createdRaw | Out-String | ConvertFrom-Json) } catch { }
  if (-not $created -or -not $created.id) {
    $retry = & $cf tunnel list --output json 2>$null | ConvertFrom-Json
    $existing = @($retry) | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
    if ($existing) { $tunnelId = [string]$existing.id } else { throw ("创建隧道失败：" + ($createdRaw | Out-String)) }
  } else { $tunnelId = [string]$created.id }
  Write-Host "[OK] 已创建隧道 $TunnelName ($tunnelId)"
}
$credSrc = Join-Path $cfHome "$tunnelId.json"
if (-not (Test-Path -LiteralPath $credSrc)) { throw "找不到隧道凭据 $credSrc（请确认 cloudflared tunnel create 成功）。" }
$credDst = Join-Path $pub "cloudflared-named.json"
Copy-Item -LiteralPath $credSrc -Destination $credDst -Force

# 4) Config (ASCII path for credentials, ingress to local backend).
$credYaml = ($credDst -replace "\\", "/")
$cfgText = @(
  "tunnel: $tunnelId",
  "credentials-file: $credYaml",
  "ingress:",
  "  - hostname: $Hostname",
  "    service: http://127.0.0.1:$Port",
  "  - service: http_status:404"
) -join "`n"
Set-Content -LiteralPath $namedCfg -Value $cfgText -Encoding ASCII
Write-Host "[OK] 已写入配置 $namedCfg"

# 5) DNS route (creates/overwrites CNAME for the hostname; zone must be active on Cloudflare).
Write-Host "[DNS] 绑定 $Hostname -> $TunnelName ..."
# cloudflared writes its INFO logs to stderr; with ErrorActionPreference=Stop PowerShell 5.1 would
# treat a successful "Added CNAME ..." line as a terminating error. Temporarily relax it.
$dnsEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$dnsOut = & $cf tunnel route dns -f $TunnelName $Hostname 2>&1
$ErrorActionPreference = $dnsEap
$dnsOut | ForEach-Object { Write-Host ("  " + $_) }

# 6) Stop old quick tunnel + its monitor (do not touch the backend or the watchdog).
$old = Get-CimInstance Win32_Process | Where-Object {
  ($_.Name -eq "cloudflared.exe" -and ($_.CommandLine -match ("--url\s+http://127\.0\.0\.1:" + $Port) -or $_.CommandLine -match "cloudflared-named\.yml")) -or
  ($_.Name -match "powershell|pwsh" -and $_.CommandLine -match "start_remote\.ps1") -or
  ($_.Name -eq "cmd.exe" -and $_.CommandLine -match "start-quantdesk-remote")
}
foreach ($p in $old) { try { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; Write-Host ("[STOP] " + $p.Name + " PID=" + $p.ProcessId) } catch { } }
Start-Sleep -Milliseconds 900

# 7) Start named tunnel in the background.
$tout = Join-Path $logDir "named-tunnel.out.log"
$terr = Join-Path $logDir "named-tunnel.err.log"
$tp = Start-Process -FilePath $cf -ArgumentList "tunnel", "--config", $namedCfg, "run", $TunnelName -WorkingDirectory $pub -RedirectStandardOutput $tout -RedirectStandardError $terr -PassThru -WindowStyle Hidden
Write-Host "[RUN] 命名隧道已启动 PID=$($tp.Id)；日志：$terr"

# 8) Publish fixed URL + provider; watchdog/update_backend honour named config.
$publicUrl = "https://$Hostname"
Set-Content -LiteralPath $urlFile -Value $publicUrl -Encoding ASCII
Set-Content -LiteralPath $providerFile -Value "cloudflare_named" -Encoding ASCII

# 9) Verify public health (DNS/Cloudflare may need a little time right after NS change).
$ok = $false
for ($i = 0; $i -lt 20; $i++) {
  Start-Sleep -Seconds 3
  try { $ph = Invoke-RestMethod -Uri "$publicUrl/api/health" -TimeoutSec 6; if ($ph.ok) { $ok = $true; Write-Host ("[OK] 公网可达：$publicUrl  version=" + $ph.version + " schema=" + $ph.db.schema) ; break } } catch { }
}
if (-not $ok) {
  Write-Host "[WAIT] 暂时无法从本机访问 $publicUrl。可能原因：Cloudflare zone 尚未 Active / DNS 未生效（NS 变更可能需数分钟到数小时）。" -ForegroundColor Yellow
  Write-Host "       命名隧道已在运行；DNS 生效后手机/浏览器可直接访问 $publicUrl。可稍后执行：Invoke-RestMethod $publicUrl/api/health" -ForegroundColor Yellow
  Write-Host "       排查：nslookup -type=NS $Hostname 应返回 Cloudflare 的 ns；Cloudflare 后台应显示 Active。"
}

# 10) Restart the watchdog so it recognises the named-tunnel config.
$watch = Join-Path $PSScriptRoot "watch_backend.ps1"
Get-CimInstance Win32_Process | Where-Object { $_.Name -match "powershell|pwsh" -and $_.CommandLine -match "watch_backend\.ps1" } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch { } }
if (Test-Path -LiteralPath $watch) {
  Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $watch -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir "watchdog.out.log") -RedirectStandardError (Join-Path $logDir "watchdog.err.log") | Out-Null
  Write-Host "[OK] 看门狗已重启：它会同时守护后端与命名隧道（掉线自动拉起，地址固定）。"
}
Write-Host ""
Write-Host "========== 完成 ==========" -ForegroundColor Cyan
Write-Host "固定公网地址 : $publicUrl"
Write-Host "以后改版     : powershell -NoProfile -ExecutionPolicy Bypass -File scripts\update_backend.ps1 -NoToken"
Write-Host "手机端       : 在“服务器连接”里把地址改为 $publicUrl（访问口令留空）；之后更新不再需要改地址。"
Write-Host "注意         : 不要再运行 start-quantdesk-remote.cmd（那会切回随机 Quick Tunnel）。"
