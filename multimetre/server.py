"""Tiny HTTP server on 127.0.0.1 only: static dashboard + JSON endpoints."""
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import analysis as A
import pilhook
import storage as ST

log = logging.getLogger("multimetre.server")
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CTYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".ico": "image/x-icon"}
HIST_KEYS = ["cpu_temp", "gpu_temp", "draw_w", "charge_w", "gpu_w", "cpu_pkg_w", "cpu_pct", "gpu_util", "nv_util", "amd_util",
             "batt_pct", "on_ac", "cpu_mhz", "mem_pct", "throttled"]
RANGES = {"1h": 3600, "6h": 6 * 3600, "24h": 86400, "7d": 7 * 86400}


class App:
    def __init__(self, cfg, collector, db_path, version):
        self.cfg = cfg
        self.c = collector
        self.db = db_path
        self.version = version
        self.quit = None  # set by multimetre.py

    # ------------------------------------------------------------------ api
    def now(self):
        c = self.c
        with c.lock:
            s = dict(c.latest) if c.latest else None
            full = list(c.latest_full_apps)
            recent = list(c.recent)
        out = {"ts": time.time(), "paused_until": c.paused_until if c.paused_until > time.time() else 0,
               "static": c.static, "overhead": c.overhead(), "alerts": c.recent_alerts[-5:]}
        if not s:
            out["sample"] = None
            return out
        culprits = A.rank_culprits(full, c.n_threads, top=6, w=A.weights(s, c.n_threads))
        out["sample"] = {k: v for k, v in s.items() if k != "apps"}
        out["culprits"] = culprits
        out["explain"] = A.explain(s, culprits, self.cfg, recent)
        out["badges"] = A.badges(s, self.cfg)
        out["top_cpu"] = sorted(full, key=lambda a: -a["cpu"])[:8]
        out["top_mem"] = sorted(full, key=lambda a: -a["mem"])[:8]
        out["top_gpu"] = sorted([a for a in full if a["gpu"] > 0], key=lambda a: -a["gpu"])[:6]
        # runtime from the last ~2 minutes of battery draw
        draws = [r["draw_w"] for r in recent if r.get("draw_w") and r["ts"] > time.time() - 120]
        if s.get("on_ac") == 0 and draws and s.get("remaining_mwh"):
            avg = sum(draws) / len(draws)
            out["runtime_h"] = round(s["remaining_mwh"] / 1000.0 / avg, 2)
            out["draw_avg_w"] = round(avg, 1)
        out["recent"] = [{k: r.get(k) for k in ("ts", "cpu_temp", "gpu_temp", "draw_w", "cpu_pct", "gpu_w", "cpu_pkg_w", "mem_pct")}
                         for r in recent[-60:]]
        return out

    def history(self, rng):
        span = RANGES.get(rng, 3600)
        now = time.time()
        t0 = now - span
        if span <= 6 * 3600:
            rows = ST.read_samples(self.db, t0, now + 1)
            for r in rows:
                r.pop("apps", None)
            rows = A.downsample(rows, 720, HIST_KEYS)
            src = "ham"
        else:
            rows = ST.read_minutes(self.db, t0, now + 1)
            keys = HIST_KEYS + ["cpu_temp_max", "gpu_temp_max", "draw_w_max"]
            for r in rows:
                r.pop("apps", None)
            rows = A.downsample(rows, 1008 if span > 86400 else 720, keys)
            src = "dakika"
        keep = set(HIST_KEYS + ["ts", "cpu_temp_max", "gpu_temp_max", "draw_w_max"])
        rows = [{k: v for k, v in r.items() if k in keep} for r in rows]
        marks = []
        for e in ST.read_events(self.db, t0, now + 1):
            if e["kind"] in ("shutdown", "unexpected", "thermal_info"):
                continue
            marks.append({"ts": e["ts"], "kind": e["kind"], "text": e["summary"]})
        for sd in ST.read_shutdowns(self.db):
            t = sd["crash_ts"] or sd["boot_ts"]
            if t0 <= t <= now:
                marks.append({"ts": t, "kind": "shutdown", "text": "Beklenmeyen kapanma: " + (sd["verdict"] or "")})
        marks.sort(key=lambda m: m["ts"])
        return {"range": rng, "t0": t0, "t1": now, "source": src, "rows": rows, "marks": marks,
                "interval": {"ac": self.cfg.get("interval_ac_s", 5), "batt": self.cfg.get("interval_batt_s", 15)}}

    def shutdowns(self):
        sds = ST.read_shutdowns(self.db)
        first = self.c.store.get_meta("first_sample_ts")
        evs = ST.read_events(self.db, time.time() - 60 * 86400, time.time() + 1,
                             kinds=("display", "nvidia", "amd", "whea", "thermal"))
        return {"shutdowns": sds, "monitor_since": float(first) if first else None,
                "wer": self.c.wer[:80], "driver_events": evs[-80:][::-1]}

    def battery(self):
        now = time.time()
        st = (self.c.static or {}).get("battery") or {}
        s = self.c.latest or {}
        full = st.get("full_mwh") or s.get("full_mwh")
        mins30 = ST.read_minutes(self.db, now - 30 * 86400, now + 1)
        mins7 = [m for m in mins30 if m["ts"] >= now - 7 * 86400]
        daily = A.battery_daily(mins30, full)
        health = None
        if st.get("design_mwh") and full:
            health = round(100.0 * full / st["design_mwh"], 1)
        return {"static": st, "health_pct": health, "full_mwh": full,
                "now": {k: s.get(k) for k in ("on_ac", "batt_pct", "draw_w", "charge_w", "remaining_mwh", "voltage_mv")},
                "daily": daily, "apps7": A.apps_on_battery(mins7), "apps30": A.apps_on_battery(mins30),
                "batt_minutes_7d": sum(1 for m in mins7 if m.get("on_ac") is not None and m["on_ac"] < 0.5)}

    def events(self, days):
        now = time.time()
        evs = ST.read_events(self.db, now - days * 86400, now + 1)
        return {"events": evs[::-1][:500]}

    def leftovers(self):
        return {"ts": time.time(), "items": self.c.leftovers.items, "hot_min": self.cfg.get("leftover_hot_min", 10)}

    def status(self):
        try:
            size = sum(os.path.getsize(self.db + x) for x in ("", "-wal") if os.path.exists(self.db + x))
        except OSError:
            size = None
        return {"version": self.version, "overhead": self.c.overhead(), "errors": self.c.errors,
                "db_mb": round(size / 2 ** 20, 2) if size else None, "db": self.db,
                "config": self.cfg, "alerts": self.c.notifier.history[-20:] if self.c.notifier else []}


