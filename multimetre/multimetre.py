"""Multimetre - lightweight PC health monitor.

    pythonw multimetre.py               start (if already running: open the panel)
    pythonw multimetre.py --arka-plan   start quietly (sign-in entry); exit if running
    python  multimetre.py --ikon        write multimetre.ico into the data folder and exit
"""
import argparse
import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import sources as S  # noqa: E402

VERSION = "1.0"
DEFAULTS = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))


def load_config():
    cfg = dict(DEFAULTS)
    user = os.path.join(S.local_appdata_dir(), "config.json")  # optional override
    if os.path.exists(user):
        try:
            cfg.update(json.load(open(user, encoding="utf-8")))
        except Exception:
            pass
    return cfg


def make_icon(size=64):
    import ikon
    return ikon.draw(size)


def write_ico():
    import ikon
    return ikon.save_ico(os.path.join(S.local_appdata_dir(), "multimetre.ico"))


def tray_icon_class(ico_path):
    """pystray.Icon that loads the tray picture from our multi-size .ico at the
    small-icon size, so Windows gets the hand-tuned 16/20/24 px drawing instead
    of a downscaled 64 px one. Falls back to pystray's own handling."""
    import ctypes
    import pystray

    class TrayIcon(pystray.Icon):
        def _assert_icon_handle(self):
            if getattr(self, "_icon_handle", None):
                return
            try:
                from pystray._util import win32 as W
                cx = ctypes.windll.user32.GetSystemMetrics(49) or 16  # SM_CXSMICON
                self._icon_handle = W.LoadImage(None, ico_path, W.IMAGE_ICON, cx, cx, W.LR_LOADFROMFILE)
                return
            except Exception:
                pass
            super()._assert_icon_handle()

    return TrayIcon if sys.platform == "win32" and os.path.isfile(ico_path) else pystray.Icon


def app_exe():
    """The desktop panel (Multimetre.exe), installed by multimetre-masaustu\\yayinla.ps1."""
    return os.path.join(S.local_appdata_dir(), "app", "Multimetre.exe")


def open_leftover_window(url):
    """The small "forgotten server" window of the desktop panel; False if the panel is not installed."""
    exe = app_exe()
    if not os.path.isfile(exe):
        return False
    try:
        import subprocess
        subprocess.Popen([exe, "--artik", "--api", url], cwd=os.path.dirname(exe), close_fds=True)
        return True
    except OSError as e:
        logging.getLogger("multimetre").warning("leftover window failed: %s", e)
        return False


def open_panel(url):
    """Open the desktop panel; the browser dashboard only if the app is not installed.
    The app is single-instance: a second launch just brings its window forward."""
    exe = app_exe()
    if os.path.isfile(exe):
        try:
            import subprocess
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True, creationflags=flags)
            return
        except OSError as e:
            logging.getLogger("multimetre").warning("panel start failed (%s), using the browser", e)
    webbrowser.open(url)


def setup_logging():
    p = os.path.join(S.local_appdata_dir(), "multimetre.log")
    h = logging.handlers.RotatingFileHandler(p, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)

    def hook(args):
        logging.getLogger("multimetre").error("thread %s crashed", args.thread, exc_info=(args.exc_type, args.exc_value,
                                                                                     args.exc_traceback))
    threading.excepthook = hook


def already_running(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=2) as r:
            return json.loads(r.read()).get("multimetre") is True
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arka-plan", action="store_true", help="no dashboard on start; exit if running")
    ap.add_argument("--ikon", action="store_true")
    ap.add_argument("--no-tray", action="store_true", help="for tests: no tray icon, run until killed")
    ap.add_argument("--no-toast", action="store_true")
    ap.add_argument("--db", help="alternate database path (tests)")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()

    if a.ikon:
        print(write_ico())
        return 0

    cfg = load_config()
    port = a.port or cfg["port"]
    url = "http://127.0.0.1:%d/" % port

    import win32api
    import win32event
    import winerror
    mutex = win32event.CreateMutex(None, False, "Local\\Multimetre_SingleInstance_%d" % port)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        if not a.arka_plan:
            for _ in range(20):  # the other instance may still be starting
                if already_running(port):
                    break
                time.sleep(0.5)
            open_panel(url)
        return 0

    setup_logging()
    log = logging.getLogger("multimetre")
    log.info("Multimetre %s starting (pid %d)", VERSION, os.getpid())

    import collector as C
    import notifier as NT
    import server as SV
    import storage as ST

    data = S.local_appdata_dir()
    db_path = a.db or os.path.join(data, "multimetre.db")
    ico = os.path.join(data, "multimetre.ico")
    if not os.path.exists(ico):
        try:
            write_ico()
        except Exception:
            pass
    store = ST.Store(db_path, flush_s=cfg.get("flush_s", 15))
    notifier = NT.Notifier(url, ico, enabled=cfg.get("toasts", True) and not a.no_toast)
    col = C.Collector(cfg, store, db_path, notifier)
    if not a.no_toast:
        col.on_leftover = lambda: open_leftover_window(url)
    app = SV.App(cfg, col, db_path, VERSION)
    try:
        httpd = SV.serve(app, port)
    except OSError as e:
        log.error("port %d busy: %s", port, e)
        return 1
    threading.Thread(target=lambda: httpd.serve_forever(poll_interval=2), name="http", daemon=True).start()
    col.start()
    log.info("dashboard %s, db %s", url, db_path)
    if not a.arka_plan:
        open_panel(url)

    def shutdown():
        log.info("stopping")
        col.stop()
        col.join(timeout=10)
        httpd.shutdown()
        store.close()
        win32api.CloseHandle(mutex)

    if a.no_tray:
        app.quit = col.stop
        try:
            while col.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        shutdown()
        return 0

    import pystray

    def is_paused(_item=None):
        return col.paused_until > time.time()

    def toggle_pause(icon, item):
        col.pause(0 if is_paused() else 3600)
        icon.update_menu()

    def quit_(icon, item):
        icon.stop()

    menu = pystray.Menu(
        # default=True: a click / double-click on the tray icon opens the panel too
        pystray.MenuItem("Paneli aç", lambda i, it: open_panel(url), default=True),
        pystray.MenuItem("Tarayıcıda aç", lambda i, it: webbrowser.open(url)),
        pystray.MenuItem(lambda it: "Devam et (duraklatıldı)" if is_paused() else "Duraklat 1 saat", toggle_pause),
        pystray.MenuItem("Çıkış", quit_),
    )
    icon = tray_icon_class(ico)("Multimetre", make_icon(64), "Multimetre", menu)
    app.quit = icon.stop

    def title_loop():
        while not col.stop_ev.wait(30):
            s = col.latest or {}
            parts = ["Multimetre"]
            if is_paused():
                parts.append("duraklatıldı")
            if s.get("cpu_temp") is not None:
                parts.append("CPU %.0f °C" % s["cpu_temp"])
            if s.get("draw_w") is not None:
                parts.append("%.0f W" % s["draw_w"])
            try:
                icon.title = " · ".join(parts)[:120]
            except Exception:
                pass
    threading.Thread(target=title_loop, name="title", daemon=True).start()
    icon.run()
    shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
