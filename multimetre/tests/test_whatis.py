import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import whatis as W  # noqa: E402


class Job(unittest.TestCase):
    def test_python(self):
        self.assertEqual(W.job_of("python.exe", ["python.exe", "-m", "pytest", "-q"]), "pytest")
        self.assertEqual(W.job_of("python.exe", ["python.exe", r"D:\x\olc.py", "--key", "secret"]), "olc.py")
        self.assertIsNone(W.job_of("python.exe", ["python.exe", "-c", "print(1)"]))

    def test_node(self):
        self.assertEqual(W.job_of("node.exe", ["node.exe", r"D:\p\node_modules\vitest\vitest.mjs"]), "vitest")
        self.assertEqual(W.job_of("node.exe", ["node.exe", "measure.mjs", "@base.json"]), "measure.mjs")
        self.assertEqual(W.job_of("node.exe", ["node.exe", r"D:\p\node_modules\vite\bin\vite.js"]), "Vite geliştirme sunucusu")

    def test_browser(self):
        self.assertIn("görünmez", W.job_of("msedge.exe", ["msedge.exe", "--headless=new"]))
        self.assertIsNone(W.job_of("msedge.exe", ["msedge.exe"]))

    def test_project_is_the_repository(self):
        with tempfile.TemporaryDirectory() as d:
            sub = os.path.join(d, "proje", "src", "a")
            os.makedirs(sub)
            os.makedirs(os.path.join(d, "proje", ".git"))
            self.assertEqual(W.project_of(["x"], sub), "proje")

    def test_other_programs_are_not_looked_up(self):
        self.assertIsNone(W.Describer().get(4, 0, "WhatsApp.exe"))


if __name__ == "__main__":
    unittest.main()
