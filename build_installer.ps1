$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "[1/4] Stopping running AuraLauncher..." -ForegroundColor Cyan
Stop-Process -Name "AuraLauncher" -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400

Write-Host "[2/4] Building onedir bundle with PyInstaller..." -ForegroundColor Cyan
& ".\.venv\Scripts\pyinstaller.exe" --noconfirm --clean AuraLauncher_onedir.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller onedir build failed with exit code $LASTEXITCODE"
}

Write-Host "[3/4] Packing payload.zip..." -ForegroundColor Cyan
$payloadZip = Join-Path $Root "dist\payload.zip"
if (Test-Path $payloadZip) { Remove-Item $payloadZip -Force }
Compress-Archive -Path ".\dist\AuraLauncher\*" -DestinationPath $payloadZip -CompressionLevel Optimal

Write-Host "[4/4] Building custom AURA glass installer .exe..." -ForegroundColor Cyan
$specPath = Join-Path $Root "installer\AuraSetup.spec"
if (-not (Test-Path $specPath)) {
    throw "Installer spec not found: $specPath"
}
New-Item -ItemType Directory -Force -Path ".\dist\installer" | Out-Null
Remove-Item ".\dist\installer\AuraLauncher_Setup_*.exe" -Force -ErrorAction SilentlyContinue
& ".\.venv\Scripts\pyinstaller.exe" --noconfirm --clean --distpath ".\dist\installer" --workpath ".\build\AuraSetup" $specPath
if ($LASTEXITCODE -ne 0) {
    throw "Installer build failed with exit code $LASTEXITCODE"
}

Write-Host "Cleaning temporary build files..." -ForegroundColor Cyan
Remove-Item ".\dist\AuraLauncher" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item ".\dist\payload.zip" -Force -ErrorAction SilentlyContinue
Remove-Item ".\build" -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "Done! Custom AURA installer created:" -ForegroundColor Green
Get-ChildItem ".\dist\installer\*.exe" | Select-Object Name, Length, LastWriteTime
