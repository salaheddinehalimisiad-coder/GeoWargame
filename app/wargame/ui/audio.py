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
ASSETS_VOIX = Path(__file__).resolve().parent.parent / "assets" / "voix"

# Annonces radio en arabe (voix de synthèse ar-DZ, cf. scripts/generer_voix.py), par priorité décroissante :
# une seule annonce par lot d'événements, la plus importante, et jamais par-dessus une annonce plus prioritaire.
PRIORITES_VOIX = ["fin_mission", "perte_amie", "roe_refus", "roe_alerte", "delai_depasse", "cible_detruite",
                  "contact", "engagement", "roe_autorise", "objectif_tenu", "ravitaillement", "ordre_attaque",
                  "ordre_mouvement", "ordre_veille", "nouveau_tour"]
VOLUME_VOIX = 0.9


def annonce_pour(type_evt: str, camp: str | None, message: str, donnees: dict, camp_ecoute: str,
                 camp_unite: str | None = None) -> str | None:
    """Annonce radio correspondant à un événement du journal, du point de vue du camp `camp_ecoute`
    (None = arbitre : écoute le camp soumis aux ROE, l'ANP). Fonction pure, testable sans audio."""
    ami = camp_ecoute or "blue"
    if donnees.get("delai_depasse"):
        return "delai_depasse"
    if type_evt == TypeEvt.PERTE.value:
        return "perte_amie" if (camp_unite or camp) == ami else "cible_detruite"
    if camp not in (None, ami):
        return None
    if type_evt == TypeEvt.ORDRE.value:
        action = message.split(" : ", 1)[-1]
        return ("ordre_attaque" if action.startswith(("attaque", "tir_cible")) else
                "ordre_veille" if action.startswith(("veille", "overwatch")) else
                "ordre_mouvement" if action.startswith("mouvement") else None)
    if type_evt == TypeEvt.DETECTION.value and not donnees.get("persistant"):
        return "contact"
    if type_evt == TypeEvt.ENGAGEMENT.value:
        return "engagement"
    if type_evt == TypeEvt.SYSTEME.value:
        if donnees.get("roe") == "ALERTE_LAD" and "refusé" in message:
            return "roe_alerte"
        if "refusé" in message and donnees.get("roe"):
            return "roe_refus"
        if "autorisé par le Commandement" in message:
            return "roe_autorise"
        if message.startswith("Ravitaillement"):
            return "ravitaillement"
        if message.startswith("Objectif") and "tenu" in message:
            return "objectif_tenu"
        if message.startswith("Tour "):
            return "nouveau_tour"
    return None


def meilleure_annonce(cles: list[str]) -> str | None:
    cles = [c for c in cles if c in PRIORITES_VOIX]
    return min(cles, key=PRIORITES_VOIX.index) if cles else None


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

    def __init__(self, parent=None, actif: bool = True, camp_ecoute: str | None = "blue") -> None:
        self.actif = actif and _audio_supportee()
        self.voix_actives = True
        self.camp_ecoute = camp_ecoute
        self._effets: dict[str, object] = {}
        self._parent = parent
        self._voix_en_cours: tuple[str, object] | None = None
        self._derniere: tuple[str, float] | None = None

    def _effet(self, nom_fichier: str, volume: float, dossier: Path = ASSETS_SFX):
        eff = self._effets.get(str(dossier / nom_fichier))
        if eff is not None:
            return eff
        chemin = dossier / nom_fichier
        if not chemin.exists():
            return None
        from PySide6.QtMultimedia import QSoundEffect  # import différé : voir _audio_supportee()
        eff = QSoundEffect(self._parent)
        eff.setSource(QUrl.fromLocalFile(str(chemin)))
        eff.setVolume(volume)
        self._effets[str(chemin)] = eff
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

    def annoncer(self, cle: str | None) -> None:
        """Joue une annonce radio arabe, sauf si une annonce plus prioritaire est en cours."""
        if not (self.actif and self.voix_actives and cle):
            return
        import time
        maintenant = time.monotonic()
        if self._derniere is not None and self._derniere[0] == cle and maintenant - self._derniere[1] < 6.0:
            return                                       # pas de répétition de la même annonce
        self._derniere = (cle, maintenant)
        from PySide6.QtMultimedia import QSoundEffect  # import différé : voir _audio_supportee()
        if self._voix_en_cours is not None:
            cle_cours, eff_cours = self._voix_en_cours
            if eff_cours.isPlaying():
                if PRIORITES_VOIX.index(cle) >= PRIORITES_VOIX.index(cle_cours):
                    return
                eff_cours.stop()
        eff = self._effet(f"{cle}.wav", VOLUME_VOIX, ASSETS_VOIX)
        if eff is None or eff.status() == QSoundEffect.Error:
            return
        eff.play()
        self._voix_en_cours = (cle, eff)

    def sur_journal_reseau(self, entrees: list[dict]) -> None:
        """Poste Bleu / Rouge en réseau : annonces à partir des entrées de journal reçues de l'arbitre."""
        cles = [annonce_pour(e.get("type", ""), e.get("camp"), e.get("message", ""), {}, self.camp_ecoute)
                for e in entrees]
        self.annoncer(meilleure_annonce([c for c in cles if c]))

    def son_tir(self, type_unite: str) -> None:
        fichier, volume = SONS_TIR.get(type_unite, SON_TIR_DEFAUT)
        self.jouer(fichier, volume)

    def son_destruction(self) -> None:
        self.jouer(*SON_DESTRUCTION)

    def son_fin_de_tour(self) -> None:
        self.jouer(*SON_FIN_DE_TOUR)

    def sur_evenements(self, evenements: list[Evenement], partie) -> None:
        """Parcourt une tranche d'événements nouvellement journalisés : effets sonores, puis l'annonce
        radio arabe la plus importante du lot."""
        cles = []
        for e in evenements:
            unite = partie.unites.get(e.donnees.get("unite")) if e.donnees.get("unite") else None
            cle = annonce_pour(e.type.value, e.camp, e.message, e.donnees, self.camp_ecoute,
                               unite.camp.value if unite else None)
            if cle:
                cles.append(cle)
        self.annoncer(meilleure_annonce(cles))
        for e in evenements:
            if e.type == TypeEvt.ENGAGEMENT:
                att_id = e.donnees.get("attaquant")
                att = partie.unites.get(att_id) if att_id else None
                self.son_tir(att.type if att else "infantry")
            elif e.type == TypeEvt.PERTE:
                self.son_destruction()
            elif e.type == TypeEvt.SYSTEME and e.message.startswith("Tour "):
                self.son_fin_de_tour()
