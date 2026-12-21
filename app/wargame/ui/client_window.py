"""Fenêtre dédiée au commandant Bleu ou Rouge, en mode réseau multi-postes.

Contrairement à la fenêtre Arbitre (`main_window.MainWindow`), cette fenêtre n'a JAMAIS accès à
l'état réel de la partie : elle n'affiche que les derniers messages `perceived_state` reçus de
l'Arbitre (unités amies + contacts détectés, déjà filtrés côté serveur). Aucun bouton de bascule
de vue ni d'accès « Arbitre » n'existe ici — impossible de tricher depuis ce poste.
"""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QTableWidget,
                               QTableWidgetItem, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from wargame.moteur.aide_decision import evaluer_options_deplacement, evaluer_prediction_combat
from wargame.moteur.deplacement import Graphe
from wargame.moteur.menace import carte_menace_estimee, pistes_depuis_unites_message
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp, TYPES_MOTORISES, Unite
from wargame.reseau.client import ClientCommandant
from wargame.sig.carte import FICHE, Carte
from wargame.ui import style
from wargame.ui.aide_decision_widget import AideDecisionWidget
from wargame.ui.alarme_chrono import SessionsPartie
from wargame.ui.audio import GestionnaireAudio, qsettings_application
from wargame.ui.overlay_alerte import STATUT_VERROU, EcranResultat, FullScreenAlertOverlay, textes_resultat
from wargame.ui.reglages_son import ajouter_menu_son
from wargame.ui.carte_view import CarteView
from wargame.ui.cible_dialog import SubsystemTargetDialog
from wargame.ui.fiche_unite import remplir_jauges_et_systemes, vider_layout
from wargame.ui.hex_hud import HexHud
from wargame.ui.poste_joueur import (RESUME_STATUT, STATUTS_ORDRE, PanneauContacts, PanneauMission, PanneauOrdres, ligne_kpi,
                                     synthese_forces_percue)
from wargame.ui.tableau_bord import CarteKPI, EtatForces
from wargame.ui.widgets import Panneau

NOMS_CAMP = {"blue": "Bleu", "red": "Rouge"}


