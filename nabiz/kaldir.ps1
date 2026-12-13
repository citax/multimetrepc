# Nabız'ı kaldırır: zamanlanmış görev, kısayol, bildirim kimliği, masaüstü paneli (%LOCALAPPDATA%\Nabiz\app).
# Kayıtlı veriler (%LOCALAPPDATA%\Nabiz) korunur; silmek için: .\kaldir.ps1 -VeriSil
param([switch]$VeriSil)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 47800
try { $port = (Get-Content (Join-Path $here "config.json") -Raw | ConvertFrom-Json).port } catch {}

Write-Host "Nabız durduruluyor..."
try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/api/quit" -Headers @{ "X-Nabiz" = "1" } -TimeoutSec 3 | Out-Null
    Start-Sleep 4
} catch {}
# still running (e.g. hung)? stop only Nabız's own pythonw process
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*nabiz\nabiz.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# the desktop panel (Nabiz.exe from the app folder) is closed too
$appDir = Join-Path $env:LOCALAPPDATA "Nabiz\app"
Get-Process -Name Nabiz -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($appDir, [System.StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { [void]$_.CloseMainWindow(); if (-not $_.WaitForExit(5000)) { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue } }
if (Test-Path $appDir) { Remove-Item $appDir -Recurse -Force; Write-Host "Masaüstü paneli silindi: $appDir" }

schtasks.exe /Query /TN "Nabiz" 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { schtasks.exe /Delete /TN "Nabiz" /F | Out-Null; Write-Host "Zamanlanmış görev silindi." }

$lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Nabız.lnk"
if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "Kısayol silindi." }
Remove-Item "HKCU:\Software\Classes\AppUserModelId\Nabiz.Monitor" -Recurse -Force -ErrorAction SilentlyContinue

$data = Join-Path $env:LOCALAPPDATA "Nabiz"
if ($VeriSil) {
    if (Test-Path $data) { Remove-Item $data -Recurse -Force; Write-Host "Veriler silindi: $data" }
} else {
    Write-Host "Veriler korundu: $data  (silmek için: .\kaldir.ps1 -VeriSil)"
}
Write-Host "Nabız kaldırıldı."
