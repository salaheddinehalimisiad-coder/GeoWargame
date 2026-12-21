"""Définition des mots de passe des comptes (poste Arbitre uniquement) — lot P0, sécurité des comptes.

Aucun mot de passe n'est livré avec le logiciel : l'Arbitre définit le sien au premier lancement, puis ceux
des joueurs depuis la salle de préparation. Un compte hérité d'une ancienne version (mots de passe initiaux
publiés) doit être redéfini avant toute connexion depuis un autre poste.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout)

from wargame.securite import (COMPTES_INITIAUX, ETAT_A_CHANGER, ETAT_A_DEFINIR, ETAT_ACTIF, LONGUEUR_MIN,
                              GestionnaireComptes)
from wargame.ui import style

LIBELLES_ETAT = {ETAT_A_DEFINIR: "non défini", ETAT_A_CHANGER: "à changer (mot de passe initial)",
                 ETAT_ACTIF: "défini"}


class NouveauMotDePasseDialog(QDialog):
    """Saisie et confirmation d'un nouveau mot de passe pour `identifiant` (validé par `GestionnaireComptes`)."""

    def __init__(self, comptes: GestionnaireComptes, identifiant: str, motif: str = "", parent=None):
        super().__init__(parent)
        self.comptes, self.identifiant = comptes, identifiant
        self.setWindowTitle(f"Al Qarar — mot de passe du compte « {identifiant} »")
        self.setMinimumWidth(440)
        self.setStyleSheet(style.QSS)
        lay = QVBoxLayout(self)
        if motif:
            lbl = QLabel(motif)
            lbl.setWordWrap(True)
            lay.addWidget(lbl)
        form = QFormLayout()
        self.ed1 = QLineEdit(echoMode=QLineEdit.Password)
        self.ed2 = QLineEdit(echoMode=QLineEdit.Password)
        self.ed1.setPlaceholderText(f"au moins {LONGUEUR_MIN} caractères, sans l'identifiant")
        form.addRow("Nouveau mot de passe :", self.ed1)
        form.addRow("Confirmation :", self.ed2)
        lay.addLayout(form)
        self.lbl_err = QLabel("", objectName="sous_titre")
        self.lbl_err.setStyleSheet(f"color: {style.ROUGE_HOSTILE}; font-weight: 600;")
        self.lbl_err.setWordWrap(True)
        lay.addWidget(self.lbl_err)
        btns = QHBoxLayout()
        btns.addStretch(1)
        b_annuler = QPushButton("Annuler")
        b_annuler.clicked.connect(self.reject)
        self.b_ok = QPushButton("Enregistrer", objectName="primaire")
        self.b_ok.setDefault(True)
        self.b_ok.clicked.connect(self.valider)
        btns.addWidget(b_annuler)
        btns.addWidget(self.b_ok)
        lay.addLayout(btns)

    def valider(self) -> bool:
        if self.ed1.text() != self.ed2.text():
            self.lbl_err.setText("Les deux saisies ne correspondent pas.")
            return False
        try:
            self.comptes.definir_mot_de_passe(self.identifiant, self.ed1.text())
        except ValueError as exc:
            self.lbl_err.setText(str(exc))
            return False
        self.ed1.clear()
        self.ed2.clear()
        self.accept()
        return True

    @classmethod
    def demander(cls, comptes: GestionnaireComptes, identifiant: str, motif: str = "", parent=None) -> bool:
        return cls(comptes, identifiant, motif, parent).exec() == QDialog.Accepted


class ComptesJoueursDialog(QDialog):
    """État des comptes joueurs et définition de leurs mots de passe (depuis la salle de préparation)."""

    def __init__(self, comptes: GestionnaireComptes, parent=None):
        super().__init__(parent)
        self.comptes = comptes
        self.setWindowTitle("Al Qarar — mots de passe des joueurs")
        self.setMinimumWidth(480)
        self.setStyleSheet(style.QSS)
        lay = QVBoxLayout(self)
        aide = QLabel("Définissez ici le mot de passe de chaque joueur, puis communiquez-le de vive voix. "
                      "Un compte « non défini » ou « à changer » ne peut pas se connecter depuis un autre poste.")
        aide.setWordWrap(True)
        lay.addWidget(aide)
        self.grille = QGridLayout()
        lay.addLayout(self.grille)
        self.etats: dict[str, QLabel] = {}
        joueurs = [i for i, (role, _) in COMPTES_INITIAUX.items() if role == "joueur"]
        for k, ident in enumerate(joueurs):
            self.grille.addWidget(QLabel(f"<b>{ident}</b>", textFormat=Qt.RichText), k, 0)
            self.etats[ident] = QLabel("")
            self.grille.addWidget(self.etats[ident], k, 1)
            b = QPushButton("Définir…")
            b.clicked.connect(lambda _=False, i=ident: self._definir(i))
            self.grille.addWidget(b, k, 2)
        b_fermer = QPushButton("Fermer")
        b_fermer.clicked.connect(self.accept)
        lay.addWidget(b_fermer, 0, Qt.AlignRight)
        self.rafraichir()

    def rafraichir(self) -> None:
        for ident, lbl in self.etats.items():
            lbl.setText(LIBELLES_ETAT.get(self.comptes.etat(ident), "inconnu"))

    def _definir(self, ident: str) -> None:
        NouveauMotDePasseDialog.demander(self.comptes, ident, parent=self)
        self.rafraichir()
