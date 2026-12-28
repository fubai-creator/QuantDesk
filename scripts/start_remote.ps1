# QuantDesk V3.6 — zero-cost public remote access: local packaged backend + public tunnel + access token.
# Provider: Cloudflare Quick Tunnel (HTTP/2), automatic fallback to Serveo SSH tunnel when Cloudflare is rate-limited/unreachable.
# The PC must stay powered on and online. Every /api/* call is protected by the random access token.
param([switch]$NoBrowser, [ValidateSet("auto", "cloudflare", "localtunnel", "serveo")][string]$Provider = "auto")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pub = Join-Path $env:PUBLIC "QuantDesk"
$port = 8765
New-Item -ItemType Directory -Force -Path $pub, (Join-Path $pub "data\quant\logs") | Out-Null
$exe = Join-Path $pub "QuantDesk.exe"
$cf = Join-Path $pub "cloudflared.exe"
$logDir = Join-Path $pub "data\quant\logs"
$serverOut = Join-Path $logDir "remote-server.out.log"
$serverErr = Join-Path $logDir "remote-server.err.log"
$urlFile = Join-Path $pub "data\quant\remote_url.txt"
$providerFile = Join-Path $pub "data\quant\remote_provider.txt"
$tokenFile = Join-Path $pub "access_token.txt"
$noTokenFlag = Join-Path $pub "data\quant\no_access_token.flag"

function Write-Step([string]$m) { Write-Host "[QuantDesk Remote] $m" }

function Stop-OldInstances {
  # Must run BEFORE copying: a running QuantDesk.exe locks the destination file.
  $procs = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -eq "QuantDesk.exe" -or
    ($_.Name -eq "cloudflared.exe" -and ($_.ExecutablePath -eq $cf -or $_.CommandLine -match "--url\s+http://127\.0\.0\.1:$port")) -or
    ($_.Name -eq "ssh.exe" -and $_.CommandLine -match "8765|serveo\.net|localhost\.run|pinggy\.io") -or
    ($_.Name -eq "node.exe" -and $_.CommandLine -match "localtunnel") -or
    ($_.Name -eq "cmd.exe" -and $_.CommandLine -match "localtunnel")
  }
  foreach ($p in $procs) {
    try { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; Write-Step "已停止旧进程 $($p.Name) PID=$($p.ProcessId)" } catch { }
  }
  for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 350
    $left = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "QuantDesk.exe" -or $_.Name -eq "cloudflared.exe" -or ($_.Name -eq "ssh.exe" -and $_.CommandLine -match "8765|serveo\.net") -or ($_.Name -eq "node.exe" -and $_.CommandLine -match "localtunnel") }
    if (-not $left) { break }
  }
}

function Copy-WithRetry([string]$src, [string]$dst) {
  for ($i = 0; $i -lt 12; $i++) {
    try { Copy-Item -LiteralPath $src -Destination $dst -Force -ErrorAction Stop; return }
    catch {
      if ($i -eq 11) { throw "无法覆盖 $dst：$($_.Exception.Message)。请关闭占用该文件的旧 QuantDesk/命令行窗口后重试。" }
      Start-Sleep -Milliseconds 500
    }
  }
}

