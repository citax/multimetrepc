"""Forgotten dev servers: a Vite / Next / http.server or a headless browser that
nobody uses any more but that keeps running, sometimes at full speed.

A server is "left over" when what started it is gone:
  closed   it was started from a Claude Code session (CLAUDE_PID in its
           environment) and that session's process no longer exists
  orphan   no such mark, and its chain of parent processes is broken
A server whose session is still open is only reported while it is busy and has
no client connected.

The warning comes only for servers that keep the processor busy; quiet ones are
just listed in the panel. Nothing is ever closed without the user's click."""
import os
import re
import time

RUNTIMES = {"node.exe", "bun.exe", "deno.exe", "python.exe", "py.exe"}
BROWSERS = {"chrome.exe", "msedge.exe", "chrome-headless-shell.exe", "headless_shell.exe"}
KINDS = [
    (r"/vite/bin/vite\.js preview", "Vite önizleme sunucusu"),
    (r"/vite/bin/vite\.js(?! build)", "Vite geliştirme sunucusu"),
    (r"/next/dist/bin/next\S* (dev|start)", "Next.js sunucusu"),
    (r"webpack(-dev-server|\S* serve)", "webpack sunucusu"),
    (r"/astro/\S+ (dev|preview)", "Astro sunucusu"),
    (r"/nuxt\S* (dev|preview)", "Nuxt sunucusu"),
    (r"react-scripts\S* start", "React sunucusu"),
    (r"/@angular/cli/\S+ serve", "Angular sunucusu"),
    (r"/wrangler/\S+ dev", "Wrangler sunucusu"),
    (r"/parcel/\S+ (?!build)", "Parcel sunucusu"),
    (r"/nodemon/|/live-server/|/browser-sync/|/serve/build/main|/http-server/", "Geliştirme sunucusu"),
    (r"-m http\.server|-m uvicorn|-m flask\b.* run|manage\.py runserver", "Python sunucusu"),
]
KINDS = [(re.compile(p, re.I), n) for p, n in KINDS]
# a parent chain that ends in one of these is a normal, living one
ROOTS = {"explorer.exe", "windowsterminal.exe", "code.exe", "claude.exe", "services.exe", "svchost.exe", "wininit.exe",
         "winlogon.exe", "taskhostw.exe", "system"}
DETAIL_S = 60  # ports and parents are looked up this often, not at every sample


def kind_of(name, cmd):
    line = " ".join(cmd).replace("\\", "/")
    if name in BROWSERS:
        return "Görünmez tarayıcı" if "--headless" in line and "--type=" not in line else None
    if name not in RUNTIMES:
        return None
    for rx, label in KINDS:
        if rx.search(line):
            return label
    return None


def folder_of(cmd, cwd):
    """The project folder: what comes before node_modules in the command, else the working folder."""
    for a in cmd:
        p = a.replace("\\", "/")
        i = p.find("/node_modules/")
        if i > 0 and ":" in p[:3]:
            return os.path.normpath(p[:i])
    return os.path.normpath(cwd) if cwd else None


class Reader:
    """Process details through psutil; replaced by a fake one in the tests."""

    def basics(self, pid, name):
        """(kind, folder, owner_pid) of a server process, None for any other process."""
        import psutil
        p = psutil.Process(pid)
        cmd = p.cmdline()
        kind = kind_of(name, cmd)
        if not kind:
            return None
        try:
            owner = p.environ().get("CLAUDE_PID", "")
        except psutil.Error:
            owner = ""
        try:
            cwd = p.cwd()
        except psutil.Error:
            cwd = None
        return kind, folder_of(cmd, cwd), int(owner) if owner.isdigit() else None

    def parent(self, pid):
        import psutil
        try:
            return psutil.Process(pid).ppid()
        except psutil.Error:
            return None

    def ports(self, pid):
        """(listening ports, number of connected clients)"""
        import psutil
        try:
            cs = psutil.Process(pid).net_connections(kind="tcp")
        except psutil.Error:
            return [], 0
        listen = sorted({c.laddr.port for c in cs if c.status == psutil.CONN_LISTEN})
        return listen, sum(1 for c in cs if c.status == psutil.CONN_ESTABLISHED and c.laddr.port in listen)

    def kill(self, pid, started):
        """Ends the process and everything it started. `started` guards against a reused process number."""
        import psutil
        try:
            p = psutil.Process(pid)
            if abs(p.create_time() - started) > 2:
                return False
            tree = p.children(recursive=True) + [p]
        except psutil.NoSuchProcess:
            return True
        for q in tree:
            try:
                q.kill()
            except psutil.NoSuchProcess:
                pass
        return not psutil.wait_procs(tree, timeout=5)[1]


def filetime_to_unix(ft):
    return ft / 1e7 - 11644473600