class ClientWindow(QMainWindow):
    """Poste de commandement réseau (Bleu ou Rouge) : carte + ordres transmis à l'Arbitre."""

    etat_recu = Signal(dict)          # relais thread-safe : le thread réseau émet, le thread Qt affiche
    message_recu = Signal(dict)       # ordres_refuses / orders_ack / erreur

    def __init__(self, carte_path: Path, host: str, port: int, role: str,
                 client: ClientCommandant | None = None, tls=None):
        super().__init__()
        # contexte TLS (certificat de l'Arbitre vérifié) réutilisé pour toute reconnexion
        self.tls = tls if tls is not None else getattr(client, "tls", None)
        self.setWindowTitle(f"Al Qarar — Poste {role.capitalize()} (réseau)")
        self.resize(1500, 900)
        self.setStyleSheet(style.QSS)
        self.carte = Carte.load(carte_path)
        self.graphe = Graphe(self.carte.hex, self.carte.edges)
        self.role = role
        self.unite_sel: str | None = None
        self.dernier_etat: dict | None = None
        self.ordres_en_cours: dict[str, Ordre] = {}
        self._unites: dict = {}
        self._analyse_dep = None
        self._analyse_dep_unite: str | None = None
        self._analyse_dep_cible: int | None = None
        self._tour_affiche: int | None = None
        self._fin_annoncee = False
        self._lad_affichee: list[int] | None = None
        self._statuts_ordres: dict[str, str] = {}             # uid -> pret / transmis / accepte / confirme
        self._ordres_refuses: dict[str, tuple] = {}            # uid -> (ordre, message neutre de l'Arbitre)
        self._ordres_deja_transmis = False

        self.view = CarteView(self)
        self.setCentralWidget(self.view)
        self.hud = HexHud(self.view)
        self.view.set_carte(self.carte)
        self.view.apply_mode("relief")
        self.view.hexHovered.connect(self._on_hover)
        self.view.hexRightClicked.connect(self._on_right)

        self._barre(host, port)
        self._panneau_details()
        self._menus()
        self.etat_recu.connect(self._afficher_etat, Qt.QueuedConnection)
        self.message_recu.connect(self._traiter_message, Qt.QueuedConnection)

        self.audio = GestionnaireAudio(self, camp_ecoute={"bleu": "blue", "rouge": "red"}[role],
                                       qsettings=qsettings_application())
        ajouter_menu_son(self, self._menu_affichage, self.audio)
        self._sessions = SessionsPartie()               # identifiant de partie sans modifier le protocole
        # alerte plein écran « délai de décision expiré » (état fourni par l'Arbitre) et verrou des décisions
        self._verrou_expiration = False
        self.overlay_delai = FullScreenAlertOverlay(self)
        self.overlay_delai.reconnue.connect(self._acquitter_expiration)
        self.ecran_resultat = EcranResultat(self)      # écran final (forfait), piloté par l'objet de résultat serveur
        self.ecran_resultat.reconnue.connect(self._acquitter_resultat)
        self.ecran_resultat.voir_resultats.connect(self._voir_resultats)
        self._session_partie = 0
        # premier état après (re)connexion : l'Arbitre renvoie tout l'historique — rien n'est réannoncé
        self._journal_rejoue = True
        self.host, self.port = host, port
        # reconnexion automatique : si la liaison Wi-Fi tombe, le poste retente toutes les 3 s et
        # récupère l'état complet (l'Arbitre renvoie tout l'historique du journal à la reconnexion)
        self.minuteur_reconnexion = QTimer(self)
        self.minuteur_reconnexion.setInterval(3000)
        self.minuteur_reconnexion.timeout.connect(self._reconnecter)
        if client is not None and client.connecte:
            self.client = client
            self.client.sur_etat = lambda msg: self.etat_recu.emit(msg)
            self.client.sur_message = lambda msg: self.message_recu.emit(msg)
            self.client.sur_deconnexion = lambda: self.etat_recu.emit({"type": "deconnecte"})
            self._statut(f"● Connecté à l'Arbitre ({self.host}:{self.port})", "pastille_ok")
            if self.client.dernier_etat:
                self._afficher_etat(self.client.dernier_etat)
        else:
            self.client = ClientCommandant(host, port, role, tls=self.tls)
            if not self._connecter(premiere=True):
                self.minuteur_reconnexion.start()

    def _connecter(self, premiere: bool = False) -> bool:
        ok, erreur = self.client.connecter(timeout=2.5)
        if not ok:
            if premiere:
                QMessageBox.warning(self, "Connexion à l'Arbitre",
                                    f"Impossible de joindre l'Arbitre ({self.host}:{self.port}) : {erreur}\n\n"
                                    "Le poste va réessayer automatiquement toutes les 3 secondes.")
            self._statut(f"● Arbitre injoignable — nouvel essai… ({erreur})", "pastille_alerte")
            return False
        self.client.sur_etat = lambda msg: self.etat_recu.emit(msg)
        self.client.sur_message = lambda msg: self.message_recu.emit(msg)
        self.client.sur_deconnexion = lambda: self.etat_recu.emit({"type": "deconnecte"})
        self._statut(f"● Connecté à l'Arbitre ({self.host}:{self.port})", "pastille_ok")
        return True

    def _reconnecter(self) -> None:
        jeton = getattr(self.client, "jeton", None)
        if jeton:
            # session authentifiée (page de connexion) : reprise par jeton, sans repasser par « hello »
            nouveau = ClientCommandant(self.host, self.port, role="auto", tls=self.tls)
            ok, erreur = nouveau.reprendre(jeton, timeout=2.5)
            if not ok:
                self._statut(f"● Reprise de session impossible ({erreur}) — relancez la page de connexion.",
                             "pastille_alerte")
                if "expirée" in erreur or "révoquée" in erreur:
                    self.minuteur_reconnexion.stop()
                return
            self.client = nouveau
            self.client.sur_etat = lambda msg: self.etat_recu.emit(msg)
            self.client.sur_message = lambda msg: self.message_recu.emit(msg)
            self.client.sur_deconnexion = lambda: self.etat_recu.emit({"type": "deconnecte"})
            self._statut(f"● Session reprise auprès de l'Arbitre ({self.host}:{self.port})", "pastille_ok")
            self.minuteur_reconnexion.stop()
            self.journal.clear()                       # l'Arbitre renvoie tout l'historique
            self._tour_affiche = None
            self._journal_rejoue = True                # … sans le réannoncer
            return
        self.client = ClientCommandant(self.host, self.port, self.role, tls=self.tls)
        if self._connecter():
            self.minuteur_reconnexion.stop()
            self.journal.clear()                       # l'Arbitre renvoie tout l'historique
            self._tour_affiche = None
            self._journal_rejoue = True                # … sans le réannoncer

    # ---------------------------------------------------------------- délai de décision expiré (état du serveur)
    def _appliquer_expiration(self, msg: dict) -> None:
        """État d'expiration reçu de l'Arbitre (source de vérité) pour CE camp et la phase EN COURS : verrouillage des
        actions de décision, alerte plein écran tant qu'elle n'est pas reconnue. Une ancienne demande (autre tour),
        la fin de partie ou une demande non expirée lèvent le verrou."""
        dd = msg.get("demande_decision") or {}
        expiree = bool(dd.get("expiree")) and dd.get("tour") == msg.get("tour") \
            and dd.get("phase") == msg.get("phase") and not msg.get("termine")
        self._verrou_expiration = expiree
        if expiree:
            self.bouton_valider.setEnabled(False)
            self._statut(f"⛔ {STATUT_VERROU}", "pastille_alerte")
            self.audio.chrono_annuler()
        # alerte : dernière expiration non reconnue fournie par l'Arbitre (même si la phase a été close depuis) ;
        # à défaut de ce champ, la demande de la phase en cours
        if "alerte_expiration" in msg:
            al = msg.get("alerte_expiration")
        else:
            al = dd if expiree and not dd.get("reconnue") else None
        if al and not msg.get("termine"):
            self.overlay_delai.afficher(al.get("id", ""))
        else:
            self.overlay_delai.masquer()                  # reconnue : l'indicateur persistant reste dans l'en-tête

    def _appliquer_resultat(self, msg: dict) -> None:
        """Résultat final par forfait (objet autoritaire de l'Arbitre) : écran final tant qu'il n'est pas consulté,
        statut permanent ensuite ; aucune action de décision possible (partie terminée)."""
        res = msg.get("resultat_final")
        if hasattr(self, "act_resultats"):
            self.act_resultats.setEnabled(bool(res))
        if not res:
            self.ecran_resultat.masquer()
            return
        self._verrou_expiration = True
        self.bouton_valider.setEnabled(False)
        self.overlay_delai.masquer()
        self.audio.chrono_annuler()
        t = textes_resultat(res)
        self._statut(f"■ PARTIE TERMINÉE — {t['titre']}", "pastille_alerte")
        if res.get("reconnu"):
            self.ecran_resultat.masquer()
        else:
            self.ecran_resultat.afficher_resultat(res)

    def _voir_resultats(self) -> None:
        """Tableau de bord des résultats du combat (données transmises par l'Arbitre, filtrées pour ce camp)."""
        res = (getattr(self, "dernier_etat", None) or {}).get("resultat_final")
        if not res:
            return
        from wargame.ui.resultats_combat import DialogueResultats
        self._dlg_resultats = DialogueResultats(res, self)
        self._dlg_resultats.show()
        self._dlg_resultats.raise_()

    def _acquitter_resultat(self, _rid: str) -> None:
        try:
            self.client.acquitter_resultat()
        except (RuntimeError, OSError):
            self.statusBar().showMessage("Liaison avec l'Arbitre indisponible : consultation non transmise.", 6000)
            self.ecran_resultat.reactiver()

    def _actions_verrouillees(self) -> bool:
        """Vrai (et explique pourquoi) si le délai de décision est expiré : aucune action de décision n'est possible."""
        if (getattr(self, "dernier_etat", None) or {}).get("termine"):
            self.statusBar().showMessage("La partie est terminée : aucune décision n'est plus possible.", 5000)
            return True
        if getattr(self, "_verrou_expiration", False):
            self.statusBar().showMessage(f"{STATUT_VERROU} : la demande de ce tour est close.", 5000)
            return True
        return False

    def _acquitter_expiration(self, _demande_id: str) -> None:
        try:
            self.client.acquitter_expiration()
        except (RuntimeError, OSError):
            self.statusBar().showMessage("Liaison avec l'Arbitre indisponible : reconnaissance non transmise.", 6000)
            self.overlay_delai.reactiver()

    def _statut(self, texte: str, objet: str) -> None:
        self.statut.setText(texte)
        self.statut.setObjectName(objet)
        self.statut.style().unpolish(self.statut)
        self.statut.style().polish(self.statut)

    # ---------------------------------------------------------------- construction
    def _barre(self, host: str, port: int) -> None:
        """En-tête sur deux niveaux (CCU : situation comprise d'un coup d'œil, action principale sans ambiguïté).
        Niveau 1 — identification : camp, tour et heure, phase, ROE, chrono ; commandes de carte.
        Niveau 2 — commandement : état des ordres du tour et bouton TRANSMETTRE MES ORDRES.
        Un seul widget dans la barre : rien ne passe en débordement, même à 1280 px."""
        tb = QToolBar("Commande", self)
        tb.setMovable(False)
        tb.setFloatable(False)
        self.addToolBar(tb)
        entete = QWidget(objectName="entete_joueur")
        v = QVBoxLayout(entete)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(6)
        l1, l2 = QHBoxLayout(), QHBoxLayout()
        l1.setSpacing(10)
        l2.setSpacing(10)
        v.addLayout(l1)
        v.addLayout(l2)
        self.camp_lbl = QLabel("■ POSTE " + self.role.upper(), objectName="horloge")
        self.horloge = QLabel("—", objectName="horloge")
        self.statut = QLabel(f"● Connexion à {host}:{port}…", objectName="pastille_attente")
        self.roe = QLabel("", objectName="pastille_attente")
        self.roe.setToolTip("Posture des règles d'engagement fixée par l'Arbitre (doctrine du scénario)")
        self.roe.setVisible(False)
        self.delai = QLabel("", objectName="pastille_attente")
        self.delai.setToolTip("Temps restant pour décider (fixé par l'Arbitre)")
        self.delai.setVisible(False)
        for w in (self.camp_lbl, self.horloge, self.statut):
            l1.addWidget(w)
        l1.addStretch(1)
        for txt, aide, sc, fn in (("⌖", "Carte entière (F)", "F", lambda: self.view.fit()),
                                  ("+", "Zoom avant (Ctrl++)", QKeySequence.ZoomIn, lambda: self.view.scale(1.25, 1.25)),
                                  ("−", "Zoom arrière (Ctrl+−)", QKeySequence.ZoomOut,
                                   lambda: self.view.scale(0.8, 0.8))):
            act = QAction(txt, self, shortcut=sc, triggered=fn)
            act.setToolTip(aide)
            b = QToolButton()
            b.setDefaultAction(act)
            l1.addWidget(b)
        self.resume_ordres = QLabel("", objectName="sous_titre")
        self.resume_ordres.setTextFormat(Qt.RichText)
        # le résumé s'adapte à la largeur disponible (jamais il n'élargit la fenêtre au-delà de l'écran)
        self.resume_ordres.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.resume_ordres.setMinimumWidth(80)
        l2.addWidget(self.delai)
        l2.addWidget(self.roe)
        l2.addWidget(QLabel("ORDRES DU TOUR", objectName="kpi_libelle"))
        l2.addWidget(self.resume_ordres, 1)
        self.bouton_valider = QPushButton("TRANSMETTRE MES ORDRES", objectName="valider")
        self.bouton_valider.setMinimumWidth(240)
        self.bouton_valider.setToolTip("Envoie à l'Arbitre l'ensemble des ordres prêts pour ce tour (WEGO)")
        self.bouton_valider.clicked.connect(self._transmettre_ordres)
        l2.addWidget(self.bouton_valider)
        tb.addWidget(entete)
        self._delai_fin: float | None = None
        # chrono figé après transmission : ((tour, phase), secondes restantes, figé localement avant l'accusé ?)
        self._delai_fige: tuple | None = None
        self._minuteur_delai = QTimer(self)
        self._minuteur_delai.setInterval(500)
        self._minuteur_delai.timeout.connect(self._afficher_delai)
        self._minuteur_delai.start()

    def _panneau_details(self) -> None:
        """Trois zones : SITUATION (gauche), COMMANDEMENT (droite), SUIVI (bas)."""
        # ---- gauche : situation perçue
        g = Panneau()
        self.mission_panneau = PanneauMission()
        self.mission_panneau.selectionner.connect(self._centrer_hex)
        g.ajouter("Mission et objectifs", self.mission_panneau)
        self.contacts_panneau = PanneauContacts()
        self.contacts_panneau.selectionner.connect(self._centrer_hex)
        self.sec_contacts = g.ajouter("Contacts détectés", self.contacts_panneau)
        self.etat_forces = EtatForces()
        g.ajouter("État de mes forces", self.etat_forces)
        self.liste_unites = QListWidget()
        self.liste_unites.itemClicked.connect(lambda it: self._choisir_unite(it.data(Qt.UserRole)))
        g.ajouter("Mes unités", self.liste_unites, ouverte=False)
        g.setMinimumWidth(290)
        self.dock_situation = self._dock("Situation", g, Qt.LeftDockWidgetArea)
        # ---- droite : commandement (ordres, unité, SIAD)
        d = Panneau()
        self.ordres_panneau = PanneauOrdres()
        self.ordres_panneau.annuler.connect(self._annuler_ordre)
        self.ordres_panneau.selectionner.connect(self._choisir_unite)
        d.ajouter("Ordres du tour", self.ordres_panneau)
        self.unite_box = QWidget()
        self.unite_lay = QVBoxLayout(self.unite_box)
        self.unite_lay.setContentsMargins(0, 0, 0, 0)
        self.unite_lay.addWidget(QLabel("Aucune unité sélectionnée.", objectName="sous_titre"))
        d.ajouter("Unité sélectionnée", self.unite_box)
        self.aide = AideDecisionWidget()
        self.aide.mission.setVisible(False)         # la mission est dans « Situation » : pas de doublon
        self.aide.itineraireApplique.connect(self._appliquer_option_deplacement)
        # Poste joueur : la décision n'est pas transmise à l'Arbitre (le protocole ne la porte pas) ; le bouton
        # « Valider la décision » n'aurait aucun effet. L'option se choisit par « Sélectionner », l'ordre part
        # avec TRANSMETTRE MES ORDRES.
        self.aide.validation_locale = False
        self.sec_aide = d.ajouter("Aide à la décision (SIAD)", self.aide)
        self.fiche = QTableWidget(len(FICHE), 2)
        self.fiche.setHorizontalHeaderLabels(["Attribut", "Valeur"])
        self.fiche.verticalHeader().hide()
        self.fiche.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, (_, label, _, _) in enumerate(FICHE):
            self.fiche.setItem(i, 0, QTableWidgetItem(label))
        d.ajouter("Cellule", self.fiche, ouverte=False)
        d.setMinimumWidth(330)
        self.panneau_commandement = d
        self.panneau_situation = g
        self.dock_commandement = self._dock("Commandement", d, Qt.RightDockWidgetArea)
        # ---- bas : journal du camp et tableau de bord
        self.journal = QListWidget(objectName="console")
        self.kpi_actives = CarteKPI("Unités actives", "⛟")
        self.kpi_pertes = CarteKPI("Pertes (nos forces)", "✚")
        self.kpi_contacts = CarteKPI("Contacts actifs", "◎")
        self.kpi_logistique = CarteKPI("Munitions / carburant", "⛽")
        tableau = QWidget()
        tv = QVBoxLayout(tableau)
        tv.setContentsMargins(6, 6, 6, 6)
        tv.addWidget(ligne_kpi(self.kpi_actives, self.kpi_pertes, self.kpi_contacts, self.kpi_logistique))
        tv.addStretch(1)
        self.onglets_suivi = QTabWidget()
        self.onglets_suivi.addTab(self.journal, "Journal du camp")
        self.onglets_suivi.addTab(tableau, "Tableau de bord")
        self.dock_suivi = self._dock("Suivi", self.onglets_suivi, Qt.BottomDockWidgetArea)
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)
        self.resizeDocks([self.dock_suivi], [170], Qt.Vertical)

    def _dock(self, titre: str, contenu: QWidget, zone) -> QDockWidget:
        d = QDockWidget(titre, self)
        d.setObjectName("dock_" + titre.lower())
        d.setWidget(contenu)
        # pas de DockWidgetFloatable : un double-clic sur le titre détachait le panneau en petite fenêtre native
        # posée sur la carte (fiches Alpha/Bravo comprimées) ; les panneaux restent déplaçables dans la fenêtre
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(zone, d)
        return d

    def _menus(self) -> None:
        m = self.menuBar().addMenu("&Partie")
        self.act_resultats = QAction("Résultats du combat…", self, triggered=self._voir_resultats)
        self.act_resultats.setEnabled(False)               # disponible quand l'Arbitre a prononcé un résultat
        m.addAction(self.act_resultats)
        m.addAction(QAction("Quitter", self, shortcut=QKeySequence.Quit, triggered=self.close))
        # Affichage : les trois panneaux restent fermables ; ces commandes (cochées = visible) les rouvrent
        a = self.menuBar().addMenu("&Affichage")
        self._menu_affichage = a
        for d, sc in ((self.dock_situation, "Ctrl+1"), (self.dock_commandement, "Ctrl+2"), (self.dock_suivi, "Ctrl+3")):
            act = d.toggleViewAction()
            act.setShortcut(sc)
            a.addAction(act)
        h = self.menuBar().addMenu("&Aide")
        h.addAction(QAction("Raccourcis…", self, triggered=lambda: QMessageBox.information(
            self, "Raccourcis", "Clic D : mouvement · Ctrl+Clic D : attaque / tir ciblé\n"
                                "Sélectionnez vos unités puis transmettez vos ordres quand vous êtes prêt.")))

    # ---------------------------------------------------------------- flux réseau -> affichage
    def _afficher_etat(self, msg: dict) -> None:
        if msg.get("type") == "deconnecte":
            self._statut("● Liaison avec l'Arbitre perdue — reconnexion automatique…", "pastille_alerte")
            self.bouton_valider.setEnabled(False)
            if not self.minuteur_reconnexion.isActive():
                self.minuteur_reconnexion.start()
            return
        self.dernier_etat = msg
        en_attente = msg.get("en_attente_ordres", False)
        camp = getattr(self.client, "camp", None)
        # ---- niveau 1 de l'en-tête : identification
        if camp in ("blue", "red"):
            couleur = style.BLEU_AMI if camp == "blue" else style.ROUGE_HOSTILE
            self.camp_lbl.setText("■ CAMP BLEU (ANP)" if camp == "blue" else "■ CAMP ROUGE (FH)")
            self.camp_lbl.setStyleSheet(f"color:{couleur}; font-weight:700;")
            self.setWindowTitle(f"Al Qarar — Poste {'Bleu' if camp == 'blue' else 'Rouge'} (réseau)")
        self.horloge.setText(f"TOUR {msg['tour']:02d}/{msg['tour_max']:02d} · {msg['heure']}")
        roe = msg.get("roe") or {}
        self.roe.setText(roe.get("libelle", "") if roe.get("soumis") else "")
        self.roe.setVisible(bool(roe.get("soumis")))
        if roe.get("lad", []) != self._lad_affichee:
            self._lad_affichee = list(roe.get("lad", []))
            self.view.set_lad(self._lad_affichee)
        restant = msg.get("delai_restant_s")
        cle = (msg.get("tour"), msg.get("phase"))
        fige = self._delai_fige if (self._delai_fige and self._delai_fige[0] == cle) else None
        if en_attente and restant is not None and msg.get("ordres_transmis"):
            # ordres transmis : le chrono de CE poste s'arrête (valeur au moment de la transmission, sinon celle
            # reçue de l'Arbitre après une reconnexion) ; l'Arbitre poursuit le décompte pour l'autre camp
            self._delai_fige = (cle, fige[1] if fige else float(restant), False)
            self._delai_fin = None
        elif fige is not None and fige[2] and en_attente:
            self._delai_fin = None                      # transmission en cours : accusé de l'Arbitre attendu
        else:
            self._delai_fige = None
            self._delai_fin = (time.monotonic() + float(restant)) if (restant is not None and en_attente) else None
        self._afficher_delai()
        # ---- alarme sonore du chrono : temps restant de l'Arbitre (autorité), clé (partie, tour, phase, camp).
        # Seulement tant que CE camp doit transmettre : rien n'est déduit de l'état de l'adversaire.
        self._session_partie = self._sessions.observer(msg["tour"], bool(msg.get("termine")))
        self.audio.chrono((self._session_partie, msg["tour"], msg.get("phase"), camp), restant,
                          actif=bool(en_attente) and not msg.get("termine"))
        # ---- phase et statut des ordres
        nouveau_tour = msg["tour"] != self._tour_affiche
        self._tour_affiche = msg["tour"]
        if nouveau_tour:
            self._statuts_ordres.clear()
            self._ordres_refuses.clear()
            self.view.set_overlay({})
            self.aide.effacer()                  # l'analyse du tour précédent ne vaut plus pour la nouvelle situation
            self._analyse_dep = None
        if msg.get("termine"):
            self._statut("■ PARTIE TERMINÉE", "pastille_alerte")
            self.bouton_valider.setEnabled(False)
        elif en_attente and msg.get("ordres_transmis"):
            # ordres déjà enregistrés par l'Arbitre pour ce tour (y compris après une reconnexion)
            self._statut("✓ Ordres transmis — attente résolution", "pastille_attente")
            self.bouton_valider.setEnabled(False)
            self._ordres_deja_transmis = True
            for uid in self.ordres_en_cours:
                if self._statuts_ordres.get(uid, "pret") == "pret":
                    self._statuts_ordres[uid] = "transmis"
        elif en_attente and not nouveau_tour:
            pass                     # simple rafraîchissement (action d'arbitrage) : ordres préparés conservés
        elif en_attente:
            self.ordres_en_cours.clear()
            self._ordres_deja_transmis = False
            self._statut("● PHASE D'ORDRES — à vous de décider", "pastille_ok")
            self.bouton_valider.setEnabled(True)
        else:
            self._statut("⟳ Résolution du tour en cours…", "pastille_attente")
            self.bouton_valider.setEnabled(False)
        self._appliquer_expiration(msg)
        self._appliquer_resultat(msg)

        unites = {u["id"]: u for u in msg["unites"]}
        self._unites = unites
        objets = {uid: SimpleNamespace(id=uid, nom=u["nom"], type=u["type"], hex_id=u["hex_id"], stats=u["stats"],
                                       sous_systemes=u.get("sous_systemes", {}),
                                       camp=SimpleNamespace(value=u["camp"])) for uid, u in unites.items()}
        # piste complète (position estimée, précision, tour d'observation, confiance) : la carte l'affiche en info-bulle
        contacts = {c["unite_id"]: SimpleNamespace(hex_estime=c["hex_estime"], precision_cellules=c["precision_cellules"],
                                                   tour_observation=c.get("tour_observation"),
                                                   confiance=c.get("confiance"))
                   for c in msg["contacts"]}
        self.view.draw_units(objets.values(), set(objets), contacts)
        if not getattr(self, "_carte_cadree", False):
            propres = [u["hex_id"] for u in unites.values() if not u.get("contact")]
            self._carte_cadree = bool(propres) and self.view.cadrer_sur(propres + [c["hex_estime"]
                                                                                  for c in msg["contacts"]])
        self.view.set_fog(set(msg["cellules_vues"]))

        # ---- situation : mission, contacts, forces
        propres = [u for u in unites.values() if not u.get("contact") and u["camp"] == camp]
        hex_amis = {u["hex_id"] for u in propres if u["stats"].get("Santé", 100) > 0}
        self.mission_panneau.definir(msg.get("briefing") or {}, hex_amis, roe.get("libelle", "") if roe.get("soumis") else "")
        pistes = [u for u in unites.values() if u.get("contact")]
        self.contacts_panneau.definir(pistes, msg["tour"])
        self.sec_contacts.entete.setText(f"Contacts détectés ({len(pistes)})")
        amies, adverses, ind = synthese_forces_percue(list(unites.values()), camp or "blue")
        self.etat_forces.definir(amies, adverses)
        self.kpi_actives.definir(f"{ind['actives']}/{ind['total']}", f"santé moyenne {ind['sante']:.0f} %")
        self.kpi_pertes.definir(str(ind["pertes"]), "unités détruites", style.ROUGE_HOSTILE if ind["pertes"] else None)
        self.kpi_contacts.definir(str(ind["contacts"]), "pistes adverses")
        self.kpi_logistique.definir(f"{ind['munitions']:.0f} / {ind['carburant']:.0f} %", "moyennes")

        self.liste_unites.clear()
        for uid, u in unites.items():
            if u["camp"] != camp or u["stats"].get("Santé", 100) <= 0:
                continue
            it = QListWidgetItem(f"{u['nom']}\n{u['type']} · santé {u['stats'].get('Santé', 100):.0f} %")
            it.setForeground(QColor(style.BLUE_SIDE if u["camp"] == "blue" else style.RED_SIDE))
            it.setData(Qt.UserRole, uid)
            self.liste_unites.addItem(it)

        # résolution encore en attente mais devenue périmée (tour suivant, fin de partie) : annulée
        self.audio.situation(msg["tour"], bool(msg.get("termine")))
        if self._journal_rejoue:
            self._journal_rejoue = False               # historique complet après (re)connexion : rien n'est réannoncé
        else:
            self.audio.sur_journal_reseau(msg.get("journal", []), termine=bool(msg.get("termine")))
        for e in msg.get("journal", []):
            etiquette = "FIN" if e["tour"] > msg.get("tour_max", e["tour"]) else f"T{e['tour']:02d}"
            self.journal.addItem(f"[{etiquette}·{e['phase'][:4].upper()}] {e['message']}")
        self.journal.scrollToBottom()
        self._rafraichir_ordres()
        if self.unite_sel:
            self._maj_unite()
        if msg.get("termine") and not self._fin_annoncee:
            self._fin_annoncee = True
            self.audio.annoncer("fin_mission")
            self.bouton_valider.setEnabled(False)
            if not msg.get("resultat_final"):              # forfait : l'écran final remplace la boîte de dialogue
                QMessageBox.information(self, "Partie terminée", "La partie est terminée : consultez le débriefing "
                                        "sur le poste Arbitre.")

    def _figer_delai(self) -> None:
        """Transmission : le compte à rebours de ce poste s'arrête immédiatement."""
        if self._delai_fin is None:
            return
        etat = getattr(self, "dernier_etat", None) or {}
        reste = max(0.0, self._delai_fin - time.monotonic())
        self._delai_fige = ((etat.get("tour"), etat.get("phase")), reste, True)
        self._delai_fin = None
        self._afficher_delai()

    def _relancer_delai(self) -> None:
        """Transmission refusée (erreur, autorisation ROE 2 attendue) : le décompte reprend."""
        if self._delai_fige is not None and self._delai_fige[2]:
            self._delai_fin = time.monotonic() + self._delai_fige[1]
            self._delai_fige = None
            self._afficher_delai()

    def _afficher_delai(self) -> None:
        if self._delai_fige is not None:
            s = int(round(self._delai_fige[1]))
            self.delai.setText(f"⏸ {s // 60:02d}:{s % 60:02d}")
            self.delai.setToolTip("Ordres transmis : le compte à rebours de votre poste est arrêté.")
            self.delai.setObjectName("pastille_ok")
            self.delai.style().unpolish(self.delai)
            self.delai.style().polish(self.delai)
            self.delai.setVisible(True)
            return
        if self._delai_fin is None:
            self.delai.setVisible(False)
            return
        s = max(0, int(round(self._delai_fin - time.monotonic())))
        self.delai.setText(f"⏳ {s // 60:02d}:{s % 60:02d}")
        self.delai.setObjectName("pastille_alerte" if s < 30 else "pastille_attente")
        self.delai.style().unpolish(self.delai)
        self.delai.style().polish(self.delai)
        self.delai.setVisible(True)

    # ---------------------------------------------------------------- ordres du tour
    def _rafraichir_ordres(self) -> None:
        """Tableau « Ordres du tour » et résumé de l'en-tête (prêts / transmis / acceptés / refusés)."""
        lignes = []
        for uid, o in self.ordres_en_cours.items():
            lignes.append({"uid": uid, "unite": self._unites.get(uid, {}).get("nom", uid), "ordre": o.type,
                           "cible": o.cible_hex, "statut": self._statuts_ordres.get(uid, "pret")})
        for uid, (o, message) in self._ordres_refuses.items():
            if uid not in self.ordres_en_cours:
                lignes.append({"uid": uid, "unite": self._unites.get(uid, {}).get("nom", uid), "ordre": o.type,
                               "cible": o.cible_hex, "statut": "refuse", "message": message})
        en_ordres = bool(self.dernier_etat and self.dernier_etat.get("en_attente_ordres")) \
            and not self._ordres_deja_transmis
        self.ordres_panneau.definir(lignes, annulable=en_ordres)
        compte = {}
        for l in lignes:
            compte[l["statut"]] = compte.get(l["statut"], 0) + 1
        morceaux = []
        for cle, (_libelle, couleur) in STATUTS_ORDRE.items():
            n = compte.get(cle, 0)
            if n:
                sing, plur = RESUME_STATUT[cle]
                morceaux.append(f"<b style='color:{couleur}'>{n} {plur if n > 1 else sing}</b>")
        if morceaux:
            texte = " · ".join(morceaux)
        elif self._ordres_deja_transmis:
            texte = "ordres déjà transmis pour ce tour (aucune modification possible)"
        elif en_ordres:
            texte = "aucun ordre préparé — sélectionnez une unité puis clic droit sur la carte"
        else:
            texte = "en attente du prochain tour"
        self.resume_ordres.setText(texte)

    def _marquer_pret(self, uid: str) -> None:
        self._statuts_ordres[uid] = "pret"
        self._ordres_refuses.pop(uid, None)
        self._rafraichir_ordres()

    def _annuler_ordre(self, uid: str) -> None:
        """Retire un ordre PRÉPARÉ (non transmis) ; un ordre déjà transmis ne peut plus être retiré."""
        if self._actions_verrouillees():          # délai expiré : aucune action de décision
            return
        if self._ordres_deja_transmis or self._statuts_ordres.get(uid, "pret") != "pret":
            return
        self.ordres_en_cours.pop(uid, None)
        self._statuts_ordres.pop(uid, None)
        if self._analyse_dep_unite == uid:
            self.aide.effacer()
            self._analyse_dep = None
        self.view.set_overlay({})
        self.statusBar().showMessage("Ordre annulé.", 3000)
        self._rafraichir_ordres()
        if self.unite_sel == uid:
            self._maj_unite()

    def _centrer_hex(self, hex_id: int) -> None:
        it = self.view.items_by_id.get(int(hex_id))
        if it is not None:
            self.view.centerOn(it)
            self.view.select(int(hex_id))

    def _traiter_message(self, msg: dict) -> None:
        """Réponses de l'Arbitre aux ordres transmis : refus ROE, alerte ROE 2, accusé, erreur."""
        t = msg.get("type")
        if t == "orders_ack":
            self._statut("✓ Ordres acceptés — attente résolution", "pastille_attente")
            for uid in self.ordres_en_cours:
                if self._statuts_ordres.get(uid) in ("transmis", "confirme", None):
                    self._statuts_ordres[uid] = "accepte"
            self._rafraichir_ordres()
            return
        if t == "erreur":
            self._relancer_delai()
            self.statusBar().showMessage(f"Arbitre : {msg.get('message', '')}", 10000)
            self.journal.addItem(f"⚠ {msg.get('message', '')}")
            return
        if t == "match_terminated":
            self._fin_annoncee = True
            self.bouton_valider.setEnabled(False)
            self.audio.annoncer("fin_mission")
            v = msg.get("vainqueur")
            v_txt = NOMS_CAMP.get(v, "Égalité") if v else "Égalité"
            QMessageBox.information(
                self, "Partie terminée par l'Arbitre",
                f"{msg.get('raison', 'Partie terminée.')}\n\n"
                f"Rapport de combat final : Bleu {msg.get('score_bleu', 50):.0f} % — "
                f"Rouge {msg.get('score_rouge', 50):.0f} %\n"
                f"Résultat : {v_txt}")
            return
        if t != "ordres_refuses":
            return
        if msg.get("en_attente"):
            self._relancer_delai()                  # autorisation ROE 2 attendue : la décision n'est pas transmise
        for r in msg.get("refus", []):
            uid = r.get("unite_id")
            nom = self._unites.get(uid, {}).get("nom", uid)
            o = self.ordres_en_cours.get(uid)
            if r.get("requiert_autorisation") and o is not None:
                self.audio.annoncer("roe_alerte")
                rep = QMessageBox.question(
                    self, "Confirmation — Commandement de Région Militaire",
                    f"{nom} : {r.get('message', '')}\n\nLe Commandement de Région Militaire confirme-t-il "
                    "l'engagement ?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if rep == QMessageBox.Yes:
                    o.autorisation_commandement = True
                    self._statuts_ordres[uid] = "confirme"
                    self.journal.addItem(f"✔ {nom} : tir autorisé par le Commandement de Région Militaire")
                    continue
            o = self.ordres_en_cours.pop(uid, None)
            if o is not None:
                self._ordres_refuses[uid] = (o, r.get("message", ""))
            self._statuts_ordres.pop(uid, None)
            self.journal.addItem(f"⛔ {nom} : ordre de tir refusé — {r.get('message', '')}")
        self.journal.scrollToBottom()
        if msg.get("en_attente"):
            # l'Arbitre attend la retransmission des ordres après la décision du Commandement
            self.client.envoyer_ordres(list(self.ordres_en_cours.values()))
        self._rafraichir_ordres()
        self._maj_unite()

    # ---------------------------------------------------------------- interaction
    def _choisir_unite(self, uid: str) -> None:
        if self._analyse_dep is not None and self._analyse_dep_unite not in (None, uid):
            # analyse d'une AUTRE unité : refermée pour éviter de modifier son ordre par erreur (ordre conservé)
            ancienne = self._unites.get(self._analyse_dep_unite, {}).get("nom", "l'unité précédente")
            self._analyse_dep = None
            self.aide.effacer(f"Analyse de {ancienne} refermée (son ordre est conservé). Clic droit sur une "
                              "destination pour analyser l'unité sélectionnée.")
        self.unite_sel = uid
        u = self._unites.get(uid)
        if u:
            self.view.select(u["hex_id"])
        self._maj_unite()

    def _maj_unite(self) -> None:
        QTimer.singleShot(0, self._ajuster_largeur_panneaux)
        vider_layout(self.unite_lay)
        u = self._unites.get(self.unite_sel) if self.unite_sel else None
        if u is None:
            self.unite_lay.addWidget(QLabel("Aucune unité sélectionnée.", objectName="sous_titre"))
            return
        self.unite_lay.addWidget(QLabel(f"<b>{u['nom']}</b>"))
        self.unite_lay.addWidget(QLabel(f"{u['type']} · cellule {u['hex_id']}", objectName="sous_titre"))
        remplir_jauges_et_systemes(self.unite_lay, u["stats"], u["type"], u.get("sous_systemes"))
        o = self.ordres_en_cours.get(self.unite_sel)
        if o and o.type == "veille":
            lbl_ow = QLabel(f"👁 <b style='color:{style.OR_TACTIQUE}'>POSTURE OVERWATCH</b> — tir d'opportunité actif",
                            objectName="sous_titre")
            lbl_ow.setWordWrap(True)
            self.unite_lay.addWidget(lbl_ow)
        else:
            etat_ordre = QLabel(f"Ordre préparé : {o.type} vers la cellule {o.cible_hex}" if o
                                else "Aucun ordre préparé.", objectName="sous_titre")
            etat_ordre.setWordWrap(True)
            self.unite_lay.addWidget(etat_ordre)
        en_ordres = bool(self.dernier_etat and self.dernier_etat.get("en_attente_ordres"))
        if en_ordres and u["camp"] == self.client.camp and u["stats"].get("Munitions", 0) > 0 and u["stats"].get("Santé", 0) > 0:
            deja_veille = o is not None and o.type == "veille"
            btn_veille = QPushButton("🔇 Annuler la veille" if deja_veille else "👁 Passer en veille (Overwatch)")
            btn_veille.clicked.connect(lambda _=None, uid=u["id"]: self._donner_ordre_veille(uid))
            self.unite_lay.addWidget(btn_veille)

    def _donner_ordre_veille(self, uid: str) -> None:
        if self._actions_verrouillees():          # délai expiré : aucune action de décision
            return
        if not self.dernier_etat or not self.dernier_etat.get("en_attente_ordres"):
            return
        actuel = self.ordres_en_cours.get(uid)
        if actuel and actuel.type == "veille":
            self.ordres_en_cours.pop(uid, None)
        else:
            self.ordres_en_cours[uid] = Ordre(uid, "veille", None)
            self._statuts_ordres[uid] = "pret"
            self._ordres_refuses.pop(uid, None)
        self._rafraichir_ordres()
        self._maj_unite()

    def _unite_obj(self, u: dict) -> Unite:
        return Unite(u["id"], u["nom"], Camp(u["camp"]), u["type"], int(u["hex_id"]),
                     float(u.get("points_mouvement", 10.0) or 10.0),
                     stats=dict(u.get("stats") or {}),
                     sous_systemes=dict(u.get("sous_systemes") or {}),
                     capacites=dict(u.get("capacites") or {}))

    def _carte_menace_percue(self) -> dict[int, float]:
        """Menace projetée par les seuls contacts reçus de l'Arbitre (position estimée, type si identifié,
        précision, confiance) — même calcul qu'en solo à perception identique (`wargame.moteur.menace`)."""
        return carte_menace_estimee(pistes_depuis_unites_message(list(self._unites.values()), self.client.camp),
                                    self.graphe)

    def _appliquer_option_deplacement(self, code: str) -> None:
        if self._actions_verrouillees():          # délai expiré : aucune action de décision
            return
        if not self._analyse_dep or not self._analyse_dep_unite or self._analyse_dep_cible is None:
            return
        opt = self._analyse_dep.options.get(code)
        if not opt or not opt.trouve:
            return
        self.ordres_en_cours[self._analyse_dep_unite] = Ordre(
            self._analyse_dep_unite, "mouvement", self._analyse_dep_cible, itineraire=list(opt.cellules))
        self.aide.marquer_appliquee(code)        # (appelait `marquer_active`, inexistante : AttributeError)
        self.view.set_overlay({h: QColor(201, 162, 75, 170) for h in opt.cellules})
        self._marquer_pret(self._analyse_dep_unite)
        self._maj_unite()

    def _on_right(self, hex_id: int, attaque: bool) -> None:
        if self._actions_verrouillees():          # délai expiré : aucune action de décision
            return
        if not self.unite_sel or not self.dernier_etat or not self.dernier_etat.get("en_attente_ordres"):
            self.statusBar().showMessage("Sélectionnez une unité pendant la phase d'ordres.", 4000)
            return
        if self._ordres_deja_transmis:
            self.statusBar().showMessage("Ordres déjà transmis pour ce tour : attendez la résolution.", 5000)
            return
        u = self._unites.get(self.unite_sel)
        if not u or u["camp"] != self.client.camp:
            return
        u_obj = self._unite_obj(u)
        if attaque:
            cible_systeme = None
            cible = next((c for c in self._unites.values()
                          if c["hex_id"] == hex_id and c["camp"] != u["camp"]
                          and c.get("stats", {}).get("Santé", 100) > 0), None)
            if cible is not None:
                pred = evaluer_prediction_combat(u_obj, self._unite_obj(cible),
                                                 cell_def=self.graphe.cells.get(hex_id, {}))
                self.aide.afficher_attaque(pred, u["nom"], cible["nom"])
            else:
                # même règle que l'Arbitre : on ne tire que sur une piste connue (l'ordre serait refusé)
                self.aide.effacer("Aucune piste sur cette cellule : visez un contact (symbole adverse estimé).")
                self.statusBar().showMessage("Tir impossible : aucun contact identifié par vos capteurs sur "
                                             "cette cellule.", 6000)
                return
            if cible is not None and cible.get("precision_cellules", 0) == 0 and cible["type"] in TYPES_MOTORISES:
                faux_unite = SimpleNamespace(nom=cible["nom"], motorisee=True)
                ok, cible_systeme = SubsystemTargetDialog.demander(faux_unite, self)
                if not ok:
                    return
            self.ordres_en_cours[self.unite_sel] = Ordre(self.unite_sel, "attaque", hex_id, cible_systeme=cible_systeme)
            self.view.set_overlay({hex_id: QColor(208, 64, 58, 140)})
        else:
            if not self.graphe.a_etoile(u_obj.hex_id, hex_id, u_obj.mobilite).trouve:
                self.statusBar().showMessage("Aucun itinéraire praticable pour ce type d'unité.", 4000)
                return
            analyse = evaluer_options_deplacement(u_obj, hex_id, self.graphe, self._carte_menace_percue())
            self._analyse_dep, self._analyse_dep_unite, self._analyse_dep_cible = analyse, self.unite_sel, hex_id
            reco = analyse.option_recommandee
            self.ordres_en_cours[self.unite_sel] = Ordre(
                self.unite_sel, "mouvement", hex_id, itineraire=list(reco.cellules) if reco else None)
            self.aide.afficher_deplacement(analyse, u["nom"])
            col = QColor(201, 162, 75, 170)
            self.view.set_overlay({h: col for h in reco.cellules} if reco else {hex_id: col})
        self._marquer_pret(self.unite_sel)
        self._montrer_analyse()
        self._maj_unite()
        self.statusBar().showMessage(f"{len(self.ordres_en_cours)} ordre(s) préparé(s) — "
                                     "cliquez « TRANSMETTRE MES ORDRES » quand vous êtes prêt.", 5000)

    def _transmettre_ordres(self) -> None:
        if self._actions_verrouillees():          # délai expiré : aucune action de décision
            return
        if not self.client.connecte:
            QMessageBox.warning(self, "Réseau", "Non connecté à l'Arbitre.")
            return
        if not self.ordres_en_cours:
            rep = QMessageBox.question(self, "Transmettre sans ordre ?",
                                       "Aucun ordre n'est préparé : vos unités resteront sur place ce tour.\n\n"
                                       "Transmettre quand même ?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if rep != QMessageBox.Yes:
                return
        self.client.envoyer_ordres(list(self.ordres_en_cours.values()))
        self._figer_delai()                         # le compte à rebours de ce poste s'arrête à la transmission
        # ordres transmis : alertes du chrono annulées pour ce camp, accusé vocal (une fois par tour)
        self.audio.chrono_annuler()
        self.audio.annoncer("ordres_transmis", ("ordres_transmis", self._session_partie, self._tour_affiche))
        for uid in self.ordres_en_cours:
            self._statuts_ordres[uid] = "transmis"
        self._ordres_deja_transmis = True
        self.bouton_valider.setEnabled(False)
        self._statut("✓ Ordres transmis — attente résolution", "pastille_attente")
        self._rafraichir_ordres()
        self.statusBar().showMessage(f"{len(self.ordres_en_cours)} ordre(s) transmis à l'Arbitre.", 4000)

    def _ajuster_largeur_panneaux(self) -> None:
        """Le contenu des panneaux latéraux change (fiches Alpha / Bravo, jauges, tableaux) : leur largeur minimale
        suit celle du contenu, pour que rien ne soit rogné à droite (pas d'ascenseur horizontal)."""
        for panneau in (self.panneau_commandement, self.panneau_situation):
            interne = panneau.widget()
            if interne is None:
                continue
            requis = interne.minimumSizeHint().width() + panneau.verticalScrollBar().sizeHint().width() + 6
            if panneau.minimumWidth() < requis:
                panneau.setMinimumWidth(requis)

    def _montrer_analyse(self) -> None:
        """Fait défiler le panneau Commandement jusqu'à l'analyse du SIAD (options Alpha / Bravo, pré-tir)."""
        def defiler():
            zone = self.panneau_commandement
            if isinstance(zone, QScrollArea):
                self.aide.cadrer_dans(zone)          # fiches Alpha / Bravo et boutons entièrement visibles (U1)
        QTimer.singleShot(0, self._ajuster_largeur_panneaux)
        QTimer.singleShot(0, defiler)

    def _on_hover(self, hex_id: int, x: float, y: float, px: int, py: int) -> None:
        if hex_id < 0:
            self.hud.cacher()
            return
        r = self.carte.row(hex_id)
        lignes = [f"Terrain : {r.terrain_type}", f"Altitude : {float(r.z_mean):,.0f} m".replace(",", " "),
                  f"Pente : {float(r.slope_deg):,.1f} °".replace(",", " ")]
        self.hud.afficher(QPoint(px, py), f"Cellule {hex_id}", lignes)

    def closeEvent(self, e) -> None:
        self.minuteur_reconnexion.stop()
        self.client.sur_deconnexion = None
        self.client.fermer()
        super().closeEvent(e)
