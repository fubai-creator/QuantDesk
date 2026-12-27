# Rebuild the QuantDesk Android APK from the repo root (Windows).
# Prereqs: Node.js, JDK21, Android SDK (platform 35, build-tools 34.0.0 + 35.0.0), Gradle 8.11.1.
# This repo's local toolchains live under .toolchains/ (gitignored); adjust paths if you use your own.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$node = (Get-Command node).Source
Push-Location (Join-Path $root "mobile")
try {
  & $node scripts\sync-www.mjs
  & $node node_modules\@capacitor\cli\bin\capacitor sync android
  # AGP rejects non-ASCII project paths. Map the workspace to an ASCII drive letter if needed.
  if ($root -match "[^\x00-\x7F]") {
    & subst.exe Q: $root
    if ($LASTEXITCODE -ne 0) { throw "subst Q: failed (drive letter may already be in use). Free Q: or adjust the build script." }
    $base = "Q:"
  } else {
    $base = $root
  }
  $tmp = Join-Path $base ".toolchains\qdtmp"; $home = Join-Path $base ".toolchains\qd_home"
  New-Item -ItemType Directory -Force -Path $tmp,(Join-Path $home ".android") | Out-Null
  $env:JAVA_HOME = Join-Path $base ".toolchains\jdk21\jdk-21.0.13.1+2"
  $env:ANDROID_HOME = Join-Path $base ".toolchains\android-sdk"
  $env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
  $env:ANDROID_USER_HOME = Join-Path $base ".toolchains\android-user-home"
  $env:GRADLE_USER_HOME = Join-Path $base ".toolchains\gradle-home"
  $env:TMP = $tmp; $env:TEMP = $tmp
  $env:Path = "$env:JAVA_HOME\bin;$env:Path"
  $project = Join-Path $base "mobile\android"
  $jvmArgs = "-Dorg.gradle.jvmargs=-Xmx2g -Djava.io.tmpdir=$($tmp -replace '\\','/') -Duser.home=$($home -replace '\\','/')"
  & (Join-Path $base ".toolchains\gradle\gradle-8.11.1\bin\gradle.bat") assembleDebug --no-daemon --console=plain $jvmArgs -p $project
  if ($LASTEXITCODE -ne 0) { throw "Gradle assembleDebug failed" }
  $apk = Join-Path $root "mobile\android\app\build\outputs\apk\debug\app-debug.apk"
  Copy-Item $apk (Join-Path $root "dist\QuantDesk-Mobile-Android.apk") -Force
  Write-Host "Built: $(Join-Path $root 'dist\QuantDesk-Mobile-Android.apk')"
} finally { Pop-Location }
