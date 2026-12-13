"""Write the Multimetre app icon (Assets\\multimetre.ico) from the shared drawing
in ..\\..\\multimetre\\ikon.py, so the desktop app, the tray and the toasts use
the same picture.

    python tools\\make_icon.py Multimetre.Desktop\\Assets\\multimetre.ico [preview.png]

The optional second argument writes a 256 px PNG preview.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "multimetre"))
import ikon  # noqa: E402

out = sys.argv[1]
ikon.save_ico(out)
if len(sys.argv) > 2:
    ikon.draw(256).save(sys.argv[2])
print("ok")
