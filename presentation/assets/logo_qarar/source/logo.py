"""Logo QARAR (قرار) — sceau militaire or sur vert, inspiré des emblèmes de l'ANP (sans les reproduire)."""
import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QRadialGradient, QTransform)

ICI = Path(__file__).parent
app = QGuiApplication(sys.argv)
for f in ("C:/Windows/Fonts/majallab.ttf", "C:/Windows/Fonts/cambriab.ttf", "C:/Windows/Fonts/BOOKOSB.TTF"):
    QFontDatabase.addApplicationFont(f)

NOM = "QARAR"
NOM_AR = "قرار"
HAUT_AR = "منظومة دعم القرار التكتيكي"
BAS = "SYSTÈME D'AIDE À LA DÉCISION · WARGAME"

N = 2048
C = N / 2


def or_(x0=0, y0=0, x1=N, y1=N):
    g = QLinearGradient(x0, y0, x1, y1)
    for t, c in ((0.0, "#FFF2B0"), (0.22, "#E9C766"), (0.45, "#B58A2E"), (0.62, "#F2D57E"), (0.8, "#C79A3C"),
                 (1.0, "#7E5A16")):
        g.setColorAt(t, QColor(c))
    return QBrush(g)


def anneau(p, r, ep, ombre=True):
    if ombre:
        p.setPen(QPen(QColor(5, 12, 7, 170), ep, Qt.SolidLine))
        p.drawEllipse(QPointF(C + 4, C + 6), r, r)
    p.setPen(QPen(or_(), ep)); p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(C, C), r, r)


def texte_courbe(p, texte, police, r, haut=True, espacement=0.0):
    """Texte posé sur un arc : le texte est d'abord mis en forme (arabe lié, accents), puis chaque point du
    contour est reporté en coordonnées polaires — les lettres restent droites et lisibles."""
    path = QPainterPath()
    f = QFont(police)
    if espacement:
        f.setLetterSpacing(QFont.AbsoluteSpacing, espacement)
    path.addText(0, 0, f, texte)
    br = path.boundingRect()
    xc = br.center().x()
    yc = br.top() + br.height() * 0.62           # ligne médiane des capitales
    for i in range(path.elementCount()):
        e = path.elementAt(i)
        th = (e.x - xc) / r
        if haut:
            rr = r - (e.y - yc)
            x, y = C + rr * math.sin(th), C - rr * math.cos(th)
        else:
            rr = r + (e.y - yc)
            x, y = C + rr * math.sin(th), C + rr * math.cos(th)
        path.setElementPositionAt(i, x, y)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(5, 12, 7, 170)); p.drawPath(path.translated(3, 5))
    p.setBrush(or_()); p.drawPath(path)
    return br.width() / r                         # angle couvert (radians)