class Tracker:
    """Fed with every process snapshot {pid: (name, create_filetime, cpu_100ns, private_bytes)}."""

    def __init__(self, cfg, reader=None):
        self.cfg = cfg
        self.r = reader or Reader()
        self.recs = {}      # (pid, ctime) -> record, None for a process that is not a server
        self.last = None    # time of the previous snapshot
        self.items = []

    # ------------------------------------------------------------------ input
    def update(self, snap, now, gap=False):
        el = now - self.last if self.last else None
        self.last = now
        seen = set()
        for pid, (name, ctime, cpu, mem) in snap.items():
            low = name.lower()
            if low not in RUNTIMES and low not in BROWSERS:
                continue
            key = (pid, ctime)
            seen.add(key)
            if key not in self.recs:
                try:
                    b = self.r.basics(pid, low)
                except Exception:  # gone already, or another user's process
                    b = None
                self.recs[key] = b and {"pid": pid, "ctime": ctime, "kind": b[0], "folder": b[1], "owner_pid": b[2],
                                        "browser": low in BROWSERS, "cpu0": None, "cores": 0.0, "hot": None, "cool": 0,
                                        "muted": False, "warned": -1e18, "detail": 0.0, "ports": [], "clients": 0,
                                        "orphan": False}
            rec = self.recs[key]
            if not rec:
                continue
            if now - rec["detail"] >= DETAIL_S:
                rec["detail"] = now
                rec["ports"], rec["clients"] = self.r.ports(pid)
                rec["orphan"] = self._orphan(pid, ctime, snap)
            if rec["browser"]:  # the work is done by the browser's child processes
                cpu += sum(v[2] for p, v in snap.items() if v[0] == name and p != pid and self.r.parent(p) == pid)
            rec["cpu"], rec["mem"] = cpu, mem
            if rec["cpu0"] is not None and el and not gap:
                rec["cores"] = max(0.0, (cpu - rec["cpu0"]) / 1e7 / el)
                self._heat(rec, now)
            elif gap:
                rec["hot"] = None
            rec["cpu0"] = cpu
        for key in [k for k in self.recs if k not in seen]:
            del self.recs[key]
        self.items = [i for i in (self._item(r, snap, now) for r in self.recs.values() if r) if i]
        self.items.sort(key=lambda i: (-i["hot_s"], i["started"]))

    def _heat(self, rec, now):
        if rec["cores"] >= self.cfg.get("leftover_cores", 0.5):
            rec["hot"] = rec["hot"] or now
            rec["cool"] = 0
        else:
            rec["cool"] += 1
            if rec["cool"] >= 3:  # one quiet sample does not end a busy stretch
                rec["hot"] = None

    def _orphan(self, pid, ctime, snap):
        for _ in range(20):
            up = self.r.parent(pid)
            row = snap.get(up) if up else None
            if not row or row[1] > ctime:  # gone, or its number was given to a younger process
                return True
            if row[0].lower() in ROOTS:
                return False
            pid, ctime = up, row[1]
        return False

    def _item(self, rec, snap, now):
        if rec["owner_pid"]:
            row = snap.get(rec["owner_pid"])
            state = "open" if row and row[1] <= rec["ctime"] else "closed"
        else:
            state = "orphan" if rec["orphan"] else "running"
        hot_s = now - rec["hot"] if rec["hot"] else 0
        busy = hot_s >= self.cfg.get("leftover_hot_min", 10) * 60
        if state in ("open", "running") and not (busy and not rec["clients"]):
            return None
        return {"pid": rec["pid"], "id": "%d-%d" % (rec["pid"], rec["ctime"]), "kind": rec["kind"], "folder": rec["folder"],
                "project": os.path.basename(rec["folder"]) if rec["folder"] else None, "ports": rec["ports"],
                "clients": rec["clients"], "state": state, "started": filetime_to_unix(rec["ctime"]),
                "cores": round(rec["cores"], 2), "hot_s": round(hot_s), "busy": busy, "cpu_s": round(rec["cpu"] / 1e7),
                "mem_mb": round(rec["mem"] / 2 ** 20), "muted": rec["muted"]}

    # ------------------------------------------------------------------ output
    def due(self, now):
        """Servers to warn about now; each one again at most every leftover_repeat_min."""
        out = []
        for i in self.items:
            rec = self._find(i["id"])
            if i["busy"] and rec and not rec["muted"] and now - rec["warned"] >= self.cfg.get("leftover_repeat_min", 60) * 60:
                out.append(i)
        return out

    def warned(self, items, now):
        for i in items:
            rec = self._find(i["id"])
            if rec:
                rec["warned"] = now

    def _find(self, ident):
        return next((r for r in list(self.recs.values()) if r and "%d-%d" % (r["pid"], r["ctime"]) == ident), None)

    def keep(self, ident):
        """"Kalsın": no more warnings for this one until it ends."""
        rec = self._find(ident)
        if rec:
            rec["muted"] = True
            for i in self.items:
                if i["id"] == ident:
                    i["muted"] = True
        return bool(rec)

    def close(self, ident):
        """Only a server that is on the list can be closed: the API must not become a general kill switch."""
        item = next((i for i in self.items if i["id"] == ident), None)
        if not item or not self.r.kill(item["pid"], item["started"]):
            return False
        self.items = [i for i in self.items if i["id"] != ident]
        return True


def text(item):
    """One line for the notification and the alert history."""
    where = item["project"] or "bilinmeyen klasör"
    port = " (port %s)" % ", ".join(map(str, item["ports"])) if item["ports"] else ""
    return "%s · %s%s: %d dakikadır %s çekirdek kullanıyor." % (
        where, item["kind"], port, item["hot_s"] // 60, ("%.1f" % item["cores"]).replace(".", ","))


if __name__ == "__main__":  # quick look: python leftovers.py
    import json
    import sources as S
    t = Tracker({})
    ps = S.ProcessSnapshot()
    t.update(ps.take(), time.time())
    time.sleep(3)
    t.update(ps.take(), time.time())
    print(json.dumps(t.items, ensure_ascii=False, indent=1))