function Start-PublicTunnel {
  # Returns @{ Process; Provider; Url; OutLog; ErrLog }. Caller keeps the process alive.
  $cfOut = Join-Path $logDir "tunnel.out.log"
  $cfErr = Join-Path $logDir "tunnel.err.log"
  $ssOut = Join-Path $logDir "serveo.out.log"
  $ssErr = Join-Path $logDir "serveo.err.log"
  if ($Provider -ne "serveo") {
    Remove-Item -LiteralPath $cfOut, $cfErr -ErrorAction SilentlyContinue
    $p = Start-Process -FilePath $cf -ArgumentList "tunnel","--url","http://127.0.0.1:$port","--no-autoupdate","--protocol","http2" -WorkingDirectory $pub -RedirectStandardOutput $cfOut -RedirectStandardError $cfErr -PassThru -WindowStyle Hidden
    $url = ""; $registered = $false
    for ($i = 0; $i -lt 32; $i++) {
      Start-Sleep -Milliseconds 700
      $txt = ""
      if (Test-Path $cfErr) { $txt += (Get-Content -LiteralPath $cfErr -Raw -ErrorAction SilentlyContinue) }
      if (Test-Path $cfOut) { $txt += "`n" + (Get-Content -LiteralPath $cfOut -Raw -ErrorAction SilentlyContinue) }
      $m = [regex]::Match($txt, "https://(?!api\.)[a-z0-9-]+(?:\.[a-z0-9-]+)*\.trycloudflare\.com")
      if ($m.Success) { $url = $m.Value }
      if ($txt -match "Registered tunnel connection") { $registered = $true }
      if ($url -and $registered) { break }
      if ($p.HasExited) { break }
    }
    if ($url -and $registered -and -not $p.HasExited) {
      # Best-effort local self-check. On Windows with a proxy/TUN (fake-IP DNS), this PC often cannot
      # reach *.trycloudflare.com even though the tunnel registered and external clients can reach it.
      # Cloudflare has no browser reminder/interstitial, whereas LocalTunnel may return 511 outside.
      # Therefore keep the registered Cloudflare tunnel; only fall back when registration failed.
      $edgeOk = $false
      for ($i = 0; $i -lt 9; $i++) {
        try { $ph = Invoke-RestMethod -Uri "$url/api/health" -Headers @{ Authorization = "Bearer $env:QUANTDESK_ACCESS_TOKEN" } -TimeoutSec 3; if ($ph.ok) { $edgeOk = $true; break } } catch { Start-Sleep -Milliseconds 800 }
      }
      if (-not $edgeOk) { Write-Step "Cloudflare 隧道已注册并取得地址；本机自检未通过（本机代理/DNS fake-IP 常导致），但隧道本身已注册，保留 Cloudflare，不再切换到 LocalTunnel。请用手机4G/5G或外部网络实测。" }
      return @{ Process = $p; Provider = "cloudflare"; Url = $url; OutLog = $cfOut; ErrLog = $cfErr; Stable = $false; EdgeOk = $edgeOk }
    } else {
      $why = "未注册/超时"
      if ($p.HasExited) { $why = "cloudflared退出($($p.ExitCode))" }
      $errTail = ""
      if (Test-Path $cfErr) { $errTail = ((Get-Content -LiteralPath $cfErr -ErrorAction SilentlyContinue | Where-Object { $_ -match "429|failed|ERR|rate" } | Select-Object -Last 1) -replace "`r","") }
      Write-Step "Cloudflare Quick Tunnel 不可用：$why $errTail；尝试备用 LocalTunnel/Serveo 隧道..."
      try { if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } } catch { }
    }
    if ($Provider -eq "cloudflare") { throw "Cloudflare Quick Tunnel 不可用（可能被临时限流/网络受限）。请去掉 -Provider cloudflare 重试，或等待后再试。" }
  }
  # ---- LocalTunnel fallback (handles large /api/market payloads; supports a stable requested subdomain) ----
  $ltOut = Join-Path $logDir "localtunnel.out.log"
  $ltErr = Join-Path $logDir "localtunnel.err.log"
  if ($Provider -ne "serveo") {
    $tokForSub = [string]$env:QUANTDESK_ACCESS_TOKEN
    $sub = if ($tokForSub.Length -ge 8) { "quantdesk-" + $tokForSub.Substring(0, 8).ToLower() } else { "quantdesk" }
    # Attempt 1: requested stable subdomain. Attempt 2: random subdomain (more reliable when the old tunnel still reserves the name).
    $attempts = @("--subdomain $sub", "")
    foreach ($attempt in $attempts) {
      Remove-Item -LiteralPath $ltOut, $ltErr -ErrorAction SilentlyContinue
      $npxArgs = "/c npx --yes localtunnel --port $port $attempt".Trim()
      $lp = Start-Process -FilePath "cmd.exe" -ArgumentList $npxArgs -WorkingDirectory $pub -RedirectStandardOutput $ltOut -RedirectStandardError $ltErr -PassThru -WindowStyle Hidden
      $lurl = ""
      for ($i = 0; $i -lt 55; $i++) {
        Start-Sleep -Milliseconds 700
        $txt = ""
        if (Test-Path $ltOut) { $txt += (Get-Content -LiteralPath $ltOut -Raw -ErrorAction SilentlyContinue) }
        if (Test-Path $ltErr) { $txt += "`n" + (Get-Content -LiteralPath $ltErr -Raw -ErrorAction SilentlyContinue) }
        $m = [regex]::Match($txt, "https://[a-z0-9-]+\.loca\.lt")
        if ($m.Success) { $lurl = $m.Value; break }
        if ($lp.HasExited -and $txt.Length -gt 0) { break }
        if ($lp.HasExited) { break }
      }
      if ($lurl) {
        $ltOk = $false
        for ($i = 0; $i -lt 18; $i++) {
          try {
            $r = Invoke-WebRequest -Uri "$lurl/api/health" -Headers @{ Authorization = "Bearer $env:QUANTDESK_ACCESS_TOKEN"; "bypass-tunnel-reminder" = "true" } -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -eq 200) { $ltOk = $true; break }
          } catch { Start-Sleep -Milliseconds 900 }
        }
        if ($ltOk) { return @{ Process = $lp; Provider = "localtunnel"; Url = $lurl; OutLog = $ltOut; ErrLog = $ltErr; Stable = ($lurl -match [regex]::Escape($sub)) } }
        Write-Step "Localtunnel 已拿到 $lurl 但API自检未通过，清理后重试..."
      } else {
        Write-Step "Localtunnel 本次未拿到地址（$($attempt -replace '--subdomain ','')），清理后重试..."
      }
      try { Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "node.exe" -and $_.CommandLine -match "localtunnel" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } } catch { }
      try { if (-not $lp.HasExited) { Stop-Process -Id $lp.Id -Force -ErrorAction SilentlyContinue } } catch { }
      Start-Sleep -Milliseconds 1500
    }
    Write-Step "Localtunnel 两次尝试均失败，切换 Serveo SSH 隧道..."
    if ($Provider -eq "localtunnel") { throw "Localtunnel 不可用（可能npm网络或子域名被占用）。请去掉 -Provider localtunnel 重试。" }
  }
  # ---- Serveo SSH reverse tunnel final fallback ----
  Remove-Item -LiteralPath $ssOut, $ssErr -ErrorAction SilentlyContinue
  $ssh = (Get-Command ssh.exe -ErrorAction SilentlyContinue).Source
  if (-not $ssh) { throw "找不到 OpenSSH ssh.exe，无法启用备用隧道。请启用 Windows OpenSSH 客户端后重试。" }
  $args = @("-o","StrictHostKeyChecking=no","-o","UserKnownHostsFile=NUL","-o","ServerAliveInterval=30","-o","ServerAliveCountMax=3","-o","ConnectTimeout=15","-o","ExitOnForwardFailure=yes","-R","80:127.0.0.1:$port","serveo.net")
  $sp = Start-Process -FilePath $ssh -ArgumentList $args -WorkingDirectory $pub -RedirectStandardOutput $ssOut -RedirectStandardError $ssErr -PassThru -WindowStyle Hidden
  $surl = ""
  for ($i = 0; $i -lt 45; $i++) {
    Start-Sleep -Milliseconds 700
    $txt = ""
    if (Test-Path $ssOut) { $txt += (Get-Content -LiteralPath $ssOut -Raw -ErrorAction SilentlyContinue) }
    if (Test-Path $ssErr) { $txt += "`n" + (Get-Content -LiteralPath $ssErr -Raw -ErrorAction SilentlyContinue) }
    $m = [regex]::Match($txt, "https://[a-z0-9-]+\.serveousercontent\.com")
    if ($m.Success) { $surl = $m.Value; break }
    if ($sp.HasExited) { break }
  }
  if (-not $surl) {
    if (Test-Path $ssOut) { Get-Content -LiteralPath $ssOut -ErrorAction SilentlyContinue | Select-Object -Last 6 | ForEach-Object { Write-Host "  $_" } }
    if (Test-Path $ssErr) { Get-Content -LiteralPath $ssErr -ErrorAction SilentlyContinue | Select-Object -Last 6 | ForEach-Object { Write-Host "  $_" } }
    throw "Serveo 备用隧道也未取得公网地址。请检查网络；或稍后重试 start-quantdesk-remote.cmd。"
  }
  for ($i = 0; $i -lt 12; $i++) {
    try { $ph = Invoke-RestMethod -Uri "$surl/api/health" -Headers @{ Authorization = "Bearer $env:QUANTDESK_ACCESS_TOKEN" } -TimeoutSec 4; if ($ph.ok) { break } } catch { Start-Sleep -Milliseconds 900 }
  }
  return @{ Process = $sp; Provider = "serveo"; Url = $surl; OutLog = $ssOut; ErrLog = $ssErr; Stable = $false }
}

