"""The Multimetre app icon: a rounded blue tile with a white multimeter
(display with a needle, rotary dial, two probe jacks).

One drawing for everything: the tray icon and the toast icon (multimetre.py),
and the desktop app's Assets\\multimetre.ico (..\\multimetre-masaustu\\tools\\make_icon.py).
Small sizes drop the fine details so the shape stays clean at 16 px.
"""
import math

from PIL import Image, ImageDraw, ImageFilter

TOP, BOT = (52, 146, 235), (14, 84, 168)  # tile gradient (unchanged from the old icon)
WHITE = (255, 255, 255, 255)


def _grad_color(y01):
    return tuple(int(TOP[i] + (BOT[i] - TOP[i]) * y01) for i in range(3)) + (255,)


def draw(size):
    """Return an RGBA image of the icon at size x size pixels."""
    S = 8  # supersampling
    W = size * S
    k = W / 64.0  # 64-unit design grid
    small = size <= 20
    mid = size <= 32

    def box(x0, y0, x1, y1):
        return [x0 * k, y0 * k, x1 * k, y1 * k]

    # tile: vertical gradient in a rounded square
    grad = Image.new("RGBA", (W, W))
    gd = ImageDraw.Draw(grad)
    for y in range(W):
        gd.line([(0, y), (W, y)], fill=_grad_color(y / (W - 1)))
    pad = round(W * (0.02 if size >= 32 else 0.0))
    mask = Image.new("L", (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([pad, pad, W - 1 - pad, W - 1 - pad], radius=int(W * 0.24), fill=255)
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    # the meter, drawn white with "holes" punched back to the tile colour
    meter = Image.new("L", (W, W), 0)
    md = ImageDraw.Draw(meter)
    if small:
        bx0, by0, bx1, by1, br = 13, 6, 51, 58, 7
    else:
        bx0, by0, bx1, by1, br = 15, 7, 49, 57, 7
    md.rounded_rectangle(box(bx0, by0, bx1, by1), radius=br * k, fill=255)

    # display window
    if small:
        dx0, dy0, dx1, dy1 = 18, 11, 46, 29
    else:
        dx0, dy0, dx1, dy1 = 19.5, 11.5, 44.5, 28.5
    md.rounded_rectangle(box(dx0, dy0, dx1, dy1), radius=(2.5 if small else 3) * k, fill=0)
    # needle: pivots at the bottom centre of the display, leans to the right,
    # crossing a scale arc (the arc only from 24 px up)
    px, py = (dx0 + dx1) / 2, dy1 - 1.5
    ar = (dy1 - dy0) - 4.5  # arc radius
    ln = (dy1 - dy0) - (4.5 if small else 3.5)
    ang = math.radians(34)  # from vertical, towards the right
    nx, ny = px + ln * math.sin(ang), py - ln * math.cos(ang)
    nw = (3.6 if small else 3.0 if mid else 2.4) * k
    if not small:
        aw = (2.0 if mid else 1.7) * k
        md.arc(box(px - ar, py - ar, px + ar, py + ar), start=-146, end=-34, fill=255, width=int(aw))
    md.line([(px * k, py * k), (nx * k, ny * k)], fill=255, width=int(nw))
    r = nw / 2
    md.ellipse([nx * k - r, ny * k - r, nx * k + r, ny * k + r], fill=255)
    hr = 2.0 if small else 3.0 if mid else 2.8  # pivot hub
    md.pieslice(box(px - hr, py - hr, px + hr, py + hr), start=180, end=360, fill=255)

    # rotary dial
    cx, cy = 32, (42 if small else 41.5)
    dr = 9.5 if small else 8.5
    md.ellipse(box(cx - dr, cy - dr, cx + dr, cy + dr), fill=0)
    pw = (3.6 if small else 3.0 if mid else 2.6) * k
    pa = math.radians(-135)  # pointer towards the upper left
    pr = dr - (2.2 if small else 2.0)
    qx, qy = cx + pr * math.cos(pa), cy + pr * math.sin(pa)
    md.line([(cx * k, cy * k), (qx * k, qy * k)], fill=255, width=int(pw))
    for x, y, rr in ((qx, qy, pw / 2 / k), (cx, cy, pw / 2 / k)):
        md.ellipse(box(x - rr, y - rr, x + rr, y + rr), fill=255)

    if not small:
        # probe jacks
        jr = 2.1 if mid else 1.9
        for jx in (24.5, 39.5):
            md.ellipse(box(jx - jr, 52.5 - jr, jx + jr, 52.5 + jr), fill=0)

    fg = Image.new("RGBA", (W, W), WHITE)
    fg.putalpha(meter)
    if size >= 48:  # soft shadow under the meter
        sh = Image.new("RGBA", (W, W), (6, 40, 90, 0))
        sh.putalpha(meter.filter(ImageFilter.GaussianBlur(W * 0.025)).point(lambda v: v * 2 // 5))
        img = Image.alpha_composite(img, sh.transform((W, W), Image.AFFINE, (1, 0, 0, 0, 1, -W * 0.015)))
    img = Image.alpha_composite(img, fg)
    return img.resize((size, size), Image.LANCZOS)


ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]


def save_ico(path, sizes=ICO_SIZES):
    """Write a multi-size .ico with each size drawn on its own (not downscaled)."""
    imgs = [draw(s) for s in sizes]
    imgs[-1].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=imgs[:-1])
    return path