def make_handler(app, port):
    allowed_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}

    class H(BaseHTTPRequestHandler):
        server_version = "Multimetre"

        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False, default=str, allow_nan=False).encode("utf-8")
            elif isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            return (self.headers.get("Host") or "") in allowed_hosts

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"hata": "host"})
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path in ("/", "/index.html"):
                    return self._file("index.html")
                if u.path.startswith("/api/"):
                    return self._api_get(u.path, q)
                name = u.path.lstrip("/")
                if "/" not in name and "\\" not in name and ".." not in name:
                    return self._file(name)
                return self._send(404, {"hata": "yok"})
            except Exception as e:
                log.exception("GET %s", self.path)
                return self._send(500, {"hata": str(e)})

        def _api_get(self, path, q):
            if path == "/api/now":
                return self._send(200, _clean(app.now()))
            if path == "/api/history":
                return self._send(200, _clean(app.history(q.get("range", ["1h"])[0])))
            if path == "/api/shutdowns":
                return self._send(200, _clean(app.shutdowns()))
            if path == "/api/battery":
                return self._send(200, _clean(app.battery()))
            if path == "/api/events":
                return self._send(200, _clean(app.events(int(q.get("days", ["30"])[0]))))
            if path == "/api/leftovers":
                return self._send(200, _clean(app.leftovers()))
            if path == "/api/status":
                return self._send(200, _clean(app.status()))
            if path == "/api/pil":
                return self._send(200, pilhook.durum())
            if path == "/api/ping":
                return self._send(200, {"multimetre": True, "version": app.version})
            return self._send(404, {"hata": "yok"})

        def do_POST(self):
            # localhost only, plus a custom header: a web page elsewhere cannot
            # send it without a CORS preflight, which this server never grants
            if not self._host_ok() or self.headers.get("X-Multimetre") != "1":
                return self._send(403, {"hata": "izin yok"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
            except ValueError:
                body = {}
            u = urlparse(self.path)
            if u.path == "/api/pil/mod":
                return self._send(200, pilhook.set_mod(str(body.get("mod", ""))))
            if u.path == "/api/quit" and app.quit:
                threading.Timer(0.3, app.quit).start()
                return self._send(200, {"ok": True})
            if u.path in ("/api/leftovers/close", "/api/leftovers/keep"):
                act = app.c.leftovers.close if u.path.endswith("close") else app.c.leftovers.keep
                ok = act(str(body.get("id", "")))
                log.info("%s %s: %s", u.path, body.get("id"), ok)
                return self._send(200, {"ok": ok})
            if u.path == "/api/pause":
                app.c.pause(int(body.get("seconds", 3600)))
                return self._send(200, {"ok": True, "paused_until": app.c.paused_until})
            return self._send(404, {"hata": "yok"})

        def _file(self, name):
            p = os.path.join(WEB, name)
            ext = os.path.splitext(name)[1].lower()
            if ext not in CTYPES or not os.path.isfile(p):
                return self._send(404, {"hata": "yok"})
            with open(p, "rb") as f:
                return self._send(200, f.read(), CTYPES[ext])

    return H


def _clean(o):
    """Replace NaN/inf (never valid JSON) with None."""
    if isinstance(o, float):
        return o if o == o and o not in (float("inf"), float("-inf")) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def serve(app, port):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, port))
    httpd.daemon_threads = True
    return httpd