try {
  # 1) Locate packaged sources first (before stopping/copying).
  $srcExe = Join-Path $root "dist\QuantDesk.exe"
  if (-not (Test-Path $srcExe)) { throw "找不到 dist\QuantDesk.exe，请先运行 scripts\build_exe.ps1 或从项目根目录启动。" }
  Stop-OldInstances

  # 2) Copy latest packaged EXE and cloudflared AFTER old instances are stopped (files no longer locked).
  Copy-WithRetry $srcExe $exe
  if (-not (Test-Path $cf)) {
    $candidates = @((Join-Path $root ".toolchains\cloudflared\cloudflared.exe"), (Join-Path $root "dist\cloudflared.exe"), (Join-Path $root "tools\cloudflared.exe"))
    $found = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($found) { Copy-WithRetry $found $cf }
    else {
      Write-Step "未找到 cloudflared.exe，正在从 Cloudflare 官方 GitHub 下载（约 53MB）..."
      $dl = Join-Path $pub "cloudflared.download.exe"
      & curl.exe -sS -L --retry 3 -o $dl "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
      if ($LASTEXITCODE -ne 0 -or -not (Test-Path $dl)) { throw "cloudflared 下载失败；可跳过Cloudflare，改用 -Provider serveo。" }
      Move-Item -LiteralPath $dl -Destination $cf -Force
    }
  }

  # 3) Access token: when data\quant\no_access_token.flag exists, the shared access-token layer is
  # temporarily disabled (account login + session is still required for every non-public API).
  # Otherwise: env override, or stable random token stored beside portable data.
  if (Test-Path -LiteralPath $noTokenFlag) {
    $token = ""
    Remove-Item Env:QUANTDESK_ACCESS_TOKEN -ErrorAction SilentlyContinue
    Write-Step "检测到 no_access_token.flag：已临时关闭访问口令层（仅账号登录；公网入口请勿外传）"
  } else {
    $token = [string]$env:QUANTDESK_ACCESS_TOKEN
    if (-not $token.Trim()) {
      if (Test-Path $tokenFile) { $token = (Get-Content -LiteralPath $tokenFile -Raw).Trim() }
      if ($token.Length -lt 16) { $token = [guid]::NewGuid().ToString("N"); Set-Content -LiteralPath $tokenFile -Value $token -Encoding ASCII }
    }
    if ($token.Length -lt 16) { throw "QUANTDESK_ACCESS_TOKEN 太短（至少16字符）。" }
    $env:QUANTDESK_ACCESS_TOKEN = $token
  }

  # 4) Start packaged backend with token protection.
  Remove-Item Env:QUANTDESK_PUBLIC_URL -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath $serverOut, $serverErr, $urlFile, $providerFile -ErrorAction SilentlyContinue
  $server = Start-Process -FilePath $exe -ArgumentList "--no-browser","--port",$port -WorkingDirectory $pub -RedirectStandardOutput $serverOut -RedirectStandardError $serverErr -PassThru -WindowStyle Hidden
  $headers = @{ Authorization = "Bearer $token" }
  $ready = $false
  for ($i = 0; $i -lt 50; $i++) {
    Start-Sleep -Milliseconds 800
    if ($server.HasExited) { break }
    try { $h = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/health" -Headers $headers -TimeoutSec 2; if ($h.ok) { $ready = $true; break } } catch { }
  }
  if (-not $ready) {
    Write-Host "后端未在端口 $port 就绪。日志：$serverErr"
    if (Test-Path $serverErr) { Get-Content $serverErr -Tail 20 | Write-Host }
    throw "QuantDesk 后端启动失败（可能端口被非本次管理的进程占用）。"
  }
  if ($token.Length -ge 16) { Write-Step "本机后端已就绪：http://127.0.0.1:$port（访问口令保护已启用，版本 $($h.version)）" }
  else { Write-Step "本机后端已就绪：http://127.0.0.1:$port（访问口令已临时关闭，仅账号登录；版本 $($h.version)）" }

  # 5) Start public tunnel with automatic fallback.
  $t = Start-PublicTunnel
  $tunnel = $t.Process; $activeProvider = $t.Provider; $publicUrl = $t.Url; $addressStable = [bool]$t.Stable
  $tunnelLogs = @($t.OutLog, $t.ErrLog)
  Set-Content -LiteralPath $urlFile -Value $publicUrl -Encoding ASCII
  Set-Content -LiteralPath $providerFile -Value $activeProvider -Encoding ASCII
  Write-Step "公网隧道已建立（$activeProvider）：$publicUrl"

  # 6) Security check on local endpoint + edge reachability.
  $protected = $false
  $tokenEnabled = $token.Length -ge 16
  try { Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop | Out-Null } catch { if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) { $protected = $true } }
  $edgeOk = $false
  for ($i = 0; $i -lt 6; $i++) {
    try { $ph = Invoke-RestMethod -Uri "$publicUrl/api/health" -Headers $headers -TimeoutSec 4; if ($ph.ok) { $edgeOk = $true; break } } catch { Start-Sleep -Milliseconds 900 }
  }
  $reachText = if ($edgeOk) { "True" } elseif ($activeProvider -eq "cloudflare") { "本机自检未通过（可能为本机代理/DNS；外网/手机请实测）" } else { "False" }
  $providerLabel = if ($activeProvider -eq "cloudflare") { "Cloudflare Quick Tunnel (HTTP/2)" } elseif ($activeProvider -eq "localtunnel") { "LocalTunnel（备用，稳定子域名）" } else { "Serveo SSH Tunnel（备用）" }
  Write-Host ""
  Write-Host "======================================================================" -ForegroundColor Cyan
  Write-Host "  QuantDesk V3.6 · 公网远程模式已启动（零成本，无需公网服务器）" -ForegroundColor Cyan
  Write-Host "  隧道方式 : $providerLabel"
  if ($activeProvider -eq "localtunnel" -and $addressStable) { Write-Host "  固定地址 : 已获取固定子域名（保持远程窗口开启即可沿用）" -ForegroundColor Green } else { Write-Host "  固定地址 : 本次为随机地址（免费隧道；重启后可能变化，以本窗口为准）" -ForegroundColor Yellow }
  Write-Host "  公网地址 : $publicUrl"
  if ($tokenEnabled) { Write-Host "  访问口令 : $token" } else { Write-Host "  访问口令 : （已临时关闭，仅账号登录）" -ForegroundColor Yellow }
  Write-Host "  手机连接 : 任意网络(4G/5G/其他Wi-Fi) → 服务器连接 → 服务器地址填公网地址，访问口令填上面口令 → 测试并连接"
  if ($tokenEnabled) { Write-Host "  本机打开 : http://127.0.0.1:$port/?token=$token" } else { Write-Host "  本机打开 : http://127.0.0.1:$port/" }
  if ($tokenEnabled) { Write-Host "  验证结果 : 公共入口可达=$reachText · 无口令被拒(401)=$protected" } else { Write-Host "  验证结果 : 公共入口可达=$reachText · 访问口令=已关闭（仍强制账号登录）" }
  if ($activeProvider -eq "serveo") {
    Write-Host "  注意     : 备用Serveo隧道下，手机APP（内置界面，走API）可直接连接；若用手机/电脑浏览器直接打开公网地址，会先出现 Serveo Warning，点 Continue to Site 即可。" -ForegroundColor Yellow
  }
  if ($activeProvider -eq "localtunnel") {
    Write-Host "  注意     : 备用LocalTunnel下，手机APP（内置界面，走API且带bypass头）可直接连接；若用手机/电脑浏览器直接打开公网地址，可能出现本地隧道提醒页，需按页面提示继续/输入密码。" -ForegroundColor Yellow
  }
  if ($tokenEnabled) { Write-Host "  安全提示 : 口令是唯一入口，勿截图发给他人/公开群；仅本机可信；不要关闭本窗口，关闭即停止公网服务。" } else { Write-Host "  安全提示 : 访问口令已关闭：任何人拿到公网地址即可打开登录页（仍须账号密码；已关闭自助注册以防陌生人注册）。勿公开转发地址。" -ForegroundColor Yellow }
  Write-Host "  重要限制 : 仍需电脑开机、联网；免费隧道地址每次重启可能变化（重启后请用窗口里的新地址）；长期稳定请迁 Oracle/Railway。" -ForegroundColor Yellow
  Write-Host "======================================================================" -ForegroundColor Cyan
  Write-Host ""
  if (-not $edgeOk) {
    if ($activeProvider -eq "cloudflare") { Write-Step "提示：Cloudflare 隧道已注册，但本机无法完成公网自检（本机代理/DNS fake-IP 常见）；请用手机4G/5G/其他网络实测公网地址。服务窗口保持打开。" }
    else { Write-Step "警告：公网地址自检暂未通过（可能刚建立需多等几秒或本机网络受限）；请稍等后用手机重试。服务窗口保持打开。" }
  }
  if ($tokenEnabled -and -not $protected) { Write-Step "警告：未确认到无口令 401（口令保护可能未生效）；请勿把地址给别人。" }
  if (-not $NoBrowser) { try { Start-Process "http://127.0.0.1:$port/?token=$token" | Out-Null } catch { } }

  # 7) Keep running; if tunnel process exits, start a fresh tunnel (auto provider) and print new URL/token unchanged.
  while (-not $server.HasExited) {
    Start-Sleep -Seconds 2
    # LocalTunnel/npx can restart and assign a different hostname; always trust the newest URL in its log.
    if ($activeProvider -eq "localtunnel" -and $tunnelLogs) {
      $ltTxt = ""
      foreach ($lf in $tunnelLogs) { if ($lf -and (Test-Path $lf)) { $ltTxt += "`n" + (Get-Content -LiteralPath $lf -Raw -ErrorAction SilentlyContinue) } }
      $ms = [regex]::Matches($ltTxt, "https://[a-z0-9-]+\.loca\.lt")
      if ($ms.Count -gt 0) {
        $latest = $ms[$ms.Count - 1].Value
        if ($latest -ne $publicUrl) {
          $publicUrl = $latest
          try { Set-Content -LiteralPath $urlFile -Value $publicUrl -Encoding ASCII; Set-Content -LiteralPath $providerFile -Value $activeProvider -Encoding ASCII } catch { }
          Write-Host ""; Write-Host "  [公网地址已同步] $publicUrl （访问口令不变）" -ForegroundColor Yellow; Write-Host ""
        }
      }
    }
    # Self-heal the advertised URL file (another older window exiting can race-delete it).
    if ($publicUrl) {
      $cur = ""
      try { if (Test-Path $urlFile) { $cur = (Get-Content -LiteralPath $urlFile -Raw -ErrorAction SilentlyContinue).Trim() } } catch { }
      if ($cur -ne $publicUrl) {
        try {
          Set-Content -LiteralPath $urlFile -Value $publicUrl -Encoding ASCII
          Set-Content -LiteralPath $providerFile -Value $activeProvider -Encoding ASCII
        } catch { }
      }
    }
    if ($tunnel -and $tunnel.HasExited) {
      Write-Step "公网隧道进程已退出，正在自动重连（可能需要约10秒）..."
      try {
        $t = Start-PublicTunnel
        $tunnel = $t.Process; $activeProvider = $t.Provider; $publicUrl = $t.Url; $addressStable = [bool]$t.Stable
        $tunnelLogs = @($t.OutLog, $t.ErrLog)
        Set-Content -LiteralPath $urlFile -Value $publicUrl -Encoding ASCII
        Set-Content -LiteralPath $providerFile -Value $activeProvider -Encoding ASCII
        Write-Host ""; Write-Host "  [新公网地址 · $activeProvider] $publicUrl （访问口令不变）" -ForegroundColor Yellow
        if ($activeProvider -eq "localtunnel" -and $addressStable) { Write-Host "  已恢复固定子域名；若仍无法连接，请以本窗口地址为准（电脑需保持开机联网）。" -ForegroundColor Green } else { Write-Host "  本次为随机地址；免费隧道重启后地址可能变化，请把本窗口地址填回手机App。" -ForegroundColor Yellow }
        Write-Host ""
      } catch { Write-Step "自动重连失败：$($_.Exception.Message)；稍后重试..." }
    }
  }
} catch {
  Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
  Write-Host "提示：同一Wi-Fi可用 start-quantdesk-lan.cmd；公网访问需电脑保持开机联网。"
  exit 1
} finally {
  try { if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue } } catch { }
  try { Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "node.exe" -and $_.CommandLine -match "localtunnel" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } } catch { }
  try { if ($server -and -not $server.HasExited) { Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue } } catch { }
  Remove-Item -LiteralPath $urlFile, $providerFile -ErrorAction SilentlyContinue
}
