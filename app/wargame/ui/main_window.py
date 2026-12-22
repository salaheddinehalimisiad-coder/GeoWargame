"""Fenêtre principale.

Organisation de l'écran (thème clair, panneaux groupés/repliables/défilants) :
- barre de commande (haut)  : horloge, vue Arbitre/Bleu/Rouge, IA, bouton de phase ;
- panneau « Carte » (gauche) : thème et légende, couches, informations — sections repliables ;
- carte (centre) ;
- panneau « Détails » (droite) : unité sélectionnée, cellule, unités du camp — sections repliables ;
- panneau « Suivi » (bas)     : onglets Journal, Rejeu, Débriefing.
Chaque panneau se masque ou se réaffiche depuis le menu Affichage.
"""
from __future__ import annotations

import math
import time
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, QPointF, Qt, QTime, QTimer, QUrl
from PySide6.QtGui import QPixmap, QAction, QColor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QGridLayout, QTreeWidget, QTreeWidgetItem, QComboBox, QDockWidget, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from wargame.config import OUTPUT_DIR, SCENARIO_DIR
from wargame.moteur import ia
from wargame.moteur import combat
from wargame.moteur.aide_decision import evaluer_options_deplacement, evaluer_prediction_combat
from wargame.moteur.bilan import indicateurs, rapport_de_force
from wargame.moteur.capteurs_overlay import halos_camp
from wargame.moteur.deplacement import Graphe, calculer_carte_menace
from wargame.moteur.delai_decision import GestionnaireDelais, appliquer_resultat, journaliser_expirations
from wargame.moteur.journal import TypeEvt, visible_par
from wargame.moteur.menace import carte_menace_estimee, force_estimee, pistes_du_camp
from wargame.moteur.partie import Ordre, Partie, Phase
from wargame.moteur.roe import LIBELLES_ROE, LigneArretDefinie, PostureROE, ViolationROE
from wargame.moteur.unites import PROFILS, SEUIL_PANNE, Camp, Unite
from wargame.moteur.visibilite import etats_fow, capteur_de
from wargame.scenario import Scenario, sauvegarder_scenario as _sauver_scenario
from wargame.sig.carte import FICHE, Carte
from wargame.ui import style
from wargame.ui import thematique as th
from wargame.ui.aide_decision_widget import AideDecisionWidget
from wargame.ui.audio import GestionnaireAudio, qsettings_application
from wargame.ui.overlay_alerte import STATUT_VERROU, EcranResultat, FullScreenAlertOverlay
from wargame.ui.reglages_son import ajouter_menu_son
from wargame.ui.board3d import Board3D
from wargame.ui.carte_view import CarteView
from wargame.ui.cible_dialog import SubsystemTargetDialog
from wargame.ui.combined_attack_panel import PanneauAttaqueCombinee
from wargame.ui.fiche_unite import SOUS_SYSTEMES_AFFICHES, remplir_jauges_et_systemes, vider_layout
from wargame.ui.hex_hud import HexHud
from wargame.ui.pages_siad import (INDICATEURS, PageAnalyse, PageRapports, construire_debrief,
                                   creer_table_lecture as _table, valeur_indicateur_vue)
from wargame.ui.panneau_bas import ControleurPanneauBas, DelegueHtml, ligne_journal
from wargame.ui.widgets import JaugeRapportForce, Panneau, colonne, jauge
from wargame.ui import tableau_bord as tbd
from wargame.moteur import synthese

# couleurs et libellés de la pastille de phase : (objectName, texte)
ETATS_PHASE = {Phase.ORDRES: ("pastille_ok", "PHASE D'ORDRES"),
               Phase.MOUVEMENT: ("pastille_attente", "MOUVEMENT & DÉTECTION"),
               Phase.CAPTEURS: ("pastille_attente", "MOUVEMENT & DÉTECTION"),
               Phase.COMBAT: ("pastille_alerte", "RÉSOLUTION DU COMBAT"),
               Phase.FIN: ("pastille_ok", "FIN DE TOUR")}

def briefings_par_camp(path, sc) -> dict[str, dict]:
    """Ce que chaque poste joueur peut connaître de sa mission (diffusé par `protocole.etat_percu_vers_message`) :
    - la description de mission du scénario, au SEUL camp pour lequel elle est rédigée (clé « side » du fichier,
      à défaut camp soumis à la doctrine) ;
    - les objectifs attribués à ce camp (« camp ») et les objectifs sans camp (communs) : cellule, valeur, libellé.
    Jamais : l'état de contrôle des objectifs (calculé sur la vérité terrain), les sources, ni rien de l'adversaire."""
    import json
    try:
        brut = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        brut = {}
    camp_mission = str(brut.get("side") or (sc.doctrine or {}).get("camp") or "").lower()
    briefings = {}
    for camp in ("blue", "red"):
        objectifs = [{"hex": int(o["hexId"]), "valeur": int(o.get("value", 10)),
                      "description": str(o.get("description", ""))[:200],
                      "tours_requis": int(o.get("tours_requis", 0))}
                     for o in sc.objectives if "hexId" in o and str(o.get("camp") or camp).lower() == camp]
        briefings[camp] = {"mission": (sc.description or "")[:1200] if camp == camp_mission else "",
                           "scenario": sc.name, "objectifs": objectifs}
    return briefings


# Navigation secondaire : onglet du panneau inférieur et hauteur du panneau associés à chaque page principale
# (source de vérité unique, utilisée par `MainWindow.naviguer`).
ONGLET_BAS_PAR_ESPACE = {
    "situation": ("tableau", "normal"),        # situation courante : indicateurs de synthèse
    "planification": ("journal", "normal"),    # ordres et événements à mesure de la préparation
    "simulation": ("rejeu", "agrandi"),         # simulation = rejeu des tours passés
    "decision": ("tableau", "normal"),          # décision : indicateurs + panneau Aide à la décision
    "analyse": ("tableau", "reduit"),           # la page Analyse occupe l'espace ; onglet cohérent conservé
    "rapports": ("debriefing", "reduit"),       # la page Rapports occupe l'espace ; débriefing associé
}

# Espaces de travail (barre de navigation) : clé, icône, libellé, raccourci
ESPACES = [("situation", "◉", "Situation", "Alt+1"), ("planification", "☷", "Planification", "Alt+2"),
           ("simulation", "⟲", "Simulation", "Alt+3"), ("decision", "⚑", "Décision", "Alt+4"),
           ("analyse", "▦", "Analyse", "Alt+5"), ("rapports", "▤", "Rapports", "Alt+6")]
VUES = [("Arbitre — état réel", None), ("Bleu — état perçu", "blue"), ("Rouge — état perçu", "red")]
NOMS_CAMP = {"blue": "Bleu", "red": "Rouge"}
NOMS_TYPE = {"tank": "Blindé", "infantry": "Infanterie", "mech_infantry": "Infanterie mécanisée",
             "artillery": "Artillerie", "defense": "Défense sol-air", "observation": "Reconnaissance",
             "supply": "Soutien", "ew": "Guerre électronique", "fort": "Fortification", "air": "Aérien"}


