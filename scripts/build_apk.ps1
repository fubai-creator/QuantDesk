# QuantDesk - build the RELEASE-SIGNED Android APK and copy it to dist\.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_apk.ps1
#        powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_apk.ps1 -Publish -Notes "更新说明"
# -Publish also copies the APK + latest.json into the running server's updates directory so existing
# 3.9.2+ clients can discover/download it automatically.
param(
  [switch]$Publish,
  [string]$Notes = "",
  [string]$NodeExe = "node",
  [string]$TargetDir = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$logDir = Join-Path $root "build"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

if (-not (Test-Path (Join-Path $root "mobile\android\app\build.gradle"))) { throw "找不到 mobile\android；请确认在 QuantDesk 仓库中运行。" }
$keystoreProps = Join-Path $root "mobile\android\keystore.properties"
if (-not (Test-Path -LiteralPath $keystoreProps)) { throw "缺少 release 签名配置 mobile\android\keystore.properties；请从安全备份恢复 keystore 与配置后再构建。" }
$gradleFile = Join-Path $root "mobile\android\app\build.gradle"
$g = Get-Content -LiteralPath $gradleFile -Raw -Encoding UTF8
$versionCode = if ($g -match 'versionCode\s+(\d+)') { [int]$Matches[1] } else { 0 }
$versionName = if ($g -match 'versionName\s+"([^"]+)"') { $Matches[1] } else { "" }
if ($versionCode -le 0 -or -not $versionName) { throw "无法从 build.gradle 解析 versionCode/versionName" }
Write-Host "[APK] 构建 QuantDesk Android $versionName (versionCode $versionCode)"

# 1) sync web assets -> Capacitor bundle
& $NodeExe (Join-Path $root "mobile\scripts\sync-www.mjs") 2>&1 | ForEach-Object { Write-Host ("  " + $_) }
if ($LASTEXITCODE -ne 0) { throw "sync-www 失败" }
Push-Location (Join-Path $root "mobile")
try {
  & $NodeExe "node_modules\@capacitor\cli\bin\capacitor" sync android 2>&1 | ForEach-Object { Write-Host ("  " + $_) }
  if ($LASTEXITCODE -ne 0) { throw "capacitor sync android 失败" }
} finally { Pop-Location }

# 2) ensure the Q: drive mapping used by the local Android toolchain (subst does not need admin)
$qRoot = "Q:\"
$qProject = "Q:\mobile\android"
if (-not (Test-Path -LiteralPath $qProject)) {
  if (Test-Path -LiteralPath $qRoot) { throw "Q: 已存在但不是本项目根目录；请手动 subst Q: `"$root`" 或移除旧映射后重试。" }
  & subst Q: $root
  if ($LASTEXITCODE -ne 0) { throw "subst Q: 失败" }
}
if (-not (Test-Path -LiteralPath $qProject)) { throw "subst Q: 后仍未找到 $qProject" }

# 3) gradle build (toolchain follows the project-local setup)
$env:JAVA_HOME = Join-Path $root ".toolchains\jdk21\jdk-21.0.13.1+2"
$env:ANDROID_HOME = Join-Path $root ".toolchains\android-sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:GRADLE_USER_HOME = Join-Path $root ".toolchains\gradle-home"
$env:ANDROID_USER_HOME = Join-Path $root ".toolchains\android-user-home"
$gradleLog = Join-Path $logDir ("apk-build-" + $versionName + ".log")
Push-Location "Q:\mobile\android"
$prevEap = $ErrorActionPreference
try {
  # Gradle/Javac print deprecation notes to stderr even on success; PowerShell 5.1 would treat
  # them as terminating errors under ErrorActionPreference=Stop. Judge success by exit code only.
  $ErrorActionPreference = "Continue"
  & .\gradlew.bat --no-daemon assembleRelease '-Dorg.gradle.jvmargs=-Xmx2g -Djava.io.tmpdir=Q:/qdtmp' *> $gradleLog
  $gExit = $LASTEXITCODE
} finally { $ErrorActionPreference = $prevEap; Pop-Location }
if ($gExit -ne 0) {
  Get-Content -LiteralPath $gradleLog -Encoding UTF8 -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host ("  " + $_) }
  throw "Gradle assembleRelease 失败，exit=$gExit；日志：$gradleLog"
}
$apkSrc = "Q:\mobile\android\app\build\outputs\apk\release\app-release.apk"
if (-not (Test-Path $apkSrc)) { throw "未找到生成 APK：$apkSrc" }
$distApk = Join-Path $root "dist\QuantDesk-Mobile-Android.apk"
New-Item -ItemType Directory -Force -Path (Join-Path $root "dist") | Out-Null
Copy-Item -LiteralPath $apkSrc -Destination $distApk -Force
$hash = (Get-FileHash -LiteralPath $distApk -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item -LiteralPath $distApk).Length
Write-Host "[OK] APK 已生成：$distApk"
Write-Host ("     版本 {0} (versionCode {1})，{2:N2} MB，SHA-256 {3}" -f $versionName, $versionCode, ($size / 1MB), $hash)

# 4) verify the release signature (must NOT be the Android debug certificate)
$apksigner = Get-ChildItem (Join-Path $env:ANDROID_HOME "build-tools") -Recurse -Filter "apksigner.bat" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
if (-not $apksigner) { throw "未找到 apksigner.bat，无法校验 release 签名。" }
$sigOut = & $apksigner verify --print-certs $distApk 2>&1
if ($LASTEXITCODE -ne 0) { throw "APK 签名校验失败：$distApk" }
if (($sigOut -join "`n") -match "Android Debug") { throw "APK 仍由 Android Debug 证书签名，拒绝作为 release 发布：$distApk" }
$certLine = ($sigOut | Select-String -Pattern "SHA-256 digest" | Select-Object -First 1).Line
Write-Host ("     签名校验通过：{0}" -f $certLine.Trim())

if ($Publish) {
  $pubArgs = @{ ApkPath = $distApk; Version = $versionName; VersionCode = $versionCode; Notes = $Notes }
  if ($TargetDir) { $pubArgs.TargetDir = $TargetDir }
  & (Join-Path $PSScriptRoot "publish_apk_update.ps1") @pubArgs
  if ($LASTEXITCODE -ne 0) { throw "发布更新清单失败" }
}
