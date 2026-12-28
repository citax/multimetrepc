"""Pil Modu: fişten çekiliyken uzun pil ömrü, takılıyken her şey eskisi gibi.

Kullanım:
  pilmodu.py durum                      -> tek satır JSON
  pilmodu.py mod tasarruf|guc|otomatik  -> uygular, JSON basar
  pilmodu.py otomatik                   -> zamanlanmış görevin çağırdığı komut (pil/fiş tarafını uygular)
  pilmodu.py kur                        -> yedek + plan + görev + kısayol + hemen uygula
  pilmodu.py kaldir                     -> geri_al ile aynı
Ek: --bildir (kısayollar için küçük bilgi kutusu gösterir)
"""
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sistem as s  # noqa: E402

KLASOR = os.path.join(os.environ["LOCALAPPDATA"], "PilModu")
DURUM = os.path.join(KLASOR, "durum.json")
YEDEK_KOK = os.path.join(KLASOR, "yedek")
GUNLUK = os.path.join(KLASOR, "pilmodu.log")

PLAN = "e0b3b5c1-6a4f-4d2e-8c7a-91f0d2b6a3e7"
PLAN_ADI = "Pil Uzun Ömür"
PLAN_ACIKLAMA = "Pilde uzun ömür (PilModu). Fişteyken Dengeli ile aynı."
GOREV = "PilModu Otomatik"
KISAYOLLAR = {"Pil - Güç lazım": "guc", "Pil - Tasarruf": "tasarruf"}
PIL_HZ = 60
MODLAR = ("tasarruf", "guc", "otomatik")

P = "54533251-82be-4824-96c1-47b60b740d00"  # işlemci
BOOST = (P, "be337238-0d82-4146-a960-4f3749d470c7")
EPP = (P, "36687f9e-e3a5-4dbf-b1dc-15eb381c6863")
EPP1 = (P, "36687f9e-e3a5-4dbf-b1dc-15eb381c6864")
GRAFIK = ("e276e160-7cb0-43c6-b20b-73f5dce39954", "a1662ab2-9d34-4e53-ba8b-2639b9e20857")
UYKU = ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "29f6c1db-86da-48c5-9fdb-f2b67b1f44da")

# Her iki modda da geçerli DC değerleri: (alt grup, ayar, değer, açıklama)
ORTAK_DC = [
    (P, "893dee8e-2bef-41e0-89c6-b55d0929964c", 5, "En düşük işlemci durumu %5"),
    ("501a4d13-42af-4429-9fd1-a8218c268e20", "ee12f906-d277-404b-b6da-e5fa1a576df5", 2, "PCIe bağlantı durumu: en yüksek tasarruf"),
    ("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", 1, "USB seçici askıya alma: açık"),
    ("19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a", 2, "Kablosuz bağdaştırıcı: orta tasarruf"),
    ("9596fb26-9850-41fd-ac3e-f7c3c00afd4b", "10778347-1370-4ee0-8bbd-33bdacaade49", 0, "Video kalite eğilimi: güç tasarrufu"),
    ("9596fb26-9850-41fd-ac3e-f7c3c00afd4b", "34c7b99f-9a6d-4b3c-8dc7-b6693b78cef4", 2, "Video oynatırken: güç tasarrufu"),
    ("7516b95f-f776-4464-8c53-06167f40cc99", "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e", 180, "Ekranı kapat: 3 dk"),
    ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "9d7815a6-7ee4-497e-8888-515a05f02364", 1800, "Hazırda beklet: 30 dk"),
    ("de830923-a562-41af-a086-e3a2c6bad2da", "e69653ca-cf7f-4f05-aa73-cb833fa90ad4", 30, "Enerji Tasarrufu otomatik: %30"),
]
# Moda göre değişen DC değerleri
MOD_DC = {
    "tasarruf": {BOOST: 0, EPP: 80, EPP1: 80, GRAFIK: 0, UYKU: 180},
    "guc": {BOOST: 4, EPP: 40, EPP1: 40, GRAFIK: 1, UYKU: 900},
}
MOD_OVERLAY_DC = {"tasarruf": s.OVERLAY_VERIMLI, "guc": s.OVERLAY_DENGELI}


