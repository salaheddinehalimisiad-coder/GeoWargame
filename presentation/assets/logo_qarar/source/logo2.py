"""Logo QARAR v2 — sceau militaire algérien : or, vert, drapeau, sabres, laurier, cavalier (décision)."""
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
for f in ("C:/Windows/Fonts/majallab.ttf", "C:/Windows/Fonts/cambriab.ttf"):
    QFontDatabase.addApplicationFont(f)

N = 2048
C = N / 2
VERT_DZ, ROUGE_DZ = QColor("#006233"), QColor("#D21034")
OMBRE = QColor(3, 8, 5, 185)

NOM, NOM_AR = "QARAR", "قرار"
HAUT_AR = "منظومة دعم القرار التكتيكي"
BAS = "SYSTÈME D'AIDE À LA DÉCISION"


def or_(x0=0, y0=0, x1=N, y1=N, clair=False):
    g = QLinearGradient(x0, y0, x1, y1)
    stops = ((0.0, "#FFF6C8"), (0.18, "#F0CF6E"), (0.42, "#B98B2C"), (0.58, "#F7DD8C"), (0.78, "#C99A39"),
             (1.0, "#7A5512"))
    for t, c in stops:
        g.setColorAt(t, QColor(c).lighter(115) if clair else QColor(c))
    return QBrush(g)


def remplir(p, path, brush, ombre=True, liseré=True):
    if ombre:
        p.setPen(Qt.NoPen); p.setBrush(OMBRE); p.drawPath(path.translated(5, 8))
    p.setPen(QPen(QColor("#5E420E"), 2.2) if liseré else Qt.NoPen)
    p.setBrush(brush); p.drawPath(path)


def cercle(r, cx=C, cy=C):
    path = QPainterPath(); path.addEllipse(QPointF(cx, cy), r, r); return path


def anneau_plein(r_ext, r_int):
    return cercle(r_ext).subtracted(cercle(r_int))


def etoile(cx, cy, R, r=None, rot=-90, branches=5):
    r = r or R * 0.40
    path = QPainterPath()
    for k in range(branches * 2):
        a = math.radians(rot + k * 180 / branches)
        rr = R if k % 2 == 0 else r
        pt = QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))
        path.moveTo(pt) if k == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def texte_arc(texte, police, r, haut=True, cx=C, cy=C, espacement=0.0):
    path = QPainterPath()
    f = QFont(police)
    if espacement:
        f.setLetterSpacing(QFont.AbsoluteSpacing, espacement)
    path.addText(0, 0, f, texte)
    br = path.boundingRect()
    xc, yc = br.center().x(), br.top() + br.height() * 0.62
    for i in range(path.elementCount()):
        e = path.elementAt(i)
        th = (e.x - xc) / r
        if haut:
            rr = r - (e.y - yc); x, y = cx + rr * math.sin(th), cy - rr * math.cos(th)
        else:
            rr = r + (e.y - yc); x, y = cx + rr * math.sin(th), cy + rr * math.cos(th)
        path.setElementPositionAt(i, x, y)
    return path


def feuille(x, y, ang, L):
    w = L * 0.34
    ca, sa = math.cos(ang), math.sin(ang)
    pt = lambda u, v: QPointF(x + u * ca - v * sa, y + u * sa + v * ca)
    gauche = QPainterPath(pt(0, 0)); gauche.quadTo(pt(L * 0.45, -w), pt(L, 0)); gauche.lineTo(pt(0, 0))
    droite = QPainterPath(pt(0, 0)); droite.quadTo(pt(L * 0.45, w), pt(L, 0)); droite.lineTo(pt(0, 0))
    return gauche, droite


def laurier(r=600, debut=40, fin=132, pas=7.4):
    tiges, clair, sombre = QPainterPath(), QPainterPath(), QPainterPath()
    n = int((fin - debut) / pas)
    for s in (-1, 1):
        for k in range(n + 1):
            th = math.radians(debut + k * pas)
            x, y = C + s * r * math.sin(th), C + r * math.cos(th)
            tang = math.atan2(-r * math.sin(th), s * r * math.cos(th))
            L = 150 - 72 * k / n
            for cote in (-1, 1):
                g, d = feuille(x, y, tang + cote * math.radians(36), L)
                clair.addPath(g); sombre.addPath(d)
            tiges.moveTo(x, y) if k == 0 else tiges.lineTo(x, y)
        th = math.radians(fin + 5)
        g, d = feuille(C + s * r * math.sin(math.radians(fin)), C + r * math.cos(math.radians(fin)),
                       math.atan2(-r * math.sin(th), s * r * math.cos(th)), 80)
        clair.addPath(g); sombre.addPath(d)
    return tiges, clair, sombre


