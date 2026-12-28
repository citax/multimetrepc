"""Pure logic (no Windows APIs): culprit ranking, minute aggregation, crash
forensics, alert rate limiting, battery statistics. Unit-tested in tests/."""
import math
import re
import time
from datetime import datetime

ENGINE_TR = {
    "3D": "çizim/3B", "VideoDecode": "video çözme", "VideoEncode": "video kodlama",
    "Copy": "kopyalama", "Compute": "hesaplama", "Compute_0": "hesaplama", "Compute_1": "hesaplama",
    "Security": "güvenlik", "Overlay": "katman",
}

# Weights for a rough "how much power does this cost" score. A busy logical CPU
# thread at battery clocks ~1.5 W, the RTX 5070 Ti fully busy ~80 W, the Radeon
# 610M ~10 W. Only used for ranking and a rough share, never shown as watts.
W_CPU_THREAD = 1.5
W_GPU = {"NVIDIA": 80.0, "AMD": 10.0, "Intel": 10.0}


def gpu_label(vendor):
    return {"NVIDIA": "NVIDIA ekran kartı", "AMD": "AMD dahili ekran kartı"}.get(vendor, "ekran kartı")


CPU_IDLE_W = 16.0  # package power with no load at all (measured on the 9955HX3D)
GPU_IDLE_W = 10.0


def weights(s, n_threads=32):
    """Watts per 1 % of CPU and per 1 % of NVIDIA load, taken from the measured power: at turbo clocks
    a busy core costs several times more than at base clock, and an idling GPU shows a high % for few watts."""
    s = s or {}
    cpu = W_CPU_THREAD * n_threads / 100.0
    if s.get("cpu_pkg_w") and s.get("cpu_pct"):
        cpu = max(cpu, min(12.0 * n_threads / 100.0, (s["cpu_pkg_w"] - CPU_IDLE_W) / max(1.0, s["cpu_pct"])))
    nv = W_GPU["NVIDIA"] / 100.0
    if s.get("gpu_w") is not None and s.get("nv_util"):
        nv = min(nv, max(0.05, (s["gpu_w"] - GPU_IDLE_W) / max(1.0, s["nv_util"])))
    return {"cpu": cpu, "NVIDIA": nv}


def rank_culprits(apps, n_threads=32, top=5, min_score=0.3, w=None):
    """apps: list of dicts {n, cpu (% of whole CPU), gpu (%), ga (vendor), ge (engine), mem, d (what it does)}.
    Score = estimated watts (rough), w = weights(sample). Returns the top entries with a Turkish line;
    "by" tells whether the processor or the graphics card makes up most of the score."""
    out = []
    w = w or weights(None, n_threads)
    for a in apps or []:
        cpu = a.get("cpu") or 0.0
        gpu = a.get("gpu") or 0.0
        ga = a.get("ga")
        cpu_w = cpu * w["cpu"]
        gpu_w = gpu * (w["NVIDIA"] if ga == "NVIDIA" else W_GPU.get(ga, 20.0) / 100.0)
        score = cpu_w + gpu_w
        if score < min_score:
            continue
        parts = [a["d"]] if a.get("d") else []
        if cpu >= 0.5:
            cores = cpu / 100.0 * n_threads
            parts.append("işlemcinin %%%s'i%s" % (_fmt_pct(cpu), " (≈%s çekirdek)" % _fmt_pct(cores) if cores >= 0.75 else ""))
        if gpu >= 0.5:
            eng = ENGINE_TR.get(a.get("ge") or "", None)
            parts.append("%s %%%s%s" % (gpu_label(ga), _fmt_pct(gpu), " (%s)" % eng if eng else ""))
        if not parts:
            continue
        out.append(dict(a, score=round(score, 2), by="gpu" if gpu_w > cpu_w else "cpu", text="%s: %s" % (a.get("n"), ", ".join(parts))))
    out.sort(key=lambda x: -x["score"])
    return out[:top]


def _fmt_pct(v):
    return ("%.0f" % v) if v >= 10 else ("%.1f" % v).replace(".", ",")


