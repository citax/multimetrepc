import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pilmodu as pm  # noqa: E402


class EnerjiTasarrufu(unittest.TestCase):
    def test_hedef(self):
        beklenen = {("tasarruf", True): True, ("tasarruf", False): True, ("guc", True): False, ("guc", False): False,
                    ("otomatik", True): True, ("otomatik", False): False, (None, False): False}
        for (mod, pilde), acik in beklenen.items():
            self.assertIs(pm.hedef_enerji_tasarrufu(mod, pilde), acik, (mod, pilde))

    def uygula(self, d, pilde, simdi, yazilir=True):
        """uygula() with every Windows call faked; returns the energy saver writes."""
        with mock.patch.object(pm, "s") as s, mock.patch.object(pm, "gunluk"), mock.patch.object(pm, "plan_dc_uygula"):
            s.pilde_mi.return_value = pilde
            s.overlay_oku.return_value = (None, None)
            s.dahili_panel.return_value = None
            s.enerji_tasarrufu_oku.return_value = simdi
            s.enerji_tasarrufu_yaz.return_value = yazilir
            pm.uygula(d, "test")
            return [c.args[0] for c in s.enerji_tasarrufu_yaz.call_args_list]

    def test_dugmeler_fiste_de_cevirir(self):
        self.assertEqual(self.uygula({"mod": "guc"}, False, True), [False])
        self.assertEqual(self.uygula({"mod": "tasarruf"}, False, False), [True])
        self.assertEqual(self.uygula({"mod": "guc"}, False, False), [])  # already so

    def test_desteklemeyen_windows(self):
        d = {"mod": "guc"}
        self.assertEqual(self.uygula(d, False, None), [])
        self.assertNotIn("onceki_enerji_tasarrufu", d)

    def test_olmazsa_uyarir_ve_ilk_hali_hatirlar(self):
        d = {"mod": "guc"}
        self.uygula(d, False, True, yazilir=False)
        self.assertTrue(any("enerji tasarrufu" in u["m"] for u in d["uyarilar"]))
        self.assertIs(d["onceki_enerji_tasarrufu"], True)

    def test_guc_fis_sonrasi_pilde_otomatige_doner(self):
        d = {"mod": "guc", "guc_sonrasi_fis": True}
        self.assertEqual(self.uygula(d, True, False), [True])
        self.assertEqual(d["mod"], "otomatik")


if __name__ == "__main__":
    unittest.main()
