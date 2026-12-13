"""Optional integration with ..\\pil\\pilmodu.py (battery power mode, built
separately). Called only when the dashboard asks or a button is clicked."""
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PIL = os.path.normpath(os.path.join(HERE, "..", "pil", "pilmodu.py"))
_cache = {"t": 0, "v": None}
_lock = threading.Lock()


def _pyw():
    d = os.path.dirname(sys.executable)
    p = os.path.join(d, "pythonw.exe")
    return p if os.path.exists(p) else sys.executable


def available():
    return os.path.isfile(PIL)


def _run(args, timeout=30):
    r = subprocess.run([_pyw(), PIL] + args, capture_output=True, timeout=timeout, cwd=os.path.dirname(PIL),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = r.stdout.decode("utf-8", "replace").strip()
    err = r.stderr.decode("utf-8", "replace").strip()
    return r.returncode, out, err


def durum(max_age=15):
    if not available():
        return {"var": False}
    with _lock:
        if _cache["v"] is not None and time.time() - _cache["t"] < max_age:
            return _cache["v"]
        try:
            code, out, err = _run(["durum"])
            try:
                v = {"var": True, "ok": code == 0, "durum": json.loads(out)}
            except ValueError:
                v = {"var": True, "ok": False, "hata": (out or err or "çıktı yok")[:300]}
        except Exception as e:
            v = {"var": True, "ok": False, "hata": str(e)[:300]}
        _cache.update(t=time.time(), v=v)
        return v


def set_mod(mod):
    if mod not in ("tasarruf", "guc", "otomatik"):
        return {"ok": False, "hata": "geçersiz mod"}
    if not available():
        return {"ok": False, "hata": "pilmodu.py yok"}
    try:
        code, out, err = _run(["mod", mod], timeout=60)
    except Exception as e:
        return {"ok": False, "hata": str(e)[:300]}
    _cache["v"] = None
    return {"ok": code == 0, "cikti": (out or err)[:500]}
