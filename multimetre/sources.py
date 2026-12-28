"""Low-level data sources. All in-process (ctypes / pywin32 / NVML); nothing here
spawns a child process. Every reader returns None for a value it cannot read:
the monitor never invents numbers."""
import ctypes
import ctypes.wintypes as wt
import logging
import os
import struct
import time
import uuid
import winreg

import win32api
import win32con
import win32pdh

log = logging.getLogger("multimetre.sources")

# --------------------------------------------------------------------------
# helpers


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_str(cls, s):
        u = uuid.UUID(s)
        g = cls()
        g.Data1, g.Data2, g.Data3 = u.time_low, u.time_mid, u.time_hi_version
        for i, b in enumerate(u.bytes[8:]):
            g.Data4[i] = b
        return g

    def __str__(self):
        b = bytes(self.Data4)
        return str(uuid.UUID(fields=(self.Data1, self.Data2, self.Data3, b[0], b[1],
                                     int.from_bytes(b[2:], "big"))))


def luid_key(high, low):
    """Same spelling as the GPU perf-counter instance names: 0x00000000_0x0000EE49."""
    return "0x%08X_0x%08X" % (high & 0xFFFFFFFF, low & 0xFFFFFFFF)


# --------------------------------------------------------------------------
# Battery: CallNtPowerInformation(SystemBatteryState). Same numbers as WMI
# root\wmi BatteryStatus (verified: DischargeRate == -Rate), but ~0.1 ms instead
# of 6-18 ms per call. Voltage and static data come from the battery IOCTLs.


class _SBS(ctypes.Structure):
    _fields_ = [("AcOnLine", ctypes.c_ubyte), ("BatteryPresent", ctypes.c_ubyte),
                ("Charging", ctypes.c_ubyte), ("Discharging", ctypes.c_ubyte),
                ("Spare1", ctypes.c_ubyte * 3), ("Tag", ctypes.c_ubyte),
                ("MaxCapacity", wt.DWORD), ("RemainingCapacity", wt.DWORD),
                ("Rate", ctypes.c_int32), ("EstimatedTime", wt.DWORD),
                ("DefaultAlert1", wt.DWORD), ("DefaultAlert2", wt.DWORD)]


_powrprof = ctypes.WinDLL("powrprof")


def battery_state():
    s = _SBS()
    r = _powrprof.CallNtPowerInformation(5, None, 0, ctypes.byref(s), ctypes.sizeof(s))
    if r != 0:
        return None
    rate = s.Rate
    if rate == -2147483648:  # BATTERY_UNKNOWN_RATE
        rate = None
    out = {
        "on_ac": bool(s.AcOnLine),
        "present": bool(s.BatteryPresent),
        "charging": bool(s.Charging),
        "remaining_mwh": s.RemainingCapacity or None,
        "full_mwh": s.MaxCapacity or None,
        "discharge_w": None,
        "charge_w": None,
    }
    if rate is not None:
        if rate < 0:
            out["discharge_w"] = round(-rate / 1000.0, 2)
        elif rate > 0:
            out["charge_w"] = round(rate / 1000.0, 2)
        elif not s.AcOnLine:
            out["discharge_w"] = 0.0
    if out["remaining_mwh"] and out["full_mwh"]:
        out["pct"] = round(100.0 * out["remaining_mwh"] / out["full_mwh"], 1)
    else:
        out["pct"] = None
    return out


class _SPDID(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("g", GUID), ("Flags", wt.DWORD), ("Reserved", ctypes.c_size_t)]


class _BQI(ctypes.Structure):
    _fields_ = [("Tag", wt.ULONG), ("Level", ctypes.c_int), ("AtRate", wt.LONG)]


class _BI(ctypes.Structure):
    _fields_ = [("Cap", wt.ULONG), ("Tech", ctypes.c_ubyte), ("R", ctypes.c_ubyte * 3), ("Chem", ctypes.c_ubyte * 4),
                ("Design", wt.ULONG), ("Full", wt.ULONG), ("A1", wt.ULONG), ("A2", wt.ULONG), ("Bias", wt.ULONG),
                ("Cycle", wt.ULONG)]


class _BWS(ctypes.Structure):
    _fields_ = [("Tag", wt.ULONG), ("Timeout", wt.ULONG), ("PS", wt.ULONG), ("Lo", wt.ULONG), ("Hi", wt.ULONG)]


