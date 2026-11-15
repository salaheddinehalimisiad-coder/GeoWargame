"""Modèle Qt exposant les unités visibles (position, type, camp, effectif empilé sur la cellule)
à la scène QtQuick3D : un `Repeater3D` en QML instancie un `Model` 3D simple (primitive intégrée
Qt — cube, cône, sphère) par entrée, coloré selon le camp."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt
from PySide6.QtGui import QColor

# Primitive QtQuick3D intégrée (`source: "#..."`) utilisée pour représenter chaque type d'unité :
# un repère simple et lisible depuis une caméra orbitale, cohérent avec la silhouette du pion en
# vue 2D (`board3d._creer_pion`) sans en reproduire le détail (hors de portée d'une primitive).
MAILLAGE_PAR_TYPE = {
    "tank": "#Cube",
    "artillery": "#Cone",
    "air": "#Cone",
    "fort": "#Cube",
    "defense": "#Cube",
    "blockhaus": "#Cube",
}
MAILLAGE_DEFAUT = "#Cylinder"   # infanterie et échelons : silhouette neutre


@dataclass(frozen=True)
class MarqueurUnite:
    hex_id: int
    x: float
    y: float
    z: float
    maillage: str
    couleur: QColor
    echelle: float


class UnitMarkersModel(QAbstractListModel):
    ROLE_X = Qt.UserRole + 1
    ROLE_Y = Qt.UserRole + 2
    ROLE_Z = Qt.UserRole + 3
    ROLE_MAILLAGE = Qt.UserRole + 4
    ROLE_COULEUR = Qt.UserRole + 5
    ROLE_ECHELLE = Qt.UserRole + 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self._marqueurs: list[MarqueurUnite] = []

    def roleNames(self):  # noqa: N802 (nom imposé par Qt)
        return {
            self.ROLE_X: b"x", self.ROLE_Y: b"y", self.ROLE_Z: b"z",
            self.ROLE_MAILLAGE: b"maillage", self.ROLE_COULEUR: b"couleur",
            self.ROLE_ECHELLE: b"echelle",
        }

    def rowCount(self, parent=QModelIndex()):  # noqa: N802
        return 0 if parent.isValid() else len(self._marqueurs)

    def data(self, index, role):  # noqa: N802
        if not index.isValid() or not (0 <= index.row() < len(self._marqueurs)):
            return None
        m = self._marqueurs[index.row()]
        return {
            self.ROLE_X: m.x, self.ROLE_Y: m.y, self.ROLE_Z: m.z,
            self.ROLE_MAILLAGE: m.maillage, self.ROLE_COULEUR: m.couleur,
            self.ROLE_ECHELLE: m.echelle,
        }.get(role)

    def definir_marqueurs(self, marqueurs: list[MarqueurUnite]) -> None:
        self.beginResetModel()
        self._marqueurs = marqueurs
        self.endResetModel()
