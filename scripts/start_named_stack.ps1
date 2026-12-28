# QuantDesk V3.9 - hidden auto-start entry for the fixed-domain stack (run at Windows logon).
# Starts whatever is missing among: backend QuantDesk.exe (port 8765), Cloudflare Named Tunnel
# (cloudflared-named.yml -> fixed https://quantai.dpdns.org) and watch_backend.ps1 watchdog.
# Idempotent; a named mutex avoids two copies racing at logon. Logs to data\quant\logs\startup.log.
$ErrorActionPreference = "SilentlyContinue"
$pub = Join-Path $env:PUBLIC "QuantDesk"
$data = Join-Path $pub "data\quant"
$logs = Join-Path $data "logs"
$log = Join-Path $logs "startup.log"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
function Write-Log([string]$m) { try { Add-Content -LiteralPath $log -Value ("{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m) -Encoding UTF8 } catch { } }
$mutex = New-Object System.Threading.Mutex($false, "Local\QuantDeskNamedStackStartup")
if (-not $mutex.WaitOne(0)) { Write-Log "another startup instance is running; exit"; exit 0 }
try {
  Write-Log "=== auto-start invoked (user=$env:USERNAME) ==="
  $exe = Join-Path $pub "QuantDesk.exe"
  $flag = Join-Path $data "no_access_token.flag"
  # 1) backend
  $up = $false; $h = $null
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 3; if ($h.ok) { $up = $true } } catch { }
  if (-not $up) {
    if (Test-Path -LiteralPath $flag) { Remove-Item Env:QUANTDESK_ACCESS_TOKEN -ErrorAction SilentlyContinue; $mode = "token-off" }
    else {
      $tok = ""
      try { $tok = (Get-Content -LiteralPath (Join-Path $pub "access_token.txt") -Raw).Trim() } catch { }
      if ($tok.Length -ge 16) { $env:QUANTDESK_ACCESS_TOKEN = $tok; $mode = "token-on" } else { $mode = "token-unknown" }
    }
    Remove-Item Env:QUANTDESK_DATA_DIR -ErrorAction SilentlyContinue
    Start-Process -FilePath $exe -ArgumentList "--no-browser", "--port", "8765" -WorkingDirectory $pub -RedirectStandardOutput (Join-Path $logs "remote-server.out.log") -RedirectStandardError (Join-Path $logs "remote-server.err.log") -WindowStyle Hidden | Out-Null
    Write-Log "backend started ($mode)"
    for ($i = 0; $i -lt 45; $i++) {
      Start-Sleep -Milliseconds 700
      try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 2; if ($h.ok) { $up = $true; break } } catch { }
    }
  }
  if ($up) { Write-Log ("backend ready version=" + $h.version + " schema=" + $h.db.schema) } else { Write-Log "backend NOT ready after wait" }

  # 2) Cloudflare Named Tunnel (fixed domain)
  $namedCfg = Join-Path $pub "cloudflared-named.yml"
  if (Test-Path -LiteralPath $namedCfg) {
    $cfp = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "cloudflared.exe" -and $_.CommandLine -match "cloudflared-named\.yml" } | Select-Object -First 1
    if (-not $cfp) {
      $cf = Join-Path $pub "cloudflared.exe"
      Start-Process -FilePath $cf -ArgumentList "tunnel", "--config", $namedCfg, "run", "quantdesk" -WorkingDirectory $pub -RedirectStandardOutput (Join-Path $logs "named-tunnel.out.log") -RedirectStandardError (Join-Path $logs "named-tunnel.err.log") -WindowStyle Hidden | Out-Null
      Write-Log "named tunnel started"
    } else { Write-Log ("named tunnel already running PID=" + $cfp.ProcessId) }
  } else { Write-Log "cloudflared-named.yml missing; skip named tunnel" }

  # 3) watchdog (also restarts backend / named tunnel if either dies)
  $watch = Join-Path $pub "watch_backend.ps1"
  $wp = Get-CimInstance Win32_Process | Where-Object { $_.Name -match "powershell|pwsh" -and $_.CommandLine -match "watch_backend\.ps1" } | Select-Object -First 1
  if (-not $wp -and (Test-Path -LiteralPath $watch)) {
    Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $watch -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs "watchdog.out.log") -RedirectStandardError (Join-Path $logs "watchdog.err.log") | Out-Null
    Write-Log "watchdog started"
  } elseif ($wp) { Write-Log ("watchdog already running PID=" + $wp.ProcessId) } else { Write-Log "watch_backend.ps1 not found in Public; watchdog skipped" }

  # 4) verify fixed public URL (network may come up a little after logon; watchdog/tunnel reconnect if needed)
  $url = ""
  try { $url = (Get-Content -LiteralPath (Join-Path $data "remote_url.txt") -Raw).Trim() } catch { }
  if ($url) {
    $edge = $false
    for ($i = 0; $i -lt 15; $i++) {
      Start-Sleep -Seconds 2
      try { $ph = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 6; if ($ph.ok) { $edge = $true; break } } catch { }
    }
    Write-Log ("external " + $url + " reachable=" + $edge)
  }
} finally {
  try { $mutex.ReleaseMutex() } catch { }
  try { $mutex.Dispose() } catch { }
}