def badges(s, cfg=None):
    """Warning badges for the live view. s = latest sample dict."""
    cfg = cfg or {}
    b = []
    on_batt = s.get("on_ac") == 0
    if s.get("throttled"):
        why = []
        if s.get("passive_limit") is not None and s["passive_limit"] < 100:
            why.append("işlemci %%%d hızla sınırlandı" % s["passive_limit"])
        if s.get("gpu_thr") and (s["gpu_thr"] & 0xE8):
            why.append("ekran kartı ısıdan yavaşladı")
        b.append({"level": "serious", "key": "throttle", "text": "Isıdan yavaşlama var" + (": " + ", ".join(why) if why else "")})
    if on_batt and s.get("nv_dstate") == 0:
        if s.get("dgpu_display"):
            b.append({"level": "warning", "key": "dgpu",
                      "text": "Pilde NVIDIA kartı uyanık: ekran ona bağlı (Optimus kapalı), boşta bile ~15-20 W"})
        else:
            b.append({"level": "warning", "key": "dgpu", "text": "Pilde NVIDIA kartı uyanık (bir uygulama kullanıyor)"})
    if on_batt and s.get("overlay") == "performans":
        b.append({"level": "warning", "key": "overlay", "text": "Pilde güç modu \"En iyi performans\""})
    if on_batt and (s.get("hz") or 0) > 60:
        b.append({"level": "warning", "key": "hz", "text": "Pilde ekran %d Hz (60 Hz birkaç W kazandırır)" % s["hz"]})
    if on_batt and s.get("batt_pct") is not None and s["batt_pct"] <= cfg.get("batt_low_pct", 15):
        b.append({"level": "critical", "key": "batt", "text": "Pil azaldı: %%%d" % s["batt_pct"]})
    if (s.get("cpu_temp") or 0) >= cfg.get("cpu_temp_c", 90):
        b.append({"level": "critical", "key": "cpuhot", "text": "İşlemci çok sıcak: %d °C" % s["cpu_temp"]})
    if (s.get("gpu_temp") or 0) >= cfg.get("gpu_temp_c", 85):
        b.append({"level": "critical", "key": "gpuhot", "text": "Ekran kartı çok sıcak: %d °C" % s["gpu_temp"]})
    return b


def clock_jump(recent, n=6, ratio=1.4):
    """The moment the processor's clock went up for good: (ts, GHz before, GHz after), None if it did not.
    recent = samples in time order. n samples on each side are averaged, so a short spike does not count."""
    r = [x for x in recent or [] if x.get("cpu_mhz")]
    best = None
    for i in range(n, len(r) - n + 1):
        a = sum(x["cpu_mhz"] for x in r[i - n:i]) / n
        b = sum(x["cpu_mhz"] for x in r[i:i + n]) / n
        if b >= a * ratio and (best is None or b / a > best[3]):
            best = (r[i]["ts"], a / 1000.0, b / 1000.0, b / a)
    if not best or r[-1]["cpu_mhz"] / 1000.0 < best[1] * ratio:  # it came down again
        return None
    return best[:3]


def _ghz(v):
    return ("%.1f" % v).replace(".", ",")


def heat_reason(s, recent=None, cfg=None):
    """Why the processor is hot although no single app stands out: clock speed and power, not only load."""
    cfg = cfg or {}
    t, w, mhz, load, base = (s.get(k) for k in ("cpu_temp", "cpu_pkg_w", "cpu_mhz", "cpu_pct", "base_mhz"))
    if (t or 0) < cfg.get("cpu_temp_c", 90) - 5 or not mhz or load is None:
        return []
    watts = " ve %.0f W harcıyor" % w if w else ""
    if load >= 50:
        return ["İşlemci yoğun çalışıyor: yük %%%.0f, hız %s GHz%s." % (load, _ghz(mhz / 1000.0), watts)]
    if not base or mhz < base * 1.2:
        return []
    lines = ["Isının asıl nedeni işlemcinin hızı: yük yalnızca %%%.0f ama turbo açık, işlemci %s GHz'te çalışıyor%s."
             % (load, _ghz(mhz / 1000.0), watts)]
    j = clock_jump(recent)
    if j:
        was_on = any(x.get("energy_saver") == 1 for x in recent if x["ts"] < j[0])
        lines.append("Hız %s'de %s GHz'ten %s GHz'e çıktı%s." % (
            time.strftime("%H:%M", time.localtime(j[0])), _ghz(j[1]), _ghz(j[2]),
            ": Windows enerji tasarrufu kapandı" if was_on and s.get("energy_saver") == 0 else ""))
    if s.get("energy_saver") == 0:
        lines.append("Serinletmek için pil modunda Tasarruf'u seçin: Windows enerji tasarrufunu açar, işlemci yavaşlar.")
    return lines


