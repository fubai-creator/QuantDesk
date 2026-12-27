# Build the portable QuantDesk desktop EXE (Windows x64).
# Requirements: Python 3.11+ with requirements.txt + pyinstaller; run from repo root.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not (Test-Path "build\seed_data\quantdesk.db")) {
  Write-Host "Preparing seed_data from data/quant ..."
  New-Item -ItemType Directory -Force -Path "build\seed_data" | Out-Null
  Copy-Item data\quant\settings.json,data\quant\market_cache.json,data\quant\ai_latest.json,data\quant\fund_list_cache.json,data\quant\fund_universe_cache.json build\seed_data -Force -ErrorAction SilentlyContinue
  Copy-Item data\quant\history build\seed_data\history -Recurse -Force -ErrorAction SilentlyContinue
  & python -c "import sqlite3; s=sqlite3.connect('data/quant/quantdesk.db'); d=sqlite3.connect('build/seed_data/quantdesk.db'); s.backup(d); d.close(); s.close()"
}
& python -c "from PIL import Image; Image.open('terminal/icon-512.png').save('build/quantdesk.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"
$terminalDir = Join-Path $root "terminal"
$seedDir = Join-Path $root "build\seed_data"
$iconPath = Join-Path $root "build\quantdesk.ico"
$entryPath = Join-Path $root "scripts\desktop_entry.py"
$runtimeTmp = "C:\Users\Public\QuantDeskRuntime"
New-Item -ItemType Directory -Force -Path $runtimeTmp | Out-Null
& python -m PyInstaller --noconfirm --clean --onefile --console --name QuantDesk `
  --distpath (Join-Path $root "dist") --workpath (Join-Path $root "build\pyinstaller") --specpath (Join-Path $root "build") `
  --paths $root --icon $iconPath --runtime-tmpdir $runtimeTmp `
  --add-data "$terminalDir;terminal" --add-data "$seedDir;seed_data" `
  --hidden-import quantdesk.main --hidden-import uvicorn.logging --hidden-import uvicorn.loops.auto --hidden-import uvicorn.loops.asyncio `
  --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.protocols.websockets.auto `
  --hidden-import uvicorn.lifespan.on --hidden-import uvicorn.lifespan.off `
  --collect-all akshare --collect-all curl_cffi --collect-all xtquant `
  $entryPath
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }
Write-Host "Built: $root\dist\QuantDesk.exe"
