# QuantDesk backend watchdog (V3.8.1, 2026-12-28).
# Restarts ONLY the local QuantDesk backend when port 8765 is down; it never touches
# cloudflared, so the current public tunnel URL stays unchanged while the tunnel process lives.
# If cloudflared itself stops, the URL is gone: run start-quantdesk-remote.cmd (a new URL is issued).
param([int]$Port = 8765, [int]$IntervalSeconds = 20)
$ErrorActionPreference = "SilentlyContinue"
$pub = Join-Path $env:PUBLIC "QuantDesk"
$dataDir = Join-Path $pub "data\quant"
$logDir = Join-Path $dataDir "logs"
$log = Join-Path $logDir "watchdog.log"
$exe = Join-Path $pub "QuantDesk.exe"
$flag = Join-Path $dataDir "no_access_token.flag"
$tokenFile = Join-Path $pub "access_token.txt"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
function Write-Log([string]$m) { try { Add-Content -LiteralPath $log -Value ("{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m) -Encoding UTF8 } catch { } }
Write-Log "watchdog started (port=$Port, interval=${IntervalSeconds}s)"
while ($true) {
  Start-Sleep -Seconds $IntervalSeconds
  $namedCfg = Join-Path $pub "cloudflared-named.yml"
  $namedMode = Test-Path -LiteralPath $namedCfg
  if ($namedMode) {
    $cf = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "cloudflared.exe" -and $_.CommandLine -match "cloudflared-named\.yml" } | Select-Object -First 1
  } else {
    $cf = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "cloudflared.exe" -and $_.CommandLine -match ("--url\s+http://127\.0\.0\.1:" + $Port) } | Select-Object -First 1
  }
  if (-not $cf) {
    if ($namedMode) {
      try {
        $cfexe = Join-Path $pub "cloudflared.exe"
        $nout = Join-Path $logDir "named-tunnel.out.log"; $nerr = Join-Path $logDir "named-tunnel.err.log"
        Start-Process -FilePath $cfexe -ArgumentList "tunnel", "--config", $namedCfg, "run", "quantdesk" -WorkingDirectory $pub -RedirectStandardOutput $nout -RedirectStandardError $nerr -WindowStyle Hidden | Out-Null
        Write-Log "named cloudflared tunnel was down; restarted (fixed URL unchanged)"
      } catch { Write-Log ("named tunnel restart failed: " + $_.Exception.Message) }
    } else {
      Write-Log "cloudflared not running: public URL unavailable until start-quantdesk-remote.cmd is run"; continue
    }
  }
  $ok = $false
  try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 3; if ($h.ok) { $ok = $true } } catch { }
  if ($ok) { continue }
  $running = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "QuantDesk.exe" } | Select-Object -First 1
  if ($running) { Write-Log "backend process exists but health failed; waiting next cycle"; continue }
  try {
    if (Test-Path -LiteralPath $flag) { Remove-Item Env:QUANTDESK_ACCESS_TOKEN -ErrorAction SilentlyContinue }
    else {
      $tok = (Get-Content -LiteralPath $tokenFile -Raw).Trim()
      if ($tok.Length -ge 16) { $env:QUANTDESK_ACCESS_TOKEN = $tok }
    }
    Remove-Item Env:QUANTDESK_DATA_DIR -ErrorAction SilentlyContinue
    $out = Join-Path $logDir "remote-server.out.log"; $err = Join-Path $logDir "remote-server.err.log"
    Start-Process -FilePath $exe -ArgumentList "--no-browser", "--port", $Port -WorkingDirectory $pub -RedirectStandardOutput $out -RedirectStandardError $err -WindowStyle Hidden | Out-Null
    Write-Log "backend was down; restarted QuantDesk.exe"
  } catch { Write-Log ("restart failed: " + $_.Exception.Message) }
}
