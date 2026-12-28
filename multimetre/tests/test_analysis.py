import os
import sys
import time
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analysis as A  # noqa: E402

CFG = {"cpu_temp_c": 90, "cpu_temp_hold_s": 30, "gpu_temp_c": 85, "gpu_temp_hold_s": 15, "throttle_hold_s": 60,
       "batt_draw_w": 35, "batt_draw_hold_s": 120, "batt_low_pct": 15, "alert_cooldown_min": 30,
       "alert_max_per_hour": 4}


class Culprits(unittest.TestCase):
    def test_gpu_heavy_app_outranks_light_cpu(self):
        apps = [
            {"n": "Chrome", "cpu": 3.0, "gpu": 20.0, "ga": "NVIDIA", "ge": "VideoDecode", "mem": 900},
            {"n": "Defender", "cpu": 6.0, "gpu": 0.0, "ga": None, "ge": None, "mem": 200},
            {"n": "Notepad", "cpu": 0.0, "gpu": 0.0, "ga": None, "ge": None, "mem": 20},
        ]
        r = A.rank_culprits(apps, n_threads=32)
        self.assertEqual([a["n"] for a in r], ["Chrome", "Defender"])  # Notepad below min score
        self.assertIn("video çözme", r[0]["text"])
        self.assertIn("NVIDIA ekran kartı", r[0]["text"])
        self.assertIn("işlemcinin %3,0'i", r[0]["text"])

    def test_igpu_weighted_lower_than_dgpu(self):
        a = {"n": "A", "cpu": 0, "gpu": 30.0, "ga": "AMD", "ge": "3D"}
        b = {"n": "B", "cpu": 0, "gpu": 10.0, "ga": "NVIDIA", "ge": "3D"}
        self.assertEqual(A.rank_culprits([a, b])[0]["n"], "B")

    def test_top_limit_and_empty(self):
        self.assertEqual(A.rank_culprits([]), [])
        apps = [{"n": str(i), "cpu": 10.0 + i, "gpu": 0} for i in range(10)]
        self.assertEqual(len(A.rank_culprits(apps, top=3)), 3)


    def test_cpu_app_on_turbo_outranks_idle_clock_gpu_percent(self):
        # 28 Dec 2026: 19 % load at 4.6 GHz took 68 W, while dwm's 27 % of an idling GPU was only a few watts
        s = {"cpu_pkg_w": 68.0, "cpu_pct": 19.0, "gpu_w": 14.0, "nv_util": 27.0}
        apps = [{"n": "dwm", "cpu": 1.0, "gpu": 27.0, "ga": "NVIDIA", "ge": "3D"},
                {"n": "Edge", "cpu": 2.1, "gpu": 7.8, "ga": "AMD", "ge": "3D"},
                {"n": "Python", "cpu": 3.1, "gpu": 0, "d": "pytest · proje"}]
        r = A.rank_culprits(apps, w=A.weights(s))
        self.assertEqual([a["n"] for a in r], ["Python", "dwm", "Edge"])
        self.assertEqual([a["by"] for a in r], ["cpu", "gpu", "cpu"])
        self.assertIn("pytest · proje, işlemcinin %3,1'i (≈1,0 çekirdek)", r[0]["text"])


class HeatReason(unittest.TestCase):
    HOT = {"on_ac": 1, "cpu_temp": 98, "cpu_pkg_w": 68, "cpu_mhz": 4630, "cpu_pct": 19, "base_mhz": 2495}

    def recent(self, *mhz):
        return [{"ts": 1_800_000_000 + 5 * i, "cpu_mhz": m} for i, m in enumerate(mhz)]

    def test_low_load_at_turbo_is_named_before_the_apps(self):
        c = [{"text": "Edge: ..."}]
        rec = [dict(x, energy_saver=1 if i < 10 else 0) for i, x in enumerate(self.recent(*[2000] * 10 + [4600] * 10))]
        r = A.explain(dict(self.HOT, energy_saver=0), c, CFG, rec)
        self.assertIn("yük yalnızca %19", r[0])
        self.assertIn("4,6 GHz", r[0])
        self.assertIn("2,0 GHz'ten 4,6 GHz'e", r[1])
        self.assertIn("enerji tasarrufu kapandı", r[1])
        self.assertIn("Tasarruf'u seçin", r[2])
        self.assertEqual(r[3], "Edge: ...")

    def test_quiet_when_cool_or_at_base_clock(self):
        self.assertEqual(A.heat_reason(dict(self.HOT, cpu_temp=70), None, CFG), [])
        self.assertEqual(A.heat_reason(dict(self.HOT, cpu_mhz=2000), None, CFG), [])

    def test_energy_saver_on_ac_is_a_hint_after_the_apps(self):
        s = {"on_ac": 1, "cpu_temp": 70, "cpu_mhz": 2000, "cpu_pct": 10, "energy_saver": 1}
        r = A.explain(s, [{"text": "Edge: ..."}], CFG)
        self.assertEqual(r[0], "Edge: ...")
        self.assertIn("enerji tasarrufu açık", r[1])
        self.assertEqual(len(A.explain(dict(s, energy_saver=0), [{"text": "Edge: ..."}], CFG)), 1)

    def test_high_load_is_called_load(self):
        self.assertIn("yoğun", A.heat_reason(dict(self.HOT, cpu_pct=80), None, CFG)[0])

    def test_clock_jump(self):
        self.assertEqual(A.clock_jump(self.recent(*[2000] * 10 + [4600] * 10))[0], 1_800_000_050)
        self.assertIsNone(A.clock_jump(self.recent(*[4600] * 20)))
        self.assertIsNone(A.clock_jump(self.recent(*[2000] * 10 + [4600] * 10 + [2000] * 10)))
        self.assertIsNone(A.clock_jump(self.recent(*[2000] * 10 + [4600] + [2000] * 10)))


