"""Feedbacks audio (IHM) : effets sonores déclenchés par les événements du journal
(tir, destruction, fin de tour), portés du prototype C++ (`D:\\WarGameQt`, `MainWindow::initSoundEffects`
/ `playIfReady`) vers PySide6/QSoundEffect.

Garde-fou environnement : sur une machine sans backend audio fonctionnel (conteneur de test
« headless »/offscreen, CI, sandbox sans PipeWire/ALSA configuré), le simple fait d'interroger
`QtMultimedia` (y compris construire un `QSoundEffect`) peut provoquer un arrêt natif (segmentation
fault) que ni `try/except` ni aucune autre protection Python ne peut intercepter — ce n'est pas une
exception. On évite donc tout appel à `QtMultimedia` dès que `QT_QPA_PLATFORM=offscreen` est détecté
(c'est le cas pour tous les tests automatisés de ce projet et toute exécution « headless ») : le
gestionnaire reste alors un simple no-op silencieux. Sur le poste de l'utilisateur en usage normal
(IHM affichée), cette variable n'est pas positionnée et le son fonctionne normalement."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QUrl

from wargame.moteur.journal import Evenement, TypeEvt

ASSETS_SFX = Path(__file__).resolve().parent.parent / "assets" / "sfx"


def _audio_supportee() -> bool:
    """Faux en environnement « headless »/offscreen (tests, CI) où QtMultimedia peut planter
    nativement rien qu'en étant sollicité — vrai en usage normal avec IHM affichée."""
    return os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"

# (fichier .wav, volume 0..1) par type d'arme — reprend le mapping du prototype C++
# (m_sfxTankGun/m_sfxHowitzer/m_sfxMissile/m_sfxInfantry, cf. MainWindow::initSoundEffects).
SONS_TIR = {
    "tank": ("tank_gun.wav", 0.5),
    "artillery": ("howitzer.wav", 0.6),
    "air": ("missile.wav", 0.4),
}
SON_TIR_DEFAUT = ("crunch.wav", 0.4)          # infanterie et unités non motorisées (m_sfxInfantry de secours)
SON_DESTRUCTION = ("explosion_large.wav", 0.7)
# aucun fichier dédié de fin de bataille n'existe dans les assets du prototype (m_sfxBattleEnd y est
# chargé mais jamais alimenté) ; on réutilise crunch.wav à faible volume comme simple « top » de tour.
SON_FIN_DE_TOUR = ("crunch.wav", 0.25)


class GestionnaireAudio:
    """Joue les effets sonores associés aux événements du journal de partie.

    Usage : `GestionnaireAudio(parent_qobject).sur_evenements(nouveaux_evenements, partie)`."""

    def __init__(self, parent=None, actif: bool = True) -> None:
        self.actif = actif and _audio_supportee()
        self._effets: dict[str, object] = {}
        self._parent = parent

    def _effet(self, nom_fichier: str, volume: float):
        eff = self._effets.get(nom_fichier)
        if eff is not None:
            return eff
        chemin = ASSETS_SFX / nom_fichier
        if not chemin.exists():
            return None
        from PySide6.QtMultimedia import QSoundEffect  # import différé : voir _audio_supportee()
        eff = QSoundEffect(self._parent)
        eff.setSource(QUrl.fromLocalFile(str(chemin)))
        eff.setVolume(volume)
        self._effets[nom_fichier] = eff
        return eff

    def jouer(self, nom_fichier: str, volume: float) -> None:
        if not self.actif:
            return
        from PySide6.QtMultimedia import QSoundEffect  # import différé : voir _audio_supportee()
        eff = self._effet(nom_fichier, volume)
        if eff is None:
            return
        # statut Error/Loading (pas de backend audio) : on ignore silencieusement,
        # comme `playIfReady()` côté prototype C++.
        if eff.status() == QSoundEffect.Error:
            return
        eff.play()

    def son_tir(self, type_unite: str) -> None:
        fichier, volume = SONS_TIR.get(type_unite, SON_TIR_DEFAUT)
        self.jouer(fichier, volume)

    def son_destruction(self) -> None:
        self.jouer(*SON_DESTRUCTION)

    def son_fin_de_tour(self) -> None:
        self.jouer(*SON_FIN_DE_TOUR)

    def sur_evenements(self, evenements: list[Evenement], partie) -> None:
        """Parcourt une tranche d'événements nouvellement journalisés et joue le son correspondant."""
        for e in evenements:
            if e.type == TypeEvt.ENGAGEMENT:
                att_id = e.donnees.get("attaquant")
                att = partie.unites.get(att_id) if att_id else None
                self.son_tir(att.type if att else "infantry")
            elif e.type == TypeEvt.PERTE:
                self.son_destruction()
            elif e.type == TypeEvt.SYSTEME and e.message.startswith("Tour "):
                self.son_fin_de_tour()
