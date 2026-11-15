"""Vrai moteur 3D du plateau : relief extrudé réel (GPU, QtQuick3D) avec caméra orbitale libre,
éclairage directionnel et ombres portées — remplace le rendu pseudo-3D (`board3d.Board3D`, hex
plats biseautés sur QGraphicsScene) quand la plateforme graphique le permet.

Expose volontairement la même API publique que `board3d.Board3D` (`set_ground_color`, `clear`,
`add_hex`, `set_unit_on_hex`, `fit`) pour rester interchangeable avec elle dans `main_window.py` :
`MainWindow` tente d'abord ce module et bascule automatiquement sur `board3d.Board3D` si la
construction échoue (voir `MainWindow._creer_vue_3d`), par exemple en l'absence de pilote
GPU/ANGLE fonctionnel. Le rendu QtQuick3D ne fonctionne pas sous la plateforme Qt « offscreen »
(pas de backend RHI) : seule la construction de la géométrie est vérifiable par les tests
automatisés ; le rendu lui-même doit être confirmé visuellement sur un poste avec écran réel.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QUrl
from PySide6.QtGui import QColor, QVector3D
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QVBoxLayout, QWidget

from wargame.ui.board3d_geometry import EXAGERATION_VERTICALE, CelluleRelief, TerrainMeshGeometry, construire_maillage
from wargame.ui.board3d_units_model import MAILLAGE_DEFAUT, MAILLAGE_PAR_TYPE, MarqueurUnite, UnitMarkersModel

_QML_SCENE = Path(__file__).resolve().parent / "board3d_quick.qml"


class Board3DQuick(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._cellules: dict[int, CelluleRelief] = {}
        # (hex_id, maillage, teinte, count) en attente de placement — la position verticale finale
        # dépend de l'altitude minimale de la carte, connue seulement une fois tous les add_hex()
        # reçus ; résolue dans fit().
        self._marqueurs_attente: list[tuple[int, str, QColor, int]] = []
        self._ground_color = QColor(60, 70, 75)

        self._terrain_geom = TerrainMeshGeometry()
        self._units_model = UnitMarkersModel()

        self._quick = QQuickWidget()
        self._quick.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
        ctx = self._quick.rootContext()
        ctx.setContextProperty("terrainGeometry", self._terrain_geom)
        ctx.setContextProperty("unitsModel", self._units_model)
        ctx.setContextProperty("groundColor", self._ground_color)
        ctx.setContextProperty("originPos", QVector3D(0.0, 0.0, 0.0))
        ctx.setContextProperty("camDistance", 10000.0)

        self._quick.setSource(QUrl.fromLocalFile(str(_QML_SCENE)))
        if self._quick.status() == QQuickWidget.Status.Error:
            erreurs = "; ".join(e.toString() for e in self._quick.errors())
            raise RuntimeError(f"Échec de chargement de la scène QtQuick3D ({_QML_SCENE.name}) : {erreurs}")

        disposition = QVBoxLayout(self)
        disposition.setContentsMargins(0, 0, 0, 0)
        disposition.addWidget(self._quick)

    # ------------------------------------------------------------ API publique (= board3d.Board3D)
    def set_ground_color(self, c: QColor) -> None:
        self._ground_color = QColor(c)
        self._quick.rootContext().setContextProperty("groundColor", self._ground_color)

    def clear(self) -> None:
        self._cellules = {}
        self._marqueurs_attente = []

    def fit(self) -> None:
        cellules = list(self._cellules.values())
        altitude_min = min((c.altitude for c in cellules), default=0.0)

        octets_sommets, octets_index, borne_min, borne_max = construire_maillage(cellules, altitude_min)
        self._terrain_geom.set_mesh(octets_sommets, octets_index, borne_min, borne_max)

        marqueurs: list[MarqueurUnite] = []
        for hex_id, maillage, teinte, count in self._marqueurs_attente:
            cell = self._cellules.get(hex_id)
            if cell is None:
                continue
            y = (cell.altitude - altitude_min) * EXAGERATION_VERTICALE + cell.rayon * 0.3
            echelle = cell.rayon * (0.14 if count <= 1 else 0.11)
            marqueurs.append(MarqueurUnite(hex_id, cell.cx, y, cell.cy, maillage, teinte, echelle))
        self._units_model.definir_marqueurs(marqueurs)

        ctx = self._quick.rootContext()
        if cellules:
            cx = (borne_min.x() + borne_max.x()) / 2.0
            cy = (borne_min.y() + borne_max.y()) / 2.0   # axe Y = altitude dans la scène 3D
            cz = (borne_min.z() + borne_max.z()) / 2.0
            etendue = max(borne_max.x() - borne_min.x(), borne_max.z() - borne_min.z(), 1.0)
            ctx.setContextProperty("originPos", QVector3D(cx, cy, cz))
            ctx.setContextProperty("camDistance", etendue * 0.9)

    # ------------------------------------------------------------ alimentation (appelée par MainWindow)
    def add_hex(self, hex_id: int, centre: QPointF, rayon: float, hauteur: float, couleur: QColor,
                altitude: float | None = None) -> None:
        z = altitude if altitude is not None else hauteur
        self._cellules[hex_id] = CelluleRelief(hex_id, float(centre.x()), float(centre.y()),
                                                float(z), float(rayon), QColor(couleur))

    def set_unit_on_hex(self, hex_id: int, type_cle: str, count: int, teinte_camp: QColor) -> None:
        maillage = MAILLAGE_PAR_TYPE.get(type_cle.lower(), MAILLAGE_DEFAUT)
        self._marqueurs_attente.append((hex_id, maillage, QColor(teinte_camp), count))
