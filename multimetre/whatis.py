"""What a busy process is doing, in a few words: "pytest · my-project · Claude Code oturumu".

"Python %6" says nothing when five sessions run Python. Only the script or module name
and the project folder are used, never the whole command line (it can hold secrets)."""
import os
import re

import leftovers as LO

CONSOLE = {"grep.exe", "find.exe", "rg.exe", "git.exe", "bash.exe", "powershell.exe", "pwsh.exe", "cmd.exe", "esbuild.exe",
           "ffmpeg.exe", "java.exe", "dotnet.exe", "cl.exe", "tar.exe", "7z.exe", "blender.exe", "awk.exe", "sed.exe"}
WANTED = LO.RUNTIMES | LO.BROWSERS | CONSOLE | {"pythonw.exe"}


def job_of(name, cmd):
    """Short name of the job, None if the command does not tell."""
    if name in LO.BROWSERS:
        return "görünmez pencere (otomatik test)" if any(a.startswith("--headless") for a in cmd) else None
    if name not in LO.RUNTIMES and name != "pythonw.exe":
        return None
    kind = LO.kind_of(name, cmd)
    if kind:
        return kind
    args = cmd[1:]
    for i, a in enumerate(args):
        if a == "-m" and i + 1 < len(args):
            return args[i + 1]
        if a in ("-c", "-e", "-"):
            return None
        p = a.replace("\\", "/")
        m = re.search(r"/node_modules/((?:@[^/]+/)?[^/]+)/", p)
        if m and m.group(1) != ".bin":
            return m.group(1)
        if re.search(r"\.(py|pyw|m?js|cjs|ts)$", p, re.I):
            return p.rsplit("/", 1)[-1]
    return None


def project_of(cmd, cwd):
    """Name of the repository the process works in, None outside a repository."""
    d = LO.folder_of(cmd, cwd)
    for _ in range(8):
        if not d:
            return None
        if os.path.exists(os.path.join(d, ".git")):
            return os.path.basename(d)
        up = os.path.dirname(d)
        d = up if up != d else None
    return None


class Describer:
    """Looks a process up once and remembers it by (pid, start time)."""

    def __init__(self):
        self.cache = {}

    def get(self, pid, ctime, name):
        name = name.lower()
        if name not in WANTED:
            return None
        key = (pid, ctime)
        if key not in self.cache:
            if len(self.cache) > 500:
                self.cache.clear()
            try:
                self.cache[key] = self._read(pid, name)
            except Exception:  # gone already, or another user's process
                self.cache[key] = None
        return self.cache[key]

    def _read(self, pid, name):
        import psutil
        p = psutil.Process(pid)
        cmd = p.cmdline()
        if name in LO.BROWSERS:
            if any(a.startswith("--type=") for a in cmd):  # a tab or the GPU helper: the main process tells
                p = p.parent() or p
                cmd = p.cmdline()
            job = job_of(name, cmd)
            if not job:  # the user's own browser
                return None
        else:
            job = job_of(name, cmd)
        try:
            claude = p.environ().get("CLAUDE_PID", "").isdigit()
        except psutil.Error:
            claude = False
        try:
            cwd = p.cwd()
        except psutil.Error:
            cwd = None
        return " · ".join(x for x in (job, project_of(cmd, cwd), "Claude Code oturumu" if claude else None) if x) or None