class _BS(ctypes.Structure):
    _fields_ = [("PS", wt.ULONG), ("Cap", wt.ULONG), ("V", wt.ULONG), ("Rate", wt.LONG)]


class BatteryIoctl:
    """The battery class driver's IOCTLs (what WMI root\\wmi BatteryStatus /
    BatteryStaticData / BatteryFullChargedCapacity / BatteryCycleCount wrap),
    opened directly: works without admin, ~0.1 ms per call and no COM/WMI
    runtime in the process (saves ~6 MB RAM and 6-18 ms per read)."""
    GUID_BATTERY = "72631e54-78a4-11d0-bcf7-00aa00b7b32a"

    def __init__(self):
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32.CreateFileW.restype = ctypes.c_void_p
        self.k32.CreateFileW.argtypes = [ctypes.c_wchar_p, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD,
                                         ctypes.c_void_p]
        self.k32.DeviceIoControl.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p,
                                             wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
        self.k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.h = None
        self.tag = None
        self._open()

    def _path(self):
        sa = ctypes.WinDLL("setupapi")
        sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
        sa.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, wt.DWORD]
        sa.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
                                                   ctypes.c_void_p]
        sa.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
                                                        ctypes.c_void_p, ctypes.c_void_p]
        sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
        g = GUID.from_str(self.GUID_BATTERY)
        hdev = sa.SetupDiGetClassDevsW(ctypes.byref(g), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
        if not hdev or hdev == ctypes.c_void_p(-1).value:
            return None
        try:
            d = _SPDID()
            d.cbSize = ctypes.sizeof(d)
            if not sa.SetupDiEnumDeviceInterfaces(hdev, None, ctypes.byref(g), 0, ctypes.byref(d)):
                return None
            req = wt.DWORD()
            sa.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(d), None, 0, ctypes.byref(req), None)
            buf = ctypes.create_string_buffer(req.value + 8)
            ctypes.memmove(buf, ctypes.byref(wt.DWORD(8)), 4)  # cbSize of the fixed part on x64
            if not sa.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(d), buf, req, None, None):
                return None
            return ctypes.wstring_at(ctypes.addressof(buf) + 4)
        finally:
            sa.SetupDiDestroyDeviceInfoList(hdev)

    def _open(self):
        path = self._path()
        if not path:
            return False
        h = self.k32.CreateFileW(path, 0x80000000 | 0x40000000, 3, None, 3, 0x80, None)
        if not h or h == ctypes.c_void_p(-1).value:
            return False
        self.h = h
        tag = wt.ULONG()
        if not self._ioctl(0x294040, wt.DWORD(0), tag) or not tag.value:
            return False
        self.tag = tag.value
        return True

    def _ioctl(self, code, inb, outb, outsize=None):
        n = wt.DWORD()
        return self.k32.DeviceIoControl(self.h, code, ctypes.byref(inb), ctypes.sizeof(inb), ctypes.byref(outb),
                                        outsize or ctypes.sizeof(outb), ctypes.byref(n), None)

    def status(self):
        """{voltage_mv, rate_mw, capacity_mwh} or None."""
        if self.tag is None and not self._open():
            return None
        bs = _BS()
        if not self._ioctl(0x29404C, _BWS(self.tag, 0, 0, 0, 0), bs):
            self.tag = None  # battery removed / tag changed: reopen next time
            return None
        return {"voltage_mv": bs.V or None, "rate_mw": None if bs.Rate == -2147483648 else bs.Rate,
                "capacity_mwh": bs.Cap}

    def voltage_mv(self):
        st = self.status()
        return st["voltage_mv"] if st else None

    def static(self):
        out = {"design_mwh": None, "full_mwh": None, "cycle_count": None, "maker": None, "chemistry": None,
               "device": None}
        if self.tag is None and not self._open():
            return out
        bi = _BI()
        if self._ioctl(0x294044, _BQI(self.tag, 0, 0), bi):
            out["design_mwh"] = bi.Design or None
            out["full_mwh"] = bi.Full or None
            out["cycle_count"] = bi.Cycle or None  # this battery reports 0 = unknown
            out["chemistry"] = bytes(bi.Chem).decode("ascii", "replace").strip("\0 ") or None
        for level, key in ((6, "maker"), (4, "device")):
            nm = ctypes.create_unicode_buffer(64)
            if self._ioctl(0x294044, _BQI(self.tag, level, 0), nm, 128):
                out[key] = nm.value.strip() or None
        return out


