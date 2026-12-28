"""Sampling loop. One thread; every reader is in-process (no child processes).

Cadence: 5 s on AC, 15 s on battery. Heavy readers (per-process CPU/RAM and
per-process GPU) every `heavy_every` samples; display / power plan / WMI
voltage once a minute; event log every 5 minutes.

dGPU wake rule (NVML is the only reader that can wake a sleeping NVIDIA GPU):
  NVML is queried only if the NVIDIA device is already in D0 (PnP power data,
  read without touching the device) AND (on AC, or the panel is driven by the
  NVIDIA GPU, or the Windows GPU-engine counters show work on the NVIDIA
  adapter's LUID). Otherwise NVML is shut down so it holds no handle."""
import collections
import logging
import os
import threading
import time

import psutil

import analysis as A
import events as EV
import leftovers as LO
import sources as S
import storage as ST
import whatis as W

log = logging.getLogger("multimetre.collector")

GAP_FACTOR = 3


class Collector(threading.Thread):
    def __init__(self, cfg, store, db_path, notifier=None):
        super().__init__(name="collector", daemon=True)
        self.cfg = cfg
        self.store = store
        self.db_path = db_path
        self.notifier = notifier
        self.stop_ev = threading.Event()
        self.paused_until = 0.0
        self.latest = None
        self.latest_full_apps = []
        self.static = {}
        self.wer = []
        self.lock = threading.Lock()
        self.alerts = A.AlertEngine(cfg)
        self.agg = A.MinuteAggregator()
        self.recent_alerts = []
        self.leftovers = LO.Tracker(cfg)
        self.on_leftover = None  # set by multimetre.py: opens the warning window, False if it could not
        self.me = psutil.Process()
        self.started = time.time()
        self.cpu0 = sum(self.me.cpu_times()[:2])
        self.n_threads = psutil.cpu_count() or 1
        self.errors = {}
        self.recent = collections.deque(maxlen=200)
        self._first_done = False

    # ------------------------------------------------------------------ setup
    def _init_sources(self):
        self.pdh = S.PdhSet(S.FAST_COUNTERS)
        self.pdh_gpu = S.PdhSet([S.C_GPU_ENGINE])
        self.base_mhz, cpu_name = S.cpu_base_mhz()
        self.adapters = S.dxgi_adapters()
        self.adapters_at = time.time()
        self.devpower = S.GpuDevicePower()
        self.nvml = S.Nvml()
        self.procs = S.ProcessSnapshot()
        self.names = S.NameResolver()
        self.what = W.Describer()
        self.prev_procs = self.procs.take()  # baseline, so the first heavy sample already has CPU deltas
        self.prev_procs_t = time.time()
        self.prev_io = None
        try:
            self.batt = S.BatteryIoctl()
        except Exception as e:
            log.warning("battery IOCTL unavailable: %s", e)
            self.batt = None
        psutil.cpu_percent(percpu=True)
        self.slow = {}
        self.slow_t = 0
        self.static = {"cpu_name": cpu_name, "base_mhz": self.base_mhz, "n_threads": self.n_threads,
                       "adapters": self.adapters, "battery": self._battery_static(),
                       "ram_total_mb": int(psutil.virtual_memory().total >> 20)}
        self.sample_no = 0

    def _battery_static(self):
        if not self.batt:
            return None
        try:
            return self.batt.static()
        except Exception as e:
            log.debug("battery static: %s", e)
            return None

    def luid_vendor(self, luid):
        for a in self.adapters:
            if a["luid"] == luid:
                return a["vendor"]
        return None

    # ------------------------------------------------------------------ loop
    def run(self):
        try:
            self._init_sources()
        except Exception:
            log.exception("source init failed")
            return
        try:
            self.sync_events(startup=True)
        except Exception:
            log.exception("initial event sync failed")
        last_events = time.time()
        last_retention = 0
        last_t = None
        while not self.stop_ev.is_set():
            now = time.time()
            if now < self.paused_until:
                self.stop_ev.wait(min(5, self.paused_until - now))
                last_t = None
                continue
            t0 = time.perf_counter()
            try:
                s, apps_full = self.sample(now, last_t)
                last_t = now
                with self.lock:
                    self.latest = s
                    self.recent.append({k: s.get(k) for k in ("ts", "cpu_temp", "gpu_temp", "draw_w", "cpu_pct", "gpu_w",
                                                                      "cpu_pkg_w", "mem_pct", "cpu_mhz")})
                if not self._first_done:
                    self._first_done = True
                    if self.store.get_meta("first_sample_ts") is None:
                        self.store.set_meta("first_sample_ts", s["ts"])
                row = self.agg.add(s, apps_full)
                self.store.add_sample(s)
                if row:
                    self.store.add_minute(row)
                self.store.flush()
                self._alerts(s, now)
            except Exception as e:
                self._err("sample", e)
            try:
                self._leftover_alert(now)
            except Exception as e:
                self._err("leftovers", e)
            if now - last_events >= self.cfg.get("event_check_s", 300):
                last_events = now
                try:
                    self.sync_events()
                except Exception as e:
                    self._err("events", e)
            if now - last_retention >= 3600:
                last_retention = now
                try:
                    self.store.retention(self.cfg.get("raw_days", 7), self.cfg.get("minute_days", 90))
                except Exception as e:
                    self._err("retention", e)
            on_ac = (self.latest or {}).get("on_ac", 1)
            interval = self.cfg.get("interval_ac_s", 5) if on_ac != 0 else self.cfg.get("interval_batt_s", 15)
            self.stop_ev.wait(max(0.5, interval - (time.perf_counter() - t0)))
        row = self.agg.flush()
        if row:
            self.store.add_minute(row)
        self.store.flush(force=True)
        self.nvml.shutdown()

    def _err(self, where, e):
        n = self.errors.get(where, 0) + 1
        self.errors[where] = n
        if n <= 5 or n % 100 == 0:
            log.exception("%s failed (%d): %s", where, n, e)

    # ------------------------------------------------------------------ sample
    def sample(self, now, last_t):
        self.sample_no += 1
        dt = (now - last_t) if last_t else None
        on_ac_guess = (self.latest or {}).get("on_ac", 1)
        interval = self.cfg.get("interval_ac_s", 5) if on_ac_guess != 0 else self.cfg.get("interval_batt_s", 15)
        gap = dt is None or dt > interval * GAP_FACTOR + 5
        s = {"ts": round(now, 2)}

        b = S.battery_state() or {}
        s["on_ac"] = 1 if b.get("on_ac", True) else 0
        s["batt_pct"] = b.get("pct")
        s["draw_w"] = b.get("discharge_w") if not b.get("on_ac", True) else None
        s["charge_w"] = b.get("charge_w")
        s["remaining_mwh"] = b.get("remaining_mwh")
        s["full_mwh"] = b.get("full_mwh")

        pd = self.pdh.read()
        temps = pd.get(S.C_TEMP) or {}
        tv = [v / 10.0 - 273.15 for v in temps.values() if v and v > 2000]
        s["cpu_temp"] = round(max(tv), 1) if tv else None
        s["zones"] = {k.strip("\\"): round(v / 10.0 - 273.15, 1) for k, v in temps.items() if v and v > 2000}
        pl = pd.get(S.C_PASSIVE) or {}
        s["passive_limit"] = round(min(pl.values())) if pl else None
        tr = pd.get(S.C_THROTTLE) or {}
        s["therm_thr"] = int(max(tr.values())) if tr else None
        perf = (pd.get(S.C_PERF) or {}).get("_Total")
        s["cpu_mhz"] = round(self.base_mhz * perf / 100.0) if perf and self.base_mhz else None
        cm = pd.get(S.C_COMMIT) or {}
        s["commit_pct"] = round(list(cm.values())[0], 1) if cm else None
        cb = pd.get(S.C_COMMITTED) or {}
        s["commit_gb"] = round(list(cb.values())[0] / 2 ** 30, 1) if cb else None

        cores = psutil.cpu_percent(percpu=True)
        s["cpu_pct"] = round(sum(cores) / len(cores), 1) if cores else None
        s["core_max"] = max(cores) if cores else None
        s["cores"] = cores
        vm = psutil.virtual_memory()
        s["mem_pct"] = vm.percent
        s["mem_used_mb"] = int((vm.total - vm.available) >> 20)

        io = (psutil.disk_io_counters(), psutil.net_io_counters(), now)
        if self.prev_io and not gap:
            d0, n0, t0 = self.prev_io
            el = max(0.1, now - t0)
            s["disk_r_bps"] = round((io[0].read_bytes - d0.read_bytes) / el)
            s["disk_w_bps"] = round((io[0].write_bytes - d0.write_bytes) / el)
            s["net_rx_bps"] = round((io[1].bytes_recv - n0.bytes_recv) / el)
            s["net_tx_bps"] = round((io[1].bytes_sent - n0.bytes_sent) / el)
        self.prev_io = io

        # slow things, once a minute
        if now - self.slow_t >= 60:
            self.slow_t = now
            self.slow.update(S.display_info())
            self.slow.update(S.power_plan())
            cc = S.control_center_mode()
            self.slow["cc_mode"], self.slow["cc_since"] = cc.get("cc_mode"), cc.get("cc_since")
            try:
                du = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
                self.slow["disk_used_pct"] = du.percent
                self.slow["disk_free_gb"] = round(du.free / 2 ** 30, 1)
            except Exception:
                pass
            if self.sample_no % 10 == 1:
                self.static["battery"] = self._battery_static() or self.static.get("battery")
        s["hz"] = self.slow.get("hz")
        s["dgpu_display"] = 1 if self.slow.get("dgpu_drives_display") else 0
        s["overlay"] = self.slow.get("overlay_dc") if s["on_ac"] == 0 else self.slow.get("overlay_ac")
        s["plan"] = self.slow.get("plan")
        s["cc_mode"], s["cc_since"] = self.slow.get("cc_mode"), self.slow.get("cc_since")
        s["base_mhz"] = self.base_mhz
        try:
            s["voltage_mv"] = self.batt.voltage_mv() if self.batt else None
        except Exception:
            s["voltage_mv"] = None
        mt = pd.get(S.C_METER) or {}
        mv = [v for k, v in mt.items() if k != "_Total" and v]
        s["meter_w"] = round(sum(mv) / 1000.0, 2) if mv else None
        rp = pd.get(S.C_RAPL) or {}
        pkg = [v for k, v in rp.items() if k.lower().endswith("_pkg") and v is not None]
        s["cpu_pkg_w"] = round(sum(pkg) / 1000.0, 2) if pkg else None

        # GPU engines (cheap, every sample: it feeds the NVML wake rule)
        ga = self.pdh_gpu.read().get(S.C_GPU_ENGINE)
        per_ad, per_pid = S.parse_gpu_engines(ga)
        unknown = [l for l, v in per_ad.items() if v > 0 and self.luid_vendor(l) is None]
        if unknown and now - self.adapters_at > 60:
            self.adapters = S.dxgi_adapters()
            self.adapters_at = now
            self.static["adapters"] = self.adapters
        s["nv_util"] = round(sum(v for l, v in per_ad.items() if self.luid_vendor(l) == "NVIDIA"), 1)
        s["amd_util"] = round(sum(v for l, v in per_ad.items() if self.luid_vendor(l) in ("AMD", "Intel")), 1)
        s["nv_dstate"] = self.devpower.dstate("NVIDIA")
        s["amd_dstate"] = self.devpower.dstate("AMD")

        want_nvml = (s["nv_dstate"] == 0 or (s["nv_dstate"] is None and s["on_ac"] == 1)) and (
            s["on_ac"] == 1 or s["dgpu_display"] or s["nv_util"] >= self.cfg.get("nv_active_util_pct", 0.5))
        # On battery every NVML query nudges the dGPU out of its lowest idle state
        # (measured: frequent polling kept it ~3-8 W higher), so read it only every
        # `nvml_batt_every`-th sample and reuse the last reading in between.
        nv = None
        if want_nvml:
            batt_every = max(1, int(self.cfg.get("nvml_batt_every", 4)))
            if s["on_ac"] == 1 or self.sample_no % batt_every == 0 or not getattr(self, "_nv_last", None):
                nv = self.nvml.read()
                self._nv_last = nv
            else:
                nv = self._nv_last
        else:
            self._nv_last = None
        if not want_nvml and self.nvml.ok:
            self.nvml.shutdown()
        s["nvml"] = bool(nv)
        for k in ("gpu_temp", "gpu_w", "gpu_util", "gpu_clk", "gpu_pstate", "gpu_thr", "gpu_vram_mb"):
            s[k] = (nv or {}).get(k)

        s["throttled"] = 1 if ((s["passive_limit"] is not None and s["passive_limit"] < 100)
                               or (s["therm_thr"] or 0) > 0
                               or ((s["gpu_thr"] or 0) & S.NV_THERMAL_MASK)) else 0

        apps_full = None
        heavy_every = self.cfg.get("heavy_every", 2)
        if self.sample_no % heavy_every == 1 or heavy_every <= 1:
            apps_full = self._apps(s, now, per_pid, gap)
        s["uptime_s"] = round(S.uptime_s())
        return s, apps_full

    def _apps(self, s, now, per_pid, gap):
        snap = self.procs.take()
        snap_t = time.time()  # not `now`: the readers before this one take a varying while, which would distort the shares
        prev, prev_t = self.prev_procs, self.prev_procs_t
        self.prev_procs, self.prev_procs_t = snap, snap_t
        el = (snap_t - prev_t) if prev_t else None
        # a long pause (sleep, "Duraklat") makes the deltas meaningless; the first
        # sample after start is fine because init took a baseline snapshot
        heavy_s = self.cfg.get("heavy_every", 2) * max(self.cfg.get("interval_ac_s", 5), self.cfg.get("interval_batt_s", 15))
        gap = el is None or el > heavy_s * GAP_FACTOR + 5
        try:
            self.leftovers.update(snap, now, gap)
        except Exception as e:
            self._err("leftovers", e)
        groups = {}
        known = fresh = 0
        prev_ft = (prev_t + 11644473600) * 1e7 if prev_t else 0
        mypid = self.me.pid
        for pid, (name, ctime, cpu, ws) in snap.items():
            if pid == 0:
                continue
            key = "multimetre" if pid == mypid else name.lower()
            g = groups.get(key)
            if g is None:
                g = groups[key] = {"x": name, "pid": pid, "cpu_s": 0.0, "mem": 0.0, "gpu": {}, "ge": {}, "top": (0, pid, ctime)}
            g["mem"] += ws / 2 ** 20
            if prev and not gap and el:
                p = prev.get(pid)
                used = 0.0
                if p and p[1] == ctime:
                    used = max(0, cpu - p[2]) / 1e7
                elif ctime >= prev_ft:  # started since the previous snapshot: all its CPU time is new
                    used = cpu / 1e7
                    fresh += 1
                g["cpu_s"] += used
                known += used
                if used > g["top"][0]:
                    g["top"] = (used, pid, ctime)
        for (pid, luid), (util, et) in per_pid.items():
            p = snap.get(pid)
            if not p:
                continue
            key = "multimetre" if pid == mypid else p[0].lower()
            g = groups.get(key)
            if g is None:
                continue
            v = self.luid_vendor(luid) or "?"
            g["gpu"][v] = g["gpu"].get(v, 0.0) + util
            if util > g["ge"].get(v, ("", 0))[1]:
                g["ge"][v] = (et, util)
        apps = []
        full = {}
        for key, g in groups.items():
            name = "Multimetre (bu izleyici)" if key == "multimetre" else None
            cpu_pct = (g["cpu_s"] / (el * self.n_threads) * 100.0) if (el and not gap) else 0.0
            gv = max(g["gpu"], key=g["gpu"].get) if g["gpu"] else None
            gpu = min(100.0, g["gpu"][gv]) if gv else 0.0
            if cpu_pct < 0.05 and gpu < 0.1 and g["mem"] < 300:
                continue
            if name is None:
                name = self.names.friendly(g["x"], g["pid"]) if (cpu_pct >= 0.2 or gpu >= 0.2 or g["mem"] >= 300) \
                    else (g["x"][:-4] if g["x"].lower().endswith(".exe") else g["x"])
            e = {"n": name, "x": g["x"], "cpu": round(cpu_pct, 2), "mem": round(g["mem"]),
                 "gpu": round(gpu, 1), "ga": gv, "ge": g["ge"].get(gv, ("", 0))[0] if gv else None}
            if el and g["top"][0] >= 0.3 * el:  # about a third of a core: worth saying what it is doing
                e["d"] = self.what.get(g["top"][1], g["top"][2], g["x"])
            apps.append(e)
            if el and not gap:
                nvs = g["gpu"].get("NVIDIA", 0.0) / 100.0 * el
                ams = (g["gpu"].get("AMD", 0.0) + g["gpu"].get("Intel", 0.0)) / 100.0 * el
                f = full.setdefault(name, [0.0, 0.0, 0.0])
                f[0] += g["cpu_s"]
                f[1] += nvs
                f[2] += ams
        # Processes that started and ended between two snapshots appear in no list, only in the total
        # (measured with a few coding sessions open: up to a third of the load). Say so instead of hiding it.
        if prev and not gap and el and 0 in snap and 0 in prev:
            lost_s = el * self.n_threads - (snap[0][2] - prev[0][2]) / 1e7 - known
            lost = lost_s / (el * self.n_threads) * 100.0
            if lost >= 1.0:
                name = "Kısa ömürlü işlemler"
                apps.append({"n": name, "x": "", "cpu": round(lost, 2), "mem": 0, "gpu": 0.0, "ga": None, "ge": None,
                             "d": "açılıp hemen kapanan komutlar (%.0f sn'de en az %d yeni işlem)" % (el, fresh)})
                full[name] = [lost_s, 0.0, 0.0]
        ranked = A.rank_culprits(apps, self.n_threads, top=8, min_score=0.0, w=A.weights(s, self.n_threads))
        top = [{k: v for k, v in a.items() if k not in ("text",)} for a in ranked]
        names = {a["n"] for a in top}
        for a in sorted(apps, key=lambda a: -a["mem"])[:4]:
            if a["n"] not in names:
                top.append(a)
        s["apps"] = top
        with self.lock:
            self.latest_full_apps = apps
        return full if (el and not gap) else None

    # ------------------------------------------------------------------ events
    def sync_events(self, startup=False):
        new = []
        for ch in ("System", "Application"):
            evs = EV.read_new(ch, self.store.max_record(ch))
            self.store.add_events(evs)
            new += evs
        self.wer = EV.wer_reports()
        if startup or any(e["kind"] in ("shutdown", "unexpected") for e in new):
            self.process_shutdowns()

    def process_shutdowns(self):
        self.store.flush(force=True)
        now = time.time()
        evs = ST.read_events(self.db_path, 0, now + 86400, kinds=("shutdown", "unexpected"))
        first_run = self.store.get_meta("shutdowns_seeded") is None
        for p in A.pair_shutdowns(evs):
            if self.store.shutdown_known(p["boot_ts"]):
                continue
            samples = self._samples_before(p["boot_ts"])
            fw = A.extract_window(samples, p["boot_ts"], p["crash_hint"], span=self.cfg.get("forensic_span_s", 300))
            nearby = []
            ref = fw.get("crash_ts") or p["crash_hint"]
            if ref:
                for e in ST.read_events(self.db_path, ref - 900, ref + 60,
                                        kinds=("display", "nvidia", "amd", "whea", "thermal")):
                    nearby.append("%s %s" % (time.strftime("%H:%M:%S", time.localtime(e["ts"])), e["summary"]))
            g = A.forensic_guess(fw, p["ev41"], nearby, self.cfg)
            win = [{k: w.get(k) for k in ("ts", "cpu_temp", "gpu_temp", "draw_w", "gpu_w", "cpu_pct", "nv_util",
                                          "amd_util", "batt_pct", "on_ac", "throttled", "apps")}
                   for w in fw["window"]]
            for w in win:
                if w.get("apps"):
                    w["apps"] = w["apps"][:4]
            d = {"boot_ts": p["boot_ts"], "record_id": p["record_id"], "crash_ts": fw.get("crash_ts") or p["crash_hint"],
                 "status": fw["status"], "verdict": g["verdict"], "lines": g["lines"], "summary": g["summary"],
                 "window": win, "ev41": p["ev41"], "notified": 1 if first_run else 0}
            self.store.add_shutdown(d)
            if not first_run and self.notifier and now - p["boot_ts"] < 3 * 86400:
                when = time.strftime("%d.%m %H:%M", time.localtime(d["crash_ts"] or p["boot_ts"]))
                self.notifier.send("shutdown", "Beklenmeyen kapanma algılandı (%s)" % when,
                                   "%s. %s" % (g["verdict"], g["lines"][0] if g["lines"] else ""))
        self.store.set_meta("shutdowns_seeded", 1)

    def _samples_before(self, boot_ts):
        con = ST.connect(self.db_path)
        try:
            rows = ST._rows(con, "SELECT * FROM samples WHERE ts < ? ORDER BY ts DESC LIMIT 400", (boot_ts,))
        finally:
            con.close()
        rows.reverse()
        return rows

    # ------------------------------------------------------------------ alerts
    def _alerts(self, s, now):
        ranked = A.rank_culprits(self.latest_full_apps, self.n_threads, 1, w=A.weights(s, self.n_threads))
        top = ranked[0]["n"] if ranked else None
        for key, title, msg in self.alerts.evaluate(s, now, top_app=top):
            self.recent_alerts.append({"ts": now, "key": key, "title": title, "msg": msg})
            self.recent_alerts = self.recent_alerts[-30:]
            if self.notifier:
                self.notifier.send(key, title, msg)

    def _leftover_alert(self, now):
        due = self.leftovers.due(now)
        if not due or S.user_is_fullscreen():  # a game or a film: ask again at the next sample
            return
        self.leftovers.warned(due, now)
        title = "Arkada unutulmuş sunucu işlemciyi yoruyor"
        msg = "\n".join(LO.text(i) for i in due[:3])
        self.recent_alerts = (self.recent_alerts + [{"ts": now, "key": "leftover", "title": title, "msg": msg}])[-30:]
        shown = bool(self.cfg.get("leftover_window", True) and self.on_leftover and self.on_leftover())
        if self.notifier:  # the window already says it: then only keep it in the alert history
            self.notifier.send("leftover", title, msg, toast=not shown)

    # ------------------------------------------------------------------ status
    def overhead(self):
        el = time.time() - self.started
        cpu = sum(self.me.cpu_times()[:2]) - self.cpu0
        mi = self.me.memory_info()
        return {"cpu_pct_total": round(cpu / max(1, el) / self.n_threads * 100.0, 3),
                "cpu_s": round(cpu, 1), "uptime_s": round(el), "rss_mb": round(mi.rss / 2 ** 20, 1),
                "private_mb": round(getattr(mi, "private", mi.vms) / 2 ** 20, 1)}

    def pause(self, seconds):
        self.paused_until = time.time() + seconds if seconds else 0.0

    def stop(self):
        self.stop_ev.set()
