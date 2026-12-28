"""Kurulum, yedek ve geri alma (yönetici gerektirmez)."""
import datetime as dt
import getpass
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

import sistem as s
import pilmodu as pm

BURASI = os.path.dirname(os.path.abspath(__file__))
PYTHONW = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
if not os.path.exists(PYTHONW):
    PYTHONW = sys.executable
BETIK = os.path.join(BURASI, "pilmodu.py")
OVERLAY_KAYIT = r"HKLM\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes"


# --- yedek ----------------------------------------------------------------------------
def son_yedek():
    yollar = sorted(glob.glob(os.path.join(pm.YEDEK_KOK, "*", "yedek.json")))
    return os.path.dirname(yollar[-1]) if yollar else None


def yedekle():
    """Değiştireceğimiz her şeyin o anki halini kaydeder. Zaten kuruluysa eski yedeği kullanır."""
    d = pm.durum_oku()
    if d.get("yedek") and os.path.exists(os.path.join(d["yedek"], "yedek.json")):
        return d["yedek"]
    aktif = s.aktif_plan()
    if aktif == pm.PLAN:  # durum dosyası kaybolmuş ama sistem bizim halimizde: eski yedeği kullan
        y = son_yedek()
        if not y:
            raise SystemExit("Plan zaten etkin ama yedek yok; önce Dengeli'yi seçip tekrar deneyin.")
        return y
    klasor = os.path.join(pm.YEDEK_KOK, dt.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(klasor, exist_ok=True)
    # powercfg /export yönetici ister; bunun yerine planın tüm AC/DC değerlerini metin olarak sakla
    # (orijinal plana hiç yazmıyoruz, geri alma onu yeniden etkinleştirir)
    _, qh = s.calistir(["powercfg", "/qh", aktif], kontrol=False)
    with open(os.path.join(klasor, "aktif_plan_degerleri.txt"), "w", encoding="utf-8") as f:
        f.write(qh)
    _, liste = s.calistir(["powercfg", "/list"], kontrol=False)
    _, reg = s.calistir(["reg", "query", OVERLAY_KAYIT], kontrol=False)
    with open(os.path.join(klasor, "powercfg_list.txt"), "w", encoding="utf-8") as f:
        f.write(liste)
    with open(os.path.join(klasor, "overlay_kayit.txt"), "w", encoding="utf-8") as f:
        f.write(reg)
    ac_ov, dc_ov = s.overlay_oku()
    panel = s.dahili_panel()
    bilgi = {
        "zaman": dt.datetime.now().isoformat(timespec="seconds"),
        "aktif_plan": aktif,
        "aktif_plan_adi": s.plan_adi(aktif),
        "overlay_ac": ac_ov,
        "overlay_dc": dc_ov,
        "panel": panel,
        "panel_mod": s.panel_mod(panel["ad"]) if panel else None,
        "panel_hz_listesi": s.panel_hz_listesi(panel["ad"]) if panel else [],
        "kaynak": "pil" if s.pilde_mi() else "fis",
        "dokunulan_kayit_degerleri": {
            OVERLAY_KAYIT + r"\ActiveOverlayAcPowerScheme": ac_ov,
            OVERLAY_KAYIT + r"\ActiveOverlayDcPowerScheme": dc_ov,
        },
        "olusturulanlar": {"plan": pm.PLAN, "gorev": pm.GOREV, "kisayollar": list(pm.KISAYOLLAR)},
    }
    with open(os.path.join(klasor, "yedek.json"), "w", encoding="utf-8") as f:
        json.dump(bilgi, f, ensure_ascii=False, indent=2)
    pm.gunluk(f"yedek alındı: {klasor}")
    return klasor


# --- plan -------------------------------------------------------------------------------
def plan_olustur(kaynak_plan):
    if not s.plan_var_mi(pm.PLAN):
        # Dengeli'den kopyala: AC değerleri birebir aynı kalır
        s.calistir(["powercfg", "/duplicatescheme", kaynak_plan, pm.PLAN])
    s.calistir(["powercfg", "/changename", pm.PLAN, pm.PLAN_ADI, pm.PLAN_ACIKLAMA])


# --- zamanlanmış görev ------------------------------------------------------------------
def _olay(saglayici, olay_id, gecikme=None):
    sorgu = ("&lt;QueryList&gt;&lt;Query Id=\"0\" Path=\"System\"&gt;&lt;Select Path=\"System\"&gt;"
             f"*[System[Provider[@Name='{saglayici}'] and EventID={olay_id}]]"
             "&lt;/Select&gt;&lt;/Query&gt;&lt;/QueryList&gt;")
    g = f"<Delay>{gecikme}</Delay>" if gecikme else ""
    return f"<EventTrigger><Enabled>true</Enabled><Subscription>{sorgu}</Subscription>{g}</EventTrigger>"


def gorev_xml(kullanici):
    kp = "Microsoft-Windows-Kernel-Power"
    tetikler = "".join([
        f"<LogonTrigger><Enabled>true</Enabled><UserId>{kullanici}</UserId><Delay>PT10S</Delay></LogonTrigger>",
        _olay(kp, 105),                 # güç kaynağı değişti (AcOnline true/false)
        _olay(kp, 105, "PT40S"),        # Kontrol Merkezi sonradan bir şey değiştirirse düzelt
        _olay(kp, 107, "PT5S"),         # uykudan / hazırda beklemeden dönüş
        _olay(kp, 507, "PT5S"),         # Modern Bekleme'den çıkış
        _olay("Microsoft-Windows-Power-Troubleshooter", 1, "PT5S"),  # düşük güç durumundan dönüş
    ])
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Pil Modu: güç kaynağı değişince pil / fiş ayarlarını uygular ({BURASI})</Description></RegistrationInfo>
  <Triggers>{tetikler}</Triggers>
  <Principals><Principal id="Author"><UserId>{kullanici}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>Queue</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT1M</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author"><Exec><Command>{PYTHONW}</Command><Arguments>"{BETIK}" otomatik</Arguments><WorkingDirectory>{BURASI}</WorkingDirectory></Exec></Actions>
</Task>
"""


def gorev_kur():
    kullanici = os.environ.get("USERDOMAIN", "") + "\\" + getpass.getuser()
    yol = os.path.join(tempfile.gettempdir(), "pilmodu_gorev.xml")
    with open(yol, "w", encoding="utf-16") as f:
        f.write(gorev_xml(kullanici))
    try:
        s.calistir(["schtasks", "/create", "/tn", pm.GOREV, "/xml", yol, "/f"])
    finally:
        os.remove(yol)


def gorev_var_mi():
    return s.calistir(["schtasks", "/query", "/tn", pm.GOREV], kontrol=False)[0] == 0


def gorev_sil():
    if gorev_var_mi():
        s.calistir(["schtasks", "/delete", "/tn", pm.GOREV, "/f"])


# --- kısayollar --------------------------------------------------------------------------
def _klasorler():
    ps = ("[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')")
    _, out = s.calistir(["powershell", "-NoProfile", "-Command", ps])
    return [x.strip() for x in out.splitlines() if x.strip()]


def _ps_tirnak(x):
    return "'" + x.replace("'", "''") + "'"


def kisayol_kur():
    satirlar = ["$w = New-Object -ComObject WScript.Shell"]
    for klasor in _klasorler():
        for ad, mod in pm.KISAYOLLAR.items():
            yol = os.path.join(klasor, ad + ".lnk")
            ikon = "%SystemRoot%\\System32\\powercpl.dll,0" if mod == "tasarruf" else "%SystemRoot%\\System32\\imageres.dll,-1023"
            satirlar += [
                f"$k = $w.CreateShortcut({_ps_tirnak(yol)})",
                f"$k.TargetPath = {_ps_tirnak(PYTHONW)}",
                f"$k.Arguments = {_ps_tirnak(chr(34) + BETIK + chr(34) + ' mod ' + mod + ' --bildir')}",
                f"$k.WorkingDirectory = {_ps_tirnak(BURASI)}",
                f"$k.IconLocation = {_ps_tirnak(ikon)}",
                f"$k.Description = {_ps_tirnak('Pil modu: ' + ad)}",
                "$k.Save()",
            ]
    betik = os.path.join(tempfile.gettempdir(), "pilmodu_kisayol.ps1")
    with open(betik, "w", encoding="utf-8-sig") as f:  # BOM: PowerShell 5.1 Türkçe harfleri doğru okusun
        f.write("\n".join(satirlar))
    try:
        s.calistir(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", betik])
    finally:
        os.remove(betik)


def kisayol_sil():
    for klasor in _klasorler():
        for ad in pm.KISAYOLLAR:
            yol = os.path.join(klasor, ad + ".lnk")
            if os.path.exists(yol):
                os.remove(yol)


# --- kur / geri al ------------------------------------------------------------------------
def kur():
    yedek = yedekle()
    with open(os.path.join(yedek, "yedek.json"), encoding="utf-8") as f:
        b = json.load(f)
    plan_olustur(b["aktif_plan"] if b["aktif_plan"] != pm.PLAN else s.DENGELI)
    s.plan_etkinlestir(pm.PLAN)
    gorev_kur()
    kisayol_kur()
    d = pm.durum_oku()
    d.update({"kurulu": True, "yedek": yedek})
    d.setdefault("mod", "otomatik")
    if b.get("panel_mod") and b["panel_mod"]["hz"] > 144:
        d.setdefault("fis_hz", b["panel_mod"]["hz"])
    d["son_kaynak"] = "pil" if s.pilde_mi() else "fis"
    pm.uygula(d, "kur")
    pm.durum_yaz(d)
    pm.gunluk("kurulum tamam")


def geri_al():
    d = pm.durum_oku()
    yedek = d.get("yedek") or son_yedek()
    if not yedek:
        raise SystemExit("Yedek bulunamadı.")
    with open(os.path.join(yedek, "yedek.json"), encoding="utf-8") as f:
        b = json.load(f)
    rapor = []
    # 1) Eski planı etkinleştir (yoksa yedekten içe aktar), bizim planı sil
    eski = b["aktif_plan"]
    if not s.plan_var_mi(eski):
        rapor.append(f"eski plan {eski} artık yok, Dengeli seçildi")
        eski = s.DENGELI
    s.plan_etkinlestir(eski)
    if s.plan_var_mi(pm.PLAN):
        s.calistir(["powercfg", "/delete", pm.PLAN])
    rapor.append(f"etkin plan: {s.plan_adi(s.aktif_plan())}")
    # 2) Güç modu (overlay) fiş ve pil
    ac_ok = s.overlay_ac_yaz(b["overlay_ac"])
    dc_ok = s.overlay_dc_yaz(b["overlay_dc"])
    rapor.append(f"güç modu fişte={'tamam' if ac_ok else 'YAPILAMADI'} pilde={'tamam' if dc_ok else 'YAPILAMADI'}")
    # 3) Panel yenileme hızı
    panel = s.dahili_panel()
    if panel and b.get("panel_mod"):
        ok, msg = s.panel_hz_ayarla(panel["ad"], b["panel_mod"]["hz"])
        rapor.append(f"panel {b['panel_mod']['hz']} Hz: {msg}")
    if d.get("onceki_enerji_tasarrufu") is not None:
        ok = s.enerji_tasarrufu_yaz(d["onceki_enerji_tasarrufu"])
        rapor.append(f"enerji tasarrufu: {'tamam' if ok else 'YAPILAMADI'}")
    # 4) Görev, kısayollar, durum dosyası
    gorev_sil()
    kisayol_sil()
    for f in (pm.DURUM,):
        if os.path.exists(f):
            os.remove(f)
    pm.gunluk("geri alındı: " + "; ".join(rapor))
    print("Geri alındı:\n  " + "\n  ".join(rapor) + f"\n  yedek klasörü korunuyor: {yedek}")