# --------------------------------------------------------------------------
# PDH performance counters (no admin needed)


class PdhSet:
    """A PDH query holding English counter paths; read() returns {path: {inst: val}}."""

    def __init__(self, paths):
        self.q = win32pdh.OpenQuery()
        self.counters = {}
        for p in paths:
            try:
                self.counters[p] = win32pdh.AddEnglishCounter(self.q, p)
            except Exception as e:
                log.warning("PDH counter unavailable %s: %s", p, e)
        try:
            win32pdh.CollectQueryData(self.q)
        except Exception:
            pass

    def read(self):
        out = {}
        try:
            win32pdh.CollectQueryData(self.q)
        except Exception as e:
            log.debug("pdh collect: %s", e)
            return out
        for p, c in self.counters.items():
            try:
                out[p] = win32pdh.GetFormattedCounterArray(c, win32pdh.PDH_FMT_DOUBLE | win32pdh.PDH_FMT_NOCAP100)
            except Exception:
                out[p] = None  # e.g. no data yet / no instances
        return out

    def close(self):
        try:
            win32pdh.CloseQuery(self.q)
        except Exception:
            pass


C_TEMP = r"\Thermal Zone Information(*)\High Precision Temperature"
C_PASSIVE = r"\Thermal Zone Information(*)\% Passive Limit"
C_THROTTLE = r"\Thermal Zone Information(*)\Throttle Reasons"
C_PERF = r"\Processor Information(_Total)\% Processor Performance"
C_UTIL = r"\Processor Information(_Total)\% Processor Utility"
C_COMMIT = r"\Memory\% Committed Bytes In Use"
C_COMMITTED = r"\Memory\Committed Bytes"
C_GPU_ENGINE = r"\GPU Engine(*)\Utilization Percentage"
C_METER = r"\Power Meter(*)\Power"
C_RAPL = r"\Energy Meter(*)\Power"  # AMD RAPL via Windows EMI, mW, no admin

FAST_COUNTERS = [C_TEMP, C_PASSIVE, C_THROTTLE, C_PERF, C_UTIL, C_COMMIT, C_COMMITTED, C_METER, C_RAPL]


def cpu_base_mhz():
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        mhz = winreg.QueryValueEx(k, "~MHz")[0]
        name = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        return int(mhz), name
    except Exception:
        return None, None


def parse_gpu_engines(arr):
    """GPU Engine instances look like
    pid_29860_luid_0x00000000_0x0000EE49_phys_0_eng_0_engtype_3D.
    Returns (per_adapter_util, per_pid) where
      per_adapter_util[luid] = max over engine types of the summed utilisation,
      per_pid[(pid, luid)] = (util, top_engtype)  - Task Manager's convention."""
    if not arr:
        return {}, {}
    by_pid = {}     # (pid, luid) -> {engtype: sum}
    by_ad = {}      # luid -> {engtype: sum}
    for inst, v in arr.items():
        if not v or v <= 0:
            continue
        try:
            parts = inst.split("_")
            pid = int(parts[1])
            luid = parts[3] + "_" + parts[4]
            et = inst.split("engtype_", 1)[1] or "?"
        except (IndexError, ValueError):
            continue
        d = by_pid.setdefault((pid, luid), {})
        d[et] = d.get(et, 0.0) + v
        a = by_ad.setdefault(luid, {})
        a[et] = a.get(et, 0.0) + v
    per_ad = {k: min(100.0, max(d.values())) for k, d in by_ad.items()}
    per_pid = {}
    for k, d in by_pid.items():
        et = max(d, key=d.get)
        per_pid[k] = (min(100.0, d[et]), et)
    return per_ad, per_pid


# --------------------------------------------------------------------------
# GPU adapters via DXGI (vtable calls through ctypes, no comtypes).
# CreateDXGIFactory1 + EnumAdapters1 + GetDesc1 read the kernel adapter list;
# they do not create a device or load the user-mode driver, so they do not wake
# a sleeping dGPU. Done at start-up and when an unknown LUID shows up.


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wt.DWORD), ("HighPart", wt.LONG)]


