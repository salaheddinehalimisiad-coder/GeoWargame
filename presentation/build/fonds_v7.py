"""Textures de la présentation v7 (thème C4ISR sombre, or et vert ANP)."""
import math, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

ICI = Path(__file__).resolve().parents[1]
A7 = ICI / "assets_v7"
W, H = 1920, 1080


def grille_hex(img, r=46, couleur=(201, 162, 75), alpha=10, largeur=1):
    calque = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(calque)
    dx, dy = r * math.sqrt(3), r * 1.5
    for j in range(-1, int(H / dy) + 2):
        for i in range(-1, int(W / dx) + 2):
            cx = i * dx + (dx / 2 if j % 2 else 0); cy = j * dy
            pts = [(cx + r * math.cos(math.radians(60 * k + 30)), cy + r * math.sin(math.radians(60 * k + 30))) for k in range(7)]
            d.line(pts, fill=couleur + (alpha,), width=largeur)
    img.alpha_composite(calque)


def lueur(img, cx, cy, rayon, couleur, alpha):
    calque = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(calque).ellipse((cx - rayon, cy - rayon, cx + rayon, cy + rayon), fill=couleur + (alpha,))
    img.alpha_composite(calque.filter(ImageFilter.GaussianBlur(rayon * 0.6)))


def degrade_vertical(haut, bas):
    g = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(g)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(haut[k] + (bas[k] - haut[k]) * t) for k in range(3)) + (255,))
    return g


def vignette(img, force=170):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse((-W * 0.25, -H * 0.35, W * 1.25, H * 1.35), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(220))
    noir = Image.new("RGBA", img.size, (2, 4, 8, force))
    noir.putalpha(Image.eval(m, lambda v: int(force * (1 - v / 255))))
    img.alpha_composite(noir)


# 1) fond principal des diapositives de contenu
f = degrade_vertical((9, 14, 23), (5, 8, 14))
lueur(f, 260, 80, 420, (201, 162, 75), 26)
lueur(f, 1750, 1020, 520, (31, 122, 77), 30)
grille_hex(f, alpha=9)
vignette(f, 150)
f.convert("RGB").save(A7 / "fond.png")


def photo_sombre(src, dst, cote="gauche", force=0.88, flou=0):
    im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
    if flou:
        im = im.filter(ImageFilter.GaussianBlur(flou))
    im = ImageEnhance.Color(im).enhance(0.85).convert("RGBA")
    g = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(g)
    for x in range(W):
        t = x / W if cote == "gauche" else 1 - x / W
        a = int(255 * force * min(1.0, max(0.28, 1 - max(0.0, t - 0.32) / 0.45))) if cote != "plein" else int(255 * force)
        d.line([(x, 0), (x, H)], fill=(4, 7, 12, max(a, 70)))
    im.alpha_composite(g)
    bas = Image.new("RGBA", (W, H))
    db = ImageDraw.Draw(bas)
    for y in range(H):
        t = max(0, (y - H * 0.55) / (H * 0.45))
        db.line([(0, y), (W, y)], fill=(4, 7, 12, int(230 * t ** 1.4)))
    im.alpha_composite(bas)
    grille_hex(im, alpha=8)
    im.convert("RGB").save(dst, quality=92)


for nom in ("s1_reunion", "s2_terrain", "s3_chars", "s4_soldats", "s5_c4isr", "s6_jumelles"):
    photo_sombre(A7 / f"{nom}.jpg", A7 / f"div_{nom}.jpg")
photo_sombre(A7 / "couverture.jpg", A7 / "div_couverture.jpg", force=0.92)
photo_sombre(A7 / "officiers.jpg", A7 / "div_problematique.jpg", cote="plein", force=0.80, flou=3)
photo_sombre(A7 / "s6_jumelles.jpg", A7 / "div_merci.jpg", cote="plein", force=0.82, flou=4)
print("ok")
