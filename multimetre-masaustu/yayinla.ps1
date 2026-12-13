# Multimetre masaüstü panelini derler ve %LOCALAPPDATA%\Multimetre\app\ içine koyar (yönetici yetkisi gerekmez).
#  - .NET 8 masaüstü çalışma zamanını kullanır (framework-dependent, win-x64, kırpma yok)
#  - açık panel varsa önce kapatılır (dosyalar kilitli olmasın)
#  - sonra: ..\multimetre\kur.ps1 Başlat menüsü kısayolunu bu exe'ye bağlar; tepsideki "Paneli aç" da bunu açar
param(
    [string]$Hedef = (Join-Path $env:LOCALAPPDATA "Multimetre\app")
)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$proj = Join-Path $here "Multimetre.Desktop\Multimetre.Desktop.csproj"

if (-not (Get-Command dotnet.exe -ErrorAction SilentlyContinue)) { throw ".NET SDK bulunamadı (dotnet). https://dot.net adresinden .NET 8 SDK kurun." }

Write-Host "1/3 Açık panel kapatılıyor..."
Get-Process -Name Multimetre -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($Hedef, [System.StringComparison]::OrdinalIgnoreCase) } |
    ForEach-Object {
        [void]$_.CloseMainWindow()
        if (-not $_.WaitForExit(5000)) { Stop-Process -Id $_.Id -Force }
    }

Write-Host "2/3 Derleniyor ve yayınlanıyor: $Hedef"
& dotnet publish $proj -c Release -r win-x64 --self-contained false -p:PublishTrimmed=false -p:PublishSingleFile=false -o $Hedef --nologo -v minimal
if ($LASTEXITCODE -ne 0) { throw "dotnet publish başarısız" }

$exe = Join-Path $Hedef "Multimetre.exe"
if (-not (Test-Path $exe)) { throw "Multimetre.exe oluşmadı: $exe" }
Write-Host "3/3 Hazır: $exe"
