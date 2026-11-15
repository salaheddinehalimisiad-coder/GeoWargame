"""Dialogue de ciblage tactique : choix du mode de tir sur une unité motorisée adverse."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QRadioButton, QVBoxLayout

from wargame.moteur.unites import Unite

OPTIONS = [
    (None, "Tir général", "Visée équilibrée : dégâts normaux répartis sur la cible."),
    ("chenilles", "Tir ciblé — Mobilité", "Vise le train de roulement : chance d'immobiliser la cible."),
    ("armement", "Tir ciblé — Armement", "Vise la tourelle/l'armement : chance de neutraliser sa puissance de feu."),
    ("optique", "Tir ciblé — Optique", "Vise les capteurs : chance d'aveugler la cible (détection réduite)."),
]


class SubsystemTargetDialog(QDialog):
    """Propose un tir général ou un tir ciblé sur un sous-système de la cible.

    Un tir ciblé est moins létal (dégâts de santé divisés par deux) mais peut dégrader
    durablement le sous-système visé (~60 % de chances), ce qui affecte la cible au-delà
    du tour en cours (mobilité, détection ou puissance de feu réduites).
    """

    def __init__(self, cible: Unite, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Ciblage — {cible.nom}")
        self.setMinimumWidth(360)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{cible.nom}</b> — choisissez le mode de tir :"))
        self._boutons: list[tuple[str | None, QRadioButton]] = []
        for systeme, titre, desc in OPTIONS:
            b = QRadioButton(titre)
            if systeme is None:
                b.setChecked(True)
            lay.addWidget(b)
            sous = QLabel(desc, objectName="sous_titre")
            sous.setWordWrap(True)
            sous.setContentsMargins(22, 0, 0, 8)
            lay.addWidget(sous)
            self._boutons.append((systeme, b))
        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        lay.addWidget(boutons)

    def systeme_vise(self) -> str | None:
        for systeme, b in self._boutons:
            if b.isChecked():
                return systeme
        return None

    @staticmethod
    def demander(cible: Unite, parent=None) -> tuple[bool, str | None]:
        """Affiche le dialogue. Retourne (confirmé, système visé ou None pour un tir général)."""
        d = SubsystemTargetDialog(cible, parent)
        ok = d.exec() == QDialog.Accepted
        return ok, (d.systeme_vise() if ok else None)
