"""Fenêtre de connexion d'un poste Bleu / Rouge : Arbitres détectés automatiquement sur le Wi-Fi,
ou saisie manuelle de l'adresse IP."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout)

from wargame.config import LOGO_PNG, NOM_SYSTEME
from wargame.reseau.decouverte import chercher_arbitres
from wargame.ui import style


class ConnexionDialog(QDialog):
    def __init__(self, role: str = "bleu", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{NOM_SYSTEME} — Connexion à l'Arbitre")
        self.setStyleSheet(style.QSS)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        tete = QHBoxLayout()
        if LOGO_PNG.exists():
            logo = QLabel(); logo.setPixmap(QPixmap(str(LOGO_PNG)).scaled(64, 64, Qt.KeepAspectRatio,
                                                                           Qt.SmoothTransformation))
            tete.addWidget(logo)
        tete.addWidget(QLabel(f"<b style='font-size:16px'>{NOM_SYSTEME}</b><br>"
                              "Poste de commandement — réseau local (même Wi-Fi que l'Arbitre)"))
        tete.addStretch(1)
        lay.addLayout(tete)

        form = QFormLayout()
        self.role = QComboBox()
        self.role.addItem("Commandant Bleu (ANP)", "bleu")
        self.role.addItem("Commandant Rouge (force hostile)", "rouge")
        self.role.setCurrentIndex(0 if role == "bleu" else 1)
        form.addRow("Rôle :", self.role)
        lay.addLayout(form)

        lay.addWidget(QLabel("Arbitres détectés sur le réseau :"))
        self.liste = QListWidget()
        self.liste.itemDoubleClicked.connect(lambda _it: self.accept())
        self.liste.currentItemChanged.connect(self._choisir)
        lay.addWidget(self.liste)
        ligne = QHBoxLayout()
        self.b_chercher = QPushButton("Rechercher à nouveau")
        self.b_chercher.clicked.connect(self.chercher)
        ligne.addWidget(self.b_chercher)
        ligne.addStretch(1)
        lay.addLayout(ligne)

        form2 = QFormLayout()
        self.adresse = QLineEdit()
        self.adresse.setPlaceholderText("ex. 192.168.1.20:8765 — affichée dans la barre de titre de l'Arbitre")
        form2.addRow("Adresse :", self.adresse)
        lay.addLayout(form2)
        self.info = QLabel("", objectName="sous_titre")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.button(QDialogButtonBox.Ok).setText("Se connecter")
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        lay.addWidget(boutons)

    def chercher(self) -> None:
        self.info.setText("Recherche de l'Arbitre sur le réseau…")
        self.b_chercher.setEnabled(False)
        self.repaint()
        self.liste.clear()
        trouves = chercher_arbitres(2.5)
        for a in trouves:
            places = a.get("places", {})
            libres = ", ".join(r for r, libre in places.items() if libre) or "aucune"
            it = QListWidgetItem(f"{a['hote']}:{a['port']}  —  {a.get('scenario', 'partie')}  "
                                 f"(places libres : {libres})")
            it.setData(Qt.UserRole, f"{a['hote']}:{a['port']}")
            self.liste.addItem(it)
        if trouves:
            self.liste.setCurrentRow(0)
            self.info.setText(f"{len(trouves)} Arbitre(s) trouvé(s). Double-cliquez ou « Se connecter ».")
        else:
            self.info.setText("Aucun Arbitre détecté. Vérifiez que l'Arbitre est lancé, que les PC sont sur le même "
                              "Wi-Fi et que le pare-feu l'autorise (autoriser_pare_feu.bat) — ou saisissez son "
                              "adresse IP ci-dessus.")
        self.b_chercher.setEnabled(True)

    def _choisir(self, it, _prec=None) -> None:
        if it is not None:
            self.adresse.setText(it.data(Qt.UserRole))

    def resultat(self) -> tuple[str, str]:
        """(rôle, « hôte:port »)."""
        return self.role.currentData(), self.adresse.text().strip()
