# Tek seferlik geçiş: uygulamanın eski adı "Nabız" (Nabiz) idi, yeni adı "Multimetre".
#  1. Eski zamanlanmış görevi ("Nabiz") siler; böylece durdurulan eski izleyici yeniden başlatılmaz
#  2. Çalışan eski izleyiciyi (nabiz\nabiz.py) kapatır ve çıkmasını bekler; açık Nabiz.exe panelini kapatır
#  3. Eski kısayolu (Nabız.lnk), bildirim kimliğini (Nabiz.Monitor) ve eski paneli (%LOCALAPPDATA%\Nabiz\app) siler
#  4. Kayıtları taşır: %LOCALAPPDATA%\Nabiz\nabiz.db (+ -wal, -shm) -> %LOCALAPPDATA%\Multimetre\multimetre.db,
#     günlükler ve config.json da taşınır; var olan bir multimetre.db'nin üzerine asla yazmaz
#  5. Boşalan eski klasörleri siler, sonra yeni kur.ps1'i çalıştırır (panel, "Multimetre" görevi, kısayol, başlatma)
# Yönetici yetkisi gerekmez. Tekrar çalıştırmak güvenlidir: yapılmış adımlar atlanır.
param(
    [string]$Python = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 47800
try { $port = (Get-Content (Join-Path $here "config.json") -Raw | ConvertFrom-Json).port } catch {}

$oldData = Join-Path $env:LOCALAPPDATA "Nabiz"
$newData = Join-Path $env:LOCALAPPDATA "Multimetre"
$oldDb = Join-Path $oldData "nabiz.db"
$newDb = Join-Path $newData "multimetre.db"
$oldApp = Join-Path $oldData "app"
$oldRepo = Join-Path (Split-Path -Parent $here) "nabiz"   # eski kod klasörü (git mv sonrası boş kalmış olabilir)

# native commands (schtasks) write to stderr; under "Stop" Windows PowerShell 5.1 would turn that into an error
function Invoke-Native([scriptblock]$Block) {
    $ErrorActionPreference = "Continue"
    & $Block 2>$null | Out-Null
    return $LASTEXITCODE
}

Write-Host "Nabız -> Multimetre geçişi"

# 0. Önce kontrol: iki tarafta da veritabanı varsa hiçbir şeye dokunmadan dur
if ((Test-Path $oldDb) -and (Test-Path $newDb)) {
    Write-Warning "Hem eski ($oldDb) hem yeni ($newDb) veritabanı var. Üzerine yazılmadı, hiçbir şey değiştirilmedi."
    Write-Warning "Hangisinin kalacağına karar verip diğerini kenara alın, sonra gecis.ps1'i yeniden çalıştırın."
    exit 1
}

# 1. eski zamanlanmış görev
if ((Invoke-Native { schtasks.exe /Query /TN "Nabiz" }) -eq 0) {
    if ((Invoke-Native { schtasks.exe /Delete /TN "Nabiz" /F }) -ne 0) { throw "Eski 'Nabiz' zamanlanmış görevi silinemedi." }
    Write-Host "- Eski 'Nabiz' zamanlanmış görevi silindi."
} else {
    Write-Host "- Eski 'Nabiz' zamanlanmış görevi yok (atlandı)."
}

# 2. eski izleyiciyi durdur
function Get-OldCollector {
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -like "*nabiz.py*" }
}
$askedToQuit = $false
try {
    $ping = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/ping" -TimeoutSec 2
    if ($ping.nabiz) {
        Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/api/quit" -Headers @{ "X-Nabiz" = "1" } -TimeoutSec 3 | Out-Null
        $askedToQuit = $true
    }
} catch {}
$procs = @(Get-OldCollector)
if ($askedToQuit -or $procs.Count -gt 0) {
    for ($i = 0; $i -lt 30 -and @(Get-OldCollector).Count -gt 0; $i++) { Start-Sleep 1 }
    $left = @(Get-OldCollector)
    if ($left.Count -gt 0) {
        # kapanmadı (takılmış olabilir): yalnızca eski izleyicinin kendi süreci zorla durdurulur
        $left | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Start-Sleep 2
        Write-Host "- Eski izleyici kendiliğinden kapanmadı, durduruldu."
    } else {
        Write-Host "- Eski izleyici kapatıldı."
    }
} else {
    Write-Host "- Çalışan eski izleyici yok (atlandı)."
}
if (@(Get-OldCollector).Count -gt 0) { throw "Eski izleyici hâlâ çalışıyor; veriler taşınmadı." }

