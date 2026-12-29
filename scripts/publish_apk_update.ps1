# QuantDesk V3.9.2 - publish an Android APK as the latest in-app update.
# Copies the APK to the server's data\quant\updates directory and writes latest.json.
# Existing 3.9.2+ clients poll /api/app/update, download /api/app/download, verify SHA-256 and then
# show the Android installer confirmation.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\publish_apk_update.ps1 -Notes "更新说明"
#   ... -TargetDir "D:\QuantDesk\data\quant\updates"    (optional; default Public QuantDesk data dir)
param(
  [string]$ApkPath = "",
  [string]$TargetDir = "",
  [string]$Version = "",
  [int]$VersionCode = 0,
  [string]$Notes = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $ApkPath) { $ApkPath = Join-Path $root "dist\QuantDesk-Mobile-Android.apk" }
if (-not $TargetDir) { $TargetDir = Join-Path $env:PUBLIC "QuantDesk\data\quant\updates" }
if (-not (Test-Path -LiteralPath $ApkPath)) { throw "找不到 APK：$ApkPath（先运行 scripts\build_apk.ps1）" }
$apk = Get-Item -LiteralPath $ApkPath
$gradleFile = Join-Path $root "mobile\android\app\build.gradle"
if ((Test-Path -LiteralPath $gradleFile) -and ((-not $Version) -or ($VersionCode -le 0))) {
  $g = Get-Content -LiteralPath $gradleFile -Raw -Encoding UTF8
  if (-not $Version -and $g -match 'versionName\s+"([^"]+)"') { $Version = $Matches[1] }
  if ($VersionCode -le 0 -and $g -match 'versionCode\s+(\d+)') { $VersionCode = [int]$Matches[1] }
}
if (-not $Version -or $Version -notmatch '^[0-9A-Za-z._-]+$') { throw "版本号无效：'$Version'（先用 build_apk.ps1 或显式传 -Version）" }
if ($VersionCode -le 0) { throw "versionCode 无效：$VersionCode" }
if (-not $Notes) { $Notes = "QuantDesk v$Version 更新（自动推送）" }
$sha256 = (Get-FileHash -LiteralPath $apk.FullName -Algorithm SHA256).Hash.ToLower()
if ($sha256 -notmatch '^[0-9a-f]{64}$') { throw "计算 SHA-256 失败" }
New-Item -ItemType Directory -Force -Path $TargetDir | Out-Null
$fileName = "QuantDesk-$Version.apk"
$dest = Join-Path $TargetDir $fileName
Copy-Item -LiteralPath $apk.FullName -Destination $dest -Force
$publishedAt = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ssK")
$manifest = [ordered]@{
  platform = "android"
  version = $Version
  versionCode = $VersionCode
  fileName = $fileName
  size = $apk.Length
  sha256 = $sha256
  publishedAt = $publishedAt
  notes = $Notes
}
$json = $manifest | ConvertTo-Json -Depth 5
$manifestPath = Join-Path $TargetDir "latest.json"
[System.IO.File]::WriteAllText($manifestPath, $json + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "[OK] APK 已发布到：$dest"
Write-Host "[OK] 更新清单：$manifestPath"
Write-Host ("     版本 {0} (versionCode {1}) · {2:N2} MB · SHA-256 {3}" -f $Version, $VersionCode, ($apk.Length / 1MB), $sha256)
Write-Host "[NEXT] 用脚本/文档里的 update_backend.ps1 -NoToken 部署新后端（若尚未部署），随后检查："
if ($VersionCode -ge 45) {
  Write-Host "       GET https://<固定域名>/api/app/update?version_code=44 应返回 migration_required=true / update_available=false（debug 签名旧版无法覆盖安装）"
  Write-Host "       GET https://<固定域名>/api/app/update?version_code=$VersionCode 应返回 update_available=false；后续 release 签名版本可正常应用内更新。"
  Write-Host "       旧 debug 客户端需卸载旧 APK 后手动安装本版；服务端账号/数据不受影响，本地偏好与登录需重建。"
} else {
  Write-Host "       GET https://<固定域名>/api/app/update?version_code=$($VersionCode - 1) 应返回 update_available=true"
  Write-Host "       3.9.2+ 旧客户端下次打开或在“我的→应用更新”中检查时会自动下载并提示安装。"
}