def explain(s, culprits, cfg=None, recent=None):
    """Plain-Turkish lines for "Neden ısınıyor / pil neden gidiyor?". The panel shows the lines
    before the first app as the headline."""
    lines = []
    on_batt = s.get("on_ac") == 0
    if on_batt and s.get("draw_w") is not None:
        lines.append("Bilgisayar şu an pilden %.0f W çekiyor." % s["draw_w"])
    lines += heat_reason(s, recent, cfg)
    for c in culprits[:4]:
        lines.append(c["text"])
    if not culprits:
        lines.append("Şu an belirgin yük bindiren bir uygulama yok.")
    if s.get("gpu_w") is not None and s.get("nv_dstate") == 0 and (s.get("gpu_util") or 0) < 10:
        lines.append("NVIDIA kartı boşta ama açık: tek başına ~%.0f W harcıyor%s." % (
            s["gpu_w"], " (ekran ona bağlı olduğu için uyuyamıyor)" if s.get("dgpu_display") else ""))
    if s.get("energy_saver") == 1 and not on_batt:
        lines.append("Windows enerji tasarrufu açık: işlemci fişteyken de düşük hızda çalışıyor. Hız gerekirse \"Güç lazım\"ı seçin.")
    if on_batt and (s.get("hz") or 0) > 60:
        lines.append("Ekran %d Hz: pilde 60 Hz'e düşürmek ekran kartının ve panelin yükünü azaltır." % s["hz"])
    if on_batt and s.get("overlay") == "performans":
        lines.append("Güç modu \"En iyi performans\": işlemci pilde de yüksek saatte kalıyor.")
    return lines


# --------------------------------------------------------------------------
# minute aggregation

AVG_KEYS = ["draw_w", "charge_w", "meter_w", "cpu_pkg_w", "cpu_pct", "cpu_mhz", "cpu_temp", "gpu_temp", "gpu_w", "gpu_util",
            "nv_util", "amd_util", "mem_pct", "disk_r_bps", "disk_w_bps", "net_rx_bps", "net_tx_bps"]
MAX_KEYS = ["draw_w", "cpu_temp", "gpu_temp", "cpu_pct", "gpu_w"]
LAST_KEYS = ["batt_pct", "hz", "overlay", "full_mwh", "remaining_mwh"]


