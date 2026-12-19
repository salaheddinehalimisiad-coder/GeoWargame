"""Détoure un écusson rond : tout ce qui est hors du disque (fond sombre) devient transparent, bord anticrénelé.
Usage : python detourer.py entree.png sortie.png"""
import sys

import cv2
import numpy as np

src, dst = sys.argv[1], sys.argv[2]
img = cv2.imread(src, cv2.IMREAD_COLOR)
H, W = img.shape[:2]
gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

# le fond est sombre et uniforme : on repère les pixels « emblème » (plus clairs ou saturés que le fond)
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
fond = np.median(np.concatenate([gris[:H // 20, :].ravel(), gris[-H // 20:, :].ravel()]))
objet = ((gris > fond + 28) | (hsv[..., 1] > 90) & (hsv[..., 2] > 60)).astype(np.uint8) * 255
objet = cv2.morphologyEx(objet, cv2.MORPH_CLOSE, np.ones((max(3, W // 60),) * 2, np.uint8))

# plus grand contour = l'écusson ; on l'ajuste par le cercle minimal qui le contient
contours, _ = cv2.findContours(objet, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
cnt = max(contours, key=cv2.contourArea)
(cx, cy), r = cv2.minEnclosingCircle(cnt)
# masque : silhouette réelle (remplie) ∩ disque, pour garder d'éventuels éléments qui dépassent du cercle
sil = np.zeros((H, W), np.uint8)
cv2.drawContours(sil, [cnt], -1, 255, cv2.FILLED)
disque = np.zeros((H, W), np.uint8)
cv2.circle(disque, (int(round(cx)), int(round(cy))), int(r), 255, -1)
masque = cv2.bitwise_and(cv2.dilate(sil, np.ones((3, 3), np.uint8)), disque)

# bord anticrénelé : suréchantillonnage du masque puis flou léger
alpha = cv2.GaussianBlur(masque.astype(np.float32), (0, 0), max(0.8, W / 1400))
rgba = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
rgba[..., 3] = np.clip(alpha, 0, 255).astype(np.uint8)

# recadrage serré sur l'écusson (marge de 1 %)
x0, y0, w, h = cv2.boundingRect(masque)
m = int(0.01 * W)
rgba = rgba[max(0, y0 - m):y0 + h + m, max(0, x0 - m):x0 + w + m]
cv2.imwrite(dst, rgba)
print(f"cercle centre=({cx:.0f},{cy:.0f}) r={r:.0f} -> {dst} {rgba.shape[1]}x{rgba.shape[0]}")
