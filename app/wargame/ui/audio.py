"""Feedbacks audio (IHM) : effets sonores déclenchés par les événements du journal
(tir, destruction, fin de tour), portés du prototype C++ (`D:\\WarGameQt`, `MainWindow::initSoundEffects`
/ `playIfReady`) vers PySide6/QSoundEffect ; annonces vocales et alarme du chronomètre de décision
(catalogue : `catalogue_sonore.py`, logique du chrono : `alarme_chrono.py`).

Garde-fou environnement : sur une machine sans backend audio fonctionnel (conteneur de test
« headless »/offscreen, CI, sandbox sans PipeWire/ALSA configuré), le simple fait d'interroger
`QtMultimedia` (y compris construire un `QSoundEffect`) peut provoquer un arrêt natif (segmentation
fault) que ni `try/except` ni aucune autre protection Python ne peut intercepter — ce n'est pas une
exception. On évite donc tout appel à `QtMultimedia` dès que `QT_QPA_PLATFORM=offscreen` est détecté
(c'est le cas pour tous les tests automatisés de ce projet et toute exécution « headless ») : le
gestionnaire reste alors un simple no-op silencieux, sauf si un lecteur de substitution est injecté (tests).

Deux canaux, jamais de superposition de voix :
- canal VOIX : une seule annonce à la fois ; une annonce plus prioritaire interrompt la voix en cours, une annonce
  moins ou aussi prioritaire attend dans une file courte (péremption de quelques secondes) ;
- canal ALERTES (chronomètre) : une alerte critique (5 s, expiration) interrompt la voix en cours ; les autres
  l'atténuent le temps de l'alerte ; aucune voix ne démarre pendant une alerte.

Brouillard de guerre : en vue filtrée (Bleu / Rouge), seuls les événements que le camp a le droit de voir
(`journal.visible_par`) produisent une annonce ou un effet sonore."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QUrl

from wargame.moteur.journal import Evenement, TypeEvt, visible_par
from wargame.ui import catalogue_sonore as cat
from wargame.ui.alarme_chrono import AlarmeChrono

ASSETS_SFX = Path(__file__).resolve().parent.parent / "assets" / "sfx"

# Annonces d'événements du journal (voix françaises, cf. catalogue_sonore.ANNONCES_FR), par priorité décroissante :
# une seule annonce tactique par lot d'événements, la plus importante.
PRIORITES_VOIX = ["fin_mission", "perte_amie", "roe_refus", "roe_alerte", "delai_depasse", "cible_detruite",
                  "contact", "engagement", "roe_autorise", "objectif_tenu", "ravitaillement", "ordre_attaque",
                  "ordre_mouvement", "ordre_veille", "nouveau_tour"]
VOLUME_VOIX = 0.9
VOLUME_ALERTE = 0.55              # alarme discrète : ne doit pas couvrir les communications
ATTENUATION_VOIX = 0.35           # voix atténuée pendant une alerte non critique
DUREE_FILE_S = 5.0                # une annonce en attente plus longtemps n'a plus de sens : abandonnée
DUREE_FILE_RESOLUTION_S = 10.0    # « Résolution terminée » attend la fin de l'annonce tactique (jusqu'à ~6 s)
RESOLUTION = "nouveau_tour"       # événement « Tour N » -> « Résolution terminée » (catalogue : FICHIERS_ANNONCE)
TAILLE_FILE = 3
REPETITION_S = 6.0                # même annonce rejouée au plus toutes les 6 s


def annonce_pour(type_evt: str, camp: str | None, message: str, donnees: dict, camp_ecoute: str,
                 camp_unite: str | None = None) -> str | None:
    """Annonce radio correspondant à un événement du journal, du point de vue du camp `camp_ecoute`
    (None = arbitre : écoute le camp soumis aux ROE, l'ANP). Fonction pure, testable sans audio.
    La visibilité de l'événement est contrôlée en amont (`GestionnaireAudio.sur_evenements`)."""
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


def rang_voix(cle: str) -> tuple[int, int]:
    """Ordre de priorité d'une annonce (plus petit = plus prioritaire) : classe du catalogue, puis rang de l'événement."""
    annonce = cat.ANNONCES_FR.get(cat.nom_fichier_voix(cle))
    idx = PRIORITES_VOIX.index(cle) if cle in PRIORITES_VOIX else len(PRIORITES_VOIX)
    return (annonce.priorite if annonce else cat.TRANSMISSION), idx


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


# ---------------------------------------------------------------- réglages (conservés par QSettings)
@dataclass
class ReglagesAudio:
    volume_general: float = 1.0
    volume_voix: float = 1.0
    volume_alertes: float = 1.0
    voix_actives: bool = True
    alertes_actives: bool = True

    CLES = ("volume_general", "volume_voix", "volume_alertes", "voix_actives", "alertes_actives")

    @classmethod
    def charger(cls, qsettings=None) -> "ReglagesAudio":
        r = cls()
        if qsettings is None:
            return r
        for nom in cls.CLES:
            v = qsettings.value(f"audio/{nom}")
            if v is None:
                continue
            defaut = getattr(r, nom)
            try:
                if isinstance(defaut, bool):
                    setattr(r, nom, v if isinstance(v, bool) else str(v).lower() in ("true", "1"))
                else:
                    setattr(r, nom, max(0.0, min(1.0, float(v))))
            except (TypeError, ValueError):
                pass                                  # valeur illisible : réglage par défaut
        return r

    def enregistrer(self, qsettings) -> None:
        if qsettings is None:
            return
        for nom in self.CLES:
            qsettings.setValue(f"audio/{nom}", getattr(self, nom))
        qsettings.sync()


def qsettings_application():
    """Unique emplacement des préférences de l'IHM (QSettings natif de Qt)."""
    from PySide6.QtCore import QSettings
    return QSettings("Al Qarar", "GeoWargame")


# ---------------------------------------------------------------- lecture (Qt réel, ou substitut en test)
class _SonQt:
    """Adaptateur QSoundEffect (chargé uniquement si l'audio est supporté)."""

    def __init__(self, chemin: Path, parent):
        from PySide6.QtMultimedia import QSoundEffect  # import différé : voir _audio_supportee()
        self._e = QSoundEffect(parent)
        self._e.setSource(QUrl.fromLocalFile(str(chemin)))
        self._erreur = QSoundEffect.Error

    def jouable(self) -> bool:
        return self._e.status() != self._erreur

    def jouer(self, volume: float) -> None:
        self._e.setVolume(max(0.0, min(1.0, volume)))
        self._e.play()

    def volume(self, v: float) -> None:
        self._e.setVolume(max(0.0, min(1.0, v)))

    def arreter(self) -> None:
        self._e.stop()

    def en_cours(self) -> bool:
        return self._e.isPlaying()


class GestionnaireAudio:
    """Effets sonores, annonces vocales et alarme du chronomètre.

    Usage : `GestionnaireAudio(parent_qobject).sur_evenements(nouveaux_evenements, partie)`.
    `fabrique(chemin) -> son` permet d'injecter un lecteur de substitution (tests, sans périphérique audio)."""

    def __init__(self, parent=None, actif: bool = True, camp_ecoute: str | None = "blue",
                 fabrique: Callable | None = None, reglages: ReglagesAudio | None = None,
                 qsettings=None, horloge: Callable[[], float] = time.monotonic) -> None:
        self.actif = actif and (fabrique is not None or _audio_supportee())
        self.camp_ecoute = camp_ecoute
        self.camp_vue: str | None | bool = False    # False : non renseigné (pas de filtrage) ; None : Arbitre
        self._parent = parent
        self._fabrique = fabrique or (lambda chemin: _SonQt(chemin, parent))
        self._qsettings = qsettings
        self.reglages = reglages or ReglagesAudio.charger(qsettings)
        self._horloge = horloge
        self._sons: dict[str, object] = {}
        self._voix_en_cours: tuple[str, object] | None = None
        self._alerte_en_cours: tuple[int, object] | None = None
        self._alerte_cle = None                        # phase (clé du chrono) de l'alerte en cours
        self._file: list[tuple[tuple[int, int], float, str]] = []
        self._derniere: tuple[str, float] | None = None
        self._deja: set = set()                      # clés de déduplication explicites (annonce jouée une fois)
        self._expiration_jouee_a: float | None = None
        self.alarme = AlarmeChrono(horloge=horloge)
        self.alarme_autorisee = True                 # faux sur l'Arbitre en réseau (il ne décide pas)
        self.journal_lectures: list[tuple[str, str, float]] = []   # (canal, clé, volume) — traçabilité et tests
        self._minuteur = None
        if self.actif and parent is not None:
            from PySide6.QtCore import QTimer
            self._minuteur = QTimer(parent)
            self._minuteur.setInterval(150)
            self._minuteur.timeout.connect(self.tic)
            self._minuteur.start()

    # compatibilité : ancien attribut public
    @property
    def voix_actives(self) -> bool:
        return self.reglages.voix_actives

    @voix_actives.setter
    def voix_actives(self, v: bool) -> None:
        self.reglages.voix_actives = bool(v)

    def appliquer_reglages(self, reglages: ReglagesAudio) -> None:
        self.reglages = reglages
        reglages.enregistrer(self._qsettings)
        if not reglages.voix_actives:
            self._couper_voix()
        if not reglages.alertes_actives and self._alerte_en_cours is not None:
            self._alerte_en_cours[1].arreter()
            self._alerte_en_cours = None
        self._volume_voix_courante()

    # ------------------------------------------------------------ chargement des fichiers
    def _son(self, chemin: Path | None):
        if chemin is None:
            return None
        cle = str(chemin)
        if cle in self._sons:
            return self._sons[cle]
        if not chemin.exists():                       # fichier absent : silence, jamais d'erreur
            return None
        try:
            s = self._fabrique(chemin)
        except Exception:  # noqa: BLE001 — un son défaillant ne doit jamais interrompre la partie
            return None
        self._sons[cle] = s
        return s

    def _effet(self, nom_fichier: str, volume: float, dossier: Path = ASSETS_SFX):
        """Effet sonore `dossier/nom_fichier` chargé (ou None s'il est absent). Interface d'origine conservée ;
        le volume est appliqué à la lecture (réglages)."""
        return self._son(dossier / nom_fichier)

    def _vol_voix(self) -> float:
        return VOLUME_VOIX * self.reglages.volume_general * self.reglages.volume_voix

    def _vol_alerte(self) -> float:
        return VOLUME_ALERTE * self.reglages.volume_general * self.reglages.volume_alertes

    # ------------------------------------------------------------ effets
    def jouer(self, nom_fichier: str, volume: float) -> None:
        if not self.actif:
            return
        s = self._effet(nom_fichier, volume)
        # statut Error/Loading (pas de backend audio) : on ignore silencieusement,
        # comme `playIfReady()` côté prototype C++.
        if s is None or not s.jouable():
            return
        v = volume * self.reglages.volume_general
        s.jouer(v)
        self.journal_lectures.append(("effet", nom_fichier, v))

    def son_tir(self, type_unite: str) -> None:
        fichier, volume = SONS_TIR.get(type_unite, SON_TIR_DEFAUT)
        self.jouer(fichier, volume)

    def son_destruction(self) -> None:
        self.jouer(*SON_DESTRUCTION)

    def son_fin_de_tour(self) -> None:
        self.jouer(*SON_FIN_DE_TOUR)

    # ------------------------------------------------------------ voix
    def annoncer(self, cle: str | None, cle_dedup=None, etiquette=None) -> None:
        """Demande une annonce vocale. `cle_dedup` : identifiant d'occurrence (ex. (« ordres_transmis », tour)) —
        une occurrence déjà annoncée ne l'est plus jamais (rafraîchissements, rediffusions, reconnexion).
        `etiquette` : tour auquel l'annonce se rapporte (annulation si la situation change avant sa lecture)."""
        if not (self.actif and self.reglages.voix_actives and cle):
            return
        if cle_dedup is not None:
            if cle_dedup in self._deja:
                return
            self._deja.add(cle_dedup)
        maintenant = self._horloge()
        if cle == "delai_depasse" and self._expiration_jouee_a is not None \
                and maintenant - self._expiration_jouee_a < 15.0:
            return                                     # l'expiration vient d'être signalée par l'alarme
        if cle_dedup is None and self._derniere is not None and self._derniere[0] == cle \
                and maintenant - self._derniere[1] < REPETITION_S:
            return                                     # pas de répétition (sauf occurrence explicitement distincte)
        self._derniere = (cle, maintenant)
        rang = rang_voix(cle)
        alerte = self._alerte_en_cours is not None and self._alerte_en_cours[1].en_cours()
        voix = self._voix_en_cours is not None and self._voix_en_cours[1].en_cours()
        if alerte or (voix and rang >= rang_voix(self._voix_en_cours[0])):
            self._mettre_en_file(rang, maintenant, cle, etiquette)  # jamais deux voix superposées
            return
        if voix:
            self._voix_en_cours[1].arreter()           # annonce plus prioritaire : interruption
            self.journal_lectures.append(("voix_interrompue", self._voix_en_cours[0], 0.0))
        self._lire_voix(cle)

    def _mettre_en_file(self, rang, instant, cle, etiquette=None) -> None:
        if cle == RESOLUTION:
            # une seule résolution en attente : la plus récente remplace toute résolution plus ancienne
            self._file = [x for x in self._file if x[2] != RESOLUTION]
            duree = DUREE_FILE_RESOLUTION_S
        else:
            if any(x[2] == cle for x in self._file):
                return
            duree = DUREE_FILE_S
        self._file.append((rang, instant, cle, instant + duree, etiquette))
        self._file.sort(key=lambda x: (x[0], x[1]))
        del self._file[TAILLE_FILE:]

    def _purger_resolution(self, tour_courant=None, termine: bool = False) -> None:
        """Annule une annonce de résolution encore en attente si la partie est terminée ou si elle concerne un autre
        tour que le tour courant (phase changée avant sa lecture) : jamais d'annonce périmée."""
        self._file = [x for x in self._file
                      if x[2] != RESOLUTION or (not termine and (tour_courant is None or x[4] == tour_courant))]

    def situation(self, tour: int, termine: bool) -> None:
        """Poste réseau : nouvel état reçu (tour, fin de partie) — purge des résolutions devenues périmées."""
        self._purger_resolution(tour, termine)

    def _annoncer_lot(self, cles: list[str], tour_resolution, termine: bool) -> None:
        """Annonces d'un lot d'événements : l'annonce tactique la plus prioritaire d'abord, puis « Résolution
        terminée » (une fois par camp et par tour), mise en file derrière elle au lieu d'être écartée. En fin de
        partie, aucune annonce de résolution : aucun nouveau tour n'est engagé (la fin de mission garde sa
        priorité)."""
        if termine:
            self._purger_resolution(termine=True)
        tactiques = [c for c in cles if c != RESOLUTION]
        self.annoncer(meilleure_annonce(tactiques))
        if RESOLUTION in cles and tour_resolution is not None and not termine:
            self._purger_resolution(tour_resolution)
            self.annoncer(RESOLUTION, cle_dedup=("resolution", self.camp_ecoute, tour_resolution),
                          etiquette=tour_resolution)

    def _lire_voix(self, cle: str) -> None:
        s = self._son(cat.chemin_voix(cle))
        if s is None or not s.jouable():
            return
        s.jouer(self._vol_voix())
        self._voix_en_cours = (cle, s)
        self.journal_lectures.append(("voix", cle, self._vol_voix()))

    def _couper_voix(self) -> None:
        if self._voix_en_cours is not None:
            self._voix_en_cours[1].arreter()
        self._voix_en_cours = None
        self._file.clear()

    def _volume_voix_courante(self) -> None:
        if self._voix_en_cours is None:
            return
        alerte = self._alerte_en_cours is not None and self._alerte_en_cours[1].en_cours()
        self._voix_en_cours[1].volume(self._vol_voix() * (ATTENUATION_VOIX if alerte else 1.0))

    # ------------------------------------------------------------ alarme du chronomètre
    def chrono(self, cle, restant: float | None, actif: bool = True) -> None:
        """Temps restant reçu de l'autorité pour la phase `cle` ; `actif` faux : le camp n'attend plus (ordres
        transmis, phase résolue, fin de partie) — toute alerte programmée est annulée."""
        self.alarme.synchroniser(cle, restant, actif and self.alarme_autorisee)
        self._arreter_alerte_perimee()

    def chrono_annuler(self) -> None:
        self.alarme.annuler()
        self._arreter_alerte_perimee()

    def _arreter_alerte_perimee(self) -> None:
        """Un son d'alerte encore en lecture (ex. compte à rebours de 30 s) s'arrête dès que la phase qu'il annonçait
        n'est plus suivie : ordres transmis, résolution, nouvelle phase, fin de partie. Le signal final d'expiration
        (seuil 0), court, n'est pas concerné."""
        if self._alerte_en_cours is None or self._alerte_cle is None or self._alerte_cle == self.alarme.cle:
            return
        seuil, s = self._alerte_en_cours
        if s.en_cours():
            s.arreter()
            self.journal_lectures.append(("alerte_arretee", str(seuil), 0.0))
        self._alerte_en_cours, self._alerte_cle = None, None
        self._volume_voix_courante()

    def _jouer_alerte(self, seuil: int) -> None:
        self.journal_lectures.append(("alerte_due", str(seuil), 0.0))
        if not (self.actif and self.reglages.alertes_actives):
            return
        s = self._son(cat.chemin_chrono(seuil))
        if s is None or not s.jouable():
            return
        if self._alerte_en_cours is not None:
            self._alerte_en_cours[1].arreter()
        voix = self._voix_en_cours is not None and self._voix_en_cours[1].en_cours()
        if voix and cat.PRIORITE_CHRONO.get(seuil, cat.MAJEUR) == cat.CRITIQUE:
            self._voix_en_cours[1].arreter()           # urgence : la voix secondaire est interrompue
            self.journal_lectures.append(("voix_interrompue", self._voix_en_cours[0], 0.0))
            self._voix_en_cours = None
        s.jouer(self._vol_alerte())
        if seuil == 0:                                 # l'annonce vocale « délai dépassé » ne doublera pas ce signal
            self._expiration_jouee_a = self._horloge()
        self._alerte_en_cours = (seuil, s)
        self._alerte_cle = None if seuil == 0 else self.alarme.cle   # phase annoncée par cette alerte
        self.journal_lectures.append(("alerte", str(seuil), self._vol_alerte()))
        self._volume_voix_courante()                   # sinon : voix atténuée pendant l'alerte

    def tic(self) -> None:
        """Appelé toutes les 150 ms : seuils du chrono échus, fin d'alerte, file des voix."""
        seuil = self.alarme.seuil_a_jouer()
        if seuil is not None:
            self._jouer_alerte(seuil)
        if self._alerte_en_cours is not None and not self._alerte_en_cours[1].en_cours():
            self._alerte_en_cours = None
            self._volume_voix_courante()               # fin d'alerte : volume normal rétabli
        if self._alerte_en_cours is not None:
            return
        if self._voix_en_cours is not None and self._voix_en_cours[1].en_cours():
            return
        maintenant = self._horloge()
        self._file = [x for x in self._file if maintenant <= x[3]]     # annonces périmées abandonnées
        if self._file and self.reglages.voix_actives:
            cle = self._file.pop(0)[2]
            self._lire_voix(cle)

    # ------------------------------------------------------------ événements du journal
    def _visible(self, e: Evenement) -> bool:
        return self.camp_vue is False or visible_par(e, self.camp_vue)

    def _type_tireur_percu(self, att, partie) -> str:
        """Type d'arme dont le son est joué : réel pour l'Arbitre et pour un tireur ami ; pour un tireur adverse,
        le type PERÇU (identifié seulement sur piste précise) — sinon son générique : le timbre ne doit pas
        révéler une identification que le camp n'a pas."""
        if att is None:
            return "inconnu"
        if self.camp_vue in (False, None) or att.camp.value == self.camp_vue:
            return att.type
        from wargame.moteur.menace import TYPE_INCONNU, type_percu
        from wargame.moteur.unites import Camp
        c = partie.percu[Camp(self.camp_vue)].contacts.get(att.id)
        return type_percu(c.precision_cellules, att.type) if c is not None else TYPE_INCONNU

    def sur_journal_reseau(self, entrees: list[dict], termine: bool = False) -> None:
        """Poste Bleu / Rouge en réseau : annonces à partir des entrées de journal reçues de l'arbitre (déjà
        filtrées par le serveur : seulement ce que le camp a le droit de voir). `termine` : état de fin de partie."""
        cles, tour_resolution = [], None
        for e in entrees:
            cle = annonce_pour(e.get("type", ""), e.get("camp"), e.get("message", ""), {}, self.camp_ecoute)
            if cle:
                cles.append(cle)
            if cle == RESOLUTION:
                tour_resolution = max(tour_resolution or 0, int(e.get("tour", 0)))
        self._annoncer_lot(cles, tour_resolution, termine)

    def sur_evenements(self, evenements: list[Evenement], partie) -> None:
        """Parcourt une tranche d'événements nouvellement journalisés : effets sonores, puis l'annonce
        radio la plus importante du lot. Seuls les événements VISIBLES de la vue courante sont sonorisés."""
        evenements = [e for e in evenements if self._visible(e)]
        cles, tour_resolution = [], None
        for e in evenements:
            unite = partie.unites.get(e.donnees.get("unite")) if e.donnees.get("unite") else None
            cle = annonce_pour(e.type.value, e.camp, e.message, e.donnees, self.camp_ecoute,
                               unite.camp.value if unite else None)
            if cle:
                cles.append(cle)
            if cle == RESOLUTION:
                tour_resolution = max(tour_resolution or 0, e.tour)
        termine = bool(getattr(partie, "terminee", lambda: False)())
        self._purger_resolution(getattr(partie, "tour", None), termine)
        self._annoncer_lot(cles, tour_resolution, termine)
        for e in evenements:
            if e.type == TypeEvt.ENGAGEMENT:
                att_id = e.donnees.get("attaquant")
                att = partie.unites.get(att_id) if att_id else None
                self.son_tir(self._type_tireur_percu(att, partie))
            elif e.type == TypeEvt.PERTE:
                self.son_destruction()
            elif e.type == TypeEvt.SYSTEME and e.message.startswith("Tour "):
                self.son_fin_de_tour()