class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [("Description", wt.WCHAR * 128), ("VendorId", wt.UINT), ("DeviceId", wt.UINT),
                ("SubSysId", wt.UINT), ("Revision", wt.UINT),
                ("DedicatedVideoMemory", ctypes.c_size_t), ("DedicatedSystemMemory", ctypes.c_size_t),
                ("SharedSystemMemory", ctypes.c_size_t), ("AdapterLuid", _LUID), ("Flags", wt.UINT)]


def _vfn(obj, idx, restype, *argtypes):
    vtbl = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])


VENDORS = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel", 0x1414: "Microsoft"}


def dxgi_adapters():
    """[{luid, vendor, name, vram_mb}] for hardware adapters (software ones skipped)."""
    res = []
    try:
        dxgi = ctypes.WinDLL("dxgi")
        f = ctypes.c_void_p()
        iid = GUID.from_str("770aae78-f26f-4dba-a829-253c83d1b387")  # IDXGIFactory1
        if dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(f)) != 0:
            return res
        try:
            i = 0
            while True:
                a = ctypes.c_void_p()
                hr = _vfn(f, 12, ctypes.c_long, wt.UINT, ctypes.POINTER(ctypes.c_void_p))(f, i, ctypes.byref(a))
                if hr != 0:
                    break
                d = _DXGI_ADAPTER_DESC1()
                _vfn(a, 10, ctypes.c_long, ctypes.POINTER(_DXGI_ADAPTER_DESC1))(a, ctypes.byref(d))
                _vfn(a, 2, wt.ULONG)(a)  # Release
                i += 1
                if d.Flags & 2:  # DXGI_ADAPTER_FLAG_SOFTWARE
                    continue
                res.append({"luid": luid_key(d.AdapterLuid.HighPart, d.AdapterLuid.LowPart),
                            "vendor": VENDORS.get(d.VendorId, hex(d.VendorId)),
                            "name": d.Description.strip(),
                            "vram_mb": int(d.DedicatedVideoMemory >> 20)})
        finally:
            _vfn(f, 2, wt.ULONG)(f)
    except Exception as e:
        log.warning("DXGI enumeration failed: %s", e)
    return res


# --------------------------------------------------------------------------
# Device power state (D0 = awake, D3 = asleep) from the PnP manager:
# DEVPKEY_Device_PowerData. A pure kernel bookkeeping read - it never touches
# the device, so it is the safe way to see "is the dGPU awake?".


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wt.ULONG)]


class _CM_POWER_DATA(ctypes.Structure):
    _fields_ = [("PD_Size", wt.ULONG), ("PD_MostRecentPowerState", ctypes.c_int),
                ("PD_Capabilities", wt.ULONG), ("PD_D1Latency", wt.ULONG), ("PD_D2Latency", wt.ULONG),
                ("PD_D3Latency", wt.ULONG), ("PD_PowerStateMapping", ctypes.c_int * 7),
                ("PD_DeepestSystemWake", ctypes.c_int)]


class GpuDevicePower:
    DISPLAY_CLASS = "{4d36e968-e325-11ce-bfc1-08002be10318}"

    def __init__(self):
        self.cfg = ctypes.WinDLL("cfgmgr32")
        self.key = _DEVPROPKEY(GUID.from_str("a45c254e-df1c-4efd-8020-67d146a850e0"), 32)
        self.devs = {}  # vendor -> devinst
        try:
            ln = wt.ULONG()
            self.cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(ln), self.DISPLAY_CLASS, 0x200)
            buf = ctypes.create_unicode_buffer(ln.value + 2)
            if self.cfg.CM_Get_Device_ID_ListW(self.DISPLAY_CLASS, buf, ln, 0x200) == 0:
                for did in [x for x in buf[:ln.value].split("\0") if x]:
                    vendor = "NVIDIA" if "VEN_10DE" in did else "AMD" if "VEN_1002" in did else \
                        "Intel" if "VEN_8086" in did else None
                    if not vendor:
                        continue
                    dn = wt.DWORD()
                    if self.cfg.CM_Locate_DevNodeW(ctypes.byref(dn), did, 0) == 0:
                        self.devs[vendor] = dn.value
        except Exception as e:
            log.warning("cfgmgr32 device list failed: %s", e)

    def dstate(self, vendor):
        """0 = D0 (awake), 3 = D3 (asleep), 1/2 = D1/D2, None = unknown."""
        dn = self.devs.get(vendor)
        if dn is None:
            return None
        pd = _CM_POWER_DATA()
        t = wt.ULONG()
        sz = wt.ULONG(ctypes.sizeof(pd))
        r = self.cfg.CM_Get_DevNode_PropertyW(wt.DWORD(dn), ctypes.byref(self.key), ctypes.byref(t),
                                              ctypes.byref(pd), ctypes.byref(sz), 0)
        if r != 0 or pd.PD_MostRecentPowerState <= 0:
            return None
        return pd.PD_MostRecentPowerState - 1  # enum PowerDeviceD0 = 1