# eski masaüstü paneli (Nabiz.exe)
$panels = @(Get-Process -Name Nabiz -ErrorAction SilentlyContinue)
foreach ($p in $panels) {
    [void]$p.CloseMainWindow()
    if (-not $p.WaitForExit(5000)) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
}
if ($panels.Count -gt 0) { Write-Host "- Açık Nabiz.exe paneli kapatıldı." }

# 3. kısayol, bildirim kimliği, eski panel
$lnk = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Nabız.lnk"
if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Host "- Eski Başlat menüsü kısayolu (Nabız) silindi." }
$aumid = "HKCU:\Software\Classes\AppUserModelId\Nabiz.Monitor"
if (Test-Path $aumid) { Remove-Item $aumid -Recurse -Force; Write-Host "- Eski bildirim kimliği (Nabiz.Monitor) silindi." }
if (Test-Path $oldApp) {
    Remove-Item $oldApp -Recurse -Force
    Write-Host "- Eski masaüstü paneli silindi: $oldApp"
}

# 4. kayıtları taşı
if (Test-Path $oldData) {
    New-Item -ItemType Directory -Force -Path $newData | Out-Null
    if (Test-Path $oldDb) {
        if (Test-Path $newDb) { throw "Hedefte zaten $newDb var; eski kayıtlar taşınmadı (üzerine yazılmaz)." }
        # WAL dosyaları veritabanıyla birlikte ve aynı adla taşınmalı
        foreach ($sfx in "-wal", "-shm") {
            if (Test-Path "$newDb$sfx") { Remove-Item "$newDb$sfx" -Force }  # veritabanı olmadan kalmış artıklar
        }
        Move-Item -LiteralPath $oldDb -Destination $newDb
        foreach ($sfx in "-wal", "-shm") {
            if (Test-Path "$oldDb$sfx") { Move-Item -LiteralPath "$oldDb$sfx" -Destination "$newDb$sfx" }
        }
        Write-Host "- Kayıtlar taşındı: $newDb"
    }
    foreach ($f in @(Get-ChildItem -LiteralPath $oldData -Force)) {
        if ($f.Name -eq "nabiz.ico") { Remove-Item -LiteralPath $f.FullName -Force; continue }  # kur.ps1 yenisini yazar
        $name = $f.Name
        if ($name -like "nabiz*") { $name = "multimetre" + $name.Substring(5) }   # nabiz.log -> multimetre.log
        $dest = Join-Path $newData $name
        if (Test-Path -LiteralPath $dest) { $dest = Join-Path $newData ("eski-" + $name) }
        if (Test-Path -LiteralPath $dest) { Write-Warning "Taşınmadı (hedefte zaten var): $($f.FullName)"; continue }
        Move-Item -LiteralPath $f.FullName -Destination $dest
        Write-Host "- Taşındı: $($f.Name) -> $dest"
    }
    if (@(Get-ChildItem -LiteralPath $oldData -Force).Count -eq 0) {
        Remove-Item -LiteralPath $oldData -Force
        Write-Host "- Boşalan eski veri klasörü silindi: $oldData"
    } else {
        Write-Warning "Eski veri klasöründe taşınamayan dosyalar kaldı: $oldData"
    }
} else {
    Write-Host "- Eski veri klasörü yok (atlandı)."
}

# eski kod klasörü: yalnızca boşsa (ya da içinde yalnız __pycache__ varsa) silinir
if (Test-Path -LiteralPath $oldRepo) {
    $real = @(Get-ChildItem -LiteralPath $oldRepo -Recurse -File -Force | Where-Object { $_.FullName -notlike "*\__pycache__\*" })
    if ($real.Count -eq 0) {
        Remove-Item -LiteralPath $oldRepo -Recurse -Force
        Write-Host "- Boş eski kod klasörü silindi: $oldRepo"
    } else {
        Write-Warning "Eski kod klasöründe dosya var, silinmedi: $oldRepo"
    }
}

# 5. yeni kurulum
Write-Host ""
Write-Host "Multimetre kuruluyor (kur.ps1)..."
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here "kur.ps1") -Python $Python
if ($LASTEXITCODE -ne 0) { Write-Warning "kur.ps1 başarısız oldu (çıkış kodu $LASTEXITCODE)."; exit $LASTEXITCODE }
Write-Host ""
Write-Host "Geçiş tamam: Multimetre çalışıyor, kayıtlar $newData içinde."
