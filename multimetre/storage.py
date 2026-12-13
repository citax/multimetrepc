"""SQLite storage (WAL). One writer connection (collector thread); readers
(HTTP threads) open their own short-lived connections.

Durability: raw samples are committed at least every `flush_s` seconds (15 s)
with synchronous=FULL, so a hard power cut loses at most ~15 s - that tail is
what the crash forensics need. Minute aggregates ride along with those commits."""
import json
import os
import sqlite3
import threading
import time

RAW_COLS = ["ts", "on_ac", "batt_pct", "draw_w", "charge_w", "remaining_mwh", "full_mwh", "voltage_mv", "meter_w", "cpu_pkg_w",
            "cpu_pct", "core_max", "cpu_mhz", "cpu_temp", "passive_limit", "therm_thr", "throttled",
            "gpu_temp", "gpu_w", "gpu_util", "gpu_clk", "gpu_pstate", "gpu_thr", "gpu_vram_mb",
            "nv_util", "amd_util", "nv_dstate", "amd_dstate", "dgpu_display",
            "mem_pct", "mem_used_mb", "commit_pct", "disk_r_bps", "disk_w_bps", "net_rx_bps", "net_tx_bps",
            "hz", "overlay", "plan"]
MIN_COLS = ["ts", "n", "on_ac", "draw_w", "charge_w", "meter_w", "cpu_pkg_w", "cpu_pct", "cpu_mhz", "cpu_temp", "gpu_temp", "gpu_w",
            "gpu_util", "nv_util", "amd_util", "mem_pct", "disk_r_bps", "disk_w_bps", "net_rx_bps", "net_tx_bps",
            "draw_w_max", "cpu_temp_max", "gpu_temp_max", "cpu_pct_max", "gpu_w_max",
            "batt_pct", "hz", "overlay", "full_mwh", "remaining_mwh", "throttled", "nv_awake"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (%s, apps TEXT);
CREATE INDEX IF NOT EXISTS samples_ts ON samples(ts);
CREATE TABLE IF NOT EXISTS minutes (%s, apps TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS minutes_ts ON minutes(ts);
CREATE TABLE IF NOT EXISTS events (
  channel TEXT, record_id INTEGER, ts REAL, event_id INTEGER, provider TEXT, level INTEGER,
  kind TEXT, summary TEXT, data TEXT, PRIMARY KEY(channel, record_id));
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS shutdowns (
  boot_ts REAL PRIMARY KEY, record_id INTEGER, crash_ts REAL, status TEXT, verdict TEXT,
  lines TEXT, summary TEXT, window TEXT, ev41 TEXT, notified INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
""" % (", ".join(c + (" REAL" if c not in ("overlay", "plan") else " TEXT") for c in RAW_COLS),
       ", ".join(c + (" REAL" if c != "overlay" else " TEXT") for c in MIN_COLS))


def connect(path, writer=False):
    con = sqlite3.connect(path, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    if writer:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=FULL")
    else:
        con.execute("PRAGMA query_only=1")
    return con


class Store:
    def __init__(self, path, flush_s=15):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.con = connect(path, writer=True)
        self.con.executescript(SCHEMA)
        for table, cols in (("samples", RAW_COLS), ("minutes", MIN_COLS)):  # add columns from newer versions
            have = {r[1] for r in self.con.execute("PRAGMA table_info(%s)" % table)}
            for c in cols:
                if c not in have:
                    self.con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, c, "TEXT" if c in ("overlay", "plan") else "REAL"))
        self.con.commit()
        self.flush_s = flush_s
        self.pending_raw = []
        self.pending_min = []
        self.last_flush = time.time()
        self.lock = threading.Lock()

    # ---- writes (collector thread)
    def add_sample(self, s):
        row = [s.get(c) for c in RAW_COLS]
        row.append(json.dumps(s["apps"], ensure_ascii=False, separators=(",", ":")) if s.get("apps") else None)
        self.pending_raw.append(row)

    def add_minute(self, r):
        row = [r.get(c) for c in MIN_COLS]
        row.append(json.dumps(r.get("apps") or {}, ensure_ascii=False, separators=(",", ":")))
        self.pending_min.append(row)

    def flush(self, force=False):
        now = time.time()
        if not force and now - self.last_flush < self.flush_s:
            return False
        if not self.pending_raw and not self.pending_min:
            self.last_flush = now
            return False
        with self.lock:
            cur = self.con.cursor()
            if self.pending_raw:
                # columns named: after ALTER TABLE ADD COLUMN the table order differs from RAW_COLS
                cur.executemany("INSERT INTO samples (%s) VALUES (%s)" % (",".join(RAW_COLS + ["apps"]), ",".join("?" * (len(RAW_COLS) + 1))),
                                self.pending_raw)
            if self.pending_min:
                cur.executemany("INSERT OR REPLACE INTO minutes (%s) VALUES (%s)" % (",".join(MIN_COLS + ["apps"]), ",".join("?" * (len(MIN_COLS) + 1))),
                                self.pending_min)
            self.con.commit()
        self.pending_raw, self.pending_min = [], []
        self.last_flush = now
        return True

    def retention(self, raw_days=7, minute_days=90):
        now = time.time()
        with self.lock:
            self.con.execute("DELETE FROM samples WHERE ts < ?", (now - raw_days * 86400,))
            self.con.execute("DELETE FROM minutes WHERE ts < ?", (now - minute_days * 86400,))
            self.con.commit()

    def add_events(self, evs):
        if not evs:
            return 0
        with self.lock:
            cur = self.con.executemany(
                "INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?)",
                [(e["channel"], e["record_id"], e["ts"], e["event_id"], e["provider"], e["level"], e["kind"],
                  e["summary"], json.dumps(e.get("data") or {}, ensure_ascii=False)) for e in evs])
            self.con.commit()
            return cur.rowcount

    def max_record(self, channel):
        r = self.con.execute("SELECT MAX(record_id) FROM events WHERE channel=?", (channel,)).fetchone()
        return r[0] or 0

    def get_meta(self, k, default=None):
        r = self.con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def set_meta(self, k, v):
        with self.lock:
            self.con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, str(v)))
            self.con.commit()

    def shutdown_known(self, boot_ts):
        return self.con.execute("SELECT 1 FROM shutdowns WHERE boot_ts=?", (boot_ts,)).fetchone() is not None

    def add_shutdown(self, d):
        with self.lock:
            self.con.execute(
                "INSERT OR REPLACE INTO shutdowns VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (d["boot_ts"], d.get("record_id"), d.get("crash_ts"), d["status"], d["verdict"],
                 json.dumps(d["lines"], ensure_ascii=False), json.dumps(d.get("summary"), ensure_ascii=False),
                 json.dumps(d.get("window") or [], ensure_ascii=False, separators=(",", ":")),
                 json.dumps(d.get("ev41") or {}), d.get("notified", 0), time.time()))
            self.con.commit()

    def close(self):
        try:
            self.flush(force=True)
            self.con.execute("PRAGMA wal_checkpoint(PASSIVE)")
            self.con.close()
        except Exception:
            pass


# ---- reads (any thread; each call opens its own connection)

def _rows(con, sql, args=()):
    out = []
    for r in con.execute(sql, args):
        d = dict(r)
        if d.get("apps"):
            try:
                d["apps"] = json.loads(d["apps"])
            except ValueError:
                d["apps"] = None
        out.append(d)
    return out


def read_samples(path, t0, t1):
    con = connect(path)
    try:
        return _rows(con, "SELECT * FROM samples WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))
    finally:
        con.close()


def read_minutes(path, t0, t1):
    con = connect(path)
    try:
        return _rows(con, "SELECT * FROM minutes WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))
    finally:
        con.close()


def read_events(path, t0, t1, kinds=None):
    con = connect(path)
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM events WHERE ts>=? AND ts<? ORDER BY ts", (t0, t1))]
    finally:
        con.close()
    for r in rows:
        try:
            r["data"] = json.loads(r["data"]) if r["data"] else {}
        except ValueError:
            r["data"] = {}
    if kinds:
        rows = [r for r in rows if r["kind"] in kinds]
    return rows


def read_shutdowns(path):
    con = connect(path)
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM shutdowns ORDER BY boot_ts DESC")]
    finally:
        con.close()
    for r in rows:
        for k in ("lines", "summary", "window", "ev41"):
            try:
                r[k] = json.loads(r[k]) if r[k] else None
            except ValueError:
                r[k] = None
    return rows
