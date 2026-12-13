"""Pil modunu tamamen geri alır: eski plan, güç modu (fiş/pil), yenileme hızı; plan, görev ve kısayolları siler."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurulum  # noqa: E402

if __name__ == "__main__":
    kurulum.geri_al()