# --------------------------------------------------------------------------
# Display: refresh rate of the primary display and which GPU drives it.


def display_info():
    out = {"hz": None, "width": None, "height": None, "adapter": None, "dgpu_drives_display": None}
    try:
        s = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
        out.update(hz=int(s.DisplayFrequency), width=int(s.PelsWidth), height=int(s.PelsHeight))
    except Exception as e:
        log.debug("EnumDisplaySettings: %s", e)
    try:
        i = 0
        drives = False
        while True:
            try:
                dd = win32api.EnumDisplayDevices(None, i)
            except Exception:
                break
            i += 1
            if dd.StateFlags & 0x1:  # DISPLAY_DEVICE_ATTACHED_TO_DESKTOP
                if dd.StateFlags & 0x4:  # PRIMARY
                    out["adapter"] = dd.DeviceString
                if "VEN_10DE" in (dd.DeviceID or "").upper():
                    drives = True
        out["dgpu_drives_display"] = drives
    except Exception as e:
        log.debug("EnumDisplayDevices: %s", e)
    return out


# --------------------------------------------------------------------------
# Power plan and Windows power-mode overlay

OVERLAYS = {
    "961cc777-2547-4f9d-8174-7d86181b8a7a": ("verimli", "En iyi güç verimliliği"),
    "00000000-0000-0000-0000-000000000000": ("dengeli", "Dengeli"),
    "ded574b5-45a0-4f42-8737-46345c09c238": ("performans", "En iyi performans"),
}


def power_plan():
    out = {"plan": None, "plan_guid": None, "overlay_ac": None, "overlay_dc": None}
    try:
        p = ctypes.POINTER(GUID)()
        if _powrprof.PowerGetActiveScheme(None, ctypes.byref(p)) == 0:
            g = p.contents
            out["plan_guid"] = str(g)
            sz = wt.DWORD(0)
            _powrprof.PowerReadFriendlyName(None, p, None, None, None, ctypes.byref(sz))
            if sz.value:
                buf = ctypes.create_string_buffer(sz.value)
                if _powrprof.PowerReadFriendlyName(None, p, None, None, buf, ctypes.byref(sz)) == 0:
                    out["plan"] = buf.raw.decode("utf-16-le").rstrip("\0")
            ctypes.windll.kernel32.LocalFree(p)
    except Exception as e:
        log.debug("power plan: %s", e)
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes")
        for nm, key in (("ActiveOverlayAcPowerScheme", "overlay_ac"), ("ActiveOverlayDcPowerScheme", "overlay_dc")):
            try:
                g = winreg.QueryValueEx(k, nm)[0].lower()
                out[key] = OVERLAYS.get(g, (g, g))[0]
            except OSError:
                pass
    except OSError as e:
        log.debug("overlay: %s", e)
    return out


# --------------------------------------------------------------------------
# NVIDIA via NVML. Only called when the collector's wake rule allows it.

NV_THROTTLE = {  # nvmlClocksEventReason* bits
    0x8: "hw_slowdown", 0x20: "sw_thermal", 0x40: "hw_thermal", 0x80: "hw_power_brake",
    0x4: "sw_power_cap",
}
NV_THERMAL_MASK = 0x8 | 0x20 | 0x40 | 0x80