def etoile(cx, cy, R, r=None, branches=5, rot=-90):
    r = r or R * 0.42
    path = QPainterPath()
    for k in range(branches * 2):
        a = math.radians(rot + k * 180 / branches)
        rr = R if k % 2 == 0 else r
        pt = QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))
        path.moveTo(pt) if k == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def picto(p, fichier, cx, cy, taille, ombre=True, opacite=1.0, miroir=False):
    """Pictogramme (masque blanc) peint en or, avec une ombre portée pour le relief."""
    m = QImage(str(ICI / fichier)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    if miroir:
        m = m.mirrored(True, False)
    m = m.scaled(int(taille), int(taille), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    w, h = m.width(), m.height()

    def teinte(brush):
        im = QImage(w, h, QImage.Format_ARGB32_Premultiplied); im.fill(Qt.transparent)
        q = QPainter(im); q.drawImage(0, 0, m); q.setCompositionMode(QPainter.CompositionMode_SourceIn)
        q.fillRect(im.rect(), brush); q.end()
        return im
    p.setOpacity(opacite)
    if ombre:
        p.drawImage(QPointF(cx - w / 2 + 5, cy - h / 2 + 8), teinte(QBrush(QColor(4, 10, 6, 180))))
    g = QLinearGradient(0, 0, w, h)
    for t, c in ((0.0, "#FFF2B0"), (0.3, "#E9C766"), (0.55, "#B58A2E"), (0.75, "#F2D57E"), (1.0, "#8C6418")):
        g.setColorAt(t, QColor(c))
    p.drawImage(QPointF(cx - w / 2, cy - h / 2), teinte(QBrush(g)))
    p.setOpacity(1.0)


def feuille(x, y, ang, L):
    """Feuille de laurier en amande, orientée selon `ang` (radians)."""
    w = L * 0.36
    ca, sa = math.cos(ang), math.sin(ang)
    def pt(u, v):
        return QPointF(x + u * ca - v * sa, y + u * sa + v * ca)
    path = QPainterPath(pt(0, 0))
    path.quadTo(pt(L * 0.45, -w), pt(L, 0))
    path.quadTo(pt(L * 0.45, w), pt(0, 0))
    path.closeSubpath()
    return path


def laurier(r=575, debut=31, fin=130, pas=8.3):
    """Deux rameaux symétriques qui montent de part et d'autre du bouclier."""
    tiges, feuilles = QPainterPath(), QPainterPath()
    for s in (-1, 1):
        for k, deg in enumerate([debut + i * pas for i in range(int((fin - debut) / pas) + 1)]):
            th = math.radians(deg)
            x, y = C + s * r * math.sin(th), C + r * math.cos(th)
            tang = math.atan2(-r * math.sin(th), s * r * math.cos(th))     # direction de montée
            L = 150 - 70 * k / ((fin - debut) / pas)
            for cote in (-1, 1):
                feuilles.addPath(feuille(x, y, tang + cote * math.radians(38), L))
            if k == 0:
                tiges.moveTo(x, y)
            else:
                tiges.lineTo(x, y)
        th = math.radians(fin + 6)
        feuilles.addPath(feuille(C + s * r * math.sin(math.radians(fin)), C + r * math.cos(math.radians(fin)),
                                 math.atan2(-r * math.sin(th), s * r * math.cos(th)), 85))
    return tiges, feuilles


def bouclier(cx, cy, w, h):
    path = QPainterPath()
    path.moveTo(cx - w / 2, cy - h / 2 + h * 0.06)
    path.quadTo(cx - w / 4, cy - h / 2 - h * 0.02, cx, cy - h / 2 + h * 0.03)
    path.quadTo(cx + w / 4, cy - h / 2 - h * 0.02, cx + w / 2, cy - h / 2 + h * 0.06)
    path.cubicTo(cx + w / 2, cy + h * 0.12, cx + w * 0.30, cy + h * 0.36, cx, cy + h / 2)
    path.cubicTo(cx - w * 0.30, cy + h * 0.36, cx - w / 2, cy + h * 0.12, cx - w / 2, cy - h / 2 + h * 0.06)
    path.closeSubpath()
    return path


def dessiner(fond_transparent=True):
    img = QImage(N, N, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent if fond_transparent else QColor("#0E1A12"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)

    # disque vert militaire
    g = QRadialGradient(C, C * 0.85, C)
    g.setColorAt(0.0, QColor("#3B5A3E")); g.setColorAt(0.65, QColor("#22362A")); g.setColorAt(1.0, QColor("#111D15"))
    p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawEllipse(QPointF(C, C), 1010, 1010)

    # anneaux
    anneau(p, 996, 16); anneau(p, 958, 5, ombre=False)
    anneau(p, 772, 12); anneau(p, 742, 5, ombre=False)

    # textes de l'anneau : arabe en haut, français en bas, étoiles de séparation
    ar = QFont("Sakkal Majalla", 118, QFont.Bold)
    texte_courbe(p, HAUT_AR, ar, 868, haut=True, espacement=4)
    fr = QFont("Cambria", 64, QFont.Bold)
    texte_courbe(p, BAS, fr, 862, haut=False, espacement=7)
    p.setPen(Qt.NoPen); p.setBrush(or_())
    for a in (math.radians(-93), math.radians(93)):
        x, y = C + 865 * math.sin(a), C - 865 * math.cos(a)
        p.drawPath(etoile(x, y, 30))

    # quadrillage hexagonal discret (le terrain du wargame) dans le médaillon central
    clip = QPainterPath(); clip.addEllipse(QPointF(C, C), 732, 732)
    p.save(); p.setClipPath(clip)
    pen = QPen(QColor(233, 199, 102, 34), 3); p.setPen(pen); p.setBrush(Qt.NoBrush)
    a = 70
    for i in range(-14, 15):
        for j in range(-14, 15):
            x = C + a * 1.5 * i
            y = C + a * math.sqrt(3) * (j + 0.5 * (i % 2))
            hexa = QPainterPath()
            for k in range(6):
                ang = math.radians(60 * k)
                pt = QPointF(x + a * math.cos(ang), y + a * math.sin(ang))
                hexa.moveTo(pt) if k == 0 else hexa.lineTo(pt)
            hexa.closeSubpath(); p.drawPath(hexa)
    p.restore()

    # couronne de laurier (deux rameaux), épées croisées derrière le bouclier
    tiges, feuilles = laurier()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(4, 10, 6, 170), 14)); p.drawPath(tiges.translated(5, 8))
    p.setPen(QPen(or_(), 12)); p.drawPath(tiges)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(4, 10, 6, 170)); p.drawPath(feuilles.translated(5, 8))
    p.setBrush(or_()); p.drawPath(feuilles)
    p.setPen(QPen(QColor("#6E4E12"), 2)); p.setBrush(Qt.NoBrush); p.drawPath(feuilles)
    picto(p, "epees.png", C, C + 30, 660)

    # bouclier : liseré or, champ vert sombre, cavalier d'échecs (la décision stratégique)
    sw, sh = 500, 610
    cy_b = C - 50
    ext = bouclier(C, cy_b, sw, sh)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(4, 10, 6, 190)); p.drawPath(ext.translated(6, 10))
    p.setBrush(or_(C - sw / 2, cy_b - sh / 2, C + sw / 2, cy_b + sh / 2)); p.drawPath(ext)
    inner = bouclier(C, cy_b + 6, sw - 52, sh - 62)
    gi = QLinearGradient(C, cy_b - sh / 2, C, cy_b + sh / 2)
    gi.setColorAt(0, QColor("#2E4A33")); gi.setColorAt(1, QColor("#14231A"))
    p.setBrush(QBrush(gi)); p.drawPath(inner)
    p.setPen(QPen(or_(), 4)); p.setBrush(Qt.NoBrush)
    p.drawPath(bouclier(C, cy_b + 8, sw - 92, sh - 108))
    picto(p, "cavalier.png", C, cy_b + 5, 300)

    # étoile au-dessus du bouclier, nom sous le bouclier
    p.setPen(Qt.NoPen); p.setBrush(QColor(4, 10, 6, 180)); p.drawPath(etoile(C + 4, C - 470 + 7, 56))
    p.setBrush(or_()); p.drawPath(etoile(C, C - 470, 56))
    nom = QPainterPath()
    fn = QFont("Cambria", 104, QFont.Bold); fn.setLetterSpacing(QFont.AbsoluteSpacing, 20)
    nom.addText(0, 0, fn, NOM)
    br = nom.boundingRect()
    nom.translate(C - br.center().x(), C + 420 - br.center().y())
    p.setBrush(QColor(4, 10, 6, 200)); p.drawPath(nom.translated(4, 7))
    p.setBrush(or_()); p.drawPath(nom)
    sous = QPainterPath()
    sous.addText(0, 0, QFont("Sakkal Majalla", 104, QFont.Bold), NOM_AR)
    b2 = sous.boundingRect()
    sous.translate(C - b2.center().x(), C + 560 - b2.center().y())
    p.setBrush(QColor(4, 10, 6, 200)); p.drawPath(sous.translated(3, 6))
    p.setBrush(or_()); p.drawPath(sous)
    p.end()
    return img


out = Path(sys.argv[1]) if len(sys.argv) > 1 else ICI
dessiner(True).save(str(out / "logo_qarar_2048.png"))
dessiner(False).save(str(out / "logo_qarar_fond_2048.png"))
for t in (1024, 512, 256):
    QImage(str(out / "logo_qarar_2048.png")).scaled(t, t, Qt.KeepAspectRatio, Qt.SmoothTransformation)\
        .save(str(out / f"logo_qarar_{t}.png"))
print("ok")
