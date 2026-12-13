# Multimetre kurulumu (yönetici yetkisi gerekmez).
#  - Python paketlerini kullanıcıya kurar (pip --user)
#  - "Multimetre" zamanlanmış görevini oluşturur (oturum açılınca, yetki yükseltmeden)
#  - Masaüstü panelini (Multimetre.exe) yoksa derler: ..\multimetre-masaustu\yayinla.ps1
#  - Başlat menüsüne "Multimetre" kısayolunu ekler (masaüstü panelini açar; o yoksa tarayıcıdaki paneli)
#  - Bildirimlerin "Multimetre" adıyla görünmesi için uygulama kimliğini kaydeder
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
$yayinla = Join-Path (Split-Path -Parent $here) "multimetre-masaustu\yayinla.ps1"
if (-not (Test-Path $app) -and (Test-Path $yayinla) -and (Get-Command dotnet.exe -ErrorAction SilentlyContinue)) {
    Write-Host "    masaüstü paneli derleniyor (ilk kurulum, ~1 dk)..."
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

Write-Host "5/6 Zamanlanmış görev 'Multimetre' oluşturuluyor..."
$user = "$env:USERDOMAIN\$env:USERNAME"
$esc = { param($t) [System.Security.SecurityElement]::Escape($t) }
$xml = @"
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Multimetre: bilgisayar sağlık izleyicisi (arka planda, düşük yük)</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>$(& $esc $user)</UserId><Delay>PT20S</Delay></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><UserId>$(& $esc $user)</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>5</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>$(& $esc $pythonw)</Command>
      <Arguments>$(& $esc "`"$script`" --arka-plan")</Arguments>
      <WorkingDirectory>$(& $esc $here)</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
$tmp = Join-Path $env:TEMP "multimetre-task.xml"
$xml | Out-File -FilePath $tmp -Encoding Unicode
schtasks.exe /Create /TN "Multimetre" /XML $tmp /F | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Zamanlanmış görev oluşturulamadı" }
Remove-Item $tmp -Force

Write-Host "6/6 Multimetre başlatılıyor..."
# a running older copy is asked to quit first, so the new code is used
try { Invoke-RestMethod -Method Post -Uri "${url}api/quit" -Headers @{ "X-Multimetre" = "1" } -TimeoutSec 3 | Out-Null; Start-Sleep 4 } catch {}
schtasks.exe /Run /TN "Multimetre" | Out-Null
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
} else {
    Write-Warning "Multimetre başlamadı. Günlük: $env:LOCALAPPDATA\Multimetre\multimetre.log"
    exit 1
}