def sabre(angle, longueur=820, cx=C, cy=C + 40):
    """Sabre tracé à la main : lame courbe, garde, poignée, pommeau ; centré sur (cx, cy), tourné de `angle`."""
    L = longueur
    lame = QPainterPath()
    lame.moveTo(-16, L * 0.08)
    lame.quadTo(-26, -L * 0.25, -6, -L * 0.52)          # dos de la lame
    lame.lineTo(0, -L * 0.58)                            # pointe
    lame.quadTo(12, -L * 0.30, 16, L * 0.08)             # tranchant
    lame.closeSubpath()
    garde = QPainterPath(); garde.addRoundedRect(QRectF(-70, L * 0.08, 140, 26), 12, 12)
    poignee = QPainterPath(); poignee.addRoundedRect(QRectF(-15, L * 0.08 + 26, 30, 120), 10, 10)
    pommeau = QPainterPath(); pommeau.addEllipse(QPointF(0, L * 0.08 + 160), 24, 24)
    t = QTransform().translate(cx, cy).rotate(angle)
    return [t.map(x) for x in (lame, garde, poignee, pommeau)]


def bouclier(cx, cy, w, h):
    path = QPainterPath()
    path.moveTo(cx - w / 2, cy - h / 2)
    path.lineTo(cx - w * 0.14, cy - h / 2)
    path.quadTo(cx, cy - h / 2 - h * 0.07, cx + w * 0.14, cy - h / 2)
    path.lineTo(cx + w / 2, cy - h / 2)
    path.cubicTo(cx + w / 2, cy + h * 0.12, cx + w * 0.32, cy + h * 0.36, cx, cy + h / 2)
    path.cubicTo(cx - w * 0.32, cy + h * 0.36, cx - w / 2, cy + h * 0.12, cx - w / 2, cy - h / 2)
    path.closeSubpath()
    return path