class Nvml:
    def __init__(self):
        self.ok = False
        self.h = None
        self.N = None
        try:
            import pynvml
            self.N = pynvml
        except Exception as e:
            log.warning("pynvml missing: %s", e)

    def init(self):
        if self.ok or self.N is None:
            return self.ok
        try:
            self.N.nvmlInit()
            self.h = self.N.nvmlDeviceGetHandleByIndex(0)
            self.ok = True
        except Exception as e:
            log.info("NVML init failed: %s", e)
            self.ok = False
        return self.ok

    def shutdown(self):
        if self.ok:
            try:
                self.N.nvmlShutdown()
            except Exception:
                pass
        self.ok = False
        self.h = None

    def read(self):
        if not self.init():
            return None
        N, h = self.N, self.h
        out = {}

        def g(key, fn):
            try:
                out[key] = fn()
            except Exception:
                out[key] = None
        g("gpu_temp", lambda: N.nvmlDeviceGetTemperature(h, 0))
        g("gpu_w", lambda: round(N.nvmlDeviceGetPowerUsage(h) / 1000.0, 1))
        g("gpu_util", lambda: N.nvmlDeviceGetUtilizationRates(h).gpu)
        g("gpu_clk", lambda: N.nvmlDeviceGetClockInfo(h, 0))
        g("gpu_memclk", lambda: N.nvmlDeviceGetClockInfo(h, 2))
        g("gpu_pstate", lambda: N.nvmlDeviceGetPerformanceState(h))
        g("gpu_thr", lambda: int(N.nvmlDeviceGetCurrentClocksEventReasons(h)))
        g("gpu_vram_mb", lambda: int(N.nvmlDeviceGetMemoryInfo(h).used >> 20))
        if all(v is None for v in out.values()):
            # driver went away (TDR, mode switch): drop the handle, retry later
            self.shutdown()
            return None
        return out


# --------------------------------------------------------------------------
# Processes: NtQuerySystemInformation(SystemProcessInformation) returns every
# process's name, CPU times and memory in one kernel call (~5 ms), where psutil's
# per-process API needed ~400 ms for 290 processes on this machine.

_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtQuerySystemInformation.restype = ctypes.c_long
_STATUS_INFO_LENGTH_MISMATCH = -1073741820  # 0xC0000004


class ProcessSnapshot:
    def __init__(self):
        self.bufsize = 1 << 20

    def take(self):
        """{pid: (name, create_time, cpu_100ns, private_ws_bytes)}"""
        for _ in range(5):
            buf = ctypes.create_string_buffer(self.bufsize)
            rl = wt.ULONG()
            st = _ntdll.NtQuerySystemInformation(5, buf, self.bufsize, ctypes.byref(rl))
            if st == _STATUS_INFO_LENGTH_MISMATCH:
                self.bufsize = max(self.bufsize * 2, rl.value + 65536)
                continue
            if st != 0:
                return {}
            break
        else:
            return {}
        raw = buf.raw
        base = ctypes.addressof(buf)
        out = {}
        off = 0
        unpack = struct.unpack_from
        while True:
            nxt = unpack("<I", raw, off)[0]
            priv_ws, = unpack("<q", raw, off + 8)
            ctime, utime, ktime = unpack("<qqq", raw, off + 32)
            nlen, = unpack("<H", raw, off + 56)
            nptr, = unpack("<Q", raw, off + 64)
            pid, = unpack("<Q", raw, off + 80)
            if nptr and nlen:
                s = nptr - base
                name = raw[s:s + nlen].decode("utf-16-le", "replace")
            else:
                name = "System Idle" if pid == 0 else "?"
            out[pid] = (name, ctime, utime + ktime, priv_ws)
            if nxt == 0:
                break
            off += nxt
        return out


# --------------------------------------------------------------------------
# Friendly names. Known names first, then the exe's FileDescription (looked up
# once per exe name, only for processes that make it into a top list).

