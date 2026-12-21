"""Remplace le logo de l'application à partir d'une image source (PNG/JPG, idéalement carrée et >= 512 px).

    python scripts/maj_logo.py chemin/vers/nouveau_logo.png

Génère dans `wargame/assets/logo/` : al_qarar_512.png, al_qarar_256.png, al_qarar_64.png et al_qarar.ico
(16 à 256 px). Les anciens fichiers sont conservés sous `ancien_logo/` (rien n'est supprimé).
Le fond blanc uni autour du disque est rendu transparent pour l'affichage sur les fonds sombres de l'IHM.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

RACINE = Path(__file__).resolve().parents[1]
DOSSIER = RACINE / "wargame" / "assets" / "logo"
FICHIERS = ("al_qarar_512.png", "al_qarar_256.png", "al_qarar_64.png", "al_qarar.ico")


def preparer(source: Path) -> Image.Image:
    img = Image.open(source).convert("RGBA")
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] < 10:
        # image déjà détourée : on garde sa transparence et on recadre au plus près du dessin, en carré
        g, h, d, b = alpha.getbbox()
        c = max(d - g, b - h)
        cx, cy = (g + d) // 2, (h + b) // 2
        carre = Image.new("RGBA", (c, c), (0, 0, 0, 0))
        carre.paste(img.crop((cx - c // 2, cy - c // 2, cx - c // 2 + c, cy - c // 2 + c)), (0, 0))
        return carre
    # carré centré
    c = min(img.size)
    g, h = (img.width - c) // 2, (img.height - c) // 2
    img = img.crop((g, h, g + c, h + c))
    # fond blanc extérieur -> transparent (remplissage depuis les 4 coins, tolérance sur le blanc)
    masque = Image.new("L", img.size, 0)
    blanc = img.convert("RGB")
    for coin in ((0, 0), (c - 1, 0), (0, c - 1), (c - 1, c - 1)):
        if min(blanc.getpixel(coin)) >= 235:
            ImageDraw.floodfill(blanc, coin, (255, 0, 255), thresh=40)
    px = blanc.load()
    alpha = masque.load()
    for y in range(c):
        for x in range(c):
            alpha[x, y] = 0 if px[x, y] == (255, 0, 255) else 255
    img.putalpha(masque)
    return img


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    source = Path(argv[0])
    if not source.is_file():
        print(f"Image introuvable : {source}")
        return 1
    img = preparer(source)
    sauvegarde = DOSSIER / "ancien_logo"
    sauvegarde.mkdir(exist_ok=True)
    for nom in FICHIERS:
        if (DOSSIER / nom).exists() and not (sauvegarde / nom).exists():
            shutil.copy2(DOSSIER / nom, sauvegarde / nom)
    for taille in (512, 256, 64):
        img.resize((taille, taille), Image.LANCZOS).save(DOSSIER / f"al_qarar_{taille}.png")
    img.resize((256, 256), Image.LANCZOS).save(DOSSIER / "al_qarar.ico",
                                               sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                                                      (128, 128), (256, 256)])
    print("Logo mis à jour :", ", ".join(FICHIERS), f"(anciens fichiers dans {sauvegarde})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