# --- yardımcılar ---------------------------------------------------------------------
def gunluk(msg):
    os.makedirs(KLASOR, exist_ok=True)
    try:
        if os.path.exists(GUNLUK) and os.path.getsize(GUNLUK) > 256_000:
            os.replace(GUNLUK, GUNLUK + ".1")
        with open(GUNLUK, "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except OSError:
        pass


def durum_oku():
    try:
        with open(DURUM, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def durum_yaz(d):
    os.makedirs(KLASOR, exist_ok=True)
    tmp = DURUM + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DURUM)


def uyari_ekle(d, metin):
    """Kalıcı uyarı (24 saat tutulur)."""
    simdi = time.time()
    liste = [u for u in d.get("uyarilar", []) if simdi - u.get("t", 0) < 86400 and u.get("m") != metin]
    liste.append({"t": simdi, "m": f"{metin} ({dt.datetime.now():%d.%m %H:%M})"})
    d["uyarilar"] = liste[-5:]


def etkin_mod(d):
    """Pildeyken uygulanacak profil: tasarruf veya guc."""
    return "guc" if d.get("mod") == "guc" else "tasarruf"


def hedef_enerji_tasarrufu(mod, pilde):
    """Seçilen mod fişte de geçerlidir; otomatik yalnızca pilde açar."""
    if mod == "guc":
        return False
    return True if mod == "tasarruf" else pilde


def hedef_pil_hz(profil, liste):
    if profil == "guc":
        uygun = [h for h in liste if h <= 144]
        tercih = 120 if 120 in liste else (max(uygun) if uygun else None)
        return tercih or (min(liste) if liste else PIL_HZ)
    return PIL_HZ if PIL_HZ in liste else (min(liste) if liste else PIL_HZ)


# --- uygulama ------------------------------------------------------------------------
def plan_dc_uygula(profil):
    for alt, ayar, deger, _ in ORTAK_DC:
        if s.deger_oku(PLAN, alt, ayar) is not None and s.deger_oku(PLAN, alt, ayar) != deger:
            s.dc_yaz(PLAN, alt, ayar, deger)
    for (alt, ayar), deger in MOD_DC[profil].items():
        mevcut = s.deger_oku(PLAN, alt, ayar)
        if mevcut is not None and mevcut != deger:
            s.dc_yaz(PLAN, alt, ayar, deger)
    # Değerlerin etkili olması için planı (yeniden) etkinleştir
    s.plan_etkinlestir(PLAN)


def uygula(d, neden):
    """Mevcut güç kaynağına ve moda göre her şeyi ayarlar. d güncellenir."""
    t0 = time.perf_counter()
    pilde = s.pilde_mi()
    kaynak = "pil" if pilde else "fis"
    onceki_kaynak = d.get("son_kaynak")

    # Güç modu: fişe takıldıktan sonra pile geçilince otomatiğe dön (tasarruf olsaydı fişte de yavaş kalırdı)
    if kaynak == "fis" and onceki_kaynak == "pil" and d.get("mod") == "guc":
        d["guc_sonrasi_fis"] = True
    if kaynak == "pil" and d.get("mod") == "guc" and d.get("guc_sonrasi_fis"):
        d["mod"] = "otomatik"
        d.pop("guc_sonrasi_fis", None)
        gunluk("güç modu: fiş sonrası pile geçildi, otomatiğe dönüldü")

    profil = etkin_mod(d)

    # 1) Plan etkin ve DC değerleri profile uygun
    if s.plan_var_mi(PLAN):
        if s.aktif_plan() != PLAN:
            uyari_ekle(d, f"Etkin plan '{s.plan_adi(s.aktif_plan())}' idi; '{PLAN_ADI}' yeniden seçildi")
        plan_dc_uygula(profil)
    else:
        uyari_ekle(d, f"'{PLAN_ADI}' planı yok; 'pilmodu.py kur' çalıştırın")

    # 2) Pildeki güç modu (overlay)
    hedef_ov = MOD_OVERLAY_DC[profil]
    ac_ov, dc_ov = s.overlay_oku()
    beklenen = d.get("beklenen_overlay_dc")
    if beklenen and dc_ov != beklenen:
        ad = s.OVERLAY_ADLARI.get(dc_ov, dc_ov)
        uyari_ekle(d, f"Pildeki güç modu dışarıdan '{ad}' yapılmış (Kontrol Merkezi veya Ayarlar); yeniden ayarlandı")
        gunluk(f"overlay DC dışarıdan değişmiş: {dc_ov} (beklenen {beklenen})")
    if dc_ov != hedef_ov and not s.overlay_dc_yaz(hedef_ov):
        uyari_ekle(d, "Pildeki güç modu ayarlanamadı: Ayarlar > Sistem > Güç ve pil > Güç modu > Pilde")
    d["beklenen_overlay_dc"] = hedef_ov

    # 3) Windows enerji tasarrufu (işlemci hızını asıl belirleyen, fişte de)
    et = s.enerji_tasarrufu_oku()
    if et is not None:
        d.setdefault("onceki_enerji_tasarrufu", et)  # geri_al için
        hedef_et = hedef_enerji_tasarrufu(d.get("mod"), pilde)
        if et != hedef_et:
            ok = s.enerji_tasarrufu_yaz(hedef_et)
            gunluk(f"enerji tasarrufu {'açıldı' if hedef_et else 'kapatıldı'}: {'tamam' if ok else 'OLMADI'}")
            if not ok:
                uyari_ekle(d, "Windows enerji tasarrufu değiştirilemedi: Ayarlar > Sistem > Güç ve pil > Enerji tasarrufu")

    # 4) Dahili panel yenileme hızı
    panel = s.dahili_panel()
    if panel:
        hz = s.panel_hz(panel["ad"])
        liste = s.panel_hz_listesi(panel["ad"])
        pil_hz_degerleri = {hedef_pil_hz("tasarruf", liste), hedef_pil_hz("guc", liste)}
        if pilde:
            # fişteki son seçimi hatırla (kullanıcı fişte 300 Hz'e geçtiyse onu geri getiririz)
            if hz and hz not in pil_hz_degerleri:
                d["fis_hz"] = hz
            hedef = hedef_pil_hz(profil, liste)
        else:
            if hz and hz not in pil_hz_degerleri and onceki_kaynak == "fis":
                d["fis_hz"] = hz
            hedef = d.get("fis_hz") or (max(liste) if liste else hz)
            if hedef not in liste and liste:
                hedef = max(liste)
        if hedef and hz != hedef:
            ok, msg = s.panel_hz_ayarla(panel["ad"], hedef)
            gunluk(f"panel {panel['ad']} {hz}->{hedef} Hz: {msg}")
            if not ok:
                uyari_ekle(d, f"Yenileme hızı {hedef} Hz yapılamadı ({msg})")
    d["son_kaynak"] = kaynak
    d["son_uygulama"] = dt.datetime.now().isoformat(timespec="seconds")
    gunluk(f"uygula ({neden}): kaynak={kaynak} mod={d.get('mod')} profil={profil} "
           f"{(time.perf_counter() - t0) * 1000:.0f} ms")
    return d


# --- durum ----------------------------------------------------------------------------
def durum_json(d=None):
    d = d if d is not None else durum_oku()
    uyarilar = [u["m"] for u in d.get("uyarilar", []) if time.time() - u.get("t", 0) < 86400]
    pilde = s.pilde_mi()
    aktif = s.aktif_plan()
    ac_ov, dc_ov = s.overlay_oku()
    panel = s.dahili_panel()
    hz = s.panel_hz(panel["ad"]) if panel else None
    if not d.get("kurulu"):
        uyarilar.append("Pil modu kurulu değil ('pilmodu.py kur')")
    else:
        if aktif != PLAN:
            uyarilar.append(f"Etkin plan '{PLAN_ADI}' değil")
        hedef_ov = MOD_OVERLAY_DC[etkin_mod(d)]
        if dc_ov != hedef_ov:
            uyarilar.append(f"Pildeki güç modu '{s.OVERLAY_ADLARI.get(dc_ov, dc_ov)}' "
                            f"(beklenen '{s.OVERLAY_ADLARI[hedef_ov]}'); Kontrol Merkezi değiştirmiş olabilir")
        if panel is None:
            uyarilar.append("Dahili panel etkin değil (kapak kapalı veya yalnız harici ekran)")
        elif pilde and hz and hz > 144:
            uyarilar.append(f"Pildeyken panel {hz} Hz'de")
    return {
        "mod": d.get("mod", "otomatik"),
        "kaynak": "pil" if pilde else "fis",
        "plan": s.plan_adi(aktif) or aktif,
        "hz": int(hz) if hz else 0,
        "overlay_dc": dc_ov,
        "overlay_ac": ac_ov,
        "enerji_tasarrufu": s.enerji_tasarrufu_oku(),
        "dgpu_direkt": bool(panel and "NVIDIA" in panel.get("adaptor", "").upper()),
        "uyarilar": uyarilar,
    }


def yazdir(obj):
    out = json.dumps(obj, ensure_ascii=False)
    try:
        sys.stdout.buffer.write(out.encode("utf-8") + b"\n")
        sys.stdout.flush()
    except (AttributeError, OSError):
        pass  # pythonw: stdout yok


# --- komutlar -------------------------------------------------------------------------
def komut_mod(mod, bildir=False):
    if mod not in MODLAR:
        raise SystemExit(f"bilinmeyen mod: {mod} (tasarruf|guc|otomatik)")
    d = durum_oku()
    d["mod"] = mod
    d.pop("guc_sonrasi_fis", None)
    d["son_kaynak"] = "pil" if s.pilde_mi() else "fis"
    if d.get("kurulu"):
        uygula(d, f"mod {mod}")
    durum_yaz(d)
    j = durum_json(d)
    yazdir(j)
    if bildir:
        adlar = {"guc": "Güç lazım", "tasarruf": "Tasarruf", "otomatik": "Otomatik"}
        et = j["enerji_tasarrufu"]
        ek = "" if et is None else f"\nWindows enerji tasarrufu {'açık' if et else 'kapalı'}."
        s.kisa_bildirim("Pil modu", f"{adlar[mod]} modu etkin. Panel {j['hz']} Hz.{ek}")


def komut_otomatik():
    d = durum_oku()
    if not d.get("kurulu"):
        return
    uygula(d, "otomatik")
    durum_yaz(d)


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    bildir = "--bildir" in argv
    argv = [a for a in argv if a != "--bildir"]
    k = argv[0]
    try:
        if k == "durum":
            yazdir(durum_json())
        elif k == "mod" and len(argv) > 1:
            komut_mod(argv[1], bildir)
        elif k == "otomatik":
            komut_otomatik()
        elif k == "kur":
            import kurulum
            kurulum.kur()
            yazdir(durum_json())
        elif k in ("kaldir", "geri_al"):
            import kurulum
            kurulum.geri_al()
        else:
            print(__doc__)
            return 1
    except Exception as e:  # görevden çağrıldığında iz bırak
        gunluk(f"HATA {k}: {e!r}")
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