class Badges(unittest.TestCase):
    def test_battery_badges(self):
        s = {"on_ac": 0, "nv_dstate": 0, "dgpu_display": 1, "overlay": "performans", "hz": 240, "batt_pct": 50}
        keys = {b["key"] for b in A.badges(s, CFG)}
        self.assertEqual(keys, {"dgpu", "overlay", "hz"})

    def test_no_battery_badges_on_ac(self):
        s = {"on_ac": 1, "nv_dstate": 0, "dgpu_display": 1, "overlay": "performans", "hz": 240, "batt_pct": 50}
        self.assertEqual(A.badges(s, CFG), [])

    def test_throttle_badge(self):
        s = {"on_ac": 1, "throttled": 1, "passive_limit": 70}
        b = A.badges(s, CFG)
        self.assertEqual(b[0]["key"], "throttle")
        self.assertIn("%70", b[0]["text"])


class Aggregation(unittest.TestCase):
    def test_minute_rollover(self):
        agg = A.MinuteAggregator()
        t = 1_800_000_000 - (1_800_000_000 % 60)
        self.assertIsNone(agg.add({"ts": t + 1, "on_ac": 0, "cpu_temp": 60, "draw_w": 30, "batt_pct": 50},
                                  {"Chrome": [2.0, 1.0, 0.0]}))
        self.assertIsNone(agg.add({"ts": t + 31, "on_ac": 0, "cpu_temp": 70, "draw_w": 50, "batt_pct": 49,
                                   "throttled": 1}, {"Chrome": [1.0, 0.0, 0.0], "Teams": [0.5, 0.0, 0.0]}))
        row = agg.add({"ts": t + 61, "on_ac": 1, "cpu_temp": 50}, None)
        self.assertEqual(row["ts"], t)
        self.assertEqual(row["n"], 2)
        self.assertEqual(row["cpu_temp"], 65.0)
        self.assertEqual(row["cpu_temp_max"], 70)
        self.assertEqual(row["draw_w"], 40.0)
        self.assertEqual(row["draw_w_max"], 50)
        self.assertEqual(row["batt_pct"], 49)
        self.assertEqual(row["on_ac"], 0.0)
        self.assertEqual(row["throttled"], 0.5)
        self.assertEqual(row["apps"]["Chrome"], [3.0, 1.0, 0.0])
        self.assertEqual(list(row["apps"])[0], "Chrome")  # NVIDIA seconds weigh heavily
        last = agg.flush()
        self.assertEqual(last["ts"], t + 60)
        self.assertEqual(last["on_ac"], 1.0)
        self.assertIsNone(agg.flush())

    def test_none_values_ignored(self):
        agg = A.MinuteAggregator()
        agg.add({"ts": 120, "gpu_temp": None, "cpu_temp": 40}, None)
        row = agg.flush()
        self.assertIsNone(row["gpu_temp"])
        self.assertIsNone(row["gpu_temp_max"])

    def test_downsample_keeps_spikes(self):
        rows = [{"ts": i, "cpu_temp": 50, "cpu_temp_max": 50 if i != 7 else 99} for i in range(100)]
        out = A.downsample(rows, 10, ["cpu_temp", "cpu_temp_max"])
        self.assertEqual(len(out), 10)
        self.assertEqual(max(r["cpu_temp_max"] for r in out), 99)
        self.assertEqual(len(A.downsample(rows[:5], 10, ["cpu_temp"])), 5)


