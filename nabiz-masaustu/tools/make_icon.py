"""Draw the Nabız app icon (rounded blue tile + white pulse line) at several sizes."""
import sys
from PIL import Image, ImageDraw, ImageFilter

def tile(size):
    S = 8  # supersampling
    W = size * S
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    # vertical gradient
    grad = Image.new("RGBA", (W, W))
    top, bot = (52, 146, 235), (14, 84, 168)
    gd = ImageDraw.Draw(grad)
    for y in range(W):
        t = y / (W - 1)
        gd.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)) + (255,))
    pad = max(1, round(W * (0.02 if size >= 32 else 0.0)))
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, W - 1 - pad, W - 1 - pad], radius=int(W * 0.24), fill=255)
    img.paste(grad, (0, 0), mask)
    # pulse line (64-unit design grid)
    k = W / 64.0
    pts = [(9, 35), (21, 35), (26, 21), (34, 47), (40, 29), (44, 35), (55, 35)]
    lw = (6.0 if size <= 20 else 5.2 if size <= 32 else 4.6) * k
    line = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(line)
    d.line([(x * k, y * k) for x, y in pts], fill=(255, 255, 255, 255), width=int(lw), joint="curve")
    r = lw / 2
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], fill=(255, 255, 255, 255))
    if size >= 48:  # soft glow under the line
        glow = line.filter(ImageFilter.GaussianBlur(W * 0.03))
        glow.putalpha(glow.getchannel('A').point(lambda v: v * 2 // 5))
        img = Image.alpha_composite(img, glow)
    img = Image.alpha_composite(img, line)
    return img.resize((size, size), Image.LANCZOS)

out = sys.argv[1]
sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
imgs = [tile(s) for s in sizes]
imgs[-1].save(out, format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
imgs[-1].save(out.replace(".ico", "-256.png"))
tile(64).resize((256, 256), Image.NEAREST).save(sys.argv[2] if len(sys.argv) > 2 else out + ".64.png")
print("ok")
