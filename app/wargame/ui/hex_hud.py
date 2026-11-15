"""HUD flottant : petit cadre semi-transparent qui suit le curseur sur la carte au survol
d'une cellule (altitude, pente, couvert, terrain, unité présente) — remplace les blocs de
texte fixes qui mangeaient l'espace de la carte."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class HexHud(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("hex_hud")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFrameShape(QFrame.NoFrame)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(1)
        self.titre = QLabel(objectName="hud_titre")
        self.corps = QLabel(objectName="hud_corps")
        self.corps.setTextFormat(Qt.RichText)
        lay.addWidget(self.titre)
        lay.addWidget(self.corps)
        self.hide()

    def afficher(self, pos: QPoint, titre: str, lignes: list[str]) -> None:
        self.titre.setText(titre)
        self.corps.setText("<br>".join(lignes))
        self.adjustSize()
        x, y = pos.x() + 20, pos.y() + 20
        limite = self.parentWidget()
        if limite is not None:
            if x + self.width() > limite.width():
                x = pos.x() - self.width() - 14
            if y + self.height() > limite.height():
                y = pos.y() - self.height() - 14
        self.move(max(0, x), max(0, y))
        self.show()
        self.raise_()

    def cacher(self) -> None:
        self.hide()