class Forensics(unittest.TestCase):
    def mk(self, t0, n, step=5, **kw):
        return [dict({"ts": t0 + i * step, "cpu_temp": 70, "gpu_temp": 55, "on_ac": 1}, **kw) for i in range(n)]

    def test_parse_6008_turkish_locale(self):
        ts = A.parse_6008("05:21:31", "‎7.‎12.‎2026")
        self.assertEqual(datetime.fromtimestamp(ts), datetime(2026, 12, 7, 5, 21, 31))
        ts = A.parse_6008("10:19:36 PM", "12/5/2026")
        self.assertEqual(datetime.fromtimestamp(ts), datetime(2026, 12, 5, 22, 19, 36))
        ts = A.parse_6008("22:19:36", "2026-12-05")
        self.assertEqual(datetime.fromtimestamp(ts), datetime(2026, 12, 5, 22, 19, 36))
        self.assertIsNone(A.parse_6008("", "x"))
        self.assertIsNone(A.parse_6008("garbage", "1.2.2026"))

    def test_window_ok(self):
        boot = 1_000_000.0
        samples = self.mk(boot - 3600, 700)  # records until boot-100
        last = samples[-1]["ts"]
        fw = A.extract_window(samples + self.mk(boot + 10, 3), boot, crash_hint=last + 8)
        self.assertEqual(fw["status"], "ok")
        self.assertEqual(fw["last_ts"], last)
        self.assertEqual(fw["crash_ts"], last + 8)
        self.assertTrue(all(last - 300 <= s["ts"] <= last for s in fw["window"]))
        self.assertEqual(len(fw["window"]), 61)

    def test_window_no_data_and_gap(self):
        boot = 1_000_000.0
        self.assertEqual(A.extract_window([], boot, None)["status"], "no_data")
        self.assertEqual(A.extract_window(self.mk(boot + 1, 5), boot, None)["status"], "no_data")
        old = self.mk(boot - 86400 * 2, 10)  # monitor was off for two days
        self.assertEqual(A.extract_window(old, boot, crash_hint=boot - 120)["status"], "gap")
        self.assertEqual(A.extract_window(old, boot, crash_hint=None)["status"], "gap")

    def test_guess_normal_temp_names_gpu_user(self):
        boot = 1_000_000.0
        samples = self.mk(boot - 600, 100)
        samples[-2]["apps"] = [{"n": "Chrome", "cpu": 2.0, "gpu": 35.0, "ga": "AMD"}]
        fw = A.extract_window(samples, boot, None)
        g = A.forensic_guess(fw, {"bugcheck": None}, [], {})
        txt = " ".join(g["lines"])
        self.assertIn("Sıcaklık normaldi", txt)
        self.assertIn("ısı kesmesi olası değil", txt)
        self.assertIn("Chrome (AMD %35)", txt)
        self.assertEqual(g["verdict"], "Isı değil; ani kesinti/donma")

    def test_guess_hot(self):
        boot = 1_000_000.0
        samples = self.mk(boot - 300, 50)
        samples[-1]["cpu_temp"] = 98
        g = A.forensic_guess(A.extract_window(samples, boot, None), {}, [], {})
        self.assertEqual(g["verdict"], "Aşırı ısınma olası")

    def test_guess_battery_empty_and_driver_event(self):
        boot = 1_000_000.0
        samples = self.mk(boot - 300, 50, on_ac=0, batt_pct=3, draw_w=40)
        g = A.forensic_guess(A.extract_window(samples, boot, None), {}, [], {})
        self.assertEqual(g["verdict"], "Pil bitmiş olabilir")
        samples = self.mk(boot - 300, 50)
        g = A.forensic_guess(A.extract_window(samples, boot, None), {}, ["05:20:01 Ekran sürücüsü yanıt vermedi"], {})
        self.assertEqual(g["verdict"], "Sürücü/donanım olayı ile ilişkili olabilir")

    def test_guess_no_data(self):
        g = A.forensic_guess({"status": "no_data", "window": []}, {}, [], {})
        self.assertEqual(g["verdict"], "Kayıt yok")
        self.assertIn("o sırada kayıt yoktu", g["lines"][0].lower())

    def test_pair_shutdowns(self):
        evs = [
            {"kind": "shutdown", "ts": 2000.0, "record_id": 10, "data": {"BugcheckCode": "0", "SleepInProgress": "0",
                                                                        "PowerButtonTimestamp": "0"}},
            {"kind": "unexpected", "ts": 2014.0, "record_id": 11, "data": {"_args": ["05:21:31", "7.12.2026"]}},
            {"kind": "shutdown", "ts": 9000.0, "record_id": 20, "data": {"BugcheckCode": "209"}},
        ]
        p = A.pair_shutdowns(evs)
        self.assertEqual([x["record_id"] for x in p], [20, 10])
        self.assertEqual(p[0]["ev41"]["bugcheck"], "0xD1")
        self.assertIsNone(p[0]["crash_hint"])
        self.assertEqual(datetime.fromtimestamp(p[1]["crash_hint"]), datetime(2026, 12, 7, 5, 21, 31))
        self.assertIsNone(p[1]["ev41"]["bugcheck"])


