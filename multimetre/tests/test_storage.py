import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage as ST  # noqa: E402


class Migration(unittest.TestCase):
    def test_columns_added_later_keep_values_aligned(self):
        """A database from an older version gets new columns appended at the end;
        inserts must still land in the right columns."""
        d = tempfile.mkdtemp()
        db = os.path.join(d, "old.db")
        old_cols = [c for c in ST.RAW_COLS if c != "cpu_pkg_w"]
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE samples (%s, apps TEXT)" % ", ".join(
            c + (" TEXT" if c in ("overlay", "plan") else " REAL") for c in old_cols))
        con.commit()
        con.close()
        st = ST.Store(db, flush_s=0)
        st.add_sample({"ts": 100.0, "cpu_pct": 12.5, "cpu_pkg_w": 9.5, "mem_pct": 40.0, "hz": 60.0,
                       "overlay": "verimli", "plan": "Dengeli", "apps": [{"n": "x", "cpu": 1.0}]})
        st.add_sample({"ts": 101.0, "cpu_pct": 3.0, "cpu_pkg_w": None, "hz": 60.0, "overlay": "dengeli", "plan": "P"})
        st.flush(force=True)
        st.close()
        rows = ST.read_samples(db, 0, 1000)
        self.assertEqual(rows[0]["cpu_pct"], 12.5)
        self.assertEqual(rows[0]["cpu_pkg_w"], 9.5)
        self.assertEqual(rows[0]["overlay"], "verimli")
        self.assertEqual(rows[0]["plan"], "Dengeli")
        self.assertEqual(rows[0]["apps"][0]["n"], "x")
        self.assertEqual(rows[1]["overlay"], "dengeli")
        self.assertIsNone(rows[1]["apps"])


if __name__ == "__main__":
    unittest.main()
