"""Panneau flottant d'attaque combinée : liste des unités sélectionnées (icône/nom/puissance),
total de puissance de feu, compteur d'unités, bouton de tir groupé actif seulement si une cible est
désignée — porté de `CombinedAttackPanel` (prototype C++, `D:\\WarGameQt\\src\\CombinedAttackPanel.cpp`)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from wargame.moteur import combat


class PanneauAttaqueCombinee(QWidget):
    tirDemande = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.Tool | Qt.FramelessWindowHint)
        self.setObjectName("panneauAttaqueCombinee")
        self.setWindowTitle("Attaque combinée")

        disposition = QVBoxLayout(self)
        disposition.setContentsMargins(8, 8, 8, 8)
        disposition.setSpacing(6)

        self.table = QTableWidget(self)
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Type", "Unité", "Puissance"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        disposition.addWidget(self.table)

        ligne_info = QHBoxLayout()
        self.lbl_total = QLabel("Puissance totale : 0")
        self.lbl_nombre = QLabel("Unités sélectionnées : 0")
        ligne_info.addWidget(self.lbl_total)
        ligne_info.addStretch()
        ligne_info.addWidget(self.lbl_nombre)
        disposition.addLayout(ligne_info)

        self.bouton_tir = QPushButton("Tir groupé sur la cible")
        self.bouton_tir.setEnabled(False)
        self.bouton_tir.clicked.connect(self.tirDemande)
        disposition.addWidget(self.bouton_tir)

    def definir_unites(self, unites: list, noms_type: dict) -> None:
        """`unites` : liste d'objets `Unite` sélectionnés. `noms_type` : dict de libellés (NOMS_TYPE)."""
        self.table.setRowCount(len(unites))
        total = 0.0
        for row, u in enumerate(unites):
            puissance = combat.vpc(u.type, u.stats_effectifs()) * u.facteur_armement
            total += puissance
            self.table.setItem(row, 0, QTableWidgetItem(noms_type.get(u.type, u.type)))
            self.table.setItem(row, 1, QTableWidgetItem(u.nom))
            self.table.setItem(row, 2, QTableWidgetItem(f"{puissance:.0f}"))
        self.lbl_total.setText(f"Puissance totale : {total:.0f}")
        self.lbl_nombre.setText(f"Unités sélectionnées : {len(unites)}")

    def definir_cible(self, cible) -> None:
        self.bouton_tir.setEnabled(cible is not None)