KNOWN_NAMES = {
    "chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "firefox.exe": "Firefox",
    "opera.exe": "Opera", "brave.exe": "Brave", "msedgewebview2.exe": "Edge WebView (uygulama içi web)",
    "dwm.exe": "Masaüstü pencere yöneticisi (dwm)", "explorer.exe": "Dosya Gezgini / Masaüstü",
    "system": "Windows çekirdeği (System)", "registry": "Windows kayıt defteri",
    "msmpeng.exe": "Windows Defender (virüs taraması)", "mpdefendercoreservice.exe": "Windows Defender",
    "svchost.exe": "Windows hizmetleri (svchost)", "searchhost.exe": "Windows Arama",
    "searchindexer.exe": "Windows Arama dizinleyici", "tiworker.exe": "Windows Update (kurulum)",
    "trustedinstaller.exe": "Windows Update (kurulum)", "wuauclt.exe": "Windows Update",
    "audiodg.exe": "Windows ses motoru", "csrss.exe": "Windows (csrss)", "lsass.exe": "Windows güvenlik (lsass)",
    "memory compression": "Windows bellek sıkıştırma", "code.exe": "Visual Studio Code",
    "windowsterminal.exe": "Windows Terminal", "spotify.exe": "Spotify", "discord.exe": "Discord",
    "steam.exe": "Steam", "steamwebhelper.exe": "Steam", "vlc.exe": "VLC", "mpc-hc64.exe": "MPC-HC",
    "video.ui.exe": "Filmler ve TV", "microsoft.media.player.exe": "Medya Oynatıcı",
    "ms-teams.exe": "Microsoft Teams", "teams.exe": "Microsoft Teams", "onedrive.exe": "OneDrive",
    "python.exe": "Python", "pythonw.exe": "Python (arka plan)", "claude.exe": "Claude",
    "node.exe": "Node.js", "powershell.exe": "PowerShell", "pwsh.exe": "PowerShell",
    "nvcontainer.exe": "NVIDIA arka plan hizmeti", "nvdisplay.container.exe": "NVIDIA ekran hizmeti",
    "nvidia overlay.exe": "NVIDIA Overlay", "nvidia app.exe": "NVIDIA App",
    "controlcenter.exe": "Control Center (fan/performans)", "gcuservice.exe": "Control Center hizmeti (GCUService)",
    "phoneexperiencehost.exe": "Telefon Bağlantısı", "widgets.exe": "Windows Pencere Öğeleri",
    "shellexperiencehost.exe": "Windows kabuğu", "startmenuexperiencehost.exe": "Başlat menüsü",
    "textinputhost.exe": "Windows klavye/giriş", "runtimebroker.exe": "Windows (RuntimeBroker)",
    "wmiprvse.exe": "Windows WMI hizmeti", "conhost.exe": "Konsol penceresi",
    "obs64.exe": "OBS Studio", "blender.exe": "Blender", "bambustudio.exe": "Bambu Studio",
}


class NameResolver:
    def __init__(self):
        self.cache = {}

    def friendly(self, exe_name, pid=None):
        k = exe_name.lower()
        if k in KNOWN_NAMES:
            return KNOWN_NAMES[k]
        if k in self.cache:
            return self.cache[k]
        nice = None
        if pid:
            try:
                import psutil
                path = psutil.Process(pid).exe()
                nice = _file_description(path)
            except Exception:
                nice = None
        if not nice:
            nice = exe_name[:-4] if k.endswith(".exe") else exe_name
        if len(self.cache) > 2000:
            self.cache.clear()
        self.cache[k] = nice
        return nice


def _file_description(path):
    try:
        trans = win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation")
        if not trans:
            return None
        lang, cp = trans[0]
        d = win32api.GetFileVersionInfo(path, "\\StringFileInfo\\%04x%04x\\FileDescription" % (lang, cp))
        d = (d or "").strip()
        return d[:60] or None
    except Exception:
        return None


# Kontrol Merkezi (TongFang / Uniwill Control Center) keeps its performance mode in a plain JSON file. The names
# follow the order of the file's own *ProfileIndex keys (Gaming, Office, Turbo, Custom).
CC_MODES = {0: "Oyun", 1: "Ofis", 2: "Turbo", 3: "Özel"}


def control_center_mode():
    """{"cc_mode": name, "cc_since": time of the last change}, {} if this laptop has no Control Center."""
    import glob
    import json
    pat = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "OEM", "*", "AiStoneService", "MyControlCenter",
                       "UserPofiles", "MainOption.json")  # "UserPofiles" is the vendor's spelling
    try:
        p = glob.glob(pat)[0]
        with open(p, encoding="utf-8-sig") as f:
            return {"cc_mode": CC_MODES.get(json.load(f).get("OperatingMode")), "cc_since": os.path.getmtime(p)}
    except (IndexError, OSError, ValueError):
        return {}


def user_is_fullscreen():
    """True while a game, a film or a presentation fills the screen (Windows holds its own notifications then too)."""
    st = ctypes.c_int(0)
    try:
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(st)) != 0:
            return False
    except Exception:
        return False
    return st.value in (2, 3, 4)  # QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE


def uptime_s():
    return ctypes.windll.kernel32.GetTickCount64() / 1000.0


def local_appdata_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local")
    d = os.path.join(base, "Multimetre")
    os.makedirs(d, exist_ok=True)
    return d


def boot_time():
    return time.time() - uptime_s()
