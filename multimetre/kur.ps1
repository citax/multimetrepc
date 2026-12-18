# Multimetre kurulumu (yönetici yetkisi gerekmez).
#  - Python paketlerini kullanıcıya kurar (pip --user)
#  - Masaüstü panelini (Multimetre.exe) yoksa ya da kaynağından eskiyse derler: ..\multimetre-masaustu\yayinla.ps1
#  - Başlat menüsüne "Multimetre" kısayolunu ekler (masaüstü panelini açar; o yoksa tarayıcıdaki paneli)
#  - Bildirimlerin "Multimetre" adıyla görünmesi için uygulama kimliğini kaydeder
#  - Oturum açılınca başlaması için başlangıç kaydı ekler: Ayarlar > Uygulamalar > Başlangıç'ta (ve Görev
#    Yöneticisi'nde) "Multimetre" olarak görünür, oradan kapatılıp açılabilir
#  - Multimetre'yi başlatır ve çalıştığını doğrular
param(
    [string]$Python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here "multimetre.py"
if (-not (Test-Path $Python)) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "Python bulunamadı. -Python parametresiyle python.exe yolunu verin." }
    $Python = $cmd.Source
}
$pythonw = Join-Path (Split-Path $Python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "pythonw.exe bulunamadı: $pythonw" }
$port = 47800
try { $port = (Get-Content (Join-Path $here "config.json") -Raw | ConvertFrom-Json).port } catch {}
$url = "http://127.0.0.1:$port/"

Write-Host "1/6 Python paketleri kuruluyor (yalnız bu kullanıcıya)..."
& $Python -m pip install --user --disable-pip-version-check -q psutil pywin32 nvidia-ml-py pystray winotify
if ($LASTEXITCODE -ne 0) { throw "pip install başarısız" }
& $Python -c "import PIL" 2>$null
if ($LASTEXITCODE -ne 0) { throw "Pillow (PIL) eksik: python -m pip install --user pillow" }

Write-Host "2/6 Simge hazırlanıyor..."
$ico = (& $Python $script --ikon | Select-Object -Last 1).Trim()

Write-Host "3/6 Bildirim kimliği kaydediliyor..."
$aumid = "HKCU:\Software\Classes\AppUserModelId\Multimetre.Monitor"
New-Item -Path $aumid -Force | Out-Null
New-ItemProperty -Path $aumid -Name DisplayName -Value "Multimetre" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $aumid -Name IconUri -Value $ico -PropertyType String -Force | Out-Null

Write-Host "4/6 Başlat menüsü kısayolu oluşturuluyor..."
# desktop panel: %LOCALAPPDATA%\Multimetre\app\Multimetre.exe (built by ..\multimetre-masaustu\yayinla.ps1)
$app = Join-Path $env:LOCALAPPDATA "Multimetre\app\Multimetre.exe"
$panelSrc = Join-Path (Split-Path -Parent $here) "multimetre-masaustu"
$yayinla = Join-Path $panelSrc "yayinla.ps1"
# an installed panel older than its sources is rebuilt (an old one does not know --arka-plan)
$stale = $false
$dll = Join-Path (Split-Path $app) "Multimetre.dll"
if ((Test-Path $dll) -and (Test-Path $panelSrc)) {
    $newest = Get-ChildItem $panelSrc -Recurse -File -Include *.cs, *.xaml, *.csproj |
        Where-Object { $_.FullName -notmatch '\\(bin|obj)\\' } |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $stale = $newest -and ($newest.LastWriteTime -gt (Get-Item $dll).LastWriteTime)
}
if ((-not (Test-Path $app) -or $stale) -and (Test-Path $yayinla) -and (Get-Command dotnet.exe -ErrorAction SilentlyContinue)) {
    Write-Host "    masaüstü paneli derleniyor (~1 dk)..."
    try { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $yayinla | Out-Null } catch { Write-Warning "Masaüstü paneli derlenemedi: $_" }
}
$lnkDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$lnk = Join-Path $lnkDir "Multimetre.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
if (Test-Path $app) {
    $s.TargetPath = $app
    $s.Arguments = ""
    $s.WorkingDirectory = Split-Path $app
    $s.IconLocation = "$app,0"
    Write-Host "    kısayol masaüstü paneline bağlandı: $app"
} else {
    # fallback: the old behaviour (pythonw multimetre.py opens the browser dashboard)
    $s.TargetPath = $pythonw
    $s.Arguments = "`"$script`""
    $s.WorkingDirectory = $here
    $s.IconLocation = $ico
    Write-Warning "Masaüstü paneli yok; kısayol tarayıcıdaki paneli açacak."
}
$s.Description = "Multimetre: bilgisayarın sıcaklık, güç ve kapanma izleyicisi (paneli açar)"
$s.Save()

Write-Host "5/6 Başlangıç kaydı oluşturuluyor..."
# where the collector is: read by the desktop panel (its "Başlat" button and Multimetre.exe --arka-plan)
$data = Join-Path $env:LOCALAPPDATA "Multimetre"
New-Item -ItemType Directory -Force -Path $data | Out-Null
$launch = [ordered]@{ pythonw = $pythonw; betik = $script } | ConvertTo-Json
[System.IO.File]::WriteAllText((Join-Path $data "baslat.json"), $launch, (New-Object System.Text.UTF8Encoding($false)))
# sign-in entry in the Run key: Windows lists it under Settings > Apps > Startup and in Task Manager, where it
# can be switched off (a switched-off entry stays off when kur.ps1 runs again). Through the panel's exe it is
# listed as "Multimetre"; without the panel pythonw is started directly and the list shows it as "Python".
if (Test-Path $app) { $startCmd = "`"$app`" --arka-plan" } else { $startCmd = "`"$pythonw`" `"$script`" --arka-plan" }
New-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Multimetre" -Value $startCmd -PropertyType String -Force | Out-Null
# older installs used a scheduled task, which the Startup list does not show
if (Get-ScheduledTask -TaskName "Multimetre" -ErrorAction SilentlyContinue) {
    schtasks.exe /Delete /TN "Multimetre" /F | Out-Null
    Write-Host "    eski 'Multimetre' zamanlanmış görevi silindi"
}

Write-Host "6/6 Multimetre başlatılıyor..."
# a running older copy is asked to quit first, so the new code is used
try { Invoke-RestMethod -Method Post -Uri "${url}api/quit" -Headers @{ "X-Multimetre" = "1" } -TimeoutSec 3 | Out-Null; Start-Sleep 4 } catch {}
# started the same way as at sign-in
if (Test-Path $app) { Start-Process -FilePath $app -ArgumentList "--arka-plan" }
else { Start-Process -FilePath $pythonw -ArgumentList "`"$script`" --arka-plan" -WorkingDirectory $here }
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep 1
    try { if ((Invoke-RestMethod -Uri "${url}api/ping" -TimeoutSec 2).multimetre) { $ok = $true; break } } catch {}
}
if ($ok) {
    Write-Host ""
    Write-Host "Multimetre çalışıyor."
    Write-Host "Başlat menüsünde 'Multimetre' ya da tepsi simgesindeki 'Paneli aç' masaüstü panelini açar."
    Write-Host "Tarayıcıdaki panel de duruyor: $url"
    Write-Host "Oturum açılınca kendiliğinden başlar; kapatmak için: Ayarlar > Uygulamalar > Başlangıç > Multimetre."
} else {
    Write-Warning "Multimetre başlamadı. Günlük: $env:LOCALAPPDATA\Multimetre\multimetre.log"
    exit 1
}
