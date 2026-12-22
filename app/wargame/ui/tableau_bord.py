"""Composants visuels du tableau de bord C4ISR (dessinés avec QPainter, sans dépendance externe).

- `GraphiqueLignes`  : courbes multi-séries (axes, grille, légende, séries pointillées « estimées ») ;
- `GraphiqueBarres`  : barres groupées par catégorie ;
- `AnneauKPI`        : anneau de pourcentage (contrôle des objectifs…) ;
- `CarteKPI`         : indicateur chiffré (valeur + libellé + icône) ;
- `PanneauForces`    : « Forces en présence » (amies ANP / force hostile, par catégorie d'armes) ;
- `EtatForces`       : barres de santé par catégorie, onglets Amies / Ennemies ;
- `ListeAlertes`     : alertes récentes horodatées ;
- `FriseChronologique` : frise du rejeu (ordres, détections, engagements, pertes par tour) ;
- `ControlesCarte`   : boutons flottants sur la carte (zoom, recentrer, calques).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from wargame.ui import style

ICONES_CAT = {"blindes": "⛟", "infanterie": "♟", "artillerie": "✸", "aerien": "✈", "dca": "⌖", "appui": "⚡"}
COULEURS_NIVEAU = {"critique": style.ROUGE_HOSTILE, "alerte": style.OR_TACTIQUE, "info": "#38bdf8",
                   "succes": style.VERT_RADAR}
ICONES_NIVEAU = {"critique": "▲", "alerte": "◆", "info": "●", "succes": "✔"}


def _police(taille: float, gras: bool = False, mono: bool = False) -> QFont:
    f = QFont("Consolas" if mono else "Segoe UI")
    f.setPointSizeF(taille)
    f.setBold(gras)
    return f


def titre_carte(texte: str) -> QLabel:
    return QLabel(texte, objectName="titre_carte")


class Carte(QFrame):
    """Carte de tableau de bord : titre + contenu."""

    def __init__(self, titre: str, contenu: QWidget | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("tb_carte")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        self.titre = titre_carte(titre)
        self._entete = QHBoxLayout()
        self._entete.addWidget(self.titre)
        self._entete.addStretch(1)
        lay.addLayout(self._entete)
        if contenu is not None:
            lay.addWidget(contenu, 1)
        self.corps = lay

    def ajouter_entete(self, w: QWidget) -> None:
        self._entete.addWidget(w)


# ===================================================================== graphiques
class GraphiqueLignes(QWidget):
    """Courbes : `series` = [(libellé, couleur, [(x, y), …], pointillé)]."""

    def __init__(self, titre_y: str = "", y_max: float | None = 100.0, suffixe: str = "%", parent=None):
        super().__init__(parent)
        self.series: list[tuple[str, str, list[tuple[float, float]], bool]] = []
        self.titre_y, self.y_max, self.suffixe = titre_y, y_max, suffixe
        self.message_vide = "Données disponibles après le premier tour."
        self.setMinimumSize(260, 150)

    def definir(self, series) -> None:
        self.series = [s if len(s) == 4 else (*s, False) for s in series]
        self.update()

    def etat_insuffisant(self) -> str | None:
        """Message d'état quand l'historique ne compte qu'un instant : une courbe n'aurait pas de sens (et
        paraîtrait cassée). Aucune donnée n'est fabriquée pour remplir le graphique."""
        abscisses = {a for _l, _c, s, _d in self.series for a, _ in s}
        if len(abscisses) == 1:
            return ("Historique en cours de constitution — 1 tour disponible.\n"
                    "La courbe apparaîtra dès le tour suivant.")
        return None

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        mg, md, mh, mb = 40, 12, 24, 22
        zone = QRectF(mg, mh, max(10, w - mg - md), max(10, h - mh - mb))
        pts = [pt for _l, _c, s, _d in self.series for pt in s]
        # légende
        x = mg
        p.setFont(_police(8.5))
        for lib, c, _s, d in self.series:
            p.setPen(QPen(QColor(c), 2, Qt.DashLine if d else Qt.SolidLine))
            p.drawLine(QPointF(x, 11), QPointF(x + 16, 11))
            p.setPen(QColor(style.MUTED))
            p.drawText(QPointF(x + 21, 15), lib)
            x += 30 + p.fontMetrics().horizontalAdvance(lib)
        if not pts:
            p.setPen(QColor(style.DIM))
            p.drawText(zone, Qt.AlignCenter, self.message_vide)
            return
        insuffisant = self.etat_insuffisant()
        if insuffisant:
            p.setPen(QColor(style.DIM))
            p.drawText(zone, Qt.AlignCenter | Qt.TextWordWrap, insuffisant)
            return
        xs = [a for a, _ in pts]
        x0, x1 = min(xs), max(max(xs), min(xs) + 1)
        ymax = self.y_max or max(1.0, max(b for _, b in pts) * 1.15)
        X = lambda v: zone.left() + (v - x0) / (x1 - x0) * zone.width()
        Y = lambda v: zone.bottom() - min(1.0, max(0.0, v / ymax)) * zone.height()
        p.setFont(_police(8, mono=True))
        for k in range(5):
            v = ymax * k / 4
            y = Y(v)
            p.setPen(QPen(QColor(style.LINE), 1))
            p.drawLine(QPointF(zone.left(), y), QPointF(zone.right(), y))
            p.setPen(QColor(style.DIM))
            p.drawText(QRectF(0, y - 7, mg - 5, 14), Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}{self.suffixe}")
        pas = max(1, int((x1 - x0) // 10) + 1)
        for t in range(int(x0), int(x1) + 1, pas):
            p.drawText(QRectF(X(t) - 15, zone.bottom() + 4, 30, 14), Qt.AlignCenter, f"T{t}")
        for _lib, c, s, d in self.series:
            if not s:
                continue
            col = QColor(c)
            chemin = QPainterPath(QPointF(X(s[0][0]), Y(s[0][1])))
            for a, b in s[1:]:
                chemin.lineTo(X(a), Y(b))
            if not d and len(s) > 1:                       # aire légère sous la courbe
                aire = QPainterPath(chemin)
                aire.lineTo(X(s[-1][0]), zone.bottom())
                aire.lineTo(X(s[0][0]), zone.bottom())
                fond = QColor(col)
                fond.setAlpha(28)
                p.fillPath(aire, fond)
            p.setPen(QPen(col, 2, Qt.DashLine if d else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            p.drawPath(chemin)
            p.setBrush(col)
            for a, b in s:
                p.drawEllipse(QPointF(X(a), Y(b)), 2.6, 2.6)


class GraphiqueBarres(QWidget):
    """Barres groupées : `categories` = [libellé], `series` = [(libellé, couleur, [valeurs])]."""

    def __init__(self, y_max: float = 1.0, parent=None):
        super().__init__(parent)
        self.categories: list[str] = []
        self.series: list[tuple[str, str, list[float]]] = []
        self.y_max = y_max
        self.setMinimumSize(260, 150)

    def definir(self, categories, series) -> None:
        self.categories, self.series = list(categories), list(series)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        mg, mh, mb = 34, 24, 22
        zone = QRectF(mg, mh, w - mg - 8, h - mh - mb)
        x = mg
        p.setFont(_police(8.5))
        for lib, c, _v in self.series:
            p.fillRect(QRectF(x, 6, 10, 10), QColor(c))
            p.setPen(QColor(style.MUTED))
            p.drawText(QPointF(x + 14, 15), lib)
            x += 26 + p.fontMetrics().horizontalAdvance(lib)
        if not self.categories:
            return
        p.setFont(_police(8, mono=True))
        for k in range(5):
            y = zone.bottom() - zone.height() * k / 4
            p.setPen(QPen(QColor(style.LINE), 1))
            p.drawLine(QPointF(zone.left(), y), QPointF(zone.right(), y))
            p.setPen(QColor(style.DIM))
            p.drawText(QRectF(0, y - 7, mg - 4, 14), Qt.AlignRight | Qt.AlignVCenter, f"{self.y_max * k / 4:.2g}")
        n, ns = len(self.categories), max(1, len(self.series))
        largeur_groupe = zone.width() / n
        lb = largeur_groupe * 0.7 / ns
        for i, cat in enumerate(self.categories):
            gx = zone.left() + i * largeur_groupe + largeur_groupe * 0.15
            for j, (_lib, c, vals) in enumerate(self.series):
                v = vals[i] if i < len(vals) else 0
                hh = zone.height() * min(1.0, max(0.0, v / self.y_max))
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c))
                p.drawRoundedRect(QRectF(gx + j * lb, zone.bottom() - hh, lb - 2, hh), 2, 2)
            p.setPen(QColor(style.MUTED))
            p.drawText(QRectF(zone.left() + i * largeur_groupe, zone.bottom() + 3, largeur_groupe, 14),
                       Qt.AlignCenter, cat)


class AnneauKPI(QWidget):
    def __init__(self, couleur: str = style.VERT_RADAR, parent=None):
        super().__init__(parent)
        self.valeur, self.couleur, self.texte = 0.0, couleur, "—"
        self.setFixedSize(76, 76)

    def definir(self, valeur: float | None, couleur: str | None = None) -> None:
        self.valeur = max(0.0, min(100.0, valeur or 0.0))
        self.texte = "—" if valeur is None else f"{valeur:.0f}%"
        if couleur:
            self.couleur = couleur
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(7, 7, self.width() - 14, self.height() - 14)
        p.setPen(QPen(QColor(style.LINE_FORTE), 7, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 0, 360 * 16)
        p.setPen(QPen(QColor(self.couleur), 7, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 90 * 16, int(-self.valeur / 100 * 360 * 16))
        p.setPen(QColor(style.INK))
        p.setFont(_police(11, gras=True, mono=True))
        p.drawText(r, Qt.AlignCenter, self.texte)


class CarteKPI(QFrame):
    """Indicateur : icône, libellé, valeur."""

    def __init__(self, libelle: str, icone: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("kpi")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        g = QVBoxLayout()
        g.setSpacing(0)
        self.libelle = QLabel(libelle, objectName="kpi_libelle")
        self.sous = QLabel("", objectName="kpi_sous")
        g.addWidget(self.libelle)
        g.addWidget(self.sous)
        lay.addLayout(g, 1)
        self.icone = QLabel(icone, objectName="kpi_icone")
        lay.addWidget(self.icone)
        self.valeur = QLabel("—", objectName="kpi_valeur")
        lay.addWidget(self.valeur)

    def definir(self, valeur: str, sous: str = "", couleur: str | None = None) -> None:
        self.valeur.setText(valeur)
        self.sous.setText(sous)
        self.valeur.setStyleSheet(f"color:{couleur};" if couleur else "")


# ===================================================================== forces
class _BarreFine(QWidget):
    def __init__(self, couleur: str, parent=None):
        super().__init__(parent)
        self.v, self.c = 0.0, couleur
        self.setFixedHeight(6)
        self.setMinimumWidth(40)

    def definir(self, v: float | None) -> None:
        self.v = max(0.0, min(100.0, v or 0.0))
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(style.LINE_FORTE))
        p.drawRoundedRect(r, 3, 3)
        p.setBrush(QColor(self.c))
        p.drawRoundedRect(QRectF(0, 0, self.width() * self.v / 100, self.height()), 3, 3)


class _CarteCamp(QFrame):
    def __init__(self, camp: str, parent=None):
        super().__init__(parent)
        self.setObjectName("carte_camp_" + camp)
        self.camp = camp
        self.couleur = style.BLEU_AMI if camp == "blue" else style.ROUGE_HOSTILE
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        h = QHBoxLayout()
        drapeau = QLabel("■")
        drapeau.setStyleSheet(f"color:{self.couleur}; font-size:15px;")
        self.nom = QLabel("—", objectName="camp_nom")
        self.vpc = QLabel("—", objectName="camp_vpc")
        self.vpc.setStyleSheet(f"color:{self.couleur};")
        self.vpc.setToolTip("Potentiel de combat : Σ VPC des unités actives")
        h.addWidget(drapeau)
        h.addWidget(self.nom, 1)
        h.addWidget(self.vpc)
        lay.addLayout(h)
        self.grille = QGridLayout()
        self.grille.setHorizontalSpacing(10)
        self.grille.setVerticalSpacing(1)
        lay.addLayout(self.grille)
        self.note = QLabel("", objectName="sous_titre")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.barre = _BarreFine(self.couleur)
        lay.addWidget(self.barre)

    def definir(self, s: dict) -> None:
        while self.grille.count():
            it = self.grille.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        self.nom.setText(s["nom"])
        if s["estime"]:
            self.vpc.setText(f"≈ {s['vpc']:.0f}")
            self.note.setText(f"{s['contacts']} contact(s) détecté(s) — composition non confirmée "
                              "(brouillard de guerre).")
            self.barre.definir(0)
            self.barre.setVisible(False)
            return
        self.barre.setVisible(True)
        self.vpc.setText(f"{s['vpc']:.0f}")
        for i, (cle, d) in enumerate(s["categories"].items()):
            r, c = divmod(i, 2)
            ic = QLabel(ICONES_CAT.get(cle, "•"))
            ic.setStyleSheet(f"color:{self.couleur}; font-size:14px;")
            ic.setToolTip(d["libelle"])
            val = QLabel(f"{d['vivantes']}/{d['total']}", objectName="mono")
            val.setToolTip(f"{d['libelle']} : {d['vivantes']} active(s) sur {d['total']} — santé moyenne {d['sante']:.0f} %")
            self.grille.addWidget(ic, r, c * 2)
            self.grille.addWidget(val, r, c * 2 + 1)
        self.note.setText(f"{s['unites_vivantes']}/{s['unites_total']} unités actives · potentiel "
                          f"{s['potentiel_pct']:.0f} % de l'initial\nObs. {s['observation_pct']:.0f} % de la zone"
                          f" · mobilité {s['mobilite_pct']:.0f} %")
        self.note.setToolTip("Capacité d'observation : part de la zone vue par les capteurs du camp.\n"
                             "Mobilité relative : points de mouvement disponibles (carburant, chenilles) / nominaux.")
        self.barre.definir(s["potentiel_pct"])


class PanneauForces(QWidget):
    """Forces en présence + soutien logistique disponible."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.cartes = {c: _CarteCamp(c) for c in ("blue", "red")}
        for c in self.cartes.values():
            lay.addWidget(c)
        soutien = QFrame(objectName="carte_soutien")
        ls = QVBoxLayout(soutien)
        ls.setContentsMargins(8, 6, 8, 6)
        h = QHBoxLayout()
        h.addWidget(QLabel("⛽ Soutien logistique disponible", objectName="camp_nom"))
        self.soutien_pct = QLabel("—", objectName="camp_vpc")
        h.addStretch(1)
        h.addWidget(self.soutien_pct)
        ls.addLayout(h)
        self.soutien_barre = _BarreFine(style.VERT_RADAR)
        ls.addWidget(self.soutien_barre)
        self.soutien_cadre = soutien
        lay.addWidget(soutien)

    def definir(self, amies: dict, adverses: dict, camp_ami: str = "blue") -> None:
        self.cartes[amies["camp"]].definir(amies)
        self.cartes[adverses["camp"]].definir(adverses)
        logi = amies.get("logistique_pct")
        self.soutien_pct.setText("—" if logi is None else f"{logi:.0f} %")
        self.soutien_barre.definir(logi)
        self.soutien_barre.c = style.VERT_RADAR if (logi or 0) >= 60 else (
            style.OR_TACTIQUE if (logi or 0) >= 30 else style.ROUGE_HOSTILE)
        self.soutien_cadre.setToolTip("Moyenne carburant / munitions des unités amies actives")


class EtatForces(QWidget):
    """Santé moyenne par catégorie d'armes (onglets Amies / Ennemies)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(0)
        self.b_amies = QToolButton(objectName="segment")
        self.b_ennemies = QToolButton(objectName="segment")
        for b, t in ((self.b_amies, "Amies"), (self.b_ennemies, "Ennemies")):
            b.setText(t)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            h.addWidget(b)
        self.b_amies.setChecked(True)
        lay.addLayout(h)
        self.grille = QGridLayout()
        self.grille.setVerticalSpacing(4)
        lay.addLayout(self.grille)
        lay.addStretch(1)
        self.donnees: dict[str, dict] = {}
        self.b_amies.toggled.connect(lambda _v: self._afficher())

    def definir(self, amies: dict, adverses: dict) -> None:
        self.donnees = {"amies": amies, "ennemies": adverses}
        self._afficher()

    def _afficher(self) -> None:
        while self.grille.count():
            it = self.grille.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        s = self.donnees.get("amies" if self.b_amies.isChecked() else "ennemies")
        if not s:
            return
        coul = style.BLEU_AMI if s["camp"] == "blue" else style.ROUGE_HOSTILE
        if s["estime"]:
            l = QLabel("Brouillard de guerre : état des forces adverses non renseigné.\n"
                       f"{s['contacts']} contact(s) détecté(s).", objectName="sous_titre")
            l.setWordWrap(True)
            self.grille.addWidget(l, 0, 0, 1, 3)
            return
        for i, (cle, d) in enumerate(s["categories"].items()):
            ic = QLabel(f"{ICONES_CAT.get(cle, '•')}  {d['libelle']}")
            b = _BarreFine(coul)
            b.definir(d["sante"])
            v = QLabel(f"{d['sante']:.0f}%", objectName="mono")
            v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.grille.addWidget(ic, i, 0)
            self.grille.addWidget(b, i, 1)
            self.grille.addWidget(v, i, 2)
        self.grille.setColumnStretch(1, 1)


class ListeAlertes(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(2)
        self.nb = 0

    def definir(self, alertes: list[dict]) -> None:
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        self.nb = len(alertes)
        if not alertes:
            self.lay.addWidget(QLabel("Aucune alerte.", objectName="sous_titre"))
            return
        for a in alertes:
            ligne = QFrame(objectName="alerte_ligne")
            h = QHBoxLayout(ligne)
            h.setContentsMargins(4, 3, 4, 3)
            h.setSpacing(8)
            c = COULEURS_NIVEAU[a["niveau"]]
            ic = QLabel(ICONES_NIVEAU[a["niveau"]])
            ic.setStyleSheet(f"color:{c}; font-size:13px;")
            ic.setFixedWidth(14)
            hr = QLabel(a["heure"], objectName="mono")
            hr.setStyleSheet(f"color:{style.DIM}; font-size:11px;")
            txt = QLabel(f"<span style='color:{style.INK}'>{a['titre']}</span>"
                         + (f"<br><span style='color:{style.MUTED}; font-size:11px'>{a['detail']}</span>"
                            if a["detail"] else ""))
            txt.setWordWrap(True)
            h.addWidget(ic, 0, Qt.AlignTop)
            h.addWidget(hr, 0, Qt.AlignTop)
            h.addWidget(txt, 1)
            self.lay.addWidget(ligne)


# ===================================================================== rejeu
class FriseChronologique(QWidget):
    """Frise du rejeu : une colonne par instantané, une ligne par famille d'événements."""
    instantaneChoisi = Signal(int)
    LIGNES = [("ordre", "Ordres", "#38bdf8"), ("decision", "Décisions", "#34d399"),
              ("evenement", "Événements", "#f59e0b"), ("detection", "Détections", "#fbbf24"),
              ("engagement", "Engagements", "#f87171"), ("perte", "Pertes", "#ef4444")]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colonnes: list[dict] = []      # {"tour", "phase", "compte": {type: n}}
        self.courant = 0
        self.setMinimumHeight(118)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def definir(self, colonnes: list[dict], courant: int) -> None:
        self.colonnes, self.courant = colonnes, courant
        self.update()

    def _zone(self) -> QRectF:
        return QRectF(92, 4, max(10, self.width() - 100), self.height() - 22)

    def _index_x(self, x: float) -> int:
        z = self._zone()
        n = max(1, len(self.colonnes))
        return int(max(0, min(n - 1, (x - z.left()) / z.width() * n)))

    def mousePressEvent(self, e) -> None:
        if self.colonnes:
            self.instantaneChoisi.emit(self._index_x(e.position().x()))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        z = self._zone()
        hl = z.height() / len(self.LIGNES)
        p.setFont(_police(8.5))
        for i, (_k, lib, c) in enumerate(self.LIGNES):
            y = z.top() + i * hl
            p.fillRect(QRectF(z.left(), y + 1, z.width(), hl - 2), QColor(15, 23, 42))
            p.setPen(QColor(style.MUTED))
            p.drawText(QRectF(0, y, 86, hl), Qt.AlignRight | Qt.AlignVCenter, lib)
        n = len(self.colonnes)
        if not n:
            return
        lc = z.width() / n
        tour_prec = None
        p.setFont(_police(7.5, mono=True))
        for j, col in enumerate(self.colonnes):
            x = z.left() + j * lc
            if col["tour"] != tour_prec:
                p.setPen(QPen(QColor(style.LINE_FORTE), 1))
                p.drawLine(QPointF(x, z.top()), QPointF(x, z.bottom()))
                p.setPen(QColor(style.DIM))
                p.drawText(QRectF(x, z.bottom() + 2, 40, 14), Qt.AlignLeft, f"T{col['tour']}")
                tour_prec = col["tour"]
            for i, (k, _lib, c) in enumerate(self.LIGNES):
                nb = col["compte"].get(k, 0)
                if nb:
                    y = z.top() + i * hl
                    q = QColor(c)
                    q.setAlpha(min(255, 90 + 40 * nb))
                    p.fillRect(QRectF(x + 1, y + 3, max(2.0, lc - 2), hl - 6), q)
        # curseur « maintenant »
        xc = z.left() + (self.courant + 0.5) * lc
        p.setPen(QPen(QColor(style.OR_TACTIQUE), 2))
        p.drawLine(QPointF(xc, z.top() - 2), QPointF(xc, z.bottom() + 2))


# ===================================================================== carte
class ControlesCarte(QWidget):
    """Boutons flottants sur la carte (coin supérieur droit)."""
    zoomPlus = Signal()
    zoomMoins = Signal()
    recentrer = Signal()
    calques = Signal()

    def __init__(self, vue):
        super().__init__(vue)
        self.setObjectName("controles_carte")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.boutons = {}
        for cle, txt, info, sig in (("plus", "+", "Zoom avant", self.zoomPlus),
                                    ("moins", "−", "Zoom arrière", self.zoomMoins),
                                    ("centre", "⌖", "Recentrer la carte (F)", self.recentrer),
                                    ("calques", "◫", "Calques et thème de la carte", self.calques)):
            b = QToolButton(objectName="btn_carte")
            b.setText(txt)
            b.setToolTip(info)
            b.setFixedSize(QSize(36, 36))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(sig.emit)
            lay.addWidget(b)
            self.boutons[cle] = b
        self.adjustSize()
        vue.viewport().installEventFilter(self)
        self._placer()

    def _placer(self) -> None:
        vp = self.parent().viewport().geometry()
        self.move(vp.right() - self.width() - 12, vp.top() + 12)
        self.raise_()

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == ev.Type.Resize:
            self._placer()
        return False


def peindre_boussole_echelle(p: QPainter, rect: QRectF, metres_par_pixel: float) -> None:
    """Flèche du nord (haut-gauche) et barre d'échelle (bas-gauche), en coordonnées écran."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    # nord
    cx, cy = rect.left() + 26, rect.top() + 34
    tri = QPainterPath(QPointF(cx, cy - 16))
    tri.lineTo(cx + 8, cy + 8)
    tri.lineTo(cx, cy + 3)
    tri.lineTo(cx - 8, cy + 8)
    tri.closeSubpath()
    p.setPen(QPen(QColor(229, 233, 242, 220), 1.2))
    p.setBrush(QColor(229, 233, 242, 200))
    p.drawPath(tri)
    p.setFont(_police(9, gras=True))
    p.drawText(QRectF(cx - 10, cy - 34, 20, 16), Qt.AlignCenter, "N")
    # échelle : longueur « ronde » ≈ 140 px
    if metres_par_pixel > 0:
        cible = 140 * metres_par_pixel
        ronds = [100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000]
        L = min(ronds, key=lambda r: abs(r - cible))
        px = L / metres_par_pixel
        x0, y0 = rect.left() + 18, rect.bottom() - 22
        p.setPen(QPen(QColor(229, 233, 242, 220), 2))
        p.drawLine(QPointF(x0, y0), QPointF(x0 + px, y0))
        for k in range(5):
            xx = x0 + px * k / 4
            p.drawLine(QPointF(xx, y0 - (6 if k in (0, 4) else 3)), QPointF(xx, y0))
        p.setFont(_police(8.5, mono=True))
        p.drawText(QPointF(x0 - 3, y0 - 9), "0")
        lib = f"{L // 1000} km" if L >= 1000 else f"{L} m"
        p.drawText(QPointF(x0 + px - 14, y0 - 9), lib)
    p.restore()