class MainWindow(QMainWindow):
    def __init__(self, carte_path: Path | None = None):
        super().__init__()
        self.setWindowTitle("Wargame — Entraînement à la prise de décision")
        self.resize(1600, 950)
        self.setStyleSheet(style.QSS)
        self.carte: Carte | None = None
        self.partie: Partie | None = None
        self.serveur = None                 # ServeurArbitre en mode multi-postes (main.py --role arbitre)
        self.vue_camp: str | None = None
        self.unite_sel: str | None = None
        self._n_evts_sonorises = 0
        # CdC § 20 : authentification de l'arbitrage et journal d'audit des actions sensibles
        from wargame.config import CONFIG_DIR
        from wargame.securite import GestionnaireAcces, JournalAudit
        self.acces = GestionnaireAcces(CONFIG_DIR / "securite.json")
        self.audit = JournalAudit(OUTPUT_DIR / "audit_arbitre.jsonl")
        self._selection_combinee: list[str] = []
        self._cible_combinee: str | None = None
        self.panneau_combine: PanneauAttaqueCombinee | None = None
        self._analyse_dep = None            # dernière analyse Alpha/Bravo (aide à la décision)
        self._analyse_dep_unite: str | None = None
        self._analyse_dep_cible: int | None = None

        self.view = CarteView(self)
        self._moteur_3d_avertissement_donne = False
        self.vue3d, self.moteur_3d, self._moteur_3d_repli_cause = self._creer_vue_3d()
        self._pile_vues = QStackedWidget(self)
        self._pile_vues.addWidget(self.view)
        self._pile_vues.addWidget(self.vue3d)
        self.page_analyse = self._construire_page_analyse()
        self.page_rapports = self._construire_page_rapports()
        self._pile_vues.addWidget(self.page_analyse)
        self._pile_vues.addWidget(self.page_rapports)
        self.controles_carte = tbd.ControlesCarte(self.view)
        self.controles_carte.zoomPlus.connect(lambda: self.view.zoomer(1.25))
        self.controles_carte.zoomMoins.connect(lambda: self.view.zoomer(0.8))
        self.controles_carte.recentrer.connect(lambda: self.view.fit())
        self.controles_carte.calques.connect(self._ouvrir_calques)
        self.setCentralWidget(self._pile_vues)
        # alerte « délai de décision expiré » (solo) : couvre la zone de travail du décideur, jamais les commandes
        # d'arbitrage (barres d'outils, menus, panneaux)
        self.delais = GestionnaireDelais()
        self.overlay_delai = FullScreenAlertOverlay(self._pile_vues)
        self.overlay_delai.reconnue.connect(self._reconnaitre_expiration_solo)
        self.ecran_resultat = EcranResultat(self._pile_vues)
        self.ecran_resultat.reconnue.connect(self._reconnaitre_resultat_arbitre)
        self.ecran_resultat.voir_resultats.connect(self._voir_resultats_arbitre)
        self.notifications_arbitre: list[tuple[str, str]] = []
        self.hud = HexHud(self.view)
        self.audio = GestionnaireAudio(self, qsettings=qsettings_application())
        self.audio.camp_vue = self.vue_camp            # vue Arbitre au démarrage : règles de visibilité de la vue
        self._barre_commande()
        self._panneau_carte()
        self._panneau_details()
        self._panneau_suivi()
        self._menus()
        self.view.hexHovered.connect(self._on_hover)
        self.view.hexSelected.connect(self._on_select)
        self.view.hexRightClicked.connect(self._on_right)
        self.view.hexShiftClicked.connect(self._on_shift_click)
        self.statusBar().showMessage("Ouvrez une carte (Fichier › Ouvrir une carte).")
        self._disposition_initiale = self.saveState()
        path = carte_path or (OUTPUT_DIR / "carte_wargame.gpkg")
        if path.exists():
            self.open_carte(path)

    # ================================================================ construction
    def _barre_commande(self) -> None:
        """En-tête C4ISR (emblème, espaces de travail, statut, horloges) et barre de commandement."""
        # ---- rangée 1 : en-tête
        tb = QToolBar("En-tête", self)
        tb.setObjectName("entete")
        tb.setMovable(False)
        self.addToolBar(tb)
        from wargame.config import LOGO_PNG, NOM_SYSTEME, NOM_SYSTEME_AR, SOUS_TITRE
        emb = QLabel(objectName="embleme")
        if LOGO_PNG.exists():
            emb.setPixmap(QPixmap(str(LOGO_PNG)).scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            emb.setText("✪")
        titre = QLabel(f"<span style='font-size:15px; font-weight:800; letter-spacing:2px'>{NOM_SYSTEME.upper()}</span>"
                       f"<span style='font-size:14px; color:#C9A24B'>  {NOM_SYSTEME_AR}</span>",
                       objectName="titre_app")
        titre.setToolTip(f"{NOM_SYSTEME} — {SOUS_TITRE} (wargame géospatial, PFE EMP / CNEST, option SIAD)")
        tb.addWidget(emb)
        self._act_titre_app = tb.addWidget(titre)
        tb.addSeparator()
        self._barre_entete = tb
        self.nav_boutons: dict[str, QToolButton] = {}
        groupe = QButtonGroup(self)
        groupe.setExclusive(True)
        for cle, ic, lib, sc in ESPACES:
            b = QToolButton(objectName="nav")
            b.setText(f"{ic}  {lib}")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Espace de travail « {lib} » ({sc})")
            b.setShortcut(sc)
            b.clicked.connect(lambda _=False, k=cle: self.naviguer(k))
            groupe.addButton(b)
            tb.addWidget(b)
            self.nav_boutons[cle] = b
        self.nav_boutons["situation"].setChecked(True)
        self.espace = "situation"
        espace = QWidget()
        espace.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(espace)
        self.statut_sim = QLabel("● Aucune partie", objectName="statut_sim")
        self.phase_lbl = QLabel("—", objectName="pastille")
        self.horloge = QLabel("Aucune partie", objectName="horloge")
        self.horloge_reelle = QLabel("--:--:--", objectName="horloge_reelle")
        self.horloge_reelle.setToolTip("Heure locale du poste")
        for w in (self.statut_sim, self.phase_lbl, self.horloge):
            tb.addWidget(w)
        self.b_terminer = QPushButton("⏹ Terminer")
        self.b_terminer.setToolTip("Terminer la partie immédiatement (Arbitre)")
        self.b_terminer.setStyleSheet(
            "background:#7f1d1d;color:#fecaca;border:1px solid #ef4444;"
            "border-radius:6px;padding:5px 12px;font-weight:700;margin-left:8px;")
        self.b_terminer.clicked.connect(self._terminer_partie_arbitre)
        self.b_terminer.setEnabled(False)
        tb.addWidget(self.b_terminer)
        self.statusBar().addPermanentWidget(self.horloge_reelle)
        self._minuteur_horloge = QTimer(self)
        self._minuteur_horloge.timeout.connect(
            lambda: (self.horloge_reelle.setText("🕒 " + QTime.currentTime().toString("HH:mm:ss")),
                     self._tic_delai()))
        self._minuteur_horloge.start(1000)
        self.horloge_reelle.setText("🕒 " + QTime.currentTime().toString("HH:mm:ss"))
        self.delai_lbl = QLabel("", objectName="delai")
        self.delai_lbl.setToolTip("Délai de décision restant pour la phase d'ordres (CdC § 8)")
        # dans une barre d'outils, la visibilité se pilote par l'action associée (pas par le widget)
        self._act_delai = tb.addWidget(self.delai_lbl)
        self._act_delai.setVisible(False)
        from wargame.moteur.temps import MinuteurDecision, ParametresTemps
        self.params_temps = ParametresTemps()
        self.minuteur = MinuteurDecision(None)

        # ---- rangée 2 : barre de commandement (vue, IA, rapport de force, ROE, validation)
        self.addToolBarBreak()
        tb_sit = QToolBar("Commandement", self)
        tb_sit.setObjectName("situation")
        tb_sit.setMovable(False)
        self.addToolBar(tb_sit)
        self.vue = QComboBox()
        for label, key in VUES:
            self.vue.addItem(label, key)
        self.vue.currentIndexChanged.connect(lambda: self._set_vue(self.vue.currentData()))
        self.ia_rouge = QCheckBox("IA Force hostile")
        self.ia_rouge.setChecked(True)
        self._barre_situation = tb_sit
        self._acts_etiquettes = [tb_sit.addWidget(QLabel("VUE", objectName="etiquette"))]
        self.vue.setToolTip("Vue : Arbitre (état réel) ou état perçu d'un camp (brouillard de guerre)")
        tb_sit.addWidget(self.vue)
        tb_sit.addWidget(self.ia_rouge)
        tb_sit.addSeparator()
        self._acts_etiquettes.append(tb_sit.addWidget(QLabel("RAPPORT DE FORCE", objectName="etiquette")))
        bop = QWidget()
        lb = QHBoxLayout(bop)
        lb.setContentsMargins(0, 0, 0, 0)
        lb.setSpacing(6)
        lb.addWidget(QLabel("ANP", objectName="bop_bleu"))
        self.jauge_force = JaugeRapportForce()
        self.jauge_force.setMinimumWidth(130)
        self.jauge_force.setMaximumWidth(190)
        self.jauge_force.setToolTip("Rapport de force (potentiel de combat ANP / FH ; estimé en vue filtrée)")
        lb.addWidget(self.jauge_force)
        lb.addWidget(QLabel("FH", objectName="bop_rouge"))
        self.lbl_combat_pct = QLabel("50% — 50%", objectName="sous_titre")
        self.lbl_combat_pct.setToolTip("Pourcentage de combat en temps réel (qui mène l'engagement)")
        lb.addWidget(self.lbl_combat_pct)
        tb_sit.addWidget(bop)
        tb_sit.addSeparator()
        self._acts_etiquettes.append(tb_sit.addWidget(QLabel("POSTURE ROE", objectName="etiquette")))
        self.roe_box = QComboBox()
        for posture in PostureROE:
            self.roe_box.addItem(LIBELLES_ROE[posture], posture)
        self.roe_box.setCurrentIndex(list(PostureROE).index(PostureROE.ROE_2_RIPOSTE_GRADUEE))
        self.roe_box.setToolTip("Règles d'engagement (قواعد الاشتباك) du camp Bleu (ANP) :\n"
                                "ROE 1 — tir offensif interdit, riposte en légitime défense uniquement ;\n"
                                "ROE 2 — tir si la cible a franchi la LAD et IFF ≥ 80 %, sinon confirmation du "
                                "Commandement de Région Militaire ;\nROE 3 — feu libre sur tout contact hostile.")
        self.roe_box.currentIndexChanged.connect(lambda: self._changer_roe(self.roe_box.currentData()))
        tb_sit.addWidget(self.roe_box)
        espace2 = QWidget()
        espace2.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb_sit.addWidget(espace2)
        self.bouton = QPushButton("Phase suivante  ▶", objectName="primaire")
        # Raccourci Espace porté par la fenêtre : QAbstractButton.setText() efface le raccourci du bouton à
        # chaque changement de libellé (« VALIDER LES ORDRES » / « Phase suivante »), d'où un Espace inopérant.
        from PySide6.QtGui import QShortcut
        self.raccourci_phase = QShortcut(QKeySequence(Qt.Key_Space), self, activated=self._phase)
        self.raccourci_phase.setContext(Qt.WindowShortcut)
        self.bouton.setToolTip("Passer à la phase suivante (Espace)")
        self.bouton.clicked.connect(self._phase)
        self.bouton.setEnabled(False)
        self.b_auto = QToolButton(objectName="btn_auto")
        self.b_auto.setText("▶ Auto")
        self.b_auto.setCheckable(True)
        self.b_auto.setToolTip("Mode accéléré : enchaîne automatiquement les phases (CdC § 8). "
                               "Décoché : mode pas-à-pas (Espace).")
        self.b_auto.toggled.connect(self._basculer_auto)
        self.vitesse_auto = QComboBox()
        for lib, ms in (("×1", 2000), ("×2", 1000), ("×4", 500), ("×8", 250)):
            self.vitesse_auto.addItem(lib, ms)
        self.vitesse_auto.setToolTip("Vitesse du mode accéléré (une phase toutes les 2 s à ×1)")
        self.vitesse_auto.currentIndexChanged.connect(
            lambda: self._minuteur_auto.setInterval(self.vitesse_auto.currentData()))
        self._minuteur_auto = QTimer(self)
        self._minuteur_auto.setInterval(2000)
        self._minuteur_auto.timeout.connect(self._tic_auto)
        self._acts_etiquettes.append(tb_sit.addWidget(QLabel("TEMPS", objectName="etiquette")))
        tb_sit.addWidget(self.b_auto)
        tb_sit.addWidget(self.vitesse_auto)
        tb_sit.addWidget(self.bouton)
        # raccourcis de carte (les boutons sont posés sur la carte)
        for sc, fn in (("F", lambda: self.view.fit()), (QKeySequence.ZoomIn, lambda: self.view.zoomer(1.25)),
                       (QKeySequence.ZoomOut, lambda: self.view.zoomer(0.8))):
            act = QAction(self, shortcut=sc, triggered=fn)
            self.addAction(act)
        # compatibilité avec les tests existants et les anciens panneaux
        self.dock_partie = SimpleNamespace(vue=self.vue, bouton=self.bouton, horloge=self.horloge)

    def _dock(self, titre: str, nom: str, widget: QWidget, zone) -> QDockWidget:
        d = QDockWidget(titre, self)
        d.setObjectName(nom)
        d.setWidget(widget)
        # pas de DockWidgetFloatable : un double-clic sur le titre détachait le panneau en petite fenêtre native
        # posée sur la carte (fiches Alpha/Bravo comprimées) ; les panneaux restent déplaçables dans la fenêtre
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        self.addDockWidget(zone, d)
        return d

    def _panneau_carte(self) -> None:
        p = Panneau()
        self.mode_box = QComboBox()
        for key, (label, *_rest) in th.MODES.items():
            self.mode_box.addItem(label, key)
        self.mode_box.currentIndexChanged.connect(lambda: self._set_mode(self.mode_box.currentData()))
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.RichText)
        self.legend.setWordWrap(True)
        self.forces = tbd.PanneauForces()
        self.sec_forces = p.ajouter("Forces en présence", self.forces, ouverte=True)
        self.alertes = tbd.ListeAlertes()
        self.sec_alertes = p.ajouter("Alertes récentes", self.alertes, ouverte=True)
        self.arbre_orbat = QTreeWidget()
        self.arbre_orbat.setHeaderLabels(["Formation / bataillon", "Unités", "Potentiel"])
        self.arbre_orbat.setIndentation(12)
        self.arbre_orbat.setMinimumHeight(240)
        self.arbre_orbat.setRootIsDecorated(True)
        self.arbre_orbat.header().setStretchLastSection(False)
        self.arbre_orbat.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2):
            self.arbre_orbat.header().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.arbre_orbat.itemClicked.connect(
            lambda it, _c: self._choisir_unite(it.data(0, Qt.UserRole)) if it.data(0, Qt.UserRole) else None)
        self.sec_orbat = p.ajouter("Ordre de bataille", self.arbre_orbat, ouverte=False)
        self.sec_theme = p.ajouter("Thème et légende", colonne(self.mode_box, self.legend), ouverte=False)
        couches = QWidget()
        lc = QVBoxLayout(couches)
        lc.setContentsMargins(0, 0, 0, 0)
        self.layer_boxes = {}
        for key, label, on in (("grille", "Contours des hexagones", True), ("aretes", "Graphe de voisinage", False),
                               ("flux", "Axes routiers", False), ("ids", "Identifiants des cellules", False)):
            cb = QCheckBox(label)
            cb.setChecked(on)
            cb.toggled.connect(lambda v, k=key: self.view.show_layer(k, v) if self.carte else None)
            lc.addWidget(cb)
            self.layer_boxes[key] = cb
        self.cb_capteurs = QCheckBox("Portées capteurs / radars")
        self.cb_capteurs.setChecked(False)
        self.cb_capteurs.toggled.connect(lambda _v: self._maj_calque_capteurs())
        lc.addWidget(self.cb_capteurs)
        self.sec_couches = p.ajouter("Couches", couches, ouverte=False)
        # les blocs « Informations sur la carte » et « Aide rapide » ne polluent plus l'écran :
        # la première va dans Aide ▸ À propos de la carte, la seconde dans la barre d'état et les info-bulles.
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setObjectName("sous_titre")
        p.setMinimumWidth(330)
        self.dock_carte = self._dock("Situation tactique", "carte", p, Qt.LeftDockWidgetArea)
        # alias conservant les attributs utilisés par les tests existants
        self.legend_title = QLabel()

    def _panneau_details(self) -> None:
        p = Panneau()
        self.aide = AideDecisionWidget()
        self.aide.itineraireApplique.connect(self._appliquer_option_deplacement)
        self.sec_aide = p.ajouter("Aide à la décision", self.aide, ouverte=True)
        self.unite_box = QWidget()
        self.unite_lay = QVBoxLayout(self.unite_box)
        self.unite_lay.setContentsMargins(0, 0, 0, 0)
        self.unite_vide = QLabel("Aucune unité sélectionnée.", objectName="sous_titre")
        self.unite_lay.addWidget(self.unite_vide)
        self.sec_unite = p.ajouter("Unité sélectionnée", self.unite_box, ouverte=True)
        self.fiche = _table(len(FICHE), ["Attribut", "Valeur"])
        for i, (_, label, _, _) in enumerate(FICHE):
            self.fiche.setItem(i, 0, QTableWidgetItem(label))
        self.sec_cellule = p.ajouter("Cellule", self.fiche, ouverte=False)
        self.liste_unites = QListWidget()
        self.liste_unites.setMinimumHeight(220)
        self.liste_unites.itemClicked.connect(lambda it: self._choisir_unite(it.data(Qt.UserRole)))
        self.sec_liste_unites = p.ajouter("Unités du camp", self.liste_unites, ouverte=False)
        p.setMinimumWidth(370)
        self.dock_details = self._dock("Aide à la décision", "details", p, Qt.RightDockWidgetArea)
        self.aide.decisionValidee.connect(self._valider_decision)

    def _panneau_suivi(self) -> None:
        tabs = QTabWidget()
        # Journal
        jw = QWidget()
        jl = QVBoxLayout(jw)
        filtre = QHBoxLayout()
        self.filtre_journal = QComboBox()
        self.filtre_journal.addItem("Tous les événements", None)
        for t in TypeEvt:
            self.filtre_journal.addItem(t.value.capitalize(), t)
        self.filtre_journal.currentIndexChanged.connect(lambda: self._remplir_journal())
        filtre.addWidget(QLabel("Afficher :"))
        filtre.addWidget(self.filtre_journal)
        filtre.addStretch(1)
        jl.addLayout(filtre)
        self.journal = QListWidget(objectName="console")
        self.journal.setAlternatingRowColors(False)
        self.journal.setItemDelegate(DelegueHtml(self.journal))
        self.journal.setUniformItemSizes(True)
        jl.addWidget(self.journal)
        tabs.addTab(self._construire_tableau_bord(), "Tableau de bord")
        tabs.addTab(jw, "Journal")
        # Rejeu
        rw = QWidget()
        rl = QVBoxLayout(rw)
        self.rejeu_titre = QLabel("Rejeu : —", objectName="horloge")
        self.curseur = QSlider(Qt.Horizontal)
        self.curseur.valueChanged.connect(self._rejouer)
        retour = QPushButton("Revenir au présent")
        retour.clicked.connect(lambda: self.curseur.setValue(self.curseur.maximum()))
        self.b_lecture = QPushButton("▶ Lecture")
        self.b_lecture.setCheckable(True)
        self.b_lecture.setToolTip("Lecture du rejeu (pause en recliquant) — CdC § 14")
        self.b_lecture.toggled.connect(self._basculer_lecture_rejeu)
        self.vitesse_rejeu = QComboBox()
        for lib, ms in (("×0,5", 2000), ("×1", 1000), ("×2", 500), ("×4", 250)):
            self.vitesse_rejeu.addItem(lib, ms)
        self.vitesse_rejeu.setCurrentIndex(1)
        self.vitesse_rejeu.setToolTip("Lecture ralentie ou accélérée (un instantané par seconde à ×1)")
        self.vitesse_rejeu.currentIndexChanged.connect(
            lambda: self._minuteur_rejeu.setInterval(self.vitesse_rejeu.currentData()))
        self._minuteur_rejeu = QTimer(self)
        self._minuteur_rejeu.setInterval(1000)
        self._minuteur_rejeu.timeout.connect(self._tic_rejeu)
        self.cb_verite = QCheckBox("Superposer Vérité Terrain (Arbitre)")
        self.cb_verite.setToolTip("Au rejeu, superpose en rouge translucide la position réelle des unités ennemies "
                                  "à la situation perçue sous brouillard (vue Bleu ou Rouge) : révèle les surprises tactiques.")
        self.cb_verite.toggled.connect(self._basculer_verite)
        self.rejeu_ecart = QLabel("", objectName="sous_titre")
        self.rejeu_ecart.setWordWrap(True)
        rl.addWidget(self.rejeu_titre)
        rl.addWidget(self.curseur)
        h = QHBoxLayout()
        h.addWidget(self.b_lecture)
        h.addWidget(self.vitesse_rejeu)
        h.addWidget(retour)
        h.addSpacing(16)
        h.addWidget(self.cb_verite)
        h.addStretch(1)
        rl.addLayout(h)
        rl.addWidget(self.rejeu_ecart)
        self.frise = tbd.FriseChronologique()
        self.frise.instantaneChoisi.connect(self.curseur.setValue)
        rl.addWidget(self.frise)
        rl.addStretch(1)
        tabs.addTab(rw, "Rejeu")
        self.dock_rejeu = SimpleNamespace(curseur=self.curseur, titre=self.rejeu_titre)
        # Débriefing
        bw = QWidget()
        self.onglet_debrief = bw
        bl = QVBoxLayout(bw)
        # résultat de mission (sans attribuer de victoire en cours de partie), puis bilan structuré en sections
        self.debrief_mission = QLabel("", objectName="sous_titre")
        self.debrief_mission.setWordWrap(True)
        self.debrief_mission.setTextFormat(Qt.RichText)
        bl.addWidget(self.debrief_mission)
        self.debrief = _table(0, ["Indicateur", "Bleu", "Rouge", "Période"])
        self._lignes_debrief = construire_debrief(self.debrief)
        exp = QPushButton("Exporter le journal… (rapport REX HTML / JSON)")
        exp.setToolTip("Rapport de retour d'expérience (After Action Review) HTML imprimable, ou journal brut JSON.")
        exp.clicked.connect(self._exporter_journal)
        bl.addWidget(self.debrief)
        h2 = QHBoxLayout()
        h2.addWidget(exp)
        h2.addStretch(1)
        bl.addLayout(h2)
        tabs.addTab(bw, "Débriefing")
        self.onglets_suivi = tabs
        self.dock_suivi = self._dock("Suivi de la partie", "suivi", tabs, Qt.BottomDockWidgetArea)
        # Panneau « style VS Code » : onglets dans l'en-tête, — / □ / ✕, Ctrl+J
        self.panneau_bas = ControleurPanneauBas(self, self.dock_suivi, tabs)
        self.setDockOptions(QMainWindow.AnimatedDocks | QMainWindow.AllowTabbedDocks | QMainWindow.AllowNestedDocks)
        self.setCorner(Qt.BottomLeftCorner, Qt.BottomDockWidgetArea)     # panneau bas sur toute la largeur
        self.setCorner(Qt.BottomRightCorner, Qt.BottomDockWidgetArea)
        self.resizeDocks([self.dock_suivi], [200], Qt.Vertical)

    # ---------------------------------------------------------------- barres adaptatives
    @staticmethod
    def _largeur_requise(tb: QToolBar) -> int:
        """Largeur nécessaire pour afficher tous les éléments VISIBLES de la barre sans débordement."""
        largeurs = [tb.widgetForAction(a).sizeHint().width() if tb.widgetForAction(a) is not None else 8
                    for a in tb.actions() if a.isVisible()]
        m = tb.contentsMargins()
        poignee = tb.style().pixelMetric(tb.style().PixelMetric.PM_ToolBarHandleExtent)
        return sum(max(0, l) for l in largeurs) + tb.layout().spacing() * max(0, len(largeurs) - 1)             + m.left() + m.right() + poignee

    def _appliquer_niveau_barres(self, entete: int, situation: int) -> None:
        compact = entete >= 1
        self._act_titre_app.setVisible(not compact)
        if compact != getattr(self, "_statut_compact", False):
            self._statut_compact = compact
            if self.partie:
                p = self.partie
                tour_txt = f"Tour {min(p.tour, p.tour_max)}/{p.tour_max}"
                self.statut_sim.setText(tour_txt if compact else
                                        f"● {'Terminée' if p.terminee() else 'En cours'} · {tour_txt}")
        for cle, ic, lib, sc in ESPACES:
            # 0-1 : icône + libellé ; 2 : libellé seul (les mots restent lisibles) ; 3 : icône seule + info-bulle
            bouton = self.nav_boutons[cle]
            texte = ic if entete >= 3 else lib if entete == 2 else f"{ic}  {lib}"
            if bouton.text() != texte:
                bouton.setText(texte)
                bouton.setShortcut(sc)          # setText() efface le raccourci d'un QAbstractButton (Alt+1…6)
        for act in self._acts_etiquettes:
            act.setVisible(situation < 1)

    def _adapter_barres(self) -> None:
        """Barres de commande adaptées à la largeur : on retire d'abord le décoratif et le redondant (titre texte,
        étiquettes, préfixe d'état), puis les libellés de navigation (icônes + info-bulles). Les actions principales
        (horloge, Terminer, chrono, Valider les ordres) ne passent jamais dans le menu de débordement.
        Niveaux de l'en-tête : 1 titre texte masqué + statut abrégé ; 2 libellés sans icône ; 3 icônes seules."""
        if not hasattr(self, "_barre_entete"):
            return
        largeur = self.width()
        niv_e = niv_s = 0
        self._appliquer_niveau_barres(niv_e, niv_s)
        while niv_e < 3 and self._largeur_requise(self._barre_entete) > largeur:
            niv_e += 1
            self._appliquer_niveau_barres(niv_e, niv_s)
        if self._largeur_requise(self._barre_situation) > largeur:
            niv_s = 1
            self._appliquer_niveau_barres(niv_e, niv_s)
        self._niveaux_barres = (niv_e, niv_s)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._adapter_barres()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if not getattr(self, "_panneau_bas_dimensionne", False):
            # au premier affichage (fenêtre maximisée) : panneau de suivi à ~26 % de la hauteur, pour laisser la
            # carte et le panneau d'aide à la décision lisibles ; Ctrl+J / □ restent disponibles
            self._panneau_bas_dimensionne = True
            QTimer.singleShot(0, lambda: self.resizeDocks([self.dock_suivi], [max(180, int(self.height() * 0.26))],
                                                          Qt.Vertical))

    def _menus(self) -> None:
        m = self.menuBar().addMenu("&Fichier")
        m.addAction(QAction("Ouvrir une carte…", self, shortcut=QKeySequence.Open, triggered=self._ask_carte))
        m.addAction(QAction("Ouvrir un scénario…", self, shortcut="Ctrl+Shift+O", triggered=self._ask_scenario))
        m.addAction(QAction("Enregistrer le scénario sous…", self, shortcut="Ctrl+S", triggered=self._enregistrer_scenario))
        m.addSeparator()
        m.addAction(QAction("Quitter", self, shortcut=QKeySequence.Quit, triggered=self.close))
        a = self.menuBar().addMenu("&Affichage")
        # Son : voix, alertes du chronomètre et volumes (réglages conservés par QSettings)
        self.actions_son = ajouter_menu_son(self, a, self.audio)
        self.act_voix = self.actions_son["voix"]       # nom conservé (compatibilité)
        for d, sc in ((self.dock_carte, "Ctrl+1"), (self.dock_details, "Ctrl+2"), (self.dock_suivi, "Ctrl+3")):
            act = d.toggleViewAction()
            act.setShortcut(sc)
            a.addAction(act)
        a.addSeparator()
        a.addAction(QAction("Mode carte seule", self, shortcut="Ctrl+0", triggered=self._carte_seule))
        a.addAction(QAction("Réinitialiser la disposition", self, triggered=lambda: self.restoreState(self._disposition_initiale)))
        a.addSeparator()
        libelle_3d = "Relief 3D" if self.moteur_3d == "quick3d" else "Relief pseudo-3D"
        self.act_3d = QAction(libelle_3d, self, checkable=True, shortcut="Ctrl+Shift+3")
        self.act_3d.toggled.connect(self._basculer_relief_3d)
        a.addAction(self.act_3d)
        a.addSeparator()
        self.act_lang = QAction("Langue : Français / العربية (RTL)", self, triggered=self._basculer_langue)
        a.addAction(self.act_lang)

        arb = self.menuBar().addMenu("&Arbitrage")
        arb.addAction(QAction("Neutraliser l'unité sélectionnée", self, triggered=self._arbitre_detruire))
        arb.addAction(QAction("Réapprovisionner l'unité sélectionnée (100% Mun/Carb)", self, triggered=self._arbitre_ravitailler))
        arb.addAction(QAction("Repositionner l'unité sur la cellule sélectionnée", self, triggered=self._arbitre_teleporter))
        arb.addSeparator()
        self.act_menace = QAction("Afficher la carte de menace (Threat Heatmap)", self, checkable=True, triggered=self._toggle_menace)
        arb.addAction(self.act_menace)
        arb.addSeparator()
        arb.addAction(QAction("Registre des délais de décision (expirations, forfait)…", self,
                              triggered=self._ouvrir_registre_delais))
        arb.addAction(QAction("Résultats du combat (fin de partie par forfait)…", self,
                              triggered=self._voir_resultats_arbitre))
        arb.addSeparator()
        arb.addAction(QAction("Déclencher un événement du scénario…", self, triggered=self._arbitre_evenement))
        arb.addAction(QAction("⏹ Terminer la partie immédiatement", self, triggered=self._terminer_partie_arbitre))
        arb.addSeparator()
        arb.addAction(QAction("Définir le mot de passe de l'arbitre…", self, triggered=self._definir_mot_de_passe))
        arb.addAction(QAction("Verrouiller l'arbitrage", self, shortcut="Ctrl+L", triggered=self._verrouiller_arbitrage))

        h = self.menuBar().addMenu("&Aide")
        h.addAction(QAction("À propos de la carte…", self, triggered=self._apropos_carte))
        self.rappel_raccourcis = QLabel(
            "Clic G : sélection  ·  Clic D : mouvement  ·  Ctrl+Clic D : attaque / tir ciblé  ·  Espace : phase suivante",
            objectName="sous_titre")
        self.statusBar().addPermanentWidget(self.rappel_raccourcis)
        # Ctrl+J : afficher / masquer le panneau inférieur ; rappel cliquable dans la barre d'état
        self.act_panneau_bas = QAction("Panneau de suivi (afficher / masquer)", self, shortcut="Ctrl+J",
                                       triggered=self.panneau_bas.basculer_visibilite)
        self.act_panneau_bas.setShortcutContext(Qt.ApplicationShortcut)
        self.addAction(self.act_panneau_bas)
        a.insertAction(a.actions()[3], self.act_panneau_bas)
        self.btn_suivi = QToolButton(objectName="btn_suivi")
        self.btn_suivi.setAutoRaise(True)
        self.btn_suivi.setCursor(Qt.PointingHandCursor)
        self.btn_suivi.clicked.connect(self.panneau_bas.basculer_visibilite)
        self.statusBar().addPermanentWidget(self.btn_suivi)
        self.dock_suivi.visibilityChanged.connect(lambda _v: self._maj_btn_suivi())
        self.panneau_bas.etatChange.connect(lambda _e: self._maj_btn_suivi())
        self._maj_btn_suivi()

    def _enregistrer_scenario(self) -> None:
        """Exporte la situation courante en scénario rechargeable (même format que `Scenario.load`) : on
        repart du fichier source (doctrine, ORBAT, temps, événements, objectifs…) et on n'y remplace que
        les unités (position, état, matériel), la posture ROE, l'heure de départ et les tours restants."""
        if not self.partie or not self._acces_donnees_reelles("enregistrer_scenario", "Enregistrement du scénario"):
            return
        f, _ = QFileDialog.getSaveFileName(self, "Enregistrer le scénario", str(SCENARIO_DIR / "scenario_sauvegarde.json"), "JSON (*.json)")
        if not f:
            return
        self.sauvegarder_scenario(Path(f))
        self.statusBar().showMessage(f"Scénario sauvegardé dans {Path(f).name}", 5000)

    def sauvegarder_scenario(self, chemin: Path) -> None:
        if not self.partie:
            return
        _sauver_scenario(
            self.partie, chemin,
            source=getattr(self, "chemin_scenario", None),
            source_unites=getattr(self, "_source_unites", None),
            nom_scenario=getattr(self, "nom_scenario", "Scénario"),
        )

    def _acces_donnees_reelles(self, action: str, libelle: str) -> bool:
        """Contrôle des sorties contenant la vérité terrain (exports REX / JSON, scénario, superposition) : en vue
        Arbitre, déjà autorisée par `_set_vue` ; en vue filtrée (Bleu / Rouge), même contrôle que le passage en
        vue Arbitre. Le refus est vérifié AVANT tout dialogue de fichier : rien n'est créé ni écrasé."""
        if self.vue_camp is None or self._autoriser("voir_etat_reel", operation=action):
            return True
        self.statusBar().showMessage(f"{libelle} refusé : contient l'état réel, réservé à l'Arbitre "
                                     f"(vue actuelle : {NOMS_CAMP.get(self.vue_camp, self.vue_camp)}).", 8000)
        return False

    def _autoriser(self, action: str, **details) -> bool:
        """Contrôle d'accès des actions d'arbitrage (CdC § 20) : mot de passe si configuré, audit systématique."""
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        if self.acces.autorise():
            self.audit.consigner("arbitre", action, "autorisé" if self.acces.configure
                                 else "autorisé (protection non configurée)", **details)
            return True
        if self.acces.bloque() > 0:
            self.statusBar().showMessage(f"Arbitrage verrouillé : trop d'échecs, réessayez dans "
                                         f"{self.acces.bloque():.0f} s.", 6000)
            self.audit.consigner("arbitre", action, "refusé (blocage)", **details)
            return False
        mdp, ok = QInputDialog.getText(self, "Authentification de l'arbitre",
                                       "Mot de passe de l'arbitre :", QLineEdit.Password)
        if ok and self.acces.deverrouiller(mdp):
            self.audit.consigner("arbitre", action, "autorisé (authentifié)", **details)
            return True
        self.audit.consigner("arbitre", action, "refusé (authentification)", **details)
        self.statusBar().showMessage("Accès arbitre refusé.", 6000)
        return False

    def _definir_mot_de_passe(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        actuel = None
        if self.acces.configure:
            actuel, ok = QInputDialog.getText(self, "Mot de passe de l'arbitre", "Mot de passe actuel :",
                                              QLineEdit.Password)
            if not ok:
                return
        nouveau, ok = QInputDialog.getText(self, "Mot de passe de l'arbitre",
                                           "Nouveau mot de passe (8 caractères minimum) :", QLineEdit.Password)
        if not ok:
            return
        confirmation, ok = QInputDialog.getText(self, "Mot de passe de l'arbitre", "Confirmer le mot de passe :",
                                                QLineEdit.Password)
        if not ok or confirmation != nouveau:
            QMessageBox.warning(self, "Mot de passe", "Les deux saisies ne correspondent pas.")
            return
        try:
            self.acces.definir_mot_de_passe(nouveau, actuel)
        except (ValueError, PermissionError) as exc:
            self.audit.consigner("arbitre", "administrer_securite", f"refusé ({exc})")
            QMessageBox.warning(self, "Mot de passe", str(exc))
            return
        self.audit.consigner("arbitre", "administrer_securite", "mot de passe défini")
        self.statusBar().showMessage("Mot de passe de l'arbitre enregistré (empreinte PBKDF2 salée).", 6000)

    def _verrouiller_arbitrage(self) -> None:
        self.acces.verrouiller()
        self.audit.consigner("arbitre", "administrer_securite", "session d'arbitrage verrouillée")
        if self.vue_camp is None and self.acces.configure:
            self.vue.setCurrentIndex(1)                     # retour à une vue de camp
        self.statusBar().showMessage("Arbitrage verrouillé.", 5000)

    def _arbitre_detruire(self) -> None:
        if not self.partie or not self.unite_sel:
            return
        if not self._autoriser("modifier_etat", operation="neutraliser", unite=self.unite_sel):
            return
        if self.partie.arbitre_detruire_unite(self.unite_sel):
            self._rafraichir()
            self.statusBar().showMessage(f"Arbitre : unité {self.unite_sel} neutralisée.", 4000)

    def _arbitre_ravitailler(self) -> None:
        if not self.partie or not self.unite_sel:
            return
        if not self._autoriser("modifier_etat", operation="ravitailler", unite=self.unite_sel):
            return
        if self.partie.arbitre_ravitailler_unite(self.unite_sel):
            self._rafraichir()
            self.statusBar().showMessage(f"Arbitre : unité {self.unite_sel} réapprovisionnée.", 4000)

    def _arbitre_teleporter(self) -> None:
        if not self.partie or not self.unite_sel or self.view.selected is None:
            self.statusBar().showMessage("Arbitre : sélectionnez d'abord une unité, puis cliquez sur la cellule de destination.", 4000)
            return
        if not self._autoriser("modifier_etat", operation="repositionner", unite=self.unite_sel,
                               cellule=self.view.selected):
            return
        if self.partie.arbitre_deplacer_unite(self.unite_sel, self.view.selected):
            self._rafraichir()
            self.statusBar().showMessage(f"Arbitre : unité {self.unite_sel} repositionnée en {self.view.selected}.", 4000)

    def _donner_ordre_veille(self, uid: str) -> None:
        """Bascule la posture Overwatch d'une unité : si déjà en veille, annule ; sinon donne l'ordre.

        Porté de la posture « Stand & Shoot » / Overwatch du prototype C++ (WarGameQt).
        Efficacité réduite (×0.7 sur la VPC) car tir d'opportunité non préparé.
        """
        if not self.partie or self.partie.phase != Phase.ORDRES:
            return
        ordre_actuel = self.partie.ordres.get(uid)
        if ordre_actuel is not None and ordre_actuel.type == "veille":
            # Annulation de la veille : suppression de l'ordre
            self.partie.ordres.pop(uid, None)
            self.statusBar().showMessage(f"Posture Overwatch annulée pour {uid}.", 4000)
        else:
            self.partie.donner_ordre(Ordre(uid, "veille", None))
            self.statusBar().showMessage(
                f"Unité {uid} en posture OVERWATCH — tir d'opportunité actif.", 4000)
        self._maj_unite()
        self._remplir_journal()

    def _toggle_menace(self, actif: bool) -> None:
        if not self.partie or not self.carte:
            return
        if not actif:
            self.view.set_overlay({})
            return
        camp_ennemi = Camp.ROUGE if self.vue_camp == "blue" else Camp.BLEU
        if self.vue_camp is None:
            menace = calculer_carte_menace(self.partie.vivantes(), self.partie.graphe, camp_ennemi)   # Arbitre : réel
        else:
            # vue filtrée : menace projetée par les seuls contacts du camp (brouillard de guerre respecté)
            menace = carte_menace_estimee(pistes_du_camp(self.partie, Camp(self.vue_camp)), self.partie.graphe)
        overlay = {}
        for hid, val in menace.items():
            if val > 0:
                alpha = min(180, int(30 + val * 15))
                overlay[hid] = QColor(220, 40, 40, alpha)
        self.view.set_overlay(overlay)
        self.statusBar().showMessage(f"Carte de menace projetée par le camp {camp_ennemi.value} activée.", 4000)

    def _basculer_langue(self) -> None:
        from wargame.ui import i18n
        nouvelle = "ar" if i18n.LANGUE_COURANTE == "fr" else "fr"
        i18n.definir_langue(nouvelle)
        self.setWindowTitle(i18n.t("titre_fenetre"))
        self.act_lang.setText("Langue : العربية (RTL)" if nouvelle == "ar" else "Langue : Français (LTR)")
        self.statusBar().showMessage(
            "Sens d'affichage RTL activé (العربية)" if nouvelle == "ar" else "Sens d'affichage LTR activé (Français)",
            4000
        )
        self._rafraichir()

    def _maj_btn_suivi(self) -> None:
        visible = not self.dock_suivi.isHidden()
        etat = {"reduit": "réduit", "agrandi": "agrandi"}.get(self.panneau_bas.etat, "ouvert") if visible else "masqué"
        self.btn_suivi.setText(f"⌸ Suivi (Ctrl+J) · {etat}")
        self.btn_suivi.setProperty("actif", "true" if visible else "false")
        self.btn_suivi.style().unpolish(self.btn_suivi)
        self.btn_suivi.style().polish(self.btn_suivi)
        self.btn_suivi.setToolTip("Masquer le panneau Journal / Rejeu / Débriefing" if visible
                                  else "Rouvrir le panneau Journal / Rejeu / Débriefing")

    def _carte_seule(self) -> None:
        visible = not any(d.isVisible() for d in (self.dock_carte, self.dock_details, self.dock_suivi))
        for d in (self.dock_carte, self.dock_details, self.dock_suivi):
            d.setVisible(visible)

    def _apropos_carte(self) -> None:
        if not self.carte:
            QMessageBox.information(self, "À propos de la carte", "Aucune carte chargée.")
            return
        QMessageBox.information(self, "À propos de la carte", self.info.text())

    # ================================================================ fichiers
    def _ask_carte(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Ouvrir une carte", str(OUTPUT_DIR), "GeoPackage (*.gpkg)")
        if p:
            self.open_carte(Path(p))

    def _ask_scenario(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Ouvrir un scénario", str(SCENARIO_DIR), "Scénario (*.json)")
        if p:
            self.open_scenario(Path(p))

    def open_carte(self, path: Path) -> bool:
        try:
            self.carte = Carte.load(path)
        except Exception as exc:
            QMessageBox.critical(self, "Carte illisible", str(exc))
            return False
        self.view.set_carte(self.carte)
        for k, cb in self.layer_boxes.items():
            self.view.show_layer(k, cb.isChecked())
        self._set_mode(self.mode_box.currentData())
        side = math.sqrt(self.carte.hex.geometry.iloc[0].area / (1.5 * math.sqrt(3)))
        self.info.setText(f"<b>{path.name}</b><br>{len(self.carte.hex)} cellules<br>côté a = {side:,.0f} m"
                          f"<br>{len(self.carte.edges)} arêtes de voisinage<br>SCR : {self.carte.hex.crs.to_string()}"
                          .replace(",", " "))
        self.statusBar().showMessage(f"Carte chargée : {path.name}", 5000)
        if self._pile_vues.currentWidget() is self.vue3d:
            self._maj_relief_3d()
        return True

    def open_scenario(self, path: Path) -> int:
        if not self.carte:
            QMessageBox.warning(self, "Scénario", "Ouvrez d'abord une carte.")
            return 0
        sc = Scenario.load(path)
        self.chemin_scenario = Path(path)
        self._source_unites = {f"{u['side']}{k}": u for k, u in enumerate(sc.units)}
        unites = {}
        for k, u in enumerate(sc.units):
            if int(u["hexId"]) not in self.carte.by_id:
                continue
            uid = f"{u['side']}{k}"
            unites[uid] = Unite(uid, u["name"] or uid, Camp(u["side"]), u["type"], int(u["hexId"]),
                                stats={"Santé": 100, "Morale": 100, "Munitions": 100, "Carburant": 100} | dict(u["stats"]))
            if u.get("sous_systemes") and unites[uid].motorisee:
                unites[uid].sous_systemes.update({k2: float(v) for k2, v in u["sous_systemes"].items()})
        # Matériels réels (catalogue sourcé) : capacités physiques converties dans le moteur
        from wargame.moteur.materiels import appliquer_materiel, charger_catalogue, pas_km_de_graphe
        graphe = Graphe(self.carte.hex, self.carte.edges)
        from wargame.moteur.temps import MinuteurDecision, ParametresTemps
        params_temps = ParametresTemps.depuis_dict(sc.temps)
        catalogue = charger_catalogue()
        pas_km = pas_km_de_graphe(graphe)
        for k, u in enumerate(sc.units):
            uid = f"{u['side']}{k}"
            if uid in unites and u.get("materiel") in catalogue:
                appliquer_materiel(unites[uid], catalogue[u["materiel"]], pas_km, params_temps.minutes_par_tour)
        self.catalogue_materiels = catalogue
        from wargame.moteur.orbat import charger_orbat, verifier
        self.orbat = charger_orbat(sc.orbat)
        self._erreurs_orbat = verifier(self.orbat, list(unites.values())) if self.orbat else []
        obj = [o for o in sc.objectives if "hexId" in o]
        objectifs = {int(o["hexId"]): int(o.get("value", 10)) for o in obj}
        tours_requis = {int(o["hexId"]): int(o.get("tours_requis", 0)) for o in obj}
        camp_objectif = {int(o["hexId"]): str(o["camp"]) for o in obj if o.get("camp")}
        self.partie = Partie(graphe, unites, tour_max=sc.turn_limit,
                             objectifs=objectifs, tours_requis=tours_requis, camp_objectif=camp_objectif,
                             minutes_par_tour=params_temps.minutes_par_tour,
                             heure_debut_min=params_temps.heure_debut_min)
        from wargame.moteur.evenements import charger_evenements
        self.partie.evenements_scenario = charger_evenements(sc.evenements)
        from wargame.moteur.pedagogie import charger_objectifs
        self.partie.objectifs_pedagogiques = charger_objectifs(sc.objectifs_pedagogiques)
        self.params_temps = params_temps
        self.minuteur = MinuteurDecision(params_temps.delai_decision_s)
        self.minuteur.demarrer()
        self.delais = GestionnaireDelais()             # demandes de décision de cette partie (solo)
        self.overlay_delai.masquer()
        self.ecran_resultat.masquer()
        self._appliquer_doctrine(sc.doctrine)
        from wargame.moteur.journal import TypeEvt as _T
        from wargame.securite import empreinte_fichier
        empreinte = empreinte_fichier(path)
        self.partie._log(_T.SYSTEME, None, f"Scénario chargé : {sc.name} (SHA-256 {empreinte[:16]}…)",
                         visibilite="arbitre", scenario=str(Path(path).name), empreinte_sha256=empreinte)
        self.empreinte_scenario = empreinte
        if not self.acces.configure:
            self.statusBar().showMessage("Sécurité : aucun mot de passe arbitre défini (Arbitrage ▸ Définir le "
                                         "mot de passe) — l'arbitrage n'est pas protégé.", 8000)
        self.partie.evaluer_evenements()          # événements planifiés au tour 1
        self._n_evts_sonorises = 0
        self.bouton.setEnabled(True)
        self.b_terminer.setEnabled(True)
        self.setWindowTitle(f"Al Qarar — {sc.name}")
        self.nom_scenario = sc.name
        self.partie.parametres_cda = dict(sc.cda)
        self.mission_scenario = sc.description or " · ".join(
            o.get("description", "") for o in sc.objectives if o.get("description")) or sc.name
        self.partie.briefings = briefings_par_camp(path, sc)
        self._rafraichir()
        if self.serveur is not None:
            self.serveur.changer_partie(self.partie)
        if not unites:
            QMessageBox.warning(self, "Scénario", f"Le scénario « {sc.name} » ne place aucune unité sur cette "
                                "carte : aucune partie ne peut être jouée.")
        self.statusBar().showMessage(f"Scénario « {sc.name} » : {len(unites)} unités placées sur {len(sc.units)}.", 8000)
        # lisibilité : ouvrir sur la zone d'opérations (unités) plutôt que sur toute la carte ; F = carte entière
        zone = [u.hex_id for u in unites.values()] if isinstance(unites, dict) else [u.hex_id for u in unites]
        QTimer.singleShot(0, lambda z=zone: self.view.cadrer_sur(z))
        return len(unites)

    # ================================================================ partie
    def _rafraichir(self) -> None:
        p = self.partie
        if not p:
            return
        if self.vue_camp is None:
            vis, contacts, vues = {u.id for u in p.unites.values()}, {}, None
        else:
            etat = p.percu[Camp(self.vue_camp)]
            vis = {u.id for u in p.unites.values() if u.camp.value == self.vue_camp}
            contacts = dict(etat.contacts)
            # FOW 3-états : visible / récemment vue / inconnue
            fow = etats_fow(etat, p.tour)
            vues    = {hid for hid, s in fow.items() if s == "visible"}
            recentes = {hid for hid, s in fow.items() if s == "recente"}
        self.view.draw_units(p.unites.values(), vis, contacts)
        self.view.set_fog(vues, recentes if self.vue_camp is not None else None)
        self._maj_calque_capteurs()
        nouveaux = p.journal.evenements[self._n_evts_sonorises:]
        self._n_evts_sonorises = len(p.journal.evenements)
        self.audio.sur_evenements(nouveaux, p)
        self._animer_tirs(nouveaux, p)
        if self._pile_vues.currentWidget() is self.vue3d:
            self._maj_relief_3d()
        self.horloge.setText(f"⏱ {p.heure}")
        self.horloge.setToolTip(f"Tour {p.tour:02d}/{p.tour_max:02d} — heure de manœuvre {p.heure}")
        self._maj_rapport_force()
        objet, texte = ETATS_PHASE.get(p.phase, ("pastille", p.phase.value))
        if p.terminee():                    # fin de partie : ne plus annoncer une phase d'ordres
            objet, texte = "pastille_alerte", "PARTIE TERMINÉE"
        self.phase_lbl.setText(texte)
        self.phase_lbl.setObjectName(objet)
        self.phase_lbl.style().unpolish(self.phase_lbl)
        self.phase_lbl.style().polish(self.phase_lbl)
        if self.serveur is not None:
            self.bouton.setText("FORCER LA RÉSOLUTION DU TOUR")
            self.bouton.setObjectName("valider")
        elif p.phase == Phase.ORDRES:
            self.bouton.setText("VALIDER LES ORDRES")
            self.bouton.setObjectName("valider")
        else:
            self.bouton.setText("Phase suivante  ▶")
            self.bouton.setObjectName("primaire")
        self.bouton.style().unpolish(self.bouton)
        self.bouton.style().polish(self.bouton)
        self._remplir_unites()
        self._remplir_journal()
        self._maj_debrief()
        self._maj_unite()
        self._maj_tableau_bord()

    def _maj_calque_capteurs(self) -> None:
        """Calque SIG « Portées capteurs / radars » : halo semi-transparent respectant le brouillard
        de guerre — une vue filtrée (Bleu/Rouge) ne voit jamais le halo des plateformes ennemies, car
        leur position et leur type sont une information classifiée que le client ne doit pas détenir.

        Inclut également le dessin des cônes d'azimut des radars sol-air (unités « defense »),
        dont l'orientation tourne de 60° par tour (rotation radar simulée — porté de WarGameQt C++).
        """
        if not self.carte:
            return
        if not self.partie or not self.cb_capteurs.isChecked():
            self.view.clear_capteurs()
            self.view.clear_cone_radar()
            return
        unites = list(self.partie.unites.values())
        terrain = self.partie.terrain
        if self.vue_camp is None:
            halo_bleu = halos_camp(unites, terrain, Camp.BLEU)
            halo_rouge = halos_camp(unites, terrain, Camp.ROUGE)
        elif self.vue_camp == Camp.BLEU.value:
            halo_bleu, halo_rouge = halos_camp(unites, terrain, Camp.BLEU), {}
        else:
            halo_bleu, halo_rouge = {}, halos_camp(unites, terrain, Camp.ROUGE)
        self.view.set_capteurs(halo_bleu, halo_rouge)

        # ---- Cônes radar sectoriel --------------------------------------------------
        unites_def = []
        for u in unites:
            if u.type != "defense" or u.stats.get("Santé", 100) <= 0:
                continue
            if self.vue_camp is not None and u.camp.value != self.vue_camp:
                continue   # cacher les radars ennemis selon la vue camp
            cap = capteur_de(u, tour=self.partie.tour)
            if cap.azimut_deg is None:
                continue
            unites_def.append({
                "hex_id":        u.hex_id,
                "azimut_deg":    cap.azimut_deg,
                "ouverture_deg": cap.ouverture_deg,
                "portee_cellules": cap.portee_cellules,
            })
        self.view.set_cone_radar(unites_def)

    def _creer_vue_3d(self):
        """Tente le vrai moteur 3D (QtQuick3D, relief extrudé réel) et se replie silencieusement
        sur le rendu pseudo-3D (`Board3D`, hex plats biseautés) si la construction échoue — par
        exemple en l'absence d'un pilote GPU/ANGLE fonctionnel sur la machine cible. Le rendu
        QtQuick3D ne peut pas être vérifié dans un environnement Qt « offscreen » (pas de backend
        RHI) : ce repli automatique est la garde-fou qui évite un plantage au premier lancement
        réel si l'environnement visé s'avérait, lui aussi, incapable de l'afficher.

        Retourne (widget, nom_moteur, cause_repli) : `nom_moteur` vaut "quick3d" ou "pseudo3d" ;
        `cause_repli` est le message d'erreur si le repli a eu lieu, sinon None.

        Moteur par défaut : pseudo-3D. Le rendu QtQuick3D construit sans erreur sur le poste cible
        mais affiche une scène vide (cause non isolée) : il reste disponible à titre expérimental
        via la variable d'environnement WARGAME_QUICK3D=1, sans pouvoir dégrader la démonstration."""
        import os
        if os.environ.get("WARGAME_QUICK3D") != "1":
            return Board3D(self), "pseudo3d", None
        try:
            from wargame.ui.board3d_quick import Board3DQuick
            return Board3DQuick(self), "quick3d", None
        except Exception as exc:  # noqa: BLE001 — tout échec de construction doit retomber sur le pseudo-3D
            import sys
            import traceback
            print("=== ÉCHEC DE CONSTRUCTION DU MOTEUR 3D (QtQuick3D) — repli sur pseudo-3D ===",
                  file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            print("=== FIN DE LA TRACE ===", file=sys.stderr)
            return Board3D(self), "pseudo3d", str(exc)

    def _basculer_relief_3d(self, actif: bool) -> None:
        self._pile_vues.setCurrentWidget(self.vue3d if actif else self.view)
        if actif:
            self._maj_relief_3d()
            if self.moteur_3d == "pseudo3d" and self._moteur_3d_repli_cause and not self._moteur_3d_avertissement_donne:
                self._moteur_3d_avertissement_donne = True
                self.statusBar().showMessage(
                    "Moteur 3D : repli sur le rendu pseudo-3D (QtQuick3D indisponible sur ce poste).", 8000)

    def _maj_relief_3d(self) -> None:
        """Construit/actualise le relief 3D (QtQuick3D si disponible, sinon pseudo-3D) et les
        unités visibles du camp courant. Coûteux (reconstruit toute la scène) : appelé uniquement
        quand cette vue est affichée."""
        if not self.carte:
            return
        self.vue3d.clear()
        mode = self.view.mode
        field = th.MODES[mode][1]
        values = list(self.carte.hex[field]) if field in self.carte.hex else [None] * len(self.carte.hex)
        lo, hi = th.bounds([v for v in values if not isinstance(v, str)], mode) if mode != "terrain" else (0, 1)
        # Élévation réelle (indépendante du thème de coloration affiché) : c'est elle qui donne sa
        # hauteur au relief extrudé du moteur QtQuick3D — le pseudo-3D l'ignore (hauteur fixe).
        altitudes = (list(self.carte.hex["z_mean"]) if "z_mean" in self.carte.hex
                     else [None] * len(self.carte.hex))
        side = math.sqrt(self.carte.hex.geometry.iloc[0].area / (1.5 * math.sqrt(3)))
        for hid, geom, v, alt in zip(self.carte.hex["id"], self.carte.hex.geometry, values, altitudes):
            c = geom.centroid
            self.vue3d.add_hex(int(hid), QPointF(c.x, -c.y), side, side * 0.3, th.color(v, mode, lo, hi),
                                altitude=float(alt) if alt is not None else None)
        if self.partie:
            p = self.partie
            if self.vue_camp is None:
                visibles = {u.id for u in p.unites.values()}
            else:
                visibles = {u.id for u in p.unites.values() if u.camp.value == self.vue_camp}
            par_hex: dict[int, list] = {}
            for u in p.unites.values():
                if u.id not in visibles or u.stats.get("Santé", 100) <= 0:
                    continue
                par_hex.setdefault(u.hex_id, []).append(u)
            for hid, unites_hex in par_hex.items():
                u0 = unites_hex[0]
                teinte = QColor("#4f83ff") if u0.camp.value == "blue" else QColor("#e0483e")
                self.vue3d.set_unit_on_hex(hid, u0.type, len(unites_hex), teinte)
        self.vue3d.fit()

    def _animer_tirs(self, evenements, partie: Partie) -> None:
        """Déclenche les animations de tir/impact (faisceau, zoom caméra, explosion ou tir manqué)
        pour chaque événement ENGAGEMENT porteur d'une position exploitable — porté de
        `MainWindow::showFireEffect` (prototype C++, `D:\\WarGameQt\\src\\MainWindow.cpp`). Les
        événements sans coordonnées utilisables (cible hors de portée, aucun contact connu, tir
        ciblé sur sous-système sans l'événement d'engagement principal associé) sont ignorés : rien
        à animer visuellement pour eux.
        Brouillard de guerre (vue Bleu / Rouge) : voir `_tir_presentable` — aucune animation ne trace la position
        réelle d'une unité que le camp ne voit pas."""
        for e in evenements:
            tir = self._tir_presentable(e, partie)
            if tir is not None:
                self.view.declencher_tir(*tir)

    def _position_presentable(self, u, partie: Partie) -> int | None:
        """Cellule où la vue courante peut montrer l'unité `u` : réelle en vue Arbitre et pour une unité amie ;
        pour une unité adverse, position ESTIMÉE de la piste (comme sur la carte) ; None si non détectée."""
        if self.vue_camp is None or u.camp.value == self.vue_camp:
            return u.hex_id
        c = partie.percu[Camp(self.vue_camp)].contacts.get(u.id)
        return int(c.hex_estime) if c is not None else None

    def _tir_presentable(self, e, partie: Partie) -> tuple[int, int, str, bool] | None:
        """(cellule du tireur, cellule de la cible, type affiché, succès) d'un ENGAGEMENT pour la vue courante, ou None.
        En vue filtrée : événement non visible du camp (`visible_par`) -> rien ; tireur ou cible adverses non
        détectés -> rien (pas de faisceau partant d'une position cachée) ; adverses détectés -> position estimée et
        type perçu (identifié seulement sur piste précise). Couche de présentation seulement : la simulation, la
        visibilité tactique et le journal ne sont pas modifiés."""
        if e.type != TypeEvt.ENGAGEMENT:
            return None
        if self.vue_camp is not None and not visible_par(e, self.vue_camp):
            return None
        att = partie.unites.get(e.donnees.get("attaquant"))
        if att is None:
            return None
        hex_att = self._position_presentable(att, partie)
        if hex_att is None:
            return None
        def_id = e.donnees.get("defenseur")
        if def_id is not None:
            cible = partie.unites.get(def_id)
            if cible is None:
                return None
            hex_cible = self._position_presentable(cible, partie)
            if hex_cible is None:
                return None
            succes = e.donnees.get("pertes_def", 0) > 0
        else:
            hex_cible = e.donnees.get("hex")
            if hex_cible is None:
                return None
            succes = False
        type_aff = att.type
        if self.vue_camp is not None and att.camp.value != self.vue_camp:
            from wargame.moteur.menace import type_percu
            type_aff = type_percu(partie.percu[Camp(self.vue_camp)].contacts[att.id].precision_cellules, att.type)
        return hex_att, hex_cible, type_aff, succes

    def _cible_connue(self, hex_id: int, camp_tireur: str):
        """Unité adverse visée sur `hex_id`, telle que le camp tireur la CONNAÎT : vérité terrain en vue
        Arbitre, sinon uniquement un contact du camp dont la position estimée est cette cellule
        (le brouillard de guerre ne doit jamais être percé par l'aide à la décision)."""
        p = self.partie
        if self.vue_camp is None:
            return next((c for c in p.vivantes() if c.hex_id == hex_id and c.camp.value != camp_tireur), None)
        contacts = p.percu[Camp(camp_tireur)].contacts
        uid = next((k for k, c in contacts.items() if c.hex_estime == hex_id), None)
        u = p.unites.get(uid) if uid else None
        return u if u is not None and u.stats.get("Santé", 100) > 0 else None

    def _selection_combinee_camp(self) -> str | None:
        p = self.partie
        if not p or not self._selection_combinee:
            return None
        u = p.unites.get(self._selection_combinee[0])
        return u.camp.value if u else None

    def _on_shift_click(self, hex_id: int) -> None:
        """Maj+clic gauche sur une unité amie : bascule sa participation à une attaque combinée —
        porté de `MainWindow::onHexShiftClicked` (prototype C++, `D:\\WarGameQt`)."""
        p = self.partie
        if not p or p.phase != Phase.ORDRES:
            self.statusBar().showMessage("Attaque combinée disponible uniquement en phase « ordres ».", 4000)
            return
        u = next((c for c in p.unites.values() if c.hex_id == hex_id and c.stats.get("Santé", 100) > 0), None)
        if u is None:
            return
        if self.vue_camp is not None and u.camp.value != self.vue_camp:
            return
        if self._selection_combinee and self._selection_combinee_camp() != u.camp.value:
            self.statusBar().showMessage("L'attaque combinée ne peut réunir que des unités du même camp.", 4000)
            return
        if u.id in self._selection_combinee:
            self._selection_combinee.remove(u.id)
        else:
            self._selection_combinee.append(u.id)
        self._maj_panneau_combine()

    def _maj_panneau_combine(self) -> None:
        hex_ids = {p_u.hex_id for p_u in self.partie.unites.values() if p_u.id in self._selection_combinee} \
            if self.partie else set()
        self.view.set_selection_combinee(hex_ids)
        if len(self._selection_combinee) < 2:
            if self.panneau_combine:
                self.panneau_combine.hide()
            return
        if self.panneau_combine is None:
            self.panneau_combine = PanneauAttaqueCombinee(self)
            self.panneau_combine.tirDemande.connect(self._tir_combine_demande)
        unites = [self.partie.unites[i] for i in self._selection_combinee if i in self.partie.unites]
        self.panneau_combine.definir_unites(unites, NOMS_TYPE)
        cible = self.partie.unites.get(self._cible_combinee) if self._cible_combinee else None
        self.panneau_combine.definir_cible(cible)
        taille = self.panneau_combine.sizeHint()
        g = self.geometry()
        self.panneau_combine.setGeometry(g.x() + (g.width() - taille.width()) // 2,
                                         g.y() + g.height() - taille.height() - 60,
                                         taille.width(), taille.height())
        self.panneau_combine.show()
        self.panneau_combine.raise_()

    def _tir_combine_demande(self) -> None:
        if self._cible_combinee:
            self._resoudre_attaque_combinee(self._cible_combinee)

    def _resoudre_attaque_combinee(self, cible_id: str) -> None:
        p = self.partie
        if not p or len(self._selection_combinee) < 2:
            return
        self._cible_combinee = cible_id
        if p.phase != Phase.ORDRES:
            self.statusBar().showMessage("Le tir combiné se commande en phase « ordres ».", 5000)
            return
        try:
            touche, pertes = p.attaque_combinee(list(self._selection_combinee), cible_id)
        except ViolationROE as exc:
            ev = exc.evaluation
            texte = ev.message if self.vue_camp is None else (ev.message_joueur or ev.message)
            if ev.requiert_autorisation:
                self.audio.annoncer("roe_alerte")
            accorde = ev.requiert_autorisation and QMessageBox.question(
                self, "Confirmation — Commandement de Région Militaire",
                f"{texte}\n\nLe Commandement de Région Militaire confirme-t-il l'engagement ?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
            if not accorde:
                self.statusBar().showMessage(f"⛔ Tir combiné refusé — {texte}", 10000)
                self._remplir_journal()
                self._maj_tableau_bord()
                return
            touche, pertes = p.attaque_combinee(list(self._selection_combinee), cible_id,
                                                autorisation_commandement=True)
        if touche:
            self.statusBar().showMessage(f"Tir combiné : {pertes} % de pertes infligées.", 5000)
        else:
            dernier = p.journal.evenements[-1] if p.journal.evenements else None
            annule = dernier is not None and dernier.donnees.get("combinee") and "annulé" in dernier.message
            self.statusBar().showMessage(dernier.message if annule else "Tir combiné manqué.", 6000)
        self._effacer_selection_combinee()
        self._remplir_journal()
        self._maj_unite()
        self._rafraichir()

    def _effacer_selection_combinee(self) -> None:
        self._selection_combinee.clear()
        self._cible_combinee = None
        self.view.set_selection_combinee(set())
        if self.panneau_combine:
            self.panneau_combine.hide()

    def _remplir_unites(self) -> None:
        self.liste_unites.clear()
        for u in self.partie.unites.values():
            if self.vue_camp not in (None, u.camp.value) or u.stats.get("Santé", 100) <= 0:
                continue
            it = QListWidgetItem(f"{u.nom}\n{NOMS_CAMP[u.camp.value]} · {NOMS_TYPE.get(u.type, u.type)} · "
                                 f"santé {u.stats.get('Santé', 100):.0f} %")
            it.setForeground(QColor(style.BLUE_SIDE if u.camp.value == "blue" else style.RED_SIDE))
            it.setData(Qt.UserRole, u.id)
            self.liste_unites.addItem(it)

    def _remplir_journal(self, jusqua: int | None = None) -> None:
        if not self.partie:
            return
        t = self.filtre_journal.currentData()
        self.journal.clear()
        for e in self.partie.journal.evenements[:jusqua]:
            if not visible_par(e, self.vue_camp):
                continue
            if t is not None and e.type != t:
                continue
            brut, riche = ligne_journal(e, self.vue_camp, self.partie.tour_max)
            it = QListWidgetItem(brut)
            it.setData(DelegueHtml.ROLE_HTML, riche)
            self.journal.addItem(it)
        self.journal.scrollToBottom()

    def _maj_debrief(self) -> None:
        p = self.partie
        ind = indicateurs(p)
        vue = self.vue_camp
        # vue filtrée : la colonne du camp adverse ne montre que ce que ce camp peut connaître (pas de vérité terrain)
        for j, camp in enumerate(("blue", "red"), start=1):
            nom = "Bleu" if camp == "blue" else "Rouge"
            self.debrief.horizontalHeaderItem(j).setText(nom if vue in (None, camp) else f"{nom} (perçu)")
        tours = f"{min(p.tour, p.tour_max)}/{p.tour_max}"
        if not p.terminee():
            mission = (f"<b>Résultat de mission</b> : partie en cours (tour {tours}). Les objectifs de fin d'exercice "
                       "seront évalués à la fin de la partie ; les valeurs ci-dessous sont celles du tour courant.")
        else:
            ami = vue or "blue"
            ctrl = p.controle_objectifs()
            tenus = [h for h, c in ctrl.items() if c == ami]
            if vue is None:
                detail = " ; ".join(f"cellule {h} : {('tenue par ' + NOMS_CAMP[c]) if c else 'non tenue'}"
                                    for h, c in ctrl.items()) or "aucun objectif"
            else:                                   # vue filtrée : seule la situation de NOS forces est affichée
                detail = (f"{len(tenus)} objectif(s) sur {len(ctrl)} tenu(s) par nos forces" if ctrl
                          else "aucun objectif")
            mission = (f"<b>Résultat de mission</b> : partie terminée ({tours} tours). État final des objectifs "
                       f"du scénario : {detail}. Aucune victoire n'est déduite des seules pertes.")
            res = getattr(p, "resultat_final", None)
            if res is not None:                     # forfait : résultat officiel, indépendant de la situation militaire
                mission = (f"<b>Résultat officiel</b> : {'DOUBLE FORFAIT — AUCUN VAINQUEUR' if res.type == 'double_forfait' else 'victoire ' + NOMS_CAMP.get(res.vainqueur, res.vainqueur) + ' par forfait'}"
                           f" — {res.motif} ({res.prononce_a}).<br>" + mission)
        self.debrief_mission.setText(mission)
        for k, i in self._lignes_debrief.items():
            for j, camp in enumerate(("blue", "red"), start=1):
                it = QTableWidgetItem(valeur_indicateur_vue(p, ind, k, camp, vue))
                if vue not in (None, camp):
                    it.setForeground(QColor(style.MUTED))
                    it.setToolTip("Information du camp adverse : seules les pertes constatées par vos forces sont "
                                  "connues ; les autres valeurs ne le sont pas (brouillard de guerre).")
                self.debrief.setItem(i, j, it)
        au_present = self.curseur.value() == self.curseur.maximum()
        self.curseur.blockSignals(True)
        self.curseur.setMaximum(max(0, len(p.historique) - 1))
        if au_present:
            self.curseur.setValue(self.curseur.maximum())
        self.curseur.blockSignals(False)
        self.rejeu_titre.setText(f"Rejeu : instantané {len(p.historique)}/{len(p.historique)} (présent)")

    def _maj_unite(self) -> None:
        vider_layout(self.unite_lay)
        u = self.partie.unites.get(self.unite_sel) if self.partie and self.unite_sel else None
        if u is None:
            self.unite_lay.addWidget(QLabel("Aucune unité sélectionnée.", objectName="sous_titre"))
            return
        titre = QLabel(f"<b style='font-size:15px'>{u.nom}</b>")
        sous = QLabel(f"{NOMS_CAMP[u.camp.value]} · {NOMS_TYPE.get(u.type, u.type)} · cellule {u.hex_id}",
                      objectName="sous_titre")
        mob = PROFILS[u.mobilite]
        budget = u.points_mouvement_effectifs
        alerte_mvt = " ⚠ immobilisée" if u.motorisee and budget <= 0 else ""
        caract = QLabel(f"Mobilité : {u.mobilite.value} · pente max {mob.pente_max:.0f}° · "
                        f"{budget:.0f} points de mouvement{alerte_mvt}", objectName="sous_titre")
        caract.setWordWrap(True)
        portee_lbl = QLabel(
            f"Portée de tir direct : <b>{u.portee_tir} cellule{'s' if u.portee_tir > 1 else ''}</b>",
            objectName="sous_titre")
        for w in (titre, sous, caract, portee_lbl):
            self.unite_lay.addWidget(w)
        nom_mat = u.capacites.get("materiel")
        mat = getattr(self, "catalogue_materiels", {}).get(nom_mat) if nom_mat else None
        if mat is not None:
            self.unite_lay.addWidget(self._fiche_materiel(mat, u))
        remplir_jauges_et_systemes(self.unite_lay, u.stats_effectifs(), u.type, u.sous_systemes)

        # --- Ordre actuel + indicateur Overwatch ------------------------------------
        ordre = self.partie.ordres.get(u.id)
        if ordre:
            if ordre.type == "veille":
                # Indicateur visuel spécifique pour la posture Overwatch
                lbl_ow = QLabel(f"👁 <b style='color:{style.OR_TACTIQUE}'>POSTURE OVERWATCH</b> — tir d'opportunité actif",
                                objectName="sous_titre")
                lbl_ow.setWordWrap(True)
                self.unite_lay.addWidget(lbl_ow)
            else:
                self.unite_lay.addWidget(QLabel(
                    f"Ordre en cours : {ordre.type} vers {ordre.cible_hex}", objectName="sous_titre"))
        else:
            self.unite_lay.addWidget(QLabel("Aucun ordre ce tour.", objectName="sous_titre"))

        # --- Bouton Veille (Overwatch) — disponible en phase ORDRES si mun > 0 ------
        if (self.partie.phase == Phase.ORDRES
                and u.stats.get("Munitions", 0) > 0
                and u.stats.get("Santé", 0) > 0
                and (self.vue_camp is None or u.camp.value == self.vue_camp)):
            deja_en_veille = ordre is not None and ordre.type == "veille"
            lbl_btn = "🔇 Annuler la veille" if deja_en_veille else "👁 Passer en veille (Overwatch)"
            btn_veille = QPushButton(lbl_btn)
            btn_veille.setToolTip(
                "Annule la posture Overwatch." if deja_en_veille else
                "Place l'unité en posture de veille : elle tirera d'opportunité sur toute unité ennemie "
                "qui passera à portée pendant la phase de mouvement."
            )
            btn_veille.clicked.connect(lambda _=None, uid=u.id: self._donner_ordre_veille(uid))
            self.unite_lay.addWidget(btn_veille)


    def _set_vue(self, camp) -> None:
        if camp is None and self.vue_camp is not None and not self._autoriser("voir_etat_reel"):
            self.vue.blockSignals(True)
            self.vue.setCurrentIndex([k for _l, k in VUES].index(self.vue_camp))
            self.vue.blockSignals(False)
            return
        cb = getattr(self, "cb_verite", None)
        if camp is not None and cb is not None and cb.isChecked():
            # repasser en vue filtrée retire la superposition : la recocher exigera de nouveau l'accès Arbitre
            self.cb_verite.blockSignals(True)
            self.cb_verite.setChecked(False)
            self.cb_verite.blockSignals(False)
            self.view.clear_verite_terrain()
        self.vue_camp = camp
        self.audio.camp_ecoute = camp or "blue"
        self.audio.camp_vue = camp                     # sons et annonces : seulement ce que la vue a le droit de voir
        self.unite_sel = None
        self.view.set_overlay({})
        self.aide.effacer()
        self._analyse_dep = None
        self._rafraichir()

    def _phase(self) -> None:
        if not self.partie or self.partie.terminee():
            return
        if self.serveur is not None:
            # Multi-postes : l'Arbitre ne fait pas avancer la partie seul (les commandants ne seraient
            # pas informés) ; il force la résolution WEGO du tour, diffusée à Bleu et Rouge.
            self.serveur.forcer_resolution()
            if self.serveur.sur_tour_resolu is None:
                # serveur non relié par `brancher_serveur` : relance explicite (sinon le rappel l'a déjà fait,
                # AVANT la diffusion, et une seconde relance décalerait le chrono de la valeur transmise)
                self._sur_tour_resolu_reseau()
            self._rafraichir()
            if self.partie.terminee():
                self.bouton.setEnabled(False)
                self.onglets_suivi.setCurrentWidget(self.onglet_debrief)
            return
        if self.partie.phase == Phase.ORDRES and self.ia_rouge.isChecked():
            ia.planifier(self.partie, Camp.ROUGE)
        if self.partie.phase == Phase.ORDRES:
            # solo : les ordres de la phase sont validés — alertes du chrono annulées, accusé vocal (une fois par tour)
            self.audio.chrono_annuler()
            self.audio.annoncer("ordres_transmis", ("ordres_transmis", id(self.partie), self.partie.tour))
        self.overlay_delai.masquer()                   # la demande de la phase précédente n'est plus d'actualité
        self.partie.phase_suivante()
        self.view.set_overlay({})
        if self.partie.phase == Phase.ORDRES:
            self.minuteur.demarrer()
        else:
            self.minuteur.arreter()
        if self.partie.phase != Phase.ORDRES:
            self.aide.effacer()
            self._analyse_dep = None
        self._rafraichir()
        if self.partie.terminee():
            self.bouton.setEnabled(False)
            self.b_auto.setChecked(False)
            self.minuteur.arreter()
            self.onglets_suivi.setCurrentWidget(self.onglet_debrief)
            self.statusBar().showMessage("Partie terminée : consultez le débriefing.", 10000)
            self.audio.annoncer("fin_mission")

    def _montrer_analyse(self) -> None:
        """Fait défiler le panneau « Aide à la décision » jusqu'à l'analyse affichée (options Alpha / Bravo ou
        analyse pré-tir) : sinon elle reste sous le bloc « Objectif stratégique », hors de la vue."""
        def defiler():
            zone = self.dock_details.widget()
            if isinstance(zone, QScrollArea):
                self.aide.cadrer_dans(zone)          # fiches Alpha / Bravo et boutons entièrement visibles (U1)
        QTimer.singleShot(0, defiler)

    def _choisir_unite(self, uid: str) -> None:
        if not self.partie:
            return
        self.unite_sel = uid
        u = self.partie.unites[uid]
        if self._analyse_dep is not None and getattr(self, "_analyse_dep_unite", None) not in (None, uid):
            # l'analyse affichée concerne une AUTRE unité : ses boutons « Sélectionner » modifieraient l'ordre de
            # cette autre unité — on la referme (l'ordre déjà posé est conservé)
            ancienne = self.partie.unites.get(self._analyse_dep_unite)
            self._analyse_dep = None
            nom_ancienne = ancienne.nom if ancienne else "l'unité précédente"
            self.aide.effacer(f"Analyse de {nom_ancienne} refermée (son ordre "
                              f"est conservé). Clic droit sur une destination pour analyser {u.nom}.")
        zone = self.partie.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
        self.view.set_overlay({h: QColor(57, 73, 171, 70) for h in zone})
        self.view.select(u.hex_id)
        self._maj_unite()
        if hasattr(self, "sec_unite"):
            self.sec_unite.basculer(True)
        if hasattr(self, "sec_aide"):
            self.sec_aide.basculer(True)
        self.statusBar().showMessage(f"{u.nom} : {len(zone) - 1} cellules atteignables ce tour.", 6000)

    def _on_right(self, hex_id: int, attaque: bool) -> None:
        p = self.partie
        if attaque and p and len(self._selection_combinee) >= 2:
            cible = self._cible_connue(hex_id, self._selection_combinee_camp())
            if cible is not None:
                self._resoudre_attaque_combinee(cible.id)
                return
        if not p or not self.unite_sel or p.phase != Phase.ORDRES:
            self.statusBar().showMessage("Choisissez une unité pendant la phase « ordres ».", 4000)
            return
        u = p.unites[self.unite_sel]
        if self.vue_camp is not None and u.camp.value != self.vue_camp:
            self.statusBar().showMessage("Cette unité n'appartient pas à votre camp.", 4000)
            return
        if attaque:
            cible_systeme = None
            cible = self._cible_connue(hex_id, u.camp.value)
            # Aide à la décision : analyse pré-tir (What-If), affichée AVANT la pose de l'ordre
            if cible is not None:
                pred = evaluer_prediction_combat(u, cible, partie=p)
                self.aide.afficher_attaque(pred, u.nom, cible.nom)
                self._montrer_analyse()
                self._debut_decision = (p.heure, time.monotonic())
                self.statusBar().showMessage(
                    f"Analyse pré-tir : P(succès) {pred.probabilite_succes:.0f} % · R = {pred.rapport:.2f} · "
                    f"{pred.niveau}", 8000)
            else:
                self.aide.effacer("Aucune cible identifiée sur cette cellule : pas d'analyse pré-tir.")
            if cible is not None and cible.motorisee:
                ok, cible_systeme = SubsystemTargetDialog.demander(cible, self)
                if not ok:
                    return
            if not self._donner_ordre_tir(Ordre(u.id, "attaque", hex_id, cible_systeme=cible_systeme)):
                return
            self.view.set_overlay({hex_id: QColor(239, 68, 68, 150)})
        else:
            if not p.graphe.a_etoile(u.hex_id, hex_id, u.mobilite).trouve:
                self.statusBar().showMessage("Aucun itinéraire praticable pour ce type d'unité.", 4000)
                return
            # Aide à la décision : Option Alpha (rapide) vs Option Bravo (sécurisée), score AHP.
            # L'ordre est posé sur l'option recommandée ; le commandant peut appliquer l'autre.
            analyse = evaluer_options_deplacement(u, hex_id, p.graphe, self._carte_menace_percue(u.camp))
            self._analyse_dep, self._analyse_dep_unite, self._analyse_dep_cible = analyse, u.id, hex_id
            reco = analyse.option_recommandee
            p.donner_ordre(Ordre(u.id, "mouvement", hex_id, itineraire=list(reco.cellules) if reco else None))
            self.aide.afficher_deplacement(analyse, u.nom)
            self._montrer_analyse()
            self._debut_decision = (p.heure, time.monotonic())
            self._dessiner_options(analyse, analyse.recommandee)
            a, b = analyse.alpha, analyse.bravo
            self.statusBar().showMessage(
                f"Option Alpha : {a.nb_cellules} cellules, exposition {a.exposition:.0f}, score {a.score:.0f}  |  "
                f"Option Bravo : {b.nb_cellules} cellules, exposition {b.exposition:.0f}, score {b.score:.0f}  →  "
                + (f"recommandée : {(analyse.recommandee or '—').capitalize()} " if analyse.est_recommandation
                   else "options équivalentes (aucun avantage significatif) ")
                + f"(budget {u.points_mouvement_effectifs:.0f} PM) — comparaison dans « Aide à la décision ».", 10000)
        self._remplir_journal()
        self._maj_unite()
        self._maj_tableau_bord()

    def _fiche_materiel(self, mat, u) -> QWidget:
        """Fiche du matériel réel : valeurs publiées, conversion moteur et sources (info-bulles)."""
        cadre = QFrame(objectName="mission")
        g = QGridLayout(cadre)
        g.setContentsMargins(8, 6, 8, 6)
        g.setVerticalSpacing(1)
        t = QLabel(f"<b>⚙ {mat.libelle}</b>")
        t.setWordWrap(True)
        g.addWidget(t, 0, 0, 1, 2)
        lignes = []
        if mat.vitesse_route_kmh:
            lignes.append(("Vitesse route / TT", f"{mat.vitesse_route_kmh:g} / {mat.vitesse_tt_kmh:g} km/h"
                           if mat.vitesse_tt_kmh else f"{mat.vitesse_route_kmh:g} km/h"))
        if mat.autonomie_km:
            lignes.append(("Autonomie", f"{mat.autonomie_km:g} km"))
        if mat.portee_tir_km is not None:
            txt = "aucun tir sol-sol" if mat.portee_tir_km <= 0 else f"{mat.portee_tir_km:g} km → {u.portee_tir} cell."
            if mat.portee_tir_min_km:
                txt += f" (min {mat.portee_tir_min_km:g} km)"
            lignes.append(("Portée de tir", txt))
        if mat.portee_capteur_km:
            lignes.append(("Capteur", f"{mat.portee_capteur_km:g} km"))
        if mat.endurance_h:
            lignes.append(("Endurance", f"{mat.endurance_h:g} h → {u.endurance_max} tours"))
        if mat.brouillage_km:
            lignes.append(("Brouillage", f"{mat.brouillage_km:g} km ({', '.join(mat.cibles_brouillage)})"))
        if mat.equipage:
            lignes.append(("Équipage", str(mat.equipage)))
        for i, (k, v) in enumerate(lignes, start=1):
            g.addWidget(QLabel(k, objectName="sous_titre"), i, 0)
            val = QLabel(v, objectName="mono")
            val.setWordWrap(True)
            g.addWidget(val, i, 1)
        src = QLabel(f"Sources : {len(mat.sources)} (survoler)", objectName="sous_titre")
        src.setStyleSheet(f"color:{style.DIM}; font-size:11px;")
        src.setToolTip("\n".join(f"• {s['ref']} — {s['url']}" for s in mat.sources)
                       + (f"\n\n{mat.notes}" if mat.notes else ""))
        g.addWidget(src, len(lignes) + 1, 0, 1, 2)
        return cadre

    # ================================================================ temps (§ 8) et rejeu (§ 14)
    # ================================================================ multi-postes
    def brancher_serveur(self, serveur) -> None:
        """Relie la fenêtre Arbitre au serveur multi-postes : Rouge est un commandant humain (IA et mode Auto
        désactivés), le chrono de décision est relancé à chaque résolution et transmis aux postes joueurs."""
        self.serveur = serveur
        self.ia_rouge.setChecked(False)
        self.ia_rouge.setEnabled(False)
        self.b_auto.setChecked(False)
        self.b_auto.setEnabled(False)
        self._reseau_dirty = False
        serveur.sur_tour_resolu = lambda p: self._sur_tour_resolu_reseau()
        serveur.fournisseur_delai = self.delai_reseau

    def delai_reseau(self) -> tuple[float | None, float | None]:
        """(secondes restantes, délai total) du chrono de décision en cours, (None, None) s'il n'y en a pas."""
        m = getattr(self, "minuteur", None)
        if m is None or not m.actif or not self.partie or self.partie.phase != Phase.ORDRES:
            return None, None
        return m.restant(), m.delai_s

    def camps_en_attente_de_decision(self) -> list[Camp]:
        """Camps commandés par un humain qui n'ont pas encore transmis leurs ordres pour ce tour.
        Multi-postes : Bleu et Rouge, moins ceux qui ont transmis ; solo : Bleu, et Rouge s'il n'est pas confié à
        l'IA (en solo, la validation porte sur l'ensemble des ordres : aucun camp n'a « transmis » avant)."""
        if self.serveur is not None:
            transmis = self.serveur.camps_ayant_transmis()
            return [c for c in (Camp.BLEU, Camp.ROUGE) if c not in transmis]
        return [Camp.BLEU] + ([] if self.ia_rouge.isChecked() else [Camp.ROUGE])

    def _sur_tour_resolu_reseau(self) -> None:
        """Un tour vient d'être résolu (par les postes ou par l'Arbitre) : nouveau délai de décision.
        Appelé dans le fil Qt (relais `executer`), AVANT la diffusion de l'état aux postes."""
        p = self.partie
        m = getattr(self, "minuteur", None)
        if p is not None and m is not None:
            if p.phase == Phase.ORDRES and not p.terminee():
                m.demarrer()
            else:
                m.arreter()
        self._reseau_dirty = True

    def _tic_delai(self) -> None:
        """Compte à rebours du délai de décision ; à l'expiration : alerte ou validation automatique."""
        from wargame.moteur.journal import TypeEvt as _T
        p = self.partie
        if not p or not getattr(self, "minuteur", None) or not self.minuteur.actif or p.phase != Phase.ORDRES:
            self._act_delai.setVisible(False)
            self.audio.chrono_annuler()
            return
        r = self.minuteur.restant()
        # alarme sonore : Arbitre en solo seulement (en réseau, il ne décide pas ; les postes ont la leur) ;
        # ce minuteur EST l'autorité : recalage à chaque seconde, clé (partie, tour, phase, camp décideur)
        self.audio.alarme_autorisee = self.serveur is None
        self.audio.chrono((id(p), p.tour, p.phase.value, "solo"), r)
        self._act_delai.setVisible(True)
        expirees = self.demandes_expirees()
        if expirees:                                   # indicateur persistant : décision non transmise, par camp
            noms = ", ".join(NOMS_CAMP.get(d.camp, d.camp) for d in expirees)
            self.delai_lbl.setText(f"⛔ {STATUT_VERROU} ({noms})")
        else:
            self.delai_lbl.setText(f"⏳ {self.minuteur.format(r)}")
        self.delai_lbl.setProperty("urgent", "true" if r <= 30 else "false")
        self.delai_lbl.style().unpolish(self.delai_lbl)
        self.delai_lbl.style().polish(self.delai_lbl)
        if self.minuteur.premiere_expiration():
            self.audio.tic()                           # signal final AVANT l'annonce « délai dépassé » (pas de doublon)
            suite = ("ordres validés automatiquement" if self.params_temps.expiration == "validation_auto"
                     else "alerte au décideur")
            # demandes de décision closes (source de vérité : registre du serveur en réseau, de cette fenêtre en solo) ;
            # dépassement attribué au(x) seul(s) camp(s) qui n'avaient pas encore transmis leurs ordres
            camps = self.camps_en_attente_de_decision()
            cloture_auto = False
            if self.serveur is not None:
                # le serveur compte, journalise, prononce un forfait ou clôture la phase (double expiration)
                demandes = self.serveur.signaler_expiration(camps, self.minuteur.delai_s, suite)
                cloture_auto = self.serveur.phase_cloturee_auto
            else:
                demandes = self.delais.expirer(p.tour, p.phase.value, camps)
                if demandes:
                    res = self.delais.prononcer(p.tour, p.phase.value, [d.camp for d in demandes])
                    journaliser_expirations(p, self.delais, demandes, self.minuteur.delai_s, suite)
                    if res is not None:
                        appliquer_resultat(p, res)
            self._notifier_expirations(demandes, cloture_auto)
            self._remplir_journal()
            if p.terminee():
                self._fin_par_forfait()
                return
            if self.serveur is None and demandes and len(camps) == 2 \
                    and self.delais.phase_doublement_expiree(p.tour, p.phase.value):
                cloture_auto = True
                self._phase()                          # solo : double expiration -> progression normale de la partie
            elif self.params_temps.expiration == "validation_auto" and not cloture_auto:
                self._phase()
            elif demandes and self.serveur is None:
                # solo : alerte au décideur sur sa zone de travail ; la console d'arbitrage reste accessible
                self.overlay_delai.afficher(demandes[0].id)
            if cloture_auto:
                self._rafraichir()

    def _reconnaitre_expiration_solo(self, _demande_id: str) -> None:
        """Solo : le décideur a pris connaissance de l'alerte. Ce n'est PAS une décision (aucun ordre, aucune
        validation) ; la reconnaissance est journalisée une seule fois par demande."""
        p = self.partie
        if p is not None:
            for d in self.delais.toutes():
                if d.tour == p.tour and d.phase == p.phase.value and \
                        self.delais.reconnaitre(d.tour, d.phase, d.camp) == "nouvelle":
                    p._log(TypeEvt.SYSTEME, Camp(d.camp), "Alerte de délai expiré reconnue par le décideur "
                           "(aucune décision transmise)", reconnaissance_expiration=True, demande=d.id,
                           expiree_a=d.expiree_a, reconnue_a=d.reconnue_a)
            self._remplir_journal()
        self.overlay_delai.masquer()

    # ------------------------------------------------------------ notifications Arbitre (expirations, forfait)
    def registre_delais(self):
        return self.serveur.delais if self.serveur is not None else self.delais

    def _notifier_expirations(self, demandes, cloture_auto: bool) -> None:
        """Notification horodatée de l'Arbitre (barre d'état + journal ; avertissement non bloquant)."""
        if not demandes:
            return
        reg = self.registre_delais()
        noms = ", ".join(NOMS_CAMP.get(d.camp, d.camp) for d in demandes)
        heure = (demandes[0].expiree_a or "")[11:19]
        if reg.resultat is not None:
            return                                         # l'écran final prend le relais
        if cloture_auto:
            texte = ("DOUBLE EXPIRATION DU DÉLAI\nLes deux camps n'ont transmis aucune décision dans le délai "
                     "imparti.\nLa phase de décision est automatiquement clôturée. Aucun ordre n'a été enregistré "
                     "pour les deux camps.")
            self._notification_arbitre("DOUBLE EXPIRATION DU DÉLAI", f"[{heure}] {texte}")
            return
        avert = [d for d in demandes if reg.compteur(d.camp) == 2]
        for d in avert:
            nom = NOMS_CAMP.get(d.camp, d.camp).upper()
            self._notification_arbitre(
                "AVERTISSEMENT — DEUXIÈME EXPIRATION",
                f"[{heure}] AVERTISSEMENT — DEUXIÈME EXPIRATION\nLe camp {nom} a déjà laissé expirer deux délais de "
                "décision pendant cette partie. Une nouvelle expiration entraînera un forfait.")
        cpt = reg.compteurs()
        self.statusBar().showMessage(
            f"⏳ [{heure}] Délai de décision expiré ({noms}) : décision non transmise — expirations Bleu "
            f"{cpt['blue']}/3 · Rouge {cpt['red']}/3 — l'Arbitre peut forcer la résolution du tour.", 15000)

    def _notification_arbitre(self, titre: str, texte: str) -> None:
        """Notification prioritaire NON bloquante (la console d'arbitrage reste utilisable)."""
        self.statusBar().showMessage(texte.replace("\n", " "), 20000)
        boite = QMessageBox(QMessageBox.Warning, titre, texte, QMessageBox.Ok, self)
        boite.setModal(False)
        boite.setAttribute(Qt.WA_DeleteOnClose)
        boite.show()
        self.notifications_arbitre.append((titre, texte))

    def _fin_par_forfait(self) -> None:
        """Fin de partie par forfait : résultat affiché à l'Arbitre (zone de travail), commandes figées, débriefing."""
        p = self.partie
        reg = self.registre_delais()
        self.minuteur.arreter()
        self.audio.chrono_annuler()
        self.overlay_delai.masquer()
        self.bouton.setEnabled(False)
        self.b_auto.setChecked(False)
        self._rafraichir()
        self.onglets_suivi.setCurrentWidget(self.onglet_debrief)
        if reg.resultat is not None:
            self.ecran_resultat.afficher_resultat(self.resultat_pour_arbitre())
            self.statusBar().showMessage(f"■ {reg.resultat.motif}", 0)
        self.audio.annoncer("fin_mission", ("fin_mission", id(p)))

    def resultat_pour_arbitre(self) -> dict | None:
        reg = self.registre_delais()
        if reg.resultat is None:
            return None
        from wargame.ui.resultats_combat import bilan_vue
        res = reg.resultat.pour_le_camp(None)
        res["bilan"] = bilan_vue(self.partie, None, reg.compteurs())   # Arbitre : vérité terrain
        return res

    def _voir_resultats_arbitre(self) -> None:
        res = self.resultat_pour_arbitre()
        if res is None:
            return
        from wargame.ui.resultats_combat import DialogueResultats
        self._dlg_resultats = DialogueResultats(res, self)
        self._dlg_resultats.show()
        self._dlg_resultats.raise_()

    def _reconnaitre_resultat_arbitre(self, _rid: str) -> None:
        reg = self.registre_delais()
        if reg.resultat is not None and self.serveur is None:
            # solo : le décideur (camp humain) consulte le résultat
            for c in [x for x in ("blue", "red") if x not in reg.resultat.reconnu_a][:1]:
                if reg.reconnaitre_resultat(c) == "nouvelle":
                    self.partie._log(TypeEvt.SYSTEME, Camp(c), "Résultat final consulté par le décideur",
                                     reconnaissance_resultat=True, resultat=reg.resultat.id,
                                     reconnu_a=reg.resultat.reconnu_a.get(c))
            self._remplir_journal()
        self.ecran_resultat.masquer()

    def _ouvrir_registre_delais(self) -> None:
        """Arbitre : registre complet des demandes de décision (compteurs, heures, transmission, reconnaissance)."""
        from PySide6.QtWidgets import QDialog
        reg = self.registre_delais()
        dlg = QDialog(self)
        dlg.setWindowTitle("Registre des délais de décision")
        lay = QVBoxLayout(dlg)
        cpt = reg.compteurs()
        entete = QLabel(f"Expirations — Bleu : {cpt['blue']}/3 · Rouge : {cpt['red']}/3"
                        + (f"\nFin de partie : {reg.resultat.motif} ({reg.resultat.prononce_a})" if reg.resultat else ""))
        lay.addWidget(entete)
        cols = ["Tour", "Phase", "Camp", "Ouverte", "Transmise", "Expirée", "Motif", "Alerte reconnue"]
        tab = QTableWidget(0, len(cols), dlg)
        tab.setHorizontalHeaderLabels(cols)
        for d in sorted(reg.toutes(), key=lambda x: (x.tour, x.phase, x.camp)):
            r = tab.rowCount()
            tab.insertRow(r)
            for c, v in enumerate([d.tour, d.phase, NOMS_CAMP.get(d.camp, d.camp), d.ouverte_a, d.transmise_a or "—",
                                   d.expiree_a or "—", d.transmission_a_expiration or "—", d.reconnue_a or "—"]):
                tab.setItem(r, c, QTableWidgetItem(str(v)))
        tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        lay.addWidget(tab)
        dlg.resize(1000, 420)
        dlg.show()
        self._dlg_registre = dlg

    def demandes_expirees(self) -> list:
        """Demandes de la phase en cours dont le délai a expiré (vue Arbitre complète)."""
        p = self.partie
        if not p:
            return []
        registre = self.serveur.delais if self.serveur is not None else self.delais
        return [d for d in registre.toutes() if d.tour == p.tour and d.phase == p.phase.value and d.expiree]

    def _basculer_auto(self, actif: bool) -> None:
        self.b_auto.setText("⏸ Pause" if actif else "▶ Auto")
        if actif and self.partie and not self.partie.terminee():
            self._minuteur_auto.start(self.vitesse_auto.currentData())
        else:
            self._minuteur_auto.stop()

    def _tic_auto(self) -> None:
        if not self.partie or self.partie.terminee() or self.serveur is not None:
            self.b_auto.setChecked(False)
            return
        self._phase()

    def _basculer_lecture_rejeu(self, actif: bool) -> None:
        self.b_lecture.setText("⏸ Pause" if actif else "▶ Lecture")
        if actif and self.partie:
            if self.curseur.value() >= self.curseur.maximum():
                self.curseur.setValue(0)
            self._minuteur_rejeu.start(self.vitesse_rejeu.currentData())
        else:
            self._minuteur_rejeu.stop()

    def _tic_rejeu(self) -> None:
        if self.curseur.value() >= self.curseur.maximum():
            self.b_lecture.setChecked(False)
            return
        self.curseur.setValue(self.curseur.value() + 1)

    def _arbitre_evenement(self) -> None:
        """Arbitre : déclenche un événement externe (manuel) du scénario (CdC § 11)."""
        from PySide6.QtWidgets import QInputDialog
        p = self.partie
        if not p:
            return
        dispo = [e for e in p.evenements_scenario if e.manuel and (e.repetable or e.declenche_au_tour is None)]
        if not dispo:
            QMessageBox.information(self, "Événements", "Aucun événement manuel disponible dans ce scénario.")
            return
        noms = [e.nom for e in dispo]
        choix, ok = QInputDialog.getItem(self, "Déclencher un événement", "Événement du scénario :", noms, 0, False)
        if ok and choix and self._autoriser("declencher_evenement", evenement=dispo[noms.index(choix)].id):
            self.declencher_evenement(dispo[noms.index(choix)].id)

    def declencher_evenement(self, ev_id: str) -> bool:
        if self.partie and self.partie.declencher_evenement(ev_id):
            self.roe_box.blockSignals(True)
            self.roe_box.setCurrentIndex(list(PostureROE).index(self.partie.posture_roe))
            self.roe_box.blockSignals(False)
            self.statusBar().showMessage("Événement déclenché par l'arbitre.", 6000)
            self._rafraichir()
            return True
        return False

    # ================================================================ espaces de travail C4ISR
    def _onglet_bas(self, nom: str) -> QWidget:
        """Onglet du panneau inférieur par son rôle (indépendant de l'ordre des onglets)."""
        return {"tableau": self.onglets_suivi.widget(0), "journal": self.onglets_suivi.widget(1),
                "rejeu": self.curseur.parentWidget(), "debriefing": self.onglet_debrief}[nom]

    def naviguer(self, cle: str) -> None:
        """Change d'espace de travail : réorganise la carte, les panneaux et le panneau inférieur."""
        self.espace = cle
        b = self.nav_boutons.get(cle)
        if b is not None and not b.isChecked():
            b.setChecked(True)
        if cle == "analyse":
            self._maj_analyse()
            self._pile_vues.setCurrentWidget(self.page_analyse)
        elif cle == "rapports":
            self._maj_rapports()
            self._pile_vues.setCurrentWidget(self.page_rapports)
        else:
            self._pile_vues.setCurrentWidget(self.vue3d if self.act_3d.isChecked() else self.view)
        ouvertes = {
            "situation": {"forces", "alertes", "aide", "unite"},
            "planification": {"orbat", "theme", "couches", "aide", "unite", "liste"},
            "simulation": {"forces", "alertes", "aide"},
            "decision": {"aide", "unite"},
            "analyse": {"forces", "alertes", "aide"},
            "rapports": {"forces", "alertes", "aide"},
        }[cle]
        for nom, sec in (("forces", self.sec_forces), ("alertes", self.sec_alertes), ("orbat", self.sec_orbat),
                         ("theme", self.sec_theme),
                         ("couches", self.sec_couches), ("aide", self.sec_aide), ("unite", self.sec_unite),
                         ("cellule", self.sec_cellule), ("liste", self.sec_liste_unites)):
            sec.basculer(nom in ouvertes)
        self.dock_carte.show()
        # pages plein écran (Analyse, Rapports) : le panneau « Aide à la décision », sans objet ici, laisse la
        # largeur au contenu (tableaux, chronologie) ; il revient sur les pages cartographiques
        self.dock_details.setVisible(cle not in ("analyse", "rapports"))
        # Navigation secondaire : UNE source de vérité (ONGLET_BAS_PAR_ESPACE). L'onglet du panneau inférieur est
        # toujours celui associé à la page principale ; il est sélectionné AVANT de réduire le panneau, sinon
        # l'onglet laissé par la page précédente (ex. Rejeu) resterait surligné sous « Rapports ».
        onglet, hauteur = ONGLET_BAS_PAR_ESPACE[cle]
        self.panneau_bas.selectionner(self._onglet_bas(onglet), rouvrir=(hauteur != "reduit"))
        if hauteur == "agrandi":
            self.panneau_bas.agrandir()
        elif hauteur == "normal":
            if self.panneau_bas.etat != "normal" or self.dock_suivi.isHidden():
                self.panneau_bas.restaurer()
        else:
            self.panneau_bas.reduire()
        if cle == "decision":
            self.dock_details.raise_()

    def _ouvrir_calques(self) -> None:
        self.dock_carte.show()
        for sec in (self.sec_theme, self.sec_couches):
            sec.basculer(True)
        self.dock_carte.widget().ensureWidgetVisible(self.sec_couches)

    def _construire_tableau_bord(self) -> QWidget:
        """Onglet « Tableau de bord » : état des forces, courbes, indicateurs clés, journal."""
        w = QWidget()
        g = QHBoxLayout(w)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(8)
        self.etat_forces = tbd.EtatForces()
        g.addWidget(tbd.Carte("État des forces", self.etat_forces), 3)
        self.graphe_resultats = tbd.GraphiqueLignes()
        g.addWidget(tbd.Carte("Résultats de la simulation — potentiel de combat (% initial)", self.graphe_resultats), 5)
        kpi = QWidget()
        lk = QGridLayout(kpi)
        lk.setContentsMargins(0, 0, 0, 0)
        lk.setVerticalSpacing(4)
        self.anneau_objectifs = tbd.AnneauKPI()
        lib = QLabel("Contrôle instantané\ndes objectifs", objectName="kpi_libelle")
        lib.setToolTip("Part de la valeur des objectifs occupée par une unité amie AU TOUR COURANT (présence "
                       "momentanée). Ce n'est pas l'évaluation d'un objectif de fin d'exercice.")
        lk.addWidget(lib, 0, 0)
        lk.addWidget(self.anneau_objectifs, 0, 1, Qt.AlignRight)
        self.kpi_pertes = tbd.CarteKPI("Pertes", "✚")
        self.kpi_tours = tbd.CarteKPI("Tours restants", "⏱")
        self.kpi_cda = tbd.CarteKPI("Charge décisionnelle", "◈")
        for i, k in enumerate((self.kpi_pertes, self.kpi_tours, self.kpi_cda), start=1):
            lk.addWidget(k, i, 0, 1, 2)
        g.addWidget(tbd.Carte("Indicateurs clés", kpi), 3)
        self.mini_journal = QListWidget(objectName="console")
        self.mini_journal.setItemDelegate(DelegueHtml(self.mini_journal))
        carte_j = tbd.Carte("Journal d'événements", self.mini_journal)
        voir = QPushButton("Voir tout →")
        voir.setFlat(True)
        voir.clicked.connect(lambda: self.onglets_suivi.setCurrentIndex(1))
        carte_j.ajouter_entete(voir)
        g.addWidget(carte_j, 5)
        return w

    def _construire_page_analyse(self) -> QWidget:
        page = PageAnalyse(self)
        self.kpi_analyse = page.kpi
        self.graphe_cda = page.graphe_cda
        self.barres_cda = page.barres_cda
        self.graphe_potentiel = page.graphe_potentiel
        self.table_analyse = page.table
        return page

    def _construire_page_rapports(self) -> QWidget:
        page = PageRapports(self._exporter_journal, self._exporter_json, self)
        page.evenementChoisi.connect(self._rejouer_evenement)
        self.rapport_meta = page.meta
        self.b_ouvrir_rex = page.b_ouvrir_rex
        self.chrono_rapport = page.chrono
        self.synthese_rapport = page.synthese
        self.table_peda = page.table_peda
        self.carte_peda = page.carte_peda
        self._dernier_rex = None
        return page

    def _camp_ami(self) -> str:
        return self.vue_camp or "blue"

    def _maj_tableau_bord(self) -> None:
        """Met à jour l'en-tête, les forces, les alertes et l'onglet Tableau de bord (brouillard respecté)."""
        p = self.partie
        if not p:
            return
        ami = self._camp_ami()
        adv = "red" if ami == "blue" else "blue"
        etat = ("Terminée" if p.terminee() else "En cours")
        tour_txt = f"Tour {min(p.tour, p.tour_max)}/{p.tour_max}"
        self.statut_sim.setText(tour_txt if getattr(self, "_statut_compact", False) else f"● {etat} · {tour_txt}")
        self.statut_sim.setToolTip(f"Partie {etat.lower()} · {tour_txt}")
        self.statut_sim.setProperty("termine", "true" if p.terminee() else "false")
        self.statut_sim.style().unpolish(self.statut_sim)
        self.statut_sim.style().polish(self.statut_sim)
        s_ami = synthese.synthese_forces(p, ami, self.vue_camp)
        s_adv = synthese.synthese_forces(p, adv, self.vue_camp)
        self.forces.definir(s_ami, s_adv)
        al = synthese.alertes(p, self.vue_camp, n=6)
        self.alertes.definir(al)
        self.sec_alertes.entete.setText(f"Alertes récentes  ({len(al)})" if al else "Alertes récentes")
        self.etat_forces.definir(s_ami, s_adv)
        series = synthese.serie_potentiel(p, self.vue_camp)
        self.graphe_resultats.definir([(f"{synthese.NOMS_CAMP[c]}", style.BLEU_AMI if c == "blue" else style.ROUGE_HOSTILE,
                                        pts) for c, pts in series.items()])
        self.anneau_objectifs.definir(synthese.controle_objectifs(p, ami) if p.objectifs else None,
                                      style.BLEU_AMI if ami == "blue" else style.ROUGE_HOSTILE)
        p_ami, p_adv = synthese.pertes(p, ami, self.vue_camp), synthese.pertes(p, adv, self.vue_camp)
        self.kpi_pertes.definir(f"{p_ami} / {p_adv}", "amies / adverses" + (" (constatées)" if self.vue_camp else ""),
                                style.ROUGE_HOSTILE if p_ami else None)
        restants = max(0, p.tour_max - p.tour + 1)
        self.kpi_tours.definir(f"{restants}", f"sur {p.tour_max} · {p.heure}")
        ind = indicateurs(p)
        cda_ami = ind[ami]["cda_serie"][-1]["cda"] if ind[ami]["cda_serie"] else 0.0
        self.kpi_cda.definir(f"{cda_ami:.0f}", "CDA(t) /100",
                             style.ROUGE_HOSTILE if cda_ami >= 66 else (style.OR_TACTIQUE if cda_ami >= 40 else style.VERT_RADAR))
        self.mini_journal.clear()
        evts = [e for e in p.journal.evenements if visible_par(e, self.vue_camp)][-12:]
        for e in evts:
            brut, riche = ligne_journal(e, self.vue_camp, self.partie.tour_max)
            it = QListWidgetItem(brut)
            it.setData(DelegueHtml.ROLE_HTML, riche)
            self.mini_journal.addItem(it)
        self.mini_journal.scrollToBottom()
        self.aide.definir_mission(getattr(self, "mission_scenario", "—"),
                                  LIBELLES_ROE[p.posture_roe] + (" · LAD active" if p.lad else ""))
        self._maj_frise()
        self._maj_orbat()
        if self.roe_box.currentData() != p.posture_roe:
            self.roe_box.blockSignals(True)
            self.roe_box.setCurrentIndex(list(PostureROE).index(p.posture_roe))
            self.roe_box.blockSignals(False)
        if self.espace == "analyse":
            self._maj_analyse()
        elif self.espace == "rapports":
            self._maj_rapports()

    def _maj_orbat(self) -> None:
        """Arbre de l'ordre de bataille avec potentiel agrégé et disponibilité (CdC § 5.3, § 10).
        Brouillard de guerre : en vue de camp, seul l'ORBAT ami est affiché."""
        from wargame.moteur.orbat import LIBELLES_ECHELON, indicateurs_formation
        p = self.partie
        orbat = getattr(self, "orbat", {}) or {}
        ouverts = {it.text(0) for it in self._items_arbre(self.arbre_orbat) if it.isExpanded()}
        premier = self.arbre_orbat.topLevelItemCount() == 0
        self.arbre_orbat.clear()
        if not p or not orbat:
            self.sec_orbat.setVisible(False)
            return
        self.sec_orbat.setVisible(True)
        par_nom = {u.nom: u for u in p.unites.values()}
        couleurs = {"blue": style.BLEU_AMI, "red": style.ROUGE_HOSTILE}

        def ajouter(f, parent_item):
            ind = indicateurs_formation(f, par_nom)
            it = QTreeWidgetItem([f.nom, f"{ind['actives']}/{ind['total']}", f"{ind['potentiel_pct']:.0f} %"])
            infos = [f"{f.nom} — {LIBELLES_ECHELON.get(f.echelon, f.echelon)}",
                     f"Disponibilité : {ind['disponibilite_pct']:.0f} % ({ind['actives']}/{ind['total']} bataillons)"]
            if f.source:
                infos.append(f"Source : {f.source['ref']} — {f.source['url']}")
            if f.hypothese:
                infos.append(f"Hypothèse : {f.hypothese}")
            infos.append(f"Logistique moyenne : {ind['logistique_pct']:.0f} % · Σ VPC : {ind['vpc']:.0f}")
            it.setToolTip(0, "\n".join(infos))
            it.setForeground(0, QColor(couleurs.get(f.camp, style.INK)))
            if f.hypothese and not f.source:
                it.setText(0, f.nom + "  ◇")
            for nom in f.unites:
                u = par_nom.get(nom)
                if u is None:
                    continue
                s = u.stats.get("Santé", 100)
                ub = QTreeWidgetItem([f"{nom}", "1/1" if s > 0 else "0/1", f"{s:.0f} %" if s > 0 else "détruit"])
                ub.setData(0, Qt.UserRole, u.id if s > 0 else None)
                ub.setForeground(0, QColor(style.DIM if s <= 0 else style.INK))
                ub.setToolTip(0, f"Bataillon · {u.capacites.get('materiel', u.type)}")
                it.addChild(ub)
            for e in f.enfants:
                ajouter(e, it)
            (parent_item.addChild(it) if parent_item is not None else self.arbre_orbat.addTopLevelItem(it))
            it.setExpanded(premier and f.echelon not in ("sous_groupement",) or it.text(0) in ouverts
                           or f.nom in ouverts)

        for camp, racine in orbat.items():
            if self.vue_camp is not None and camp != self.vue_camp:
                continue
            ajouter(racine, None)
        if self._erreurs_orbat:
            self.sec_orbat.entete.setText(f"Ordre de bataille  ⚠ {len(self._erreurs_orbat)}")
            self.sec_orbat.entete.setToolTip("\n".join(self._erreurs_orbat))

    @staticmethod
    def _items_arbre(arbre):
        pile = [arbre.topLevelItem(i) for i in range(arbre.topLevelItemCount())]
        while pile:
            it = pile.pop()
            yield it
            pile.extend(it.child(i) for i in range(it.childCount()))

    def _maj_frise(self) -> None:
        p = self.partie
        if not p:
            return
        cols = []
        evts = p.journal.evenements
        prec = 0
        for snap in p.historique:
            compte: dict[str, int] = {}
            for e in evts[prec:snap["n_evt"]]:
                if self.vue_camp is not None and e.camp not in (None, self.vue_camp):
                    continue
                compte[e.type.value] = compte.get(e.type.value, 0) + 1
            prec = snap["n_evt"]
            cols.append({"tour": snap["tour"], "phase": snap["phase"], "compte": compte})
        self.frise.definir(cols, self.curseur.value())

    def _maj_analyse(self) -> None:
        if self.partie:
            self.page_analyse.rafraichir(self.partie, self.vue_camp, self._camp_ami())

    def _maj_rapports(self) -> None:
        if self.partie:
            self.page_rapports.rafraichir(self.partie, self.vue_camp, self._camp_ami(),
                                          getattr(self, "nom_scenario", "—"))

    def _maj_objectifs_pedagogiques(self) -> None:
        if self.partie:
            self.page_rapports._maj_objectifs_pedagogiques(self.partie, self.vue_camp)

    def _exporter_json(self) -> None:
        if not self.partie or not self._acces_donnees_reelles("exporter_journal_json", "Export du journal brut"):
            return
        f, _ = QFileDialog.getSaveFileName(self, "Exporter le journal brut", str(OUTPUT_DIR / "journal_partie.json"),
                                           "JSON (*.json)")
        if f:
            self.partie.journal.exporter(Path(f).with_suffix(".json"))
            self.statusBar().showMessage(f"Journal exporté : {Path(f).with_suffix('.json').name}", 6000)

    def _situation_percue(self, camp: Camp) -> tuple[dict, list[dict]]:
        """Situation perçue et informations disponibles du camp au moment de la décision (CdC § 9)."""
        from wargame.moteur.roe import confiance_iff
        p = self.partie
        contacts = p.percu[camp].contacts
        infos = [{"hex_estime": c.hex_estime, "precision_cellules": c.precision_cellules,
                  "age_tours": p.tour - c.tour_observation, "source": c.source, "capteur": c.capteur,
                  "confiance_detection": c.confiance,
                  "confiance": confiance_iff(p, camp, p.unites.get(uid))} for uid, c in contacts.items()]
        sit = {"unites_amies_actives": len(p.vivantes(camp)), "contacts": len(contacts),
               "posture_roe": p.posture_roe.value}
        return sit, infos

    def _valider_decision(self, cle: str) -> None:
        """« Valider la décision » : confirme l'ordre courant et enregistre la décision complète (CdC § 9) :
        situation perçue, informations disponibles, options envisagées, option retenue, heures de début
        et de validation. Le résultat observé est reconstruit après résolution du tour."""
        p = self.partie
        if not p or not self.unite_sel or self.unite_sel not in p.unites:
            return
        u = p.unites[self.unite_sel]
        o = p.ordres.get(u.id)
        heure_debut, t0 = getattr(self, "_debut_decision", (p.heure, None))
        duree = round(time.monotonic() - t0, 1) if t0 is not None else None
        sit, infos = self._situation_percue(u.camp)
        commun = dict(unite=u.id, heure_debut=heure_debut, duree_reflexion_s=duree,
                      situation_percue=sit, informations=infos)
        if cle.startswith("deplacement") and self._analyse_dep is not None:
            code = cle.split(":", 1)[1]
            a = self._analyse_dep
            # « recommandee » : vrai seulement pour une recommandation RÉELLE du SIAD (statut recommandée, départagée
            # ou unique) ; une option par défaut entre options équivalentes n'est pas tracée comme recommandée.
            # « par_defaut » et « selectionnee » distinguent l'option retenue par défaut et le choix du décideur.
            options = [{"code": k, "libelle": op.libelle.split(" — ")[0], "score": op.score,
                        "exposition": op.exposition, "cout_pm": op.cout_pm,
                        "recommandee": k == a.recommandee and a.est_recommandation,
                        "par_defaut": k == a.recommandee and not a.est_recommandation,
                        "selectionnee": k == code}
                       for k, op in a.options.items() if op.trouve]
            libelle = a.options[code].libelle if code in a.options else code
            p.journaliser_decision(u.camp, f"{u.nom} — {libelle} vers {self._analyse_dep_cible}",
                                   type_ordre="mouvement", cible=self._analyse_dep_cible, option=code,
                                   choix=libelle.split(" — ")[0], options=options, statut_siad=a.statut,
                                   ecart_score=a.ecart_score, critere_decisif=a.critere_decisif, **commun)
        elif cle == "attaque" and o is not None and o.type == "attaque":
            pred = self.aide.prediction
            options = [{"code": "engager", "libelle": "Engager la cible",
                        "score": pred.probabilite_succes if pred else None},
                       {"code": "ne_pas_engager", "libelle": "Ne pas engager", "score": None}]
            p.journaliser_decision(u.camp, f"{u.nom} — engagement de la cellule {o.cible_hex}"
                                   + (f" (P(succès) {pred.probabilite_succes:.0f} %)" if pred else ""),
                                   type_ordre="attaque", cible=o.cible_hex, choix="Engager la cible",
                                   options=options, statut_roe=pred.statut_roe if pred else None, **commun)
        else:
            self.statusBar().showMessage("Aucun ordre à valider pour cette unité.", 5000)
            return
        self.statusBar().showMessage("Décision validée et tracée au journal.", 5000)
        self._remplir_journal()
        self._maj_tableau_bord()

    # ================================================================ doctrine / ROE
    def _appliquer_doctrine(self, doctrine: dict) -> None:
        """Le camp Bleu (ANP) est soumis aux ROE ; posture et LAD viennent du scénario s'il les définit."""
        p = self.partie
        p.camp_roe = Camp(doctrine.get("camp", "blue"))
        p.lad = LigneArretDefinie.depuis_dict(doctrine.get("lad"))
        posture = PostureROE(doctrine.get("roe", PostureROE.ROE_2_RIPOSTE_GRADUEE.value))
        p.posture_roe = posture
        self.roe_box.blockSignals(True)
        self.roe_box.setCurrentIndex(list(PostureROE).index(posture))
        self.roe_box.blockSignals(False)
        self.view.set_lad(p.lad.cellules(p.graphe) if p.lad else [])

    def _changer_roe(self, posture) -> None:
        if not self.partie or posture is None:
            return
        self.partie.changer_posture_roe(posture)
        self.statusBar().showMessage(f"Posture d'engagement : {LIBELLES_ROE[PostureROE(posture)]}", 6000)
        if self.aide.mode == "attaque":
            self.aide.effacer("Posture ROE modifiée : relancez l'analyse pré-tir (Ctrl+clic droit).")
        self._remplir_journal()
        self._maj_unite()
        self._maj_tableau_bord()

    def _donner_ordre_tir(self, ordre: Ordre) -> bool:
        """Pose un ordre de tir en respectant les ROE : refus en ROE 1, demande de confirmation au
        Commandement de Région Militaire en cas d'alerte ROE 2. Renvoie True si l'ordre est posé."""
        p = self.partie
        u = p.unites.get(ordre.unite_id)
        if u is not None and ordre.cible_hex is not None and not p.contact_sur(u.camp, ordre.cible_hex):
            # Refus expliqué AVANT toute demande au Commandement : un tir exige une piste du camp sur la cellule.
            if self.vue_camp is None:
                texte = ("Tir impossible : cible non détectée par ce camp (vue Arbitre) — passez en vue du camp "
                         "et visez une piste")
            else:
                texte = "aucun contact identifié par vos capteurs sur cette cellule : tir impossible"
            self.statusBar().showMessage(f"⛔ {texte}", 12000)
            return False
        try:
            p.donner_ordre(ordre)
            return True
        except ViolationROE as exc:
            ev = exc.evaluation
            texte = ev.message if self.vue_camp is None else (ev.message_joueur or ev.message)
            if not ev.requiert_autorisation:
                self.statusBar().showMessage(f"⛔ {texte}", 10000)
                self._remplir_journal()
                self._maj_tableau_bord()
                return False
            self.audio.annoncer("roe_alerte")
            reponse = QMessageBox.question(
                self, "Confirmation — Commandement de Région Militaire",
                f"{texte}\n\nLe Commandement de Région Militaire confirme-t-il l'engagement ?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reponse != QMessageBox.Yes:
                self.statusBar().showMessage("Tir suspendu : confirmation du Commandement non obtenue.", 8000)
                self._remplir_journal()
                self._maj_tableau_bord()
                return False
            ordre.autorisation_commandement = True
            try:
                p.donner_ordre(ordre)
            except RuntimeError as exc:                # ex. aucun contact sur la cellule : refus neutre
                self.statusBar().showMessage(f"⛔ {exc}", 10000)
                return False
            self.statusBar().showMessage("Tir autorisé par le Commandement de Région Militaire.", 8000)
            return True
        except RuntimeError as exc:                    # après ViolationROE (sous-classe) : refus hors ROE
            self.statusBar().showMessage(f"⛔ {exc}", 10000)
            return False

    # ================================================================ aide à la décision
    def _carte_menace_percue(self, camp_ami: Camp) -> dict[int, float]:
        """Carte de menace adverse : réelle en vue Arbitre, reconstruite depuis les seuls contacts
        (positions estimées) en vue filtrée — l'aide à la décision respecte le brouillard de guerre."""
        p = self.partie
        if self.vue_camp is not None:
            # même calcul que les postes réseau, à perception identique (wargame.moteur.menace)
            return carte_menace_estimee(pistes_du_camp(p, camp_ami), p.graphe)
        ennemis = [v for v in p.unites.values() if v.camp != camp_ami and v.stats.get("Santé", 100) > 0]
        return calculer_carte_menace(ennemis, p.graphe)

    def _dessiner_options(self, analyse, active: str | None) -> None:
        """Superpose les deux itinéraires : Alpha (vert radar), Bravo (cyan) ; l'option active est opaque."""
        overlay: dict[int, QColor] = {}
        for code, rgb in (("alpha", (16, 185, 129)), ("bravo", (34, 211, 238))):
            o = analyse.options[code]
            if code == active:
                continue
            for h in o.cellules:
                overlay[h] = QColor(*rgb, 70)
        if active and analyse.options[active].trouve:
            rgb = (16, 185, 129) if active == "alpha" else (34, 211, 238)
            for h in analyse.options[active].cellules:
                overlay[h] = QColor(*rgb, 170)
            overlay[analyse.options[active].cellules[-1]] = QColor(245, 158, 11, 190)
        self.view.set_overlay(overlay)

    def _appliquer_option_deplacement(self, code: str) -> None:
        """Bouton « Appliquer » du widget : remplace l'ordre de mouvement par l'itinéraire choisi."""
        p, a = self.partie, self._analyse_dep
        if not p or a is None or p.phase != Phase.ORDRES or self._analyse_dep_unite not in p.unites:
            return
        o = a.options.get(code)
        if o is None or not o.trouve:
            return
        p.donner_ordre(Ordre(self._analyse_dep_unite, "mouvement", self._analyse_dep_cible, itineraire=list(o.cellules)))
        self.aide.marquer_appliquee(code)
        self._dessiner_options(a, code)
        self.statusBar().showMessage(f"Ordre mis à jour : {o.libelle} ({o.nb_cellules} cellules).", 5000)
        self._remplir_journal()
        self._maj_unite()

    def _terminer_partie_arbitre(self) -> None:
        """Permet à l'Arbitre de clore la partie à tout moment avant la fin du temps imparti."""
        if not self.partie or self.partie.terminee():
            return
        if not self._autoriser("modifier_etat", action_arbitre="terminer_partie"):
            return
        rep = QMessageBox.question(
            self, "Terminer la partie",
            "Voulez-vous mettre fin à la partie immédiatement et afficher le bilan final ?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if rep != QMessageBox.Yes:
            return
        if self.serveur is not None:
            self.serveur.terminer_partie("Arrêt anticipé décidé par l'Arbitre")
        else:
            self.partie.force_terminee = True
            self.partie._log(TypeEvt.SYSTEME, None, "Fin de partie anticipée décidée par l'Arbitre.")
        self.bouton.setEnabled(False)
        self.b_terminer.setEnabled(False)
        self.b_auto.setChecked(False)
        self.minuteur.arreter()
        self._rafraichir()
        self.onglets_suivi.setCurrentWidget(self.onglet_debrief)
        self.statusBar().showMessage("Partie terminée par l'Arbitre : bilan final disponible.", 10000)

    def _maj_rapport_force(self) -> None:
        """Jauge Balance of Power : Σ VPC par camp. En vue filtrée, la force adverse n'est
        estimée qu'à partir des unités détectées (contacts)."""
        p = self.partie
        if not p:
            return
        if self.vue_camp is None:
            r = rapport_de_force(p)
            self.jauge_force.definir(r["blue"], r["red"])
            tot = (r["blue"] + r["red"]) or 1.0
            pb, pr = 100.0 * r["blue"] / tot, 100.0 * r["red"] / tot
            self.lbl_combat_pct.setText(f"{pb:.0f}% — {pr:.0f}%")
            return
        ami = Camp(self.vue_camp)
        f_ami = sum(combat.vpc_unite(u) for u in p.vivantes(ami))
        # force adverse : pistes seules, potentiel nominal du type perçu (jamais la santé ni la survie réelles)
        f_adv = force_estimee(pistes_du_camp(p, ami))
        b, r = (f_ami, f_adv) if ami == Camp.BLEU else (f_adv, f_ami)
        self.jauge_force.definir(b, r, estime=True)
        tot = (b + r) or 1.0
        self.lbl_combat_pct.setText(f"Est. {100 * b / tot:.0f} % — {100 * r / tot:.0f} %")

    # ================================================================ rejeu
    def _rejouer_evenement(self, indice_evt: int) -> None:
        """Chronologie → rejeu : ouvre l'instantané qui suit immédiatement l'événement (premier instantané dont le
        journal contient cet événement). Réutilise le rejeu existant, sans nouveau mécanisme."""
        p = self.partie
        if not p or not p.historique:
            return
        k = next((i for i, h in enumerate(p.historique) if h.get("n_evt", 0) > indice_evt), len(p.historique) - 1)
        self.naviguer("simulation")
        self.curseur.setValue(k)
        self._rejouer(k)
        e = p.journal.evenements[indice_evt]
        self.statusBar().showMessage(f"Rejeu : état de la carte après « {e.message[:70]} » (instantané {k + 1}/"
                                     f"{len(p.historique)}).", 8000)

    def _basculer_verite(self, coche: bool) -> None:
        """Superposition de la vérité terrain au rejeu : en vue filtrée, soumise au même contrôle que la vue
        Arbitre ; refusée, la case est décochée et rien n'est affiché."""
        if coche and not self._acces_donnees_reelles("superposer_verite_terrain", "Superposition de la vérité terrain"):
            self.cb_verite.blockSignals(True)
            self.cb_verite.setChecked(False)
            self.cb_verite.blockSignals(False)
            self.view.clear_verite_terrain()
            return
        self._rejouer(self.curseur.value())

    def _rejouer(self, k: int) -> None:
        p = self.partie
        if not p or k >= len(p.historique):
            return
        self.view.clear_verite_terrain()
        if k == len(p.historique) - 1:
            self.rejeu_ecart.setText("")
            self._rafraichir()
            return
        h = p.historique[k]
        fantomes = [SimpleNamespace(id=uid, camp=p.unites[uid].camp, type=p.unites[uid].type, nom=p.unites[uid].nom,
                                    hex_id=hx, stats={"Santé": s}) for uid, (hx, s) in h["unites"].items()]
        if self.vue_camp is None:
            # vue Arbitre : la situation affichée EST la vérité terrain
            self.view.draw_units(fantomes, {f.id for f in fantomes}, {})
            self.rejeu_ecart.setText("Vue Arbitre : situation réelle. Choisissez la vue Bleu ou Rouge pour comparer "
                                     "le perçu au réel." if self.cb_verite.isChecked() else "")
        else:
            # situation PERÇUE à l'instant t : unités amies + contacts tels qu'enregistrés à t
            amis = {f.id for f in fantomes if f.camp.value == self.vue_camp}
            contacts_t = {uid: SimpleNamespace(hex_estime=hx, tour_observation=t_obs, precision_cellules=prec)
                          for uid, (hx, t_obs, prec) in h.get("contacts", {}).get(self.vue_camp, {}).items()}
            self.view.draw_units(fantomes, amis, contacts_t)
            ennemis = [f for f in fantomes if f.camp.value != self.vue_camp and f.stats["Santé"] > 0]
            if self.cb_verite.isChecked():
                self.view.set_verite_terrain([(f.hex_id, f.type, f.nom) for f in ennemis])
                inconnus = [f for f in ennemis if f.id not in contacts_t]
                ecarts = [p.graphe.distance(contacts_t[f.id].hex_estime, f.hex_id)
                          for f in ennemis if f.id in contacts_t and f.hex_id in p.graphe.qr
                          and contacts_t[f.id].hex_estime in p.graphe.qr]
                moy = sum(ecarts) / len(ecarts) if ecarts else 0.0
                self.rejeu_ecart.setText(
                    f"Écart réel / perçu : {len(ennemis)} unité(s) ennemie(s) réelle(s) · {len(contacts_t)} contact(s) · "
                    f"<b style='color:{style.ROUGE_HOSTILE}'>{len(inconnus)} non détectée(s)</b> · "
                    f"erreur moyenne de localisation {moy:.1f} cellule(s).")
            else:
                self.rejeu_ecart.setText("")
        self.view.set_fog(None)
        self.rejeu_titre.setText(f"Rejeu : tour {h['tour']} · {h['heure']} · après « {h['phase']} » "
                                 f"({k + 1}/{len(p.historique)})")
        self._remplir_journal(h["n_evt"])
        self.frise.definir(self.frise.colonnes, k)

    def _exporter_journal(self) -> None:
        """Exporte le rapport REX (HTML autonome et imprimable) ou le journal brut (JSON), selon le filtre."""
        if not self.partie or not self._acces_donnees_reelles("exporter_rex", "Export du rapport REX / journal"):
            return
        f, filtre = QFileDialog.getSaveFileName(
            self, "Exporter le journal", str(OUTPUT_DIR / "rapport_rex.html"),
            "Rapport REX / AAR (*.html);;Journal brut (*.json)")
        if not f:
            return
        chemin = Path(f)
        if chemin.suffix.lower() == ".json" or ("json" in filtre and chemin.suffix.lower() != ".html"):
            self.partie.journal.exporter(chemin.with_suffix(".json"))
            self.statusBar().showMessage(f"Journal exporté : {chemin.with_suffix('.json').name}", 6000)
            return
        from wargame.moteur.rapport_rex import generer_rapport_rex
        sortie = generer_rapport_rex(self.partie, chemin.with_suffix(".html"),
                                     nom_scenario=getattr(self, "nom_scenario", None))
        self._dernier_rex = sortie
        self.page_rapports.dernier_rex = sortie
        self.b_ouvrir_rex.setEnabled(True)
        self.statusBar().showMessage(f"Rapport REX généré : {sortie.name}", 6000)

    # ================================================================ carte
    def _set_mode(self, mode: str) -> None:
        if not self.carte:
            return
        lo, hi = self.view.apply_mode(mode)
        label, _, _, stops = th.MODES[mode]
        self.legend_title.setText(label)
        if mode == "terrain":
            present = sorted(set(self.carte.hex["terrain_type"].astype(str)))
            items = [f'<span style="color:{th.TERRAIN_COLORS.get(t, "#d9cf9c")};font-size:16px">■</span> {t}' for t in present]
        else:
            items = [f'<span style="color:{th.ramp(lo + (hi - lo) * k / 4, lo, hi, stops).name()};font-size:16px">■</span> '
                     f'{lo + (hi - lo) * k / 4:,.1f}'.replace(",", " ") for k in range(5)]
        self.legend.setText("<br>".join(items))

    def _on_select(self, hex_id: int) -> None:
        if getattr(self, "_en_selection", False):
            return
        self._en_selection = True
        try:
            row = self.carte.row(hex_id)
            for i, (field, _, unit, dec) in enumerate(FICHE):
                v = row.get(field, None)
                if v is None or (isinstance(v, float) and math.isnan(v)):
                    txt = "—"
                elif isinstance(v, str):
                    txt = v
                elif field in ("id", "q", "r"):
                    txt = str(int(v))
                else:
                    txt = f"{float(v):,.{dec}f}".replace(",", " ") + (f" {unit}" if unit else "")
                self.fiche.setItem(i, 1, QTableWidgetItem(txt))

            # Sélection directe de l'unité présente sur cette cellule au clic gauche
            if self.partie:
                occupant = next((u for u in self.partie.unites.values()
                                 if u.hex_id == hex_id and u.stats.get("Santé", 0) > 0
                                 and (self.vue_camp is None or u.camp.value == self.vue_camp)), None)
                if occupant is not None and occupant.id != self.unite_sel:
                    self._choisir_unite(occupant.id)
                    if hasattr(self, "sec_unite"):
                        self.sec_unite.basculer(True)
                    if hasattr(self, "sec_aide"):
                        self.sec_aide.basculer(True)
        finally:
            self._en_selection = False

    def _on_hover(self, hex_id: int, x: float, y: float, px: int, py: int) -> None:
        if not self.carte:
            return
        pos = f"UTM 30N   X {x:,.0f}   Y {y:,.0f}".replace(",", " ")
        if hex_id < 0:
            self.statusBar().showMessage(pos)
            self.hud.cacher()
            return
        r = self.carte.row(hex_id)
        self.statusBar().showMessage(f"Cellule {hex_id}  (q={r.q}, r={r.r})   ·   {r.terrain_type}   ·   {pos}")
        occupant = None
        if self.partie:
            for u in self.partie.unites.values():
                if u.hex_id == hex_id and u.stats.get("Santé", 100) > 0 and self.vue_camp in (None, u.camp.value):
                    occupant = u
                    break
        lignes = [f"Terrain : {r.terrain_type}", f"Altitude : {float(r.z_mean):,.0f} m".replace(",", " "),
                  f"Pente : {float(r.slope_deg):,.1f} °".replace(",", " "),
                  f"Couvert : {float(r.couvert):,.2f}".replace(",", " ")]
        if occupant is not None:
            lignes.append(f"Unité : {occupant.nom} ({NOMS_CAMP[occupant.camp.value]})")
        self.hud.afficher(QPoint(px, py), f"Cellule {hex_id}", lignes)
