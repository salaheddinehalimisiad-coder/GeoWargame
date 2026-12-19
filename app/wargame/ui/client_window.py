"""Fenêtre dédiée au commandant Bleu ou Rouge, en mode réseau multi-postes.

Contrairement à la fenêtre Arbitre (`main_window.MainWindow`), cette fenêtre n'a JAMAIS accès à
l'état réel de la partie : elle n'affiche que les derniers messages `perceived_state` reçus de
l'Arbitre (unités amies + contacts détectés, déjà filtrés côté serveur). Aucun bouton de bascule
de vue ni d'accès « Arbitre » n'existe ici — impossible de tricher depuis ce poste.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (QDockWidget, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QToolBar, QVBoxLayout, QWidget)

from wargame.moteur.aide_decision import evaluer_options_deplacement, evaluer_prediction_combat
from wargame.moteur.deplacement import Graphe, calculer_carte_menace
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp, TYPES_MOTORISES, Unite
from wargame.reseau.client import ClientCommandant
from wargame.sig.carte import FICHE, Carte
from wargame.ui import style
from wargame.ui.aide_decision_widget import AideDecisionWidget
from wargame.ui.audio import GestionnaireAudio
from wargame.ui.carte_view import CarteView
from wargame.ui.cible_dialog import SubsystemTargetDialog
from wargame.ui.fiche_unite import remplir_jauges_et_systemes, vider_layout
from wargame.ui.hex_hud import HexHud
from wargame.ui.widgets import Panneau

NOMS_CAMP = {"blue": "Bleu", "red": "Rouge"}


class ClientWindow(QMainWindow):
    """Poste de commandement réseau (Bleu ou Rouge) : carte + ordres transmis à l'Arbitre."""

    etat_recu = Signal(dict)          # relais thread-safe : le thread réseau émet, le thread Qt affiche
    message_recu = Signal(dict)       # ordres_refuses / orders_ack / erreur

    def __init__(self, carte_path: Path, host: str, port: int, role: str,
                 client: ClientCommandant | None = None):
        super().__init__()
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

        self.audio = GestionnaireAudio(self, camp_ecoute={"bleu": "blue", "rouge": "red"}[role])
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
            self.client = ClientCommandant(host, port, role)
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
        self.client = ClientCommandant(self.host, self.port, self.role)
        if self._connecter():
            self.minuteur_reconnexion.stop()
            self.journal.clear()                       # l'Arbitre renvoie tout l'historique
            self._tour_affiche = None

    def _statut(self, texte: str, objet: str) -> None:
        self.statut.setText(texte)
        self.statut.setObjectName(objet)
        self.statut.style().unpolish(self.statut)
        self.statut.style().polish(self.statut)

    # ---------------------------------------------------------------- construction
    def _barre(self, host: str, port: int) -> None:
        tb = QToolBar("Commande", self)
        tb.setMovable(False)
        self.addToolBar(tb)
        self.horloge = QLabel("—", objectName="horloge")
        self.statut = QLabel(f"● Connexion à {host}:{port}…", objectName="pastille_attente")
        self.roe = QLabel("", objectName="pastille_attente")
        self.roe.setToolTip("Posture des règles d'engagement fixée par l'Arbitre (doctrine du scénario)")
        for w in (self.horloge, self.statut, self.roe):
            tb.addWidget(w)
        tb.addSeparator()
        espace = QWidget()
        espace.setSizePolicy(espace.sizePolicy().horizontalPolicy().Expanding, espace.sizePolicy().verticalPolicy())
        tb.addWidget(espace)
        for txt, sc, fn in (("Ajuster", "F", lambda: self.view.fit()),
                            ("Zoom +", QKeySequence.ZoomIn, lambda: self.view.scale(1.25, 1.25)),
                            ("Zoom −", QKeySequence.ZoomOut, lambda: self.view.scale(0.8, 0.8))):
            tb.addAction(QAction(txt, self, shortcut=sc, triggered=fn))
        tb.addSeparator()
        self.bouton_valider = QPushButton("TRANSMETTRE MES ORDRES", objectName="valider")
        self.bouton_valider.clicked.connect(self._transmettre_ordres)
        tb.addWidget(self.bouton_valider)

    def _panneau_details(self) -> None:
        p = Panneau()
        self.unite_box = QWidget()
        self.unite_lay = QVBoxLayout(self.unite_box)
        self.unite_lay.setContentsMargins(0, 0, 0, 0)
        self.unite_lay.addWidget(QLabel("Aucune unité sélectionnée.", objectName="sous_titre"))
        p.ajouter("Unité sélectionnée", self.unite_box)
        self.aide = AideDecisionWidget()
        self.aide.optionChoisie.connect(self._appliquer_option_deplacement)
        p.ajouter("Aide à la décision (SIAD)", self.aide)
        self.liste_unites = QListWidget()
        self.liste_unites.itemClicked.connect(lambda it: self._choisir_unite(it.data(Qt.UserRole)))
        p.ajouter("Mes unités", self.liste_unites)
        self.fiche = QTableWidget(len(FICHE), 2)
        self.fiche.setHorizontalHeaderLabels(["Attribut", "Valeur"])
        self.fiche.verticalHeader().hide()
        self.fiche.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, (_, label, _, _) in enumerate(FICHE):
            self.fiche.setItem(i, 0, QTableWidgetItem(label))
        p.ajouter("Cellule", self.fiche, ouverte=False)
        self.journal = QListWidget(objectName="console")
        p.ajouter("Journal", self.journal)
        p.setMinimumWidth(320)
        d = QDockWidget("Détails", self)
        d.setWidget(p)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.RightDockWidgetArea, d)

    def _menus(self) -> None:
        m = self.menuBar().addMenu("&Partie")
        m.addAction(QAction("Quitter", self, shortcut=QKeySequence.Quit, triggered=self.close))
        h = self.menuBar().addMenu("&Aide")
        h.addAction(QAction("Raccourcis…", self, triggered=lambda: QMessageBox.information(
            self, "Raccourcis", "Clic D : mouvement · Ctrl+Clic D : attaque / tir ciblé\n"
                                "Sélectionnez vos unités puis transmettez vos ordres quand vous êtes prêt.")))

    # ---------------------------------------------------------------- flux réseau -> affichage
    def _afficher_etat(self, msg: dict) -> None:
        if msg.get("type") == "deconnecte":
            self._statut("● Connexion à l'Arbitre perdue — reconnexion automatique…", "pastille_alerte")
            self.bouton_valider.setEnabled(False)
            if not self.minuteur_reconnexion.isActive():
                self.minuteur_reconnexion.start()
            return
        self.dernier_etat = msg
        self.horloge.setText(f"TOUR {msg['tour']:02d}/{msg['tour_max']:02d}   ·   {msg['heure']}")
        en_attente = msg.get("en_attente_ordres", False)
        roe = msg.get("roe") or {}
        self.roe.setText(f"ROE : {roe['libelle']}" if roe.get("soumis") else "")
        self.roe.setVisible(bool(roe.get("soumis")))
        if roe.get("lad", []) != self._lad_affichee:
            self._lad_affichee = list(roe.get("lad", []))
            self.view.set_lad(self._lad_affichee)
        nouveau_tour = msg["tour"] != self._tour_affiche
        self._tour_affiche = msg["tour"]
        if en_attente and not nouveau_tour:
            pass                     # simple rafraîchissement (action d'arbitrage) : ordres préparés conservés
        elif en_attente:
            self.ordres_en_cours.clear()
            self.statut.setText("En attente de vos ordres")
            self.statut.setObjectName("pastille_ok")
            self.bouton_valider.setEnabled(True)
        else:
            self.statut.setText("Ordres transmis — en attente de l'adversaire / résolution…")
            self.statut.setObjectName("pastille_attente")
            self.bouton_valider.setEnabled(False)
        self.statut.style().unpolish(self.statut)
        self.statut.style().polish(self.statut)

        unites = {u["id"]: u for u in msg["unites"]}
        self._unites = unites
        objets = {uid: SimpleNamespace(id=uid, nom=u["nom"], type=u["type"], hex_id=u["hex_id"], stats=u["stats"],
                                       sous_systemes=u.get("sous_systemes", {}),
                                       camp=SimpleNamespace(value=u["camp"])) for uid, u in unites.items()}
        contacts = {c["unite_id"]: SimpleNamespace(hex_estime=c["hex_estime"], precision_cellules=c["precision_cellules"])
                   for c in msg["contacts"]}
        self.view.draw_units(objets.values(), set(objets), contacts)
        self.view.set_fog(set(msg["cellules_vues"]))

        self.liste_unites.clear()
        for uid, u in unites.items():
            if u["camp"] != self.client.camp or u["stats"].get("Santé", 100) <= 0:
                continue
            it = QListWidgetItem(f"{u['nom']}\n{u['type']} · santé {u['stats'].get('Santé', 100):.0f} %")
            it.setForeground(QColor(style.BLUE_SIDE if u["camp"] == "blue" else style.RED_SIDE))
            it.setData(Qt.UserRole, uid)
            self.liste_unites.addItem(it)

        self.audio.sur_journal_reseau(msg.get("journal", []))
        for e in msg.get("journal", []):
            self.journal.addItem(f"[T{e['tour']:02d}·{e['phase'][:4].upper()}] {e['message']}")
        self.journal.scrollToBottom()
        if self.unite_sel:
            self._maj_unite()
        if msg.get("termine") and not self._fin_annoncee:
            self._fin_annoncee = True
            self.audio.annoncer("fin_mission")
            self.bouton_valider.setEnabled(False)
            QMessageBox.information(self, "Partie terminée", "La partie est terminée : consultez le débriefing "
                                    "sur le poste Arbitre.")

    def _traiter_message(self, msg: dict) -> None:
        """Réponses de l'Arbitre aux ordres transmis : refus ROE, alerte ROE 2, accusé, erreur."""
        t = msg.get("type")
        if t == "orders_ack":
            self.statut.setText("Ordres acceptés — en attente de l'adversaire / résolution…")
            return
        if t == "erreur":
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
                    self.journal.addItem(f"✔ {nom} : tir autorisé par le Commandement de Région Militaire")
                    continue
            self.ordres_en_cours.pop(uid, None)
            self.journal.addItem(f"⛔ {nom} : ordre de tir refusé — {r.get('message', '')}")
        self.journal.scrollToBottom()
        if msg.get("en_attente"):
            # l'Arbitre attend la retransmission des ordres après la décision du Commandement
            self.client.envoyer_ordres(list(self.ordres_en_cours.values()))
        self._maj_unite()

    # ---------------------------------------------------------------- interaction
    def _choisir_unite(self, uid: str) -> None:
        self.unite_sel = uid
        u = self._unites.get(uid)
        if u:
            self.view.select(u["hex_id"])
        self._maj_unite()

    def _maj_unite(self) -> None:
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
            self.unite_lay.addWidget(QLabel(f"Ordre en attente de transmission : {o.type} vers {o.cible_hex}" if o
                                            else "Aucun ordre préparé.", objectName="sous_titre"))
        en_ordres = bool(self.dernier_etat and self.dernier_etat.get("en_attente_ordres"))
        if en_ordres and u["camp"] == self.client.camp and u["stats"].get("Munitions", 0) > 0 and u["stats"].get("Santé", 0) > 0:
            deja_veille = o is not None and o.type == "veille"
            btn_veille = QPushButton("🔇 Annuler la veille" if deja_veille else "👁 Passer en veille (Overwatch)")
            btn_veille.clicked.connect(lambda _=None, uid=u["id"]: self._donner_ordre_veille(uid))
            self.unite_lay.addWidget(btn_veille)

    def _donner_ordre_veille(self, uid: str) -> None:
        if not self.dernier_etat or not self.dernier_etat.get("en_attente_ordres"):
            return
        actuel = self.ordres_en_cours.get(uid)
        if actuel and actuel.type == "veille":
            self.ordres_en_cours.pop(uid, None)
        else:
            self.ordres_en_cours[uid] = Ordre(uid, "veille", None)
        self._maj_unite()

    def _unite_obj(self, u: dict) -> Unite:
        return Unite(u["id"], u["nom"], Camp(u["camp"]), u["type"], int(u["hex_id"]),
                     float(u.get("points_mouvement", 10.0) or 10.0),
                     stats=dict(u.get("stats") or {}),
                     sous_systemes=dict(u.get("sous_systemes") or {}),
                     capacites=dict(u.get("capacites") or {}))

    def _carte_menace_percue(self) -> dict[int, float]:
        camp_adverse = Camp.ROUGE if self.client.camp == "blue" else Camp.BLEU
        ennemis = [self._unite_obj(u) for u in self._unites.values() if u["camp"] != self.client.camp]
        return calculer_carte_menace(ennemis, self.graphe, camp_adverse)

    def _appliquer_option_deplacement(self, code: str) -> None:
        if not self._analyse_dep or not self._analyse_dep_unite or self._analyse_dep_cible is None:
            return
        opt = self._analyse_dep.options.get(code)
        if not opt or not opt.trouve:
            return
        self.ordres_en_cours[self._analyse_dep_unite] = Ordre(
            self._analyse_dep_unite, "mouvement", self._analyse_dep_cible, itineraire=list(opt.cellules))
        self.aide.marquer_active(code)
        self.view.set_overlay({h: QColor(201, 162, 75, 170) for h in opt.cellules})
        self._maj_unite()

    def _on_right(self, hex_id: int, attaque: bool) -> None:
        if not self.unite_sel or not self.dernier_etat or not self.dernier_etat.get("en_attente_ordres"):
            self.statusBar().showMessage("Sélectionnez une unité pendant la phase d'ordres.", 4000)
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
                                                 cell_cible=self.graphe.cells.get(hex_id, {}))
                self.aide.afficher_attaque(pred, u["nom"], cible["nom"])
            else:
                self.aide.effacer("Aucune cible identifiée sur cette cellule : pas d'analyse pré-tir.")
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
        self._maj_unite()
        self.statusBar().showMessage(f"{len(self.ordres_en_cours)} ordre(s) préparé(s) — "
                                     "cliquez « TRANSMETTRE MES ORDRES » quand vous êtes prêt.", 5000)

    def _transmettre_ordres(self) -> None:
        if not self.client.connecte:
            QMessageBox.warning(self, "Réseau", "Non connecté à l'Arbitre.")
            return
        self.client.envoyer_ordres(list(self.ordres_en_cours.values()))
        self.bouton_valider.setEnabled(False)
        self.statusBar().showMessage("Ordres transmis à l'Arbitre.", 4000)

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
