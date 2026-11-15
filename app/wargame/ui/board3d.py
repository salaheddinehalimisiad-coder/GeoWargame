"""Relief « pseudo-3D » du plateau : rendu en fausse 3D sur QGraphicsScene (biseau + ombre portée
par hex, pions stylisés par type d'unité) — porté fidèlement de `Board3D` (prototype C++,
`D:\\WarGameQt\\src\\Board3D.cpp`). Ce n'est PAS de la vraie 3D (pas d'OpenGL/Qt3D) : exactement comme
le prototype, l'illusion de relief vient de dégradés et d'une couronne biseautée autour de chaque
hexagone plat, posés sur la même QGraphicsScene que la carte 2D."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (QGraphicsEllipseItem, QGraphicsItemGroup, QGraphicsPathItem,
                               QGraphicsPolygonItem, QGraphicsScene, QGraphicsView, QVBoxLayout, QWidget)


def _polygone_hex(rayon: float, c: QPointF = QPointF(0, 0)) -> QPolygonF:
    poly = QPolygonF()
    for i in range(6):
        a = (math.pi / 3.0) * i + math.pi / 6.0   # plat en haut
        poly.append(QPointF(c.x() + rayon * math.cos(a), c.y() + rayon * math.sin(a)))
    return poly


class _InfoHex:
    __slots__ = ("groupe", "centre", "rayon", "hauteur")

    def __init__(self, groupe: QGraphicsItemGroup, centre: QPointF, rayon: float, hauteur: float):
        self.groupe = groupe
        self.centre = centre
        self.rayon = rayon
        self.hauteur = hauteur


class Board3D(QWidget):
    """Widget autonome : une QGraphicsScene/QGraphicsView dédiée au rendu relief, interchangeable
    avec la vue 2D habituelle (`CarteView`) via un `QStackedWidget` dans la fenêtre principale."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        # Pas de sceneRect fixe (contrairement au prototype C++, qui suppose des coordonnées « monde »
        # proches de zéro) : nos centres d'hex sont en coordonnées UTM réelles (de l'ordre de 10^5-10^6),
        # donc la scène doit s'ajuster automatiquement au contenu plutôt que de le tronquer.

        self._view = QGraphicsView(self._scene, self)
        self._view.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        self._view.setDragMode(QGraphicsView.ScrollHandDrag)
        self._view.setViewportUpdateMode(QGraphicsView.SmartViewportUpdate)

        disposition = QVBoxLayout(self)
        disposition.setContentsMargins(0, 0, 0, 0)
        disposition.addWidget(self._view)

        self._hex: dict[int, _InfoHex] = {}
        self.set_ground_color(QColor(60, 70, 75))

    def set_ground_color(self, c: QColor) -> None:
        self._view.setBackgroundBrush(QBrush(c))

    def clear(self) -> None:
        self._scene.clear()
        self._hex.clear()

    def fit(self) -> None:
        self._view.fitInView(self._scene.itemsBoundingRect(), Qt.KeepAspectRatio)

    # ------------------------------------------------------------ hex « relief »
    def _creer_hex(self, rayon: float, couleur: QColor) -> QGraphicsItemGroup:
        grp = QGraphicsItemGroup()

        # Ombre portée
        ombre = QGraphicsEllipseItem(-rayon * 0.9, -rayon * 0.35, rayon * 1.8, rayon * 0.9, grp)
        ombre.setBrush(QColor(0, 0, 0, 55))
        ombre.setPen(Qt.NoPen)
        ombre.setZValue(-1)

        # Biseau (couronne autour)
        exterieur = _polygone_hex(rayon)
        interieur = _polygone_hex(rayon * 0.92)
        anneau = QPainterPath()
        anneau.addPolygon(exterieur)
        trou = QPainterPath()
        trou.addPolygon(interieur)
        anneau = anneau.subtracted(trou)

        biseau = QGraphicsPathItem(anneau, grp)
        g = QLinearGradient(0, -rayon, 0, rayon)
        c1, c2 = couleur.darker(130), couleur.lighter(140)
        g.setColorAt(0.0, c2)
        g.setColorAt(0.5, couleur)
        g.setColorAt(1.0, c1)
        biseau.setBrush(QBrush(g))
        plume = QPen(QColor(0, 0, 0, 180), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        biseau.setPen(plume)

        # Plateau central
        haut = QGraphicsPolygonItem(interieur, grp)
        rg = QRadialGradient(QPointF(0, -rayon * 0.2), rayon * 1.6)
        rg.setColorAt(0.0, couleur.lighter(115))
        rg.setColorAt(0.7, couleur)
        rg.setColorAt(1.0, couleur.darker(120))
        haut.setBrush(QBrush(rg))
        haut.setPen(Qt.NoPen)

        # Arête brillante sur le bord supérieur
        rim = QPolygonF()
        for i in range(3):
            rim.append(exterieur[i])
        brillant = QGraphicsPolygonItem(rim, grp)
        brillant.setBrush(QColor(255, 255, 255, 40))
        brillant.setPen(Qt.NoPen)

        return grp

    # ------------------------------------------------------------ pion « 3D light »
    _SOCLE = [QPointF(-12, -6), QPointF(12, -4), QPointF(10, 8), QPointF(-10, 6)]

    def _creer_pion(self, type_cle: str, teinte: QColor, echelle: float = 1.0) -> QGraphicsItemGroup:
        grp = QGraphicsItemGroup()

        ombre = QGraphicsEllipseItem(-9 * echelle, 7 * echelle, 18 * echelle, 7 * echelle, grp)
        ombre.setBrush(QColor(0, 0, 0, 65))
        ombre.setPen(Qt.NoPen)
        ombre.setZValue(-1)

        socle_poly = QPolygonF([QPointF(p.x() * echelle, p.y() * echelle) for p in self._SOCLE])
        socle = QGraphicsPolygonItem(socle_poly, grp)
        socle.setBrush(QColor(180, 160, 120, 230))
        socle.setPen(QPen(QColor(90, 70, 40, 230), 1.0))

        chemin = QPainterPath()
        k = type_cle.lower()
        if k == "tank":
            chemin.addRect(QRectF(-10, -2, 20, 8))
            chemin.addRect(QRectF(-12, 5, 24, 6))
            chemin.addRect(QRectF(-5, -6, 10, 4))
            chemin.moveTo(2, -4)
            chemin.lineTo(16, -4)
        elif k == "artillery":
            chemin.addRect(QRectF(-12, 6, 24, 5))
            chemin.moveTo(-2, 6)
            chemin.lineTo(0, -8)
            chemin.lineTo(14, -10)
        elif k == "air":
            chemin.moveTo(-14, 0)
            chemin.lineTo(14, 0)
            chemin.moveTo(0, -10)
            chemin.lineTo(0, 8)
            chemin.moveTo(-7, 6)
            chemin.lineTo(7, 6)
        elif k in ("fort", "defense", "blockhaus"):
            chemin.addRect(QRectF(-13, 1, 26, 12))
            chemin.addRect(QRectF(-8, -4, 16, 6))
            chemin.moveTo(-8, -1)
            chemin.lineTo(-16, -1)
        else:
            # infanterie et échelons -> silhouette « soldat »
            chemin.addEllipse(QPointF(0, -12), 4, 4)
            chemin.addRect(QRectF(-2, -12, 4, 14))
            chemin.moveTo(0, -6)
            chemin.lineTo(-8, 2)
            chemin.moveTo(0, -6)
            chemin.lineTo(8, 2)
            chemin.moveTo(-2, 2)
            chemin.lineTo(-6, 14)
            chemin.moveTo(2, 2)
            chemin.lineTo(6, 14)

        fig = QGraphicsPathItem(chemin, grp)
        fig.setPen(QPen(QColor(20, 20, 20, 240), 1.6 * echelle, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        fig.setBrush(QBrush(teinte))
        return grp

    # ------------------------------------------------------------ API publique
    def add_hex(self, hex_id: int, centre: QPointF, rayon: float, hauteur: float, couleur: QColor,
                altitude: float | None = None) -> None:
        # `altitude` (élévation réelle, utilisée par le moteur QtQuick3D pour extruder le relief)
        # n'a pas de sens ici : ce rendu pseudo-3D garde une hauteur de biseau fixe (`hauteur`).
        del altitude
        if hex_id in self._hex:
            self._scene.removeItem(self._hex[hex_id].groupe)
            del self._hex[hex_id]
        grp = self._creer_hex(rayon, couleur)
        grp.setPos(centre)
        grp.setZValue(0.0)
        self._scene.addItem(grp)
        self._hex[hex_id] = _InfoHex(grp, centre, rayon, hauteur)

    def set_unit_on_hex(self, hex_id: int, type_cle: str, count: int, teinte_camp: QColor) -> None:
        info = self._hex.get(hex_id)
        if info is None:
            return
        # Les 4 premiers enfants (ombre, biseau, plateau, arête brillante) sont le décor de l'hex ;
        # on ne retire que les pions ajoutés par un appel précédent.
        enfants = info.groupe.childItems()
        for item in enfants[4:]:
            if item.scene():
                self._scene.removeItem(item)

        pas = info.rayon * 0.55
        if count <= 1:
            offsets = [QPointF(0, 0)]
        elif count == 2:
            offsets = [QPointF(-pas * 0.4, 0), QPointF(pas * 0.4, 0)]
        elif count == 3:
            offsets = [QPointF(-pas * 0.5, pas * 0.3), QPointF(pas * 0.5, pas * 0.3), QPointF(0, -pas * 0.3)]
        else:
            offsets = [QPointF(-pas * 0.45, pas * 0.35), QPointF(pas * 0.45, pas * 0.35),
                       QPointF(-pas * 0.45, -pas * 0.35), QPointF(pas * 0.45, -pas * 0.35)]

        k = type_cle.lower()
        echelle = 1.1 if k == "air" else (1.0 if k == "tank" else 0.9)

        for off in offsets:
            pion = self._creer_pion(type_cle, teinte_camp, echelle)
            pion.setPos(off)
            pion.setZValue(5.0)
            pion.setParentItem(info.groupe)