class MinuteAggregator:
    def __init__(self):
        self.minute = None
        self.buf = []
        self.apps = {}

    def add(self, s, apps_full=None):
        """Feed one sample. apps_full = {name: [cpu_s, gpu_s_nv, gpu_s_amd]} accrued
        since the previous heavy sample (None for light samples). Returns the
        finished minute row when the minute changes, else None."""
        m = int(s["ts"] // 60 * 60)
        row = None
        if self.minute is not None and m != self.minute and self.buf:
            row = self.flush()
        self.minute = m
        self.buf.append(s)
        if apps_full:
            for k, v in apps_full.items():
                acc = self.apps.setdefault(k, [0.0, 0.0, 0.0])
                for i in range(3):
                    acc[i] += v[i]
        return row

    def flush(self):
        if not self.buf:
            return None
        b = self.buf
        row = {"ts": self.minute, "n": len(b)}
        acs = [x.get("on_ac") for x in b if x.get("on_ac") is not None]
        row["on_ac"] = round(sum(acs) / len(acs), 2) if acs else None
        for k in AVG_KEYS:
            vals = [x[k] for x in b if x.get(k) is not None]
            row[k] = round(sum(vals) / len(vals), 2) if vals else None
        for k in MAX_KEYS:
            vals = [x[k] for x in b if x.get(k) is not None]
            row[k + "_max"] = max(vals) if vals else None
        for k in LAST_KEYS:
            vals = [x[k] for x in b if x.get(k) is not None]
            row[k] = vals[-1] if vals else None
        row["throttled"] = round(sum(1 for x in b if x.get("throttled")) / len(b), 2)
        aw = [x.get("nv_dstate") for x in b if x.get("nv_dstate") is not None]
        row["nv_awake"] = round(sum(1 for d in aw if d == 0) / len(aw), 2) if aw else None
        top = sorted(self.apps.items(), key=lambda kv: -(kv[1][0] * W_CPU_THREAD + kv[1][1] * W_GPU["NVIDIA"]
                                                          + kv[1][2] * W_GPU["AMD"]))[:12]
        row["apps"] = {k: [round(v[0], 2), round(v[1], 2), round(v[2], 2)] for k, v in top
                       if v[0] >= 0.05 or v[1] >= 0.05 or v[2] >= 0.05}
        self.buf = []
        self.apps = {}
        return row


def downsample(rows, max_points, keys):
    """Bucket-average rows (sorted by ts) to at most max_points. Max-type keys
    (ending in _max) keep the bucket max so spikes survive."""
    if len(rows) <= max_points:
        return rows
    step = math.ceil(len(rows) / max_points)
    out = []
    for i in range(0, len(rows), step):
        chunk = rows[i:i + step]
        r = {"ts": chunk[0]["ts"]}
        for k in keys:
            vals = [c[k] for c in chunk if c.get(k) is not None]
            if not vals:
                r[k] = None
            elif k.endswith("_max"):
                r[k] = max(vals)
            elif isinstance(vals[0], (int, float)):
                r[k] = round(sum(vals) / len(vals), 2)
            else:
                r[k] = vals[-1]
        out.append(r)
    return out


# --------------------------------------------------------------------------
# crash forensics


def parse_6008(time_str, date_str):
    """Event 6008 carries the previous shutdown's local time and date as text in
    the system locale (here '05:21:31', '‎7.‎12.‎2026'). Returns
    epoch seconds or None."""
    if not time_str or not date_str:
        return None
    clean = lambda x: re.sub(r"[‎‏‪-‮\s]", "", x)
    t = clean(time_str)
    d = clean(date_str)
    pm = None
    m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?(AM|PM|ÖÖ|ÖS)?$", t, re.I)
    if not m:
        return None
    hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if m.group(4):
        pm = m.group(4).upper() in ("PM", "ÖS")
        hh = hh % 12 + (12 if pm else 0)
    nums = re.findall(r"\d+", d)
    if len(nums) != 3:
        return None
    a, b, c = (int(x) for x in nums)
    cands = []
    if a > 31:                    # Y-M-D
        cands.append((a, b, c))
    else:
        if "/" in d:              # US first, then D/M/Y
            cands += [(c, a, b), (c, b, a)]
        else:                     # D.M.Y (tr, de, ...)
            cands += [(c, b, a), (c, a, b)]
    for y, mo, da in cands:
        try:
            return datetime(y, mo, da, hh, mm, ss).timestamp()
        except ValueError:
            continue
    return None


def extract_window(samples, boot_ts, crash_hint=None, span=300, max_gap=900):
    """samples: dicts with 'ts', sorted ascending, covering at least the hours
    before boot_ts. crash_hint: time from event 6008 (may be None).
    Returns {status, crash_ts, last_ts, window}. status:
      ok       - records exist right up to the shutdown
      gap      - the monitor had stopped recording > max_gap before the crash
      no_data  - nothing recorded before this boot"""
    prev = [s for s in samples if s["ts"] < boot_ts]
    if not prev:
        return {"status": "no_data", "crash_ts": crash_hint, "last_ts": None, "window": []}
    last = prev[-1]["ts"]
    ref = crash_hint if crash_hint is not None else boot_ts
    if crash_hint is None:
        # without 6008 we only know it happened before boot; accept if the
        # recording ran until shortly before the machine came back
        if boot_ts - last > max_gap * 8:
            return {"status": "gap", "crash_ts": None, "last_ts": last, "window": []}
    elif ref - last > max_gap or last - ref > max_gap:
        return {"status": "gap", "crash_ts": crash_hint, "last_ts": last, "window": []}
    win = [s for s in prev if s["ts"] >= last - span]
    crash = crash_hint if crash_hint is not None and crash_hint >= last else last
    return {"status": "ok", "crash_ts": crash, "last_ts": last, "window": win}


def summarize_window(win):
    def mx(k):
        v = [s[k] for s in win if s.get(k) is not None]
        return max(v) if v else None

    def lastv(k):
        v = [s[k] for s in win if s.get(k) is not None]
        return v[-1] if v else None
    apps = {}
    for s in win:
        for a in s.get("apps") or []:
            r = apps.setdefault(a["n"], {"n": a["n"], "cpu": 0.0, "gpu": 0.0, "ga": a.get("ga"), "k": 0})
            r["cpu"] = max(r["cpu"], a.get("cpu") or 0)
            if (a.get("gpu") or 0) > r["gpu"]:
                r["gpu"], r["ga"] = a.get("gpu") or 0, a.get("ga")
            r["k"] += 1
    gpu_users = sorted([a for a in apps.values() if a["gpu"] >= 1], key=lambda a: -a["gpu"])[:3]
    cpu_users = sorted([a for a in apps.values() if a["cpu"] >= 1], key=lambda a: -a["cpu"])[:3]
    return {
        "cpu_temp_max": mx("cpu_temp"), "gpu_temp_max": mx("gpu_temp"),
        "draw_max": mx("draw_w"), "gpu_w_max": mx("gpu_w"), "cpu_pct_max": mx("cpu_pct"),
        "batt_last": lastv("batt_pct"), "on_ac_last": lastv("on_ac"),
        "throttled": any(s.get("throttled") for s in win), "samples": len(win),
        "gpu_users": gpu_users, "cpu_users": cpu_users, "nv_awake": lastv("nv_dstate") == 0,
    }


def forensic_guess(fw, ev41=None, nearby_events=None, cfg=None):
    """Turn a window (from extract_window) + the 41 event data + events logged
    shortly before the crash into a verdict and plain-Turkish lines."""
    cfg = cfg or {}
    ev41 = ev41 or {}
    lines = []
    if ev41.get("bugcheck"):
        lines.append("Mavi ekran kodu %s kaydedilmiş: bu bir sistem çökmesi (yazılım/sürücü)." % ev41["bugcheck"])
    if ev41.get("power_button"):
        lines.append("Güç düğmesine basılı tutularak kapatılmış görünüyor (donma sonrası elle kapatma olabilir).")
    if ev41.get("sleep"):
        lines.append("Kapanma uyku/uyanma sırasında olmuş.")
    for e in nearby_events or []:
        lines.append("Kapanmadan önce kayıtlı olay: %s" % e)
    if fw["status"] == "no_data":
        lines.insert(0, "O sırada kayıt yoktu (Multimetre henüz çalışmıyordu).")
        return {"verdict": "Kayıt yok", "lines": lines, "summary": None}
    if fw["status"] == "gap":
        lines.insert(0, "O sırada kayıt yoktu: Multimetre kapanmadan önceki dakikalarda kayıt almıyordu "
                        "(kapalı ya da duraklatılmıştı).")
        return {"verdict": "Kayıt yok", "lines": lines, "summary": None}
    sm = summarize_window(fw["window"])
    hot = cfg.get("forensic_cpu_hot_c", 95)
    warm = cfg.get("forensic_cpu_warm_c", 85)
    ghot = cfg.get("forensic_gpu_hot_c", 87)
    verdict = None
    ct, gt = sm["cpu_temp_max"], sm["gpu_temp_max"]
    if ct is not None and ct >= hot:
        lines.append("İşlemci sıcaklığı çok yüksekti (en fazla %d °C) → ısı koruması kapatmış olabilir." % ct)
        verdict = "Aşırı ısınma olası"
    elif gt is not None and gt >= ghot:
        lines.append("Ekran kartı çok sıcaktı (en fazla %d °C) → ısı koruması kapatmış olabilir." % gt)
        verdict = "Aşırı ısınma olası"
    elif ct is not None and ct >= warm:
        lines.append("Sıcaklık yüksekti ama kritik değildi (işlemci en fazla %d °C)." % ct)
    elif ct is not None:
        lines.append("Sıcaklık normaldi (işlemci en fazla %d °C%s) → ısı kesmesi olası değil." % (
            ct, ", ekran kartı %d °C" % gt if gt is not None else ""))
    if sm["throttled"]:
        lines.append("Kapanmadan önce ısıdan yavaşlama (throttling) vardı.")
    if sm["on_ac_last"] == 0:
        if sm["batt_last"] is not None and sm["batt_last"] <= 5:
            lines.append("Pildeydi ve pil %%%d'e düşmüştü → pil bitmiş olabilir." % sm["batt_last"])
            verdict = verdict or "Pil bitmiş olabilir"
        else:
            lines.append("Pildeydi (pil %%%s), çekiş en fazla %s W." % (
                "?" if sm["batt_last"] is None else "%d" % sm["batt_last"],
                "?" if sm["draw_max"] is None else "%.0f" % sm["draw_max"]))
    elif sm["on_ac_last"] == 1:
        lines.append("Prizdeydi.")
    if sm["gpu_users"]:
        lines.append("O sırada ekran kartını kullananlar: " + ", ".join(
            "%s (%s %%%d)" % (a["n"], "NVIDIA" if a.get("ga") == "NVIDIA" else "AMD", round(a["gpu"]))
            for a in sm["gpu_users"]) + ".")
    if sm["cpu_users"]:
        lines.append("İşlemciyi en çok kullananlar: " + ", ".join(
            "%s (%%%d)" % (a["n"], round(a["cpu"])) for a in sm["cpu_users"]) + ".")
    if nearby_events and not verdict:
        verdict = "Sürücü/donanım olayı ile ilişkili olabilir"
    if not verdict:
        if ev41.get("bugcheck"):
            verdict = "Sistem çökmesi"
        elif ct is not None and ct < warm:
            verdict = "Isı değil; ani kesinti/donma"
        else:
            verdict = "Belirsiz"
    return {"verdict": verdict, "lines": lines, "summary": sm}


def pair_shutdowns(events, pair_window_s=600):
    """events: dicts with kind ('shutdown' = Kernel-Power 41, 'unexpected' = 6008),
    ts, record_id, data. Each 41 is matched with the 6008 logged at the same boot.
    Returns [{boot_ts, record_id, crash_hint, ev41}] sorted newest first."""
    s41 = [e for e in events if e["kind"] == "shutdown"]
    s6008 = [e for e in events if e["kind"] == "unexpected"]
    used = set()
    out = []
    for e in s41:
        hint = None
        for u in s6008:
            if u["record_id"] not in used and abs(u["ts"] - e["ts"]) <= pair_window_s:
                used.add(u["record_id"])
                args = (u.get("data") or {}).get("_args") or []
                if len(args) >= 2:
                    hint = parse_6008(args[0], args[1])
                break
        d = e.get("data") or {}
        bc = d.get("BugcheckCode") or "0"
        try:
            bc_hex = "0x%X" % int(bc) if int(bc) else None
        except ValueError:
            bc_hex = None
        out.append({"boot_ts": e["ts"], "record_id": e["record_id"], "crash_hint": hint, "ev41": {
            "bugcheck": bc_hex,
            "sleep": (d.get("SleepInProgress") or "0") not in ("0", "false"),
            "power_button": (d.get("PowerButtonTimestamp") or "0") not in ("0", ""),
        }})
    for u in s6008:  # a 6008 without its 41 (rare) still marks an unexpected shutdown
        if u["record_id"] in used:
            continue
        args = (u.get("data") or {}).get("_args") or []
        hint = parse_6008(args[0], args[1]) if len(args) >= 2 else None
        out.append({"boot_ts": u["ts"], "record_id": u["record_id"], "crash_hint": hint, "ev41": {}})
    out.sort(key=lambda r: -r["boot_ts"])
    return out


# --------------------------------------------------------------------------
# alerts with rate limiting


class AlertEngine:
    """Rules fire when their condition has held for hold_s, then stay quiet for
    cooldown_s; a global cap limits alerts per hour. Time is passed in so the
    logic is testable."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.state = {}
        self.sent = []  # timestamps of all fired alerts
        self.batt_latched = False

    def _held(self, key, active, now, hold_s):
        st = self.state.setdefault(key, {"since": None, "seen": None, "last": -1e18})
        if st["seen"] is not None and now - st["seen"] > max(120, hold_s):
            st["since"] = None  # gap (sleep / pause): start over
        st["seen"] = now
        if not active:
            st["since"] = None
            return False
        if st["since"] is None:
            st["since"] = now
        return now - st["since"] >= hold_s

    def _allow(self, key, now):
        st = self.state.setdefault(key, {"since": None, "seen": None, "last": -1e18})
        if now - st["last"] < self.cfg.get("alert_cooldown_min", 30) * 60:
            return False
        self.sent = [t for t in self.sent if now - t < 3600]
        if len(self.sent) >= self.cfg.get("alert_max_per_hour", 4):
            return False
        st["last"] = now
        self.sent.append(now)
        return True

    def evaluate(self, s, now, top_app=None):
        c = self.cfg
        out = []
        on_batt = s.get("on_ac") == 0
        ct, gt = s.get("cpu_temp"), s.get("gpu_temp")
        if self._held("cpu_hot", ct is not None and ct >= c.get("cpu_temp_c", 90), now, c.get("cpu_temp_hold_s", 30)) \
                and self._allow("cpu_hot", now):
            out.append(("cpu_hot", "İşlemci çok sıcak: %d °C" % ct,
                        "30 sn'dir %d °C üstünde." % c.get("cpu_temp_c", 90) + (" En çok yükleyen: %s." % top_app if top_app else "")))
        if self._held("gpu_hot", gt is not None and gt >= c.get("gpu_temp_c", 85), now, c.get("gpu_temp_hold_s", 15)) \
                and self._allow("gpu_hot", now):
            out.append(("gpu_hot", "Ekran kartı çok sıcak: %d °C" % gt,
                        "NVIDIA kartı %d °C üstünde." % c.get("gpu_temp_c", 85) + (" Kullanan: %s." % top_app if top_app else "")))
        if self._held("throttle", bool(s.get("throttled")), now, c.get("throttle_hold_s", 60)) and self._allow("throttle", now):
            out.append(("throttle", "Isıdan yavaşlama sürüyor",
                        "1 dakikadır işlemci/ekran kartı ısı yüzünden yavaşlatılıyor; havalandırmayı kontrol edin."))
        draw = s.get("draw_w")
        if self._held("draw", on_batt and draw is not None and draw > c.get("batt_draw_w", 35), now,
                      c.get("batt_draw_hold_s", 120)) and self._allow("draw", now):
            out.append(("draw", "Pil hızlı bitiyor: %.0f W" % draw,
                        "2 dakikadır %d W üstü çekiş." % c.get("batt_draw_w", 35) +
                        (" En çok harcayan: %s." % top_app if top_app else "")))
        pct = s.get("batt_pct")
        low = c.get("batt_low_pct", 15)
        if not on_batt or (pct is not None and pct >= low + 5):
            self.batt_latched = False
        elif pct is not None and pct <= low and not self.batt_latched:
            self.batt_latched = True
            st = self.state.setdefault("batt", {"since": None, "seen": None, "last": -1e18})
            st["last"] = now
            self.sent.append(now)
            out.append(("batt", "Pil azaldı: %%%d" % pct, "Şarja takın; kalan süre kısa."))
        return out


# --------------------------------------------------------------------------
# battery statistics


def _local_day(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def battery_daily(minutes, full_mwh=None):
    """minutes: minute rows (dicts) with ts, on_ac, draw_w, batt_pct.
    Returns per-day battery stats, newest first."""
    days = {}
    for r in minutes:
        if r.get("on_ac") is None or r["on_ac"] >= 0.5 or r.get("draw_w") is None:
            continue
        d = days.setdefault(_local_day(r["ts"]), {"day": _local_day(r["ts"]), "minutes": 0, "wh": 0.0})
        d["minutes"] += 1
        d["wh"] += r["draw_w"] / 60.0
    out = []
    for d in days.values():
        avg = d["wh"] / (d["minutes"] / 60.0) if d["minutes"] else None
        row = {"day": d["day"], "hours_on_batt": round(d["minutes"] / 60.0, 2), "wh": round(d["wh"], 1),
               "avg_w": round(avg, 1) if avg else None}
        if avg and full_mwh:
            row["pct_per_h"] = round(avg / (full_mwh / 1000.0) * 100.0, 1)
            row["runtime_h"] = round((full_mwh / 1000.0) / avg, 2)
        out.append(row)
    out.sort(key=lambda r: r["day"], reverse=True)
    return out


def apps_on_battery(minutes, top=12):
    acc = {}
    for r in minutes:
        if r.get("on_ac") is None or r["on_ac"] >= 0.5:
            continue
        for name, v in (r.get("apps") or {}).items():
            a = acc.setdefault(name, [0.0, 0.0, 0.0])
            for i in range(3):
                a[i] += v[i]
    rows = []
    for name, (cs, gn, ga) in acc.items():
        e = cs * W_CPU_THREAD + gn * W_GPU["NVIDIA"] + ga * W_GPU["AMD"]
        rows.append({"n": name, "cpu_min": round(cs / 60.0, 1), "gpu_nv_min": round(gn / 60.0, 1),
                     "gpu_amd_min": round(ga / 60.0, 1), "e": e})
    tot = sum(r["e"] for r in rows) or 1.0
    for r in rows:
        r["share"] = round(100.0 * r["e"] / tot, 1)
        del r["e"]
    rows.sort(key=lambda r: -r["share"])
    return rows[:top]