def picto(p, fichier, cx, cy, taille):
    m = QImage(str(ICI / fichier)).convertToFormat(QImage.Format_ARGB32_Premultiplied)
    m = m.scaled(int(taille), int(taille), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    w, h = m.width(), m.height()

    def teinte(brush):
        im = QImage(w, h, QImage.Format_ARGB32_Premultiplied); im.fill(Qt.transparent)
        q = QPainter(im); q.drawImage(0, 0, m); q.setCompositionMode(QPainter.CompositionMode_SourceIn)
        q.fillRect(im.rect(), brush); q.end(); return im
    p.drawImage(QPointF(cx - w / 2 + 5, cy - h / 2 + 8), teinte(QBrush(OMBRE)))
    g = QLinearGradient(0, 0, w, h)
    for t, c in ((0.0, "#FFF6C8"), (0.3, "#F0CF6E"), (0.55, "#B98B2C"), (0.75, "#F7DD8C"), (1.0, "#7A5512")):
        g.setColorAt(t, QColor(c))
    p.drawImage(QPointF(cx - w / 2, cy - h / 2), teinte(QBrush(g)))


def dessiner(fond):
    img = QImage(N, N, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#0B1610") if fond else Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)

    # ---------------------------------------------------------------- disque et pourtour
    g = QRadialGradient(C, C * 0.8, C * 1.05)
    g.setColorAt(0, QColor("#355C3E")); g.setColorAt(0.6, QColor("#1D3424")); g.setColorAt(1, QColor("#0D1A12"))
    p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawPath(cercle(1016))
    remplir(p, anneau_plein(1016, 984), or_())                     # anneau extérieur massif
    p.setBrush(or_())                                              # anneau perlé
    for k in range(0, 360, 3):
        a = math.radians(k)
        p.setPen(Qt.NoPen); p.drawEllipse(QPointF(C + 962 * math.cos(a), C + 962 * math.sin(a)), 7, 7)
    remplir(p, anneau_plein(942, 934), or_(), ombre=False, liseré=False)
    # bande de texte
    remplir(p, texte_arc(HAUT_AR, QFont("Sakkal Majalla", 116, QFont.Bold), 858, True, espacement=3), or_())
    remplir(p, texte_arc(BAS, QFont("Cambria", 70, QFont.Bold), 852, False, espacement=9), or_())
    for a in (-90, 90):                                            # étoiles de séparation
        x = C + 862 * math.sin(math.radians(a))
        remplir(p, etoile(x, C, 34), or_())
    # liseré national : vert, blanc, rouge
    for r_ext, r_int, col in ((778, 770, VERT_DZ), (770, 764, QColor("white")), (764, 756, ROUGE_DZ)):
        p.setPen(Qt.NoPen); p.setBrush(col); p.drawPath(anneau_plein(r_ext, r_int))
    remplir(p, anneau_plein(756, 742), or_(), ombre=False)

    # ---------------------------------------------------------------- médaillon : graduations et soleil
    medaillon = cercle(742)
    p.save(); p.setClipPath(medaillon)
    g2 = QRadialGradient(C, C - 80, 760)
    g2.setColorAt(0, QColor("#2F5638")); g2.setColorAt(1, QColor("#13241A"))
    p.setBrush(QBrush(g2)); p.drawPath(medaillon)
    p.setPen(QPen(QColor(240, 207, 110, 120), 4))
    for k in range(0, 360, 5):                                     # graduations de boussole
        a = math.radians(k)
        l = 46 if k % 30 == 0 else 22
        p.drawLine(QPointF(C + (742 - l) * math.cos(a), C + (742 - l) * math.sin(a)),
                   QPointF(C + 742 * math.cos(a), C + 742 * math.sin(a)))
    rayons = QPainterPath()                                        # soleil rayonnant derrière le bouclier
    for k in range(48):
        a = math.radians(k * 7.5)
        R = 600 if k % 2 == 0 else 470
        da = math.radians(2.0)
        rayons.moveTo(C, C - 40)
        rayons.lineTo(C + R * math.cos(a - da), C - 40 + R * math.sin(a - da))
        rayons.lineTo(C + R * math.cos(a + da), C - 40 + R * math.sin(a + da))
        rayons.closeSubpath()
    gr = QRadialGradient(C, C - 40, 620)
    gr.setColorAt(0, QColor(247, 221, 140, 150)); gr.setColorAt(1, QColor(247, 221, 140, 0))
    p.setPen(Qt.NoPen); p.setBrush(QBrush(gr)); p.drawPath(rayons)
    p.restore()

    # ---------------------------------------------------------------- laurier et sabres
    tiges, clair, sombre = laurier()
    p.setBrush(Qt.NoBrush); p.setPen(QPen(OMBRE, 13)); p.drawPath(tiges.translated(5, 8))
    p.setPen(QPen(or_(), 11)); p.drawPath(tiges)
    p.setPen(Qt.NoPen); p.setBrush(OMBRE); p.drawPath(clair.united(sombre).translated(5, 8))
    p.setBrush(or_(clair=True)); p.drawPath(clair)
    p.setBrush(or_()); p.drawPath(sombre)
    p.setPen(QPen(QColor("#5E420E"), 1.8)); p.setBrush(Qt.NoBrush); p.drawPath(clair.united(sombre))
    for ang in (-42, 42):
        for part in sabre(ang, longueur=1080, cy=C + 70):
            remplir(p, part, or_())

    # ---------------------------------------------------------------- bouclier aux couleurs de l'Algérie
    sw, sh, cyb = 470, 560, C - 10
    ext = bouclier(C, cyb, sw, sh)
    remplir(p, ext, or_(C - sw / 2, cyb - sh / 2, C + sw / 2, cyb + sh / 2))
    champ = bouclier(C, cyb + 4, sw - 50, sh - 56)
    p.save(); p.setClipPath(champ)
    p.setPen(Qt.NoPen)
    p.setBrush(VERT_DZ); p.drawRect(QRectF(C - sw, cyb - sh, sw, 2 * sh))
    p.setBrush(QColor("#FAFAF7")); p.drawRect(QRectF(C, cyb - sh, sw, 2 * sh))
    ombre_int = QRadialGradient(C, cyb - 60, sw * 0.75)            # léger modelé du champ
    ombre_int.setColorAt(0, QColor(255, 255, 255, 0)); ombre_int.setColorAt(1, QColor(0, 0, 0, 70))
    p.setBrush(QBrush(ombre_int)); p.drawPath(champ)
    # croissant et étoile (géométrie du drapeau, ouverts vers le battant)
    R1, cxc, cyc = 118, C + 10, cyb - 6
    crois = cercle(R1, cxc, cyc).subtracted(cercle(R1 * 0.80, cxc + R1 * 0.25, cyc))
    p.setBrush(ROUGE_DZ); p.drawPath(crois)
    p.drawPath(etoile(cxc + R1 * 0.38, cyc, R1 * 0.42, rot=180 - 18))
    p.restore()
    p.setPen(QPen(or_(), 5)); p.setBrush(Qt.NoBrush); p.drawPath(bouclier(C, cyb + 6, sw - 84, sh - 100))

    # ---------------------------------------------------------------- cimier : le cavalier (la décision)
    base = QPainterPath(); base.addRoundedRect(QRectF(C - 120, cyb - sh / 2 - 46, 240, 34), 14, 14)
    remplir(p, base, or_())
    picto(p, "cavalier.png", C, cyb - sh / 2 - 170, 250)

    # ---------------------------------------------------------------- ruban au nom du système
    rc_y, Rr = C - 930, 1430                                       # arc du ruban (sourire)
    def arc_bande(r_ext, r_int, a0, a1):
        band = QPainterPath()
        pts_ext = [(C + r_ext * math.sin(math.radians(a)), rc_y + r_ext * math.cos(math.radians(a)))
                   for a in [a0 + (a1 - a0) * t / 40 for t in range(41)]]
        pts_int = [(C + r_int * math.sin(math.radians(a)), rc_y + r_int * math.cos(math.radians(a)))
                   for a in [a1 - (a1 - a0) * t / 40 for t in range(41)]]
        band.moveTo(*pts_ext[0])
        for x, y in pts_ext[1:] + pts_int:
            band.lineTo(x, y)
        band.closeSubpath()
        return band
    for s in (-1, 1):                                              # pans repliés du ruban
        pan = QPainterPath()
        a = math.radians(s * 14.8)
        x0, y0 = C + Rr * math.sin(a), rc_y + Rr * math.cos(a)
        pan.moveTo(x0, y0 - 66); pan.lineTo(x0 + s * 95, y0 - 36); pan.lineTo(x0 + s * 62, y0 + 12)
        pan.lineTo(x0 + s * 98, y0 + 60); pan.lineTo(x0, y0 + 40); pan.closeSubpath()
        remplir(p, pan, QBrush(QColor("#8E0B22")))
    ruban = arc_bande(Rr + 70, Rr - 70, -14.5, 14.5)
    remplir(p, ruban, QBrush(QColor("#A50E28")))
    p.setPen(QPen(or_(), 6)); p.setBrush(Qt.NoBrush)
    p.drawPath(arc_bande(Rr + 56, Rr - 56, -14.1, 14.1))
    nom = texte_arc(NOM, QFont("Cambria", 104, QFont.Bold), Rr - 4, haut=False, cy=rc_y, espacement=26)
    p.setPen(Qt.NoPen); p.setBrush(OMBRE); p.drawPath(nom.translated(3, 5))
    p.setBrush(or_(clair=True)); p.drawPath(nom)
    p.end()
    return img


out = Path(sys.argv[1]) if len(sys.argv) > 1 else ICI
dessiner(False).save(str(out / "logo_qarar_2048.png"))
dessiner(True).save(str(out / "logo_qarar_fond_2048.png"))
for t in (1024, 512, 256):
    QImage(str(out / "logo_qarar_2048.png")).scaled(t, t, Qt.KeepAspectRatio, Qt.SmoothTransformation)\
        .save(str(out / f"logo_qarar_{t}.png"))
print("ok")
