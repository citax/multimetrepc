# Multimetre'yi kaldırır: başlangıç kaydı, kısayol, bildirim kimliği, masaüstü paneli (%LOCALAPPDATA%\Multimetre\app).
# Kayıtlı veriler (%LOCALAPPDATA%\Multimetre) korunur; silmek için: .\kaldir.ps1 -VeriSil
param([switch]$VeriSil)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 47800
try { $port = (Get-Content (Join-Path $here "config.json") -Raw | ConvertFrom-Json).port } catch {}

Write-Host "Multimetre durduruluyor..."
try {
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/api/quit" -Headers @{ "X-Multimetre" = "1" } -TimeoutSec 3 | Out-Null
    Start-Sleep 4
} catch {}
# still running (e.g. hung)? stop only Multimetre's own pythonw process
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*multimetre\multimetre.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# the desktop panel (Multimetre.exe from the app folder) is closed too
$appDir = Join-Path $env:LOCALAPPDATA "Multimetre\app"
Get-Process -Name Multimetre -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($appDir, [System.StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object { [void]$_.CloseMainWindow(); if (-not $_.WaitForExit(5000)) { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue } }
if (Test-Path $appDir) { Remove-Item $appDir -Recurse -Force; Write-Host "Masaüstü paneli silindi: $appDir" }

$cv = "HKCU:\Software\Microsoft\Windows\CurrentVersion"
if (Get-ItemProperty -Path "$cv\Run" -Name "Multimetre" -ErrorAction SilentlyContinue) {
    Remove-ItemProperty -Path "$cv\Run" -Name "Multimetre" -Force
    Write-Host "Başlangıç kaydı silindi."
}
# the on/off choice Windows keeps for the entry
Remove-ItemProperty -Path "$cv\Explorer\StartupApproved\Run" -Name "Multimetre" -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:LOCALAPPDATA "Multimetre\baslat.json") -Force -ErrorAction SilentlyContinue
# older installs: the scheduled task
schtasks.exe /Query /TN "Multimetre" 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { schtasks.exe /Delete /TN "Multimetre" /F | Out-Null; Write-Host "Zamanlanmış görev silindi." }

$lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Multimetre.lnk"
if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "Kısayol silindi." }
Remove-Item "HKCU:\Software\Classes\AppUserModelId\Multimetre.Monitor" -Recurse -Force -ErrorAction SilentlyContinue

$data = Join-Path $env:LOCALAPPDATA "Multimetre"
if ($VeriSil) {
    if (Test-Path $data) { Remove-Item $data -Recurse -Force; Write-Host "Veriler silindi: $data" }
} else {
    Write-Host "Veriler korundu: $data  (silmek için: .\kaldir.ps1 -VeriSil)"
}
Write-Host "Multimetre kaldırıldı."
