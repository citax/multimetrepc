"""Düşük seviye Windows sarmalayıcıları (yalnızca ctypes, yönetici gerektirmez).

- Güç planı okuma/yazma (powrprof.dll)
- Güç modu overlay'i (Ayarlar > Güç modu: Fişte / Pilde)
- Dahili panelin yenileme hızı (QueryDisplayConfig + ChangeDisplaySettingsExW)
- Güç kaynağı (GetSystemPowerStatus)
"""
import ctypes
import subprocess
import time
import uuid
import winreg
from ctypes import wintypes

powrprof = ctypes.WinDLL("powrprof.dll")
user32 = ctypes.WinDLL("user32.dll")
kernel32 = ctypes.WinDLL("kernel32.dll")

CREATE_NO_WINDOW = 0x08000000

# --- GUID'ler -----------------------------------------------------------------
DENGELI = "381b4222-f694-41f0-9685-ff5bb260df2e"          # Balanced
OVERLAY_VERIMLI = "961cc777-2547-4f9d-8174-7d86181b8a7a"   # En iyi güç verimliliği
OVERLAY_DENGELI = "00000000-0000-0000-0000-000000000000"   # Dengeli (overlay yok)
OVERLAY_PERFORMANS = "ded574b5-45a0-4f42-8737-46345c09c238"  # En iyi performans
OVERLAY_ADLARI = {
    OVERLAY_VERIMLI: "En iyi güç verimliliği",
    OVERLAY_DENGELI: "Dengeli",
    OVERLAY_PERFORMANS: "En iyi performans",
    "3af9b8d9-7c97-431d-ad78-34a8bfea439f": "Daha iyi performans (eski)",
}


class GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, s):
        g = cls()
        ctypes.memmove(g.b, uuid.UUID(s).bytes_le, 16)
        return g

    def __str__(self):
        return str(uuid.UUID(bytes_le=bytes(self.b)))


def calistir(args, kontrol=True):
    """Konsol penceresi açmadan komut çalıştırır (pythonw altında da)."""
    r = subprocess.run(args, capture_output=True, creationflags=CREATE_NO_WINDOW)
    cikti = r.stdout.decode("mbcs", "replace") + r.stderr.decode("mbcs", "replace")
    if kontrol and r.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, args))} -> {r.returncode}: {cikti.strip()}")
    return r.returncode, cikti


# --- Güç planı ------------------------------------------------------------------
def aktif_plan():
    p = ctypes.POINTER(GUID)()
    if powrprof.PowerGetActiveScheme(None, ctypes.byref(p)) != 0:
        raise OSError("PowerGetActiveScheme")
    s = str(p.contents)
    kernel32.LocalFree(p)
    return s


def plan_etkinlestir(guid):
    r = powrprof.PowerSetActiveScheme(None, ctypes.byref(GUID.of(guid)))
    if r != 0:
        calistir(["powercfg", "/setactive", guid])


def plan_adi(guid):
    g = GUID.of(guid)
    boyut = wintypes.DWORD(0)
    if powrprof.PowerReadFriendlyName(None, ctypes.byref(g), None, None, None, ctypes.byref(boyut)) != 0:
        return None
    buf = ctypes.create_string_buffer(boyut.value)
    powrprof.PowerReadFriendlyName(None, ctypes.byref(g), None, None, buf, ctypes.byref(boyut))
    return buf.raw.decode("utf-16le").rstrip("\0")


def plan_var_mi(guid):
    return plan_adi(guid) is not None


def deger_oku(plan, alt, ayar, dc=True):
    v = wintypes.DWORD()
    fn = powrprof.PowerReadDCValueIndex if dc else powrprof.PowerReadACValueIndex
    r = fn(None, ctypes.byref(GUID.of(plan)), ctypes.byref(GUID.of(alt)), ctypes.byref(GUID.of(ayar)), ctypes.byref(v))
    return v.value if r == 0 else None


def dc_yaz(plan, alt, ayar, deger):
    r = powrprof.PowerWriteDCValueIndex(None, ctypes.byref(GUID.of(plan)), ctypes.byref(GUID.of(alt)),
                                        ctypes.byref(GUID.of(ayar)), wintypes.DWORD(deger))
    if r != 0:  # API reddederse powercfg ile dene
        calistir(["powercfg", "/setdcvalueindex", plan, alt, ayar, str(deger)])


# --- Güç modu overlay'i -----------------------------------------------------------
def overlay_oku():
    """(fişte, pilde) kullanıcının seçtiği güç modu GUID'leri."""
    sonuc = []
    for fn in ("PowerGetUserConfiguredACPowerMode", "PowerGetUserConfiguredDCPowerMode"):
        g = GUID()
        if getattr(powrprof, fn)(ctypes.byref(g)) == 0:
            sonuc.append(str(g))
        else:
            sonuc.append(None)
    if None in sonuc:  # eski Windows: kayıt defterinden oku
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes")
        sonuc = [winreg.QueryValueEx(k, n)[0] for n in ("ActiveOverlayAcPowerScheme", "ActiveOverlayDcPowerScheme")]
    return sonuc[0], sonuc[1]


