"""Réglages du son (Arbitre et postes joueurs Qt) : volume général, volume des voix, volume des alertes,
activation séparée des voix et des alertes. Les réglages sont conservés par QSettings (voir `audio.ReglagesAudio`) ;
couper les voix ne coupe pas le compte à rebours, couper les alertes ne coupe pas les voix."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QSlider, QVBoxLayout

from wargame.ui.audio import GestionnaireAudio


class DialogueVolumes(QDialog):
    def __init__(self, audio: GestionnaireAudio, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Volumes du son")
        self.audio = audio
        self._initial = replace(audio.reglages)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.curseurs: dict[str, QSlider] = {}
        for nom, libelle in (("volume_general", "Volume général"), ("volume_voix", "Voix"),
                             ("volume_alertes", "Alertes du chronomètre")):
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.setValue(round(getattr(audio.reglages, nom) * 100))
            valeur = QLabel(f"{s.value()} %")
            s.valueChanged.connect(lambda v, n=nom, lbl=valeur: (lbl.setText(f"{v} %"), self._appliquer(n, v)))
            ligne = QVBoxLayout()
            ligne.addWidget(s)
            ligne.addWidget(valeur)
            form.addRow(libelle, ligne)
            self.curseurs[nom] = s
        lay.addLayout(form)
        boutons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        lay.addWidget(boutons)

    def _appliquer(self, nom: str, valeur: int) -> None:
        r = replace(self.audio.reglages)
        setattr(r, nom, valeur / 100.0)
        self.audio.appliquer_reglages(r)

    def reject(self) -> None:
        self.audio.appliquer_reglages(self._initial)    # Annuler : réglages d'origine rétablis
        super().reject()


def ajouter_menu_son(fenetre, menu, audio: GestionnaireAudio) -> dict[str, QAction]:
    """Sous-menu « Son » : voix, alertes, volumes. Renvoie les actions (pour les tests et la compatibilité)."""
    m = menu.addMenu("Son")

    def basculer(nom: str, v: bool) -> None:
        r = replace(audio.reglages)
        setattr(r, nom, v)
        audio.appliquer_reglages(r)

    voix = QAction("Annonces vocales", fenetre, checkable=True, checked=audio.reglages.voix_actives)
    voix.toggled.connect(lambda v: basculer("voix_actives", v))
    alertes = QAction("Alertes du chronomètre", fenetre, checkable=True, checked=audio.reglages.alertes_actives)
    alertes.toggled.connect(lambda v: basculer("alertes_actives", v))
    volumes = QAction("Volumes…", fenetre, triggered=lambda: DialogueVolumes(audio, fenetre).exec())
    for a in (voix, alertes, volumes):
        m.addAction(a)
    return {"voix": voix, "alertes": alertes, "volumes": volumes}
