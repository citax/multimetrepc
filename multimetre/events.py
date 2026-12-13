"""Windows event log (System + Application, readable without admin) and the
names of Windows Error Reporting kernel reports. Incremental by record id."""
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import win32evtlog

log = logging.getLogger("multimetre.events")
NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"

SYSTEM_Q = ("*[System[(EventID=41 or EventID=6008 or EventID=125 or EventID=86 or EventID=4101 "
            "or Provider[@Name='Microsoft-Windows-WHEA-Logger'] or Provider[@Name='nvlddmkm'] "
            "or Provider[@Name='amdkmdag'] or Provider[@Name='amdwddmg']) and EventRecordID > %d]]")
APP_Q = ("*[System[(Provider[@Name='Application Error'] and EventID=1000 or "
         "Provider[@Name='Application Hang'] and EventID=1002) and EventRecordID > %d]]")


def _classify(provider, eid, data):
    p = provider.lower()
    if eid == 41 and "kernel-power" in p:
        bc = data.get("BugcheckCode", "0")
        txt = "Beklenmeyen kapanma (Kernel-Power 41)"
        if bc not in ("0", "", None):
            txt += ", mavi ekran kodu %s" % bc
        return "shutdown", txt
    if eid == 6008 and p == "eventlog":
        args = data.get("_args") or []
        t = " ".join(a.replace("\u200e", "") for a in args[:2] if a)
        return "unexpected", "Önceki kapanış beklenmedikti" + (" (%s)" % t if t else "")
    if "kernel-power" in p and eid == 125:
        return "thermal_info", "Termal bölge bilgisi kaydedildi (%s)" % data.get("ThermalZoneDeviceInstance", "?")
    if "kernel-power" in p and eid == 86:
        return "thermal", "Kernel-Power 86 güç/ısı olayı"
    if "whea" in p:
        return "whea", "Donanım hatası bildirildi (WHEA-Logger %d)" % eid
    if eid == 4101:
        return "display", "Ekran sürücüsü yanıt vermedi ve kurtarıldı (Display 4101)"
    if p == "nvlddmkm":
        return "nvidia", "NVIDIA sürücü hatası (nvlddmkm %d)" % eid
    if p in ("amdkmdag", "amdwddmg"):
        return "amd", "AMD ekran sürücüsü hatası (%s %d)" % (provider, eid)
    if p == "application error":
        return "appcrash", "%s çöktü" % (data.get("AppName") or data.get("_args", ["?"])[0])
    if p == "application hang":
        args = data.get("_args") or ["?"]
        return "apphang", "%s yanıt vermedi ve kapatıldı" % args[0]
    return "other", "%s %d" % (provider, eid)


def _parse(xml, channel):
    root = ET.fromstring(xml)
    sysn = root.find(NS + "System")
    provider = sysn.find(NS + "Provider").get("Name")
    eid = int(sysn.find(NS + "EventID").text)
    level = int(sysn.find(NS + "Level").text or 0)
    rid = int(sysn.find(NS + "EventRecordID").text)
    st = sysn.find(NS + "TimeCreated").get("SystemTime")
    ts = _parse_iso(st)
    data = {}
    args = []
    ed = root.find(NS + "EventData")
    if ed is not None:
        for d in ed.findall(NS + "Data"):
            nm = d.get("Name")
            if nm:
                data[nm] = d.text or ""
            else:
                args.append(d.text or "")
    if args:
        data["_args"] = args
    kind, summary = _classify(provider, eid, data)
    return {"channel": channel, "record_id": rid, "ts": ts, "event_id": eid, "provider": provider,
            "level": level, "kind": kind, "summary": summary, "data": data}


def _parse_iso(s):
    s = s.rstrip("Z")
    if "." in s:
        a, b = s.split(".")
        s = a + "." + b[:6]
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f")
    else:
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%S")
    return dt.replace(tzinfo=timezone.utc).timestamp()


def read_new(channel, after_record):
    q = (SYSTEM_Q if channel == "System" else APP_Q) % after_record
    out = []
    try:
        h = win32evtlog.EvtQuery(channel, win32evtlog.EvtQueryForwardDirection, q)
    except Exception as e:
        log.warning("EvtQuery %s failed: %s", channel, e)
        return out
    while True:
        try:
            evs = win32evtlog.EvtNext(h, 64)
        except Exception:
            break
        if not evs:
            break
        for e in evs:
            try:
                out.append(_parse(win32evtlog.EvtRender(e, win32evtlog.EvtRenderEventXml), channel))
            except Exception as ex:
                log.debug("event parse: %s", ex)
    return out


# --------------------------------------------------------------------------
# WER kernel report folder names (names only; contents are not read)

WER_DIRS = [r"C:\ProgramData\Microsoft\Windows\WER\ReportQueue",
            r"C:\ProgramData\Microsoft\Windows\WER\ReportArchive"]
LIVEKERNEL = {
    "141": "Ekran kartı dondu, Windows yeniden başlattı (VIDEO_ENGINE_TIMEOUT)",
    "117": "Ekran sürücüsü zaman aşımı ve kurtarma (TDR)",
    "1a8": "Siyah ekran tanı kaydı (dxgkrnl)",
    "1b8": "Siyah ekran tanı kaydı (ekran sürücüsü)",
    "193": "Ekran çekirdeği (dxgkrnl) tanı kaydı",
    "144": "USB / Thunderbolt denetleyici hatası",
    "1a1": "Ekran kartı donması (WIN32K_CALLOUT_WATCHDOG)",
    "15f": "Bağlı bekleme (connected standby) zaman aşımı",
    "0": "Çekirdek raporu",
}


def wer_reports():
    out = []
    for d in WER_DIRS:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        where = "kuyruk" if d.endswith("Queue") else "arşiv"
        for n in names:
            up = n.upper()
            code = None
            if n.startswith("Kernel_"):
                code = n.split("_")[1].lower()
                desc = LIVEKERNEL.get(code, "Çekirdek tanı raporu (%s)" % code.upper())
            elif "WATCHDOG" in up or "LIVEKERNEL" in up:
                desc = "AMD ekran kartı izleyici (watchdog) raporu" if "AMD" in up else "Canlı çekirdek raporu"
                code = "watchdog"
            else:
                continue
            try:
                ct = os.stat(os.path.join(d, n)).st_ctime
            except OSError:
                ct = None
            out.append({"name": n[:60], "code": code, "desc": desc, "where": where, "ts": ct})
    out.sort(key=lambda r: r["ts"] or 0, reverse=True)
    return out
