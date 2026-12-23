import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import leftovers as L  # noqa: E402

VITE = ["node", r"C:\work\shop\node_modules\.bin\\..\vite\bin\vite.js"]
CFG = {"leftover_cores": 0.5, "leftover_hot_min": 10, "leftover_repeat_min": 60}


class FakeReader(L.Reader):
    def __init__(self, cmds, owners=None, parents=None, clients=0):
        self.cmds, self.owners, self.parents, self.clients = cmds, owners or {}, parents or {}, clients
        self.killed = []

    def basics(self, pid, name):
        cmd = self.cmds.get(pid)
        kind = L.kind_of(name, cmd) if cmd else None
        return (kind, L.folder_of(cmd, None), self.owners.get(pid)) if kind else None

    def parent(self, pid):
        return self.parents.get(pid)

    def ports(self, pid):
        return [5188], self.clients

    def kill(self, pid, started):
        self.killed.append(pid)
        return True


def run(tr, minutes, cores, extra=None, start=0.0, cpu=0.0):
    """Feeds one snapshot every 10 s; process 50 uses `cores` cores."""
    t = start
    for _ in range(int(minutes * 6) + 1):
        snap = {50: ("node.exe", 1000, int(cpu * 1e7), 2 ** 27)}
        snap.update(extra or {})
        tr.update(snap, 1000.0 + t)
        t += 10
        cpu += cores * 10
    return 1000.0 + t - 10


class Kinds(unittest.TestCase):
    def test_servers_and_non_servers(self):
        self.assertEqual(L.kind_of("node.exe", VITE), "Vite geliştirme sunucusu")
        self.assertEqual(L.kind_of("node.exe", ["node", "node_modules/vite/bin/vite.js", "preview"][:1] +
                                   ["x/node_modules/vite/bin/vite.js", "preview"]), "Vite önizleme sunucusu")
        self.assertIsNone(L.kind_of("node.exe", ["node", "x/node_modules/vite/bin/vite.js", "build"]))
        self.assertIsNone(L.kind_of("python.exe", ["python", "train.py"]))
        self.assertIsNone(L.kind_of("pythonw.exe", ["pythonw", "-m", "http.server"]))
        self.assertEqual(L.kind_of("python.exe", ["python", "-m", "http.server", "8000"]), "Python sunucusu")
        self.assertIsNone(L.kind_of("chrome.exe", ["chrome.exe"]))
        self.assertEqual(L.kind_of("chrome.exe", ["chrome.exe", "--headless"]), "Görünmez tarayıcı")

    def test_folder(self):
        self.assertEqual(L.folder_of(VITE, None), r"C:\work\shop")


class Tracking(unittest.TestCase):
    def test_busy_server_of_closed_session_warns_once(self):
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        now = run(tr, 9, 1.5)
        self.assertEqual(tr.items[0]["state"], "closed")
        self.assertEqual(tr.due(now), [])                       # not long enough yet
        now = run(tr, 2, 1.5, start=9 * 60 + 10, cpu=825)
        due = tr.due(now)
        self.assertEqual([i["project"] for i in due], ["shop"])
        tr.warned(due, now)
        self.assertEqual(tr.due(now + 60), [])                  # quiet until the repeat time
        self.assertEqual(len(tr.due(now + 3601)), 1)

    def test_quiet_leftover_is_listed_but_does_not_warn(self):
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        now = run(tr, 30, 0.0)
        self.assertEqual(len(tr.items), 1)
        self.assertEqual(tr.due(now), [])

    def test_open_session(self):
        claude = {7: ("claude.exe", 500, 0, 0)}
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        run(tr, 5, 1.5, claude)
        self.assertEqual(tr.items, [])                          # at work: not our business
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        now = run(tr, 11, 1.5, claude)
        self.assertEqual(tr.due(now)[0]["state"], "open")       # busy for long with no client
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}, clients=1))
        run(tr, 11, 1.5, claude)
        self.assertEqual(tr.items, [])                          # a browser is using it

    def test_reused_owner_number_counts_as_closed(self):
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        run(tr, 1, 0.0, {7: ("notepad.exe", 2000, 0, 0)})       # younger than the server
        self.assertEqual(tr.items[0]["state"], "closed")

    def test_unmarked_server(self):
        cmd, exp = ("cmd.exe", 900, 0, 0), ("explorer.exe", 100, 0, 0)
        tr = L.Tracker(CFG, FakeReader({50: VITE}, parents={50: 40, 40: 30}))
        run(tr, 1, 0.0, {40: cmd, 30: exp})
        self.assertEqual(tr.items, [])                          # the user's own terminal
        tr = L.Tracker(CFG, FakeReader({50: VITE}, parents={50: 40, 40: 30}))
        run(tr, 1, 0.0, {40: cmd})
        self.assertEqual(tr.items[0]["state"], "orphan")

    def test_short_quiet_moment_and_sleep(self):
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        now = run(tr, 9, 1.5)
        now = run(tr, 0, 0, start=now - 1000 + 10, cpu=810)     # one idle sample
        self.assertGreater(tr.items[0]["hot_s"], 500)
        tr.update({50: ("node.exe", 1000, int(9e10), 0)}, now + 9000, gap=True)
        self.assertEqual(tr.items[0]["hot_s"], 0)

    def test_keep_and_close(self):
        rd = FakeReader({50: VITE}, owners={50: 7})
        tr = L.Tracker(CFG, rd)
        now = run(tr, 11, 1.5)
        ident = tr.items[0]["id"]
        self.assertFalse(tr.close("4-1"))                       # not on the list: never killed
        self.assertEqual(rd.killed, [])
        self.assertTrue(tr.keep(ident))
        self.assertEqual(tr.due(now), [])
        self.assertTrue(tr.close(ident))
        self.assertEqual((rd.killed, tr.items), ([50], []))

    def test_text(self):
        tr = L.Tracker(CFG, FakeReader({50: VITE}, owners={50: 7}))
        run(tr, 11, 1.5)
        self.assertEqual(L.text(tr.items[0]),
                         "shop · Vite geliştirme sunucusu (port 5188): 10 dakikadır 1,5 çekirdek kullanıyor.")


if __name__ == "__main__":
    unittest.main()