class Alerts(unittest.TestCase):
    def test_hold_then_fire_once_then_cooldown(self):
        e = A.AlertEngine(CFG)
        t = 1000.0
        hot = {"on_ac": 1, "cpu_temp": 93}
        self.assertEqual(e.evaluate(hot, t), [])
        self.assertEqual(e.evaluate(hot, t + 15), [])
        r = e.evaluate(hot, t + 30, top_app="Blender")
        self.assertEqual([x[0] for x in r], ["cpu_hot"])
        self.assertIn("Blender", r[0][2])
        fired = []
        for k in range(1, 400):  # still hot every 5 s: quiet for the 30 min cooldown, then once again
            if e.evaluate(hot, t + 30 + k * 5):
                fired.append(k * 5)
        self.assertEqual(fired, [1800])

    def test_condition_reset(self):
        e = A.AlertEngine(CFG)
        e.evaluate({"cpu_temp": 95}, 0)
        e.evaluate({"cpu_temp": 70}, 20)       # cooled down: timer restarts
        self.assertEqual(e.evaluate({"cpu_temp": 95}, 35), [])
        self.assertEqual([x[0] for x in e.evaluate({"cpu_temp": 95}, 65)], ["cpu_hot"])

    def test_gap_resets_timer(self):
        e = A.AlertEngine(CFG)
        e.evaluate({"on_ac": 0, "draw_w": 50}, 0)
        # laptop slept 1 h: the 2 minutes must be counted again
        self.assertEqual(e.evaluate({"on_ac": 0, "draw_w": 50}, 3600), [])
        self.assertEqual([x[0] for x in e.evaluate({"on_ac": 0, "draw_w": 50}, 3600 + 120)], ["draw"])

    def test_draw_only_on_battery(self):
        e = A.AlertEngine(CFG)
        for k in range(30):
            self.assertEqual(e.evaluate({"on_ac": 1, "draw_w": 80}, k * 15), [])

    def test_battery_low_latch(self):
        e = A.AlertEngine(CFG)
        self.assertEqual([x[0] for x in e.evaluate({"on_ac": 0, "batt_pct": 15}, 0)], ["batt"])
        self.assertEqual(e.evaluate({"on_ac": 0, "batt_pct": 12}, 15), [])
        self.assertEqual(e.evaluate({"on_ac": 1, "batt_pct": 12}, 30), [])  # plugged in: re-armed
        self.assertEqual([x[0] for x in e.evaluate({"on_ac": 0, "batt_pct": 12}, 45)], ["batt"])

    def test_global_cap(self):
        cfg = dict(CFG, alert_max_per_hour=2, cpu_temp_hold_s=0, gpu_temp_hold_s=0, throttle_hold_s=0)
        e = A.AlertEngine(cfg)
        r = e.evaluate({"cpu_temp": 99, "gpu_temp": 99, "throttled": 1}, 0)
        self.assertEqual(len(r), 2)


class Battery(unittest.TestCase):
    def test_daily_and_apps(self):
        base = time.mktime((2026, 12, 10, 10, 0, 0, 0, 0, -1))
        mins = [{"ts": base + i * 60, "on_ac": 0, "draw_w": 60.0, "apps": {"Chrome": [30.0, 6.0, 0.0], "Defender": [60.0, 0, 0]}}
                for i in range(60)]
        mins += [{"ts": base + 7200 + i * 60, "on_ac": 1, "draw_w": None, "apps": {"Steam": [600.0, 60.0, 0]}}
                 for i in range(30)]
        d = A.battery_daily(mins, full_mwh=99000)
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["hours_on_batt"], 1.0)
        self.assertEqual(d[0]["wh"], 60.0)
        self.assertEqual(d[0]["avg_w"], 60.0)
        self.assertEqual(d[0]["runtime_h"], 1.65)
        self.assertEqual(d[0]["pct_per_h"], 60.6)
        apps = A.apps_on_battery(mins)
        self.assertEqual([a["n"] for a in apps], ["Chrome", "Defender"])  # Steam only on AC
        self.assertAlmostEqual(sum(a["share"] for a in apps), 100.0, delta=0.2)
        self.assertEqual(apps[0]["gpu_nv_min"], 6.0)


if __name__ == "__main__":
    unittest.main()
