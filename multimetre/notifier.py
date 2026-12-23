"""Windows toast notifications via winotify (it starts one short powershell.exe
per toast; toasts are rare and rate-limited, never per sample)."""
import logging
import os
import threading
import time

log = logging.getLogger("multimetre.notify")
APP_ID = "Multimetre.Monitor"  # registered under HKCU\Software\Classes\AppUserModelId by kur.ps1


class Notifier:
    def __init__(self, url, icon_path=None, enabled=True):
        self.url = url
        self.icon = icon_path if icon_path and os.path.exists(icon_path) else ""
        self.enabled = enabled
        self.history = []
        self.lock = threading.Lock()

    def send(self, key, title, msg, toast=True):
        with self.lock:
            self.history.append({"ts": time.time(), "key": key, "title": title, "msg": msg})
            self.history = self.history[-50:]
        if not self.enabled or not toast:
            return
        try:
            from winotify import Notification
            n = Notification(app_id=APP_ID, title=title, msg=msg, icon=self.icon, duration="long",
                             launch=self.url)
            n.add_actions(label="Paneli aç", launch=self.url)
            n.show()
        except Exception as e:
            log.warning("toast failed: %s", e)