def overlay_etkin():
    g = GUID()
    powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(g))
    return str(g)


def overlay_dc_yaz(guid):
    """Pildeki güç modunu ayarlar (fişte olsa bile). Başarılıysa True."""
    r = powrprof.PowerSetUserConfiguredDCPowerMode(ctypes.byref(GUID.of(guid)))
    if r != 0 and pilde_mi():
        r = powrprof.PowerSetActiveOverlayScheme(ctypes.byref(GUID.of(guid)))
    return overlay_oku()[1] == guid


def overlay_ac_yaz(guid):
    r = powrprof.PowerSetUserConfiguredACPowerMode(ctypes.byref(GUID.of(guid)))
    if r != 0 and not pilde_mi():
        r = powrprof.PowerSetActiveOverlayScheme(ctypes.byref(GUID.of(guid)))
    return overlay_oku()[0] == guid


# --- Enerji tasarrufu ---------------------------------------------------------------
# Windows 11 24H2'nin "Enerji tasarrufu" anahtarı. Fişteyken de çalışır ve işlemciyi ~2 GHz'e indirir. Belgeli bir
# API'si yok (plandaki şarj eşiği fişteyken etkisiz). Ayarlar uygulaması bu WNF durumunu yayımlar, Windows'un güç
# hizmeti de değeri kayıt defterine yazar: 1 = açık, 2 = kapalı. Yönetici gerekmez. 28.12.2026'da ölçüldü.
WNF_ENERJI_TASARRUFU = 0x41C6013DA3BC3075
ntdll = ctypes.WinDLL("ntdll.dll")


def enerji_tasarrufu_oku():
    """True açık, False kapalı, None bu Windows'ta yok."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Power") as k:
            return {1: True, 2: False}.get(winreg.QueryValueEx(k, "EnergySaverState")[0])
    except OSError:
        return None


def enerji_tasarrufu_yaz(acik):
    """Anahtarı çevirir; Windows'un uyguladığı görülürse True."""
    if enerji_tasarrufu_oku() == acik:
        return True
    ad = ctypes.c_uint64(WNF_ENERJI_TASARRUFU)
    deger = wintypes.DWORD(1 if acik else 2)
    if ntdll.NtUpdateWnfStateData(ctypes.byref(ad), ctypes.byref(deger), 4, None, None, 0, 0) != 0:
        return False
    for _ in range(20):
        if enerji_tasarrufu_oku() == acik:
            return True
        time.sleep(0.05)
    return False


# --- Güç kaynağı ------------------------------------------------------------------
class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]


def guc_durumu():
    s = SYSTEM_POWER_STATUS()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return s


def pilde_mi():
    return guc_durumu().ACLineStatus == 0


# --- Ekran ------------------------------------------------------------------------
class DEVMODEW(ctypes.Structure):
    _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
                ("dmFields", wintypes.DWORD), ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32),
                ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD),
                ("dmICMIntent", wintypes.DWORD), ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
                ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
                ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", ctypes.c_long)]


class DC_PATH_SOURCE(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("statusFlags", ctypes.c_uint32)]


class DC_PATH_TARGET(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32), ("modeInfoIdx", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("refreshNum", ctypes.c_uint32), ("refreshDen", ctypes.c_uint32),
                ("scanLineOrdering", ctypes.c_uint32), ("targetAvailable", wintypes.BOOL),
                ("statusFlags", ctypes.c_uint32)]


class DC_PATH_INFO(ctypes.Structure):
    _fields_ = [("sourceInfo", DC_PATH_SOURCE), ("targetInfo", DC_PATH_TARGET), ("flags", ctypes.c_uint32)]


class DC_HEADER(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32), ("adapterId", LUID), ("id", ctypes.c_uint32)]


class DC_SOURCE_NAME(ctypes.Structure):
    _fields_ = [("header", DC_HEADER), ("viewGdiDeviceName", wintypes.WCHAR * 32)]


class DC_TARGET_NAME(ctypes.Structure):
    _fields_ = [("header", DC_HEADER), ("flags", ctypes.c_uint32), ("outputTechnology", ctypes.c_uint32),
                ("edidManufactureId", ctypes.c_uint16), ("edidProductCodeId", ctypes.c_uint16),
                ("connectorInstance", ctypes.c_uint32), ("monitorFriendlyDeviceName", wintypes.WCHAR * 64),
                ("monitorDevicePath", wintypes.WCHAR * 128)]


DAHILI_CIKISLAR = {0x80000000, 6, 11, 13}  # INTERNAL, LVDS, eDP, UDI gömülü


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128),
                ("StateFlags", wintypes.DWORD), ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]


def dahili_panel():
    """Dahili panelin GDI adı (\\\\.\\DISPLAYn), adaptör adı ve monitör yolu; yoksa None (kapak kapalı vb.)."""
    np_, nm = ctypes.c_uint32(), ctypes.c_uint32()
    QDC_ONLY_ACTIVE_PATHS = 2
    if user32.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(np_), ctypes.byref(nm)) != 0:
        return None
    yollar = (DC_PATH_INFO * np_.value)()
    modlar = (ctypes.c_ubyte * (64 * max(nm.value, 1)))()
    if user32.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(np_), yollar, ctypes.byref(nm), modlar, None) != 0:
        return None
    for i in range(np_.value):
        y = yollar[i]
        if y.targetInfo.outputTechnology not in DAHILI_CIKISLAR:
            continue
        kaynak = DC_SOURCE_NAME()
        kaynak.header.type, kaynak.header.size = 1, ctypes.sizeof(kaynak)
        kaynak.header.adapterId, kaynak.header.id = y.sourceInfo.adapterId, y.sourceInfo.id
        if user32.DisplayConfigGetDeviceInfo(ctypes.byref(kaynak)) != 0:
            continue
        hedef = DC_TARGET_NAME()
        hedef.header.type, hedef.header.size = 2, ctypes.sizeof(hedef)
        hedef.header.adapterId, hedef.header.id = y.targetInfo.adapterId, y.targetInfo.id
        user32.DisplayConfigGetDeviceInfo(ctypes.byref(hedef))
        ad = kaynak.viewGdiDeviceName
        adaptor = ""
        j = 0
        while True:
            dd = DISPLAY_DEVICEW()
            dd.cb = ctypes.sizeof(dd)
            if not user32.EnumDisplayDevicesW(None, j, ctypes.byref(dd), 0):
                break
            if dd.DeviceName == ad:
                adaptor = dd.DeviceString
                break
            j += 1
        return {"ad": ad, "adaptor": adaptor, "monitor": hedef.monitorDevicePath,
                "cikis": y.targetInfo.outputTechnology}
    return None


def _mevcut_mod(ad):
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(dm)
    if not user32.EnumDisplaySettingsW(ad, -1, ctypes.byref(dm)):  # ENUM_CURRENT_SETTINGS
        return None
    return dm


def panel_hz(ad):
    dm = _mevcut_mod(ad)
    return int(dm.dmDisplayFrequency) if dm else None


def panel_mod(ad):
    dm = _mevcut_mod(ad)
    if not dm:
        return None
    return {"genislik": dm.dmPelsWidth, "yukseklik": dm.dmPelsHeight, "bpp": dm.dmBitsPerPel,
            "hz": dm.dmDisplayFrequency}


def panel_hz_listesi(ad):
    """Mevcut çözünürlükte panelin sunduğu yenileme hızları."""
    dm = _mevcut_mod(ad)
    if not dm:
        return []
    hz = set()
    j = 0
    while True:
        m = DEVMODEW()
        m.dmSize = ctypes.sizeof(m)
        if not user32.EnumDisplaySettingsW(ad, j, ctypes.byref(m)):
            break
        j += 1
        if (m.dmPelsWidth, m.dmPelsHeight, m.dmBitsPerPel) == (dm.dmPelsWidth, dm.dmPelsHeight, dm.dmBitsPerPel):
            hz.add(int(m.dmDisplayFrequency))
    return sorted(hz)


def panel_hz_ayarla(ad, hz):
    """Yalnızca verilen ekranın yenileme hızını değiştirir. (başarılı, mesaj)"""
    dm = _mevcut_mod(ad)
    if not dm:
        return False, "ekran bulunamadı"
    if dm.dmDisplayFrequency == hz:
        return True, "zaten"
    dm.dmDisplayFrequency = hz
    dm.dmFields = 0x400000  # DM_DISPLAYFREQUENCY
    CDS_UPDATEREGISTRY, CDS_TEST = 0x1, 0x2
    r = user32.ChangeDisplaySettingsExW(ad, ctypes.byref(dm), None, CDS_TEST, None)
    if r != 0:
        return False, f"test reddedildi ({r})"
    r = user32.ChangeDisplaySettingsExW(ad, ctypes.byref(dm), None, CDS_UPDATEREGISTRY, None)
    return r == 0, f"ChangeDisplaySettingsExW={r}"


# --- Bildirim -----------------------------------------------------------------------
def kisa_bildirim(baslik, metin, ms=2500):
    """Kendiliğinden kapanan küçük bilgi kutusu (kısayollar için)."""
    try:
        fn = user32.MessageBoxTimeoutW
        fn.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT, wintypes.WORD, wintypes.DWORD]
        fn(None, metin, baslik, 0x40 | 0x40000, 0, ms)  # MB_ICONINFORMATION | MB_TOPMOST
    except Exception:
        pass
