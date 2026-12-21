"""Salle de configuration de l'Arbitre (avant lancement simultané du combat sur les 3 PC)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout, QFrame, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from wargame.config import SCENARIO_DIR
from wargame.moteur.roe import LIBELLES_ROE, PostureROE
from wargame.moteur.unites import Camp
from wargame.reseau.serveur import ServeurArbitre
from wargame.ui import style

_STYLE_CARTE = """
QFrame#slot_carte {
    background: #111827;
    border: 1px solid #334155;
    border-radius: 10px;
}
QLabel#lampe_on {
    background: #22c55e;
    border: 2px solid #86efac;
    border-radius: 7px;
}
QLabel#lampe_off {
    background: #475569;
    border: 2px solid #64748b;
    border-radius: 7px;
}
QLabel#lampe_bleu {
    background: #2563eb;
    border: 2px solid #93c5fd;
    border-radius: 7px;
}
QLabel#lampe_rouge {
    background: #dc2626;
    border: 2px solid #fca5a5;
    border-radius: 7px;
}
QPushButton#btn_bleu_off, QPushButton#btn_rouge_off {
    background: #1e293b;
    color: #94a3b8;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton#btn_bleu_off:hover { border-color: #3b82f6; color: #e2e8f0; }
QPushButton#btn_rouge_off:hover { border-color: #ef4444; color: #e2e8f0; }
QPushButton#btn_bleu_on {
    background: #1d4ed8;
    color: #ffffff;
    border: 2px solid #93c5fd;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 700;
}
QPushButton#btn_rouge_on {
    background: #dc2626;
    color: #ffffff;
    border: 2px solid #fca5a5;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 700;
}
"""


class LobbyArbitreDialog(QDialog):
    """Interface de l'Arbitre avant le match :
    - affiche le lien Web d'accès direct pour les 2 joueurs ;
    - affiche les joueurs connectés avec voyant LED (On/Off + couleur d'équipe) ;
    - permet à l'Arbitre de désigner qui est BLEU et qui est ROUGE (1 vs 1 strict) ;
    - règle les paramètres du combat et débloque « LANCER LE COMBAT » uniquement en 1 vs 1 prêt."""

    _lobby_maj = Signal()

    def __init__(self, serveur: ServeurArbitre, ip_locale: str, port_reel: int,
                 port_web: int | None = None, parent=None, port_amorce: int | None = None,
                 empreinte: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Al Qarar (القرار) — Salle de préparation Arbitre")
        self.setMinimumSize(760, 680)
        self.setStyleSheet(style.QSS + _STYLE_CARTE)
        self.serveur = serveur
        self.config_choisie: dict | None = None
        self._signature_lobby = None

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(16, 16, 16, 16)

        entete = QLabel(
            f"<h2 style='margin:0'>Salle de préparation — Arbitre</h2>"
            f"<span style='color:#94a3b8'>Réseau Wi-Fi : <b>{ip_locale}:{port_reel}</b> · Balise UDP active</span>"
        )
        entete.setTextFormat(Qt.RichText)
        lay.addWidget(entete)

        if port_web:
            url_web = f"https://{ip_locale}:{port_web}"
            box_url = QGroupBox("Lien d'accès chiffré (HTTPS) pour les 2 joueurs (navigateur)")
            row_url = QHBoxLayout(box_url)
            row_url.setContentsMargins(12, 12, 12, 12)
            ed_url = QLineEdit(url_web)
            ed_url.setReadOnly(True)
            ed_url.setMinimumHeight(34)
            ed_url.setStyleSheet("font-size: 14px; font-weight: 700;")
            self.b_copier = QPushButton("Copier le lien")
            self.b_copier.setMinimumHeight(34)

            def _copier():
                QApplication.clipboard().setText(url_web)
                self.b_copier.setText("Copié ✔")
                QTimer.singleShot(1800, lambda: self.b_copier.setText("Copier le lien"))

            self.b_copier.clicked.connect(_copier)
            row_url.addWidget(ed_url, 1)
            row_url.addWidget(self.b_copier)
            lay.addWidget(box_url)
        if empreinte:
            from wargame.reseau.tls import empreinte_courte
            amorce = f"http://{ip_locale}:{port_amorce}" if port_amorce else "—"
            self.lbl_empreinte = QLabel(
                f"<b>Certificat de l'Arbitre</b> — à installer une fois sur chaque poste joueur depuis "
                f"<b>{amorce}</b> (ou bouton « Importer le certificat » du client Qt).<br>"
                f"Empreinte SHA-256 à faire vérifier par les joueurs : <code>{empreinte}</code><br>"
                f"(début : <b>{empreinte_courte(empreinte)}</b>)")
            self.lbl_empreinte.setTextFormat(Qt.RichText)
            self.lbl_empreinte.setWordWrap(True)
            self.lbl_empreinte.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(self.lbl_empreinte)

        # ---- Joueurs connectés & lampes On/Off Bleu / Rouge ------------------
        box_pcs = QGroupBox("Joueurs connectés (affectation stricte 1 Bleu vs 1 Rouge)")
        vpcs = QVBoxLayout(box_pcs)
        vpcs.setSpacing(8)
        vpcs.setContentsMargins(12, 14, 12, 12)

        self.slots_container = QWidget()
        self.slots_layout = QVBoxLayout(self.slots_container)
        self.slots_layout.setContentsMargins(0, 0, 0, 0)
        self.slots_layout.setSpacing(8)
        vpcs.addWidget(self.slots_container)

        row_pcs = QHBoxLayout()
        self.lbl_statut_pcs = QLabel("En attente de connexion des 2 joueurs…")
        self.lbl_statut_pcs.setWordWrap(True)
        b_swap = QPushButton("⇄ Inverser Bleu / Rouge")
        b_swap.setMinimumHeight(32)
        b_swap.clicked.connect(self._inverser_equipes)
        self.b_comptes = QPushButton("🔑 Mots de passe des joueurs")
        self.b_comptes.setMinimumHeight(32)
        self.b_comptes.clicked.connect(self._gerer_comptes)
        row_pcs.addWidget(self.lbl_statut_pcs, 1)
        row_pcs.addWidget(self.b_comptes)
        row_pcs.addWidget(b_swap)
        vpcs.addLayout(row_pcs)
        self.lbl_comptes = QLabel("", objectName="sous_titre")
        self.lbl_comptes.setWordWrap(True)
        self.lbl_comptes.setStyleSheet("color: #f59e0b;")
        vpcs.addWidget(self.lbl_comptes)
        self._maj_etat_comptes()
        lay.addWidget(box_pcs)

        # ---- Paramètres de la partie -----------------------------------------
        box_cfg = QGroupBox("Paramètres du combat")
        form = QFormLayout(box_cfg)
        form.setSpacing(10)
        form.setContentsMargins(12, 14, 12, 12)

        self.cb_scenario = QComboBox()
        self.cb_scenario.setMinimumHeight(32)
        for p in sorted(SCENARIO_DIR.glob("*.json")):
            if p.name == "catalogue_materiels.json":
                continue
            self.cb_scenario.addItem(p.name, p)
        idx_defaut = next((i for i in range(self.cb_scenario.count())
                           if self.cb_scenario.itemText(i) == "bouclier_anp2025.json"), 0)
        if self.cb_scenario.count():
            self.cb_scenario.setCurrentIndex(idx_defaut)

        self.sp_tours = QSpinBox()
        self.sp_tours.setMinimumHeight(32)
        self.sp_tours.setRange(1, 100)
        self.sp_tours.setValue(15)

        self.sp_minutes = QSpinBox()
        self.sp_minutes.setMinimumHeight(32)
        self.sp_minutes.setRange(5, 240)
        self.sp_minutes.setValue(30)
        self.sp_minutes.setSuffix(" min / tour")

        self.sp_delai = QSpinBox()
        self.sp_delai.setMinimumHeight(32)
        self.sp_delai.setRange(0, 600)
        self.sp_delai.setValue(0)
        self.sp_delai.setSuffix(" s (0 = illimité)")

        self.cb_roe = QComboBox()
        self.cb_roe.setMinimumHeight(32)
        for posture in PostureROE:
            self.cb_roe.addItem(LIBELLES_ROE[posture], posture)
        self.cb_roe.setCurrentIndex(1)  # ROE 2 par défaut

        form.addRow("Scénario :", self.cb_scenario)
        form.addRow("Nombre de tours :", self.sp_tours)
        form.addRow("Temps simulé par tour :", self.sp_minutes)
        form.addRow("Délai de décision :", self.sp_delai)
        form.addRow("Posture ROE initiale :", self.cb_roe)
        lay.addWidget(box_cfg)

        # ---- Actions ---------------------------------------------------------
        btns = QHBoxLayout()
        b_quitter = QPushButton("Quitter")
        b_quitter.setMinimumHeight(38)
        b_quitter.clicked.connect(self.reject)
        self.b_lancer = QPushButton("⚔  LANCER LE COMBAT", objectName="valider")
        self.b_lancer.setMinimumHeight(40)
        self.b_lancer.setEnabled(False)
        self.b_lancer.clicked.connect(self._lancer)
        btns.addWidget(b_quitter)
        btns.addStretch(1)
        btns.addWidget(self.b_lancer)
        lay.addLayout(btns)

        self._lobby_maj.connect(self._rafraichir_pcs, Qt.QueuedConnection)
        self.serveur.sur_lobby_change = lambda: self._lobby_maj.emit()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._rafraichir_pcs)
        self._timer.start(700)
        self._rafraichir_pcs()

    def _vider_slots(self) -> None:
        while self.slots_layout.count():
            item = self.slots_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _creer_carte_joueur(self, pc: dict | None, index: int) -> QFrame:
        carte = QFrame(objectName="slot_carte")
        carte.setMinimumHeight(58)
        hl = QHBoxLayout(carte)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(12)

        # Lampe LED d'état (éteinte si hors ligne, verte si connecté sans équipe, bleue/rouge si assigné)
        lampe = QLabel()
        lampe.setFixedSize(14, 14)
        if pc is None:
            lampe.setObjectName("lampe_off")
            hl.addWidget(lampe)
            lbl = QLabel(f"<b>Poste Joueur {index + 1}</b> · <span style='color:#94a3b8'>En attente de connexion…</span>")
            lbl.setTextFormat(Qt.RichText)
            hl.addWidget(lbl, 1)
            return carte

        camp = pc["camp"]
        lampe.setObjectName("lampe_bleu" if camp == "blue" else ("lampe_rouge" if camp == "red" else "lampe_on"))
        hl.addWidget(lampe)

        info = QLabel(
            f"<b style='font-size:14px;color:#f8fafc'>{pc['identifiant']}</b>"
            f" <span style='color:#94a3b8'>· {pc['pc_nom']} ({pc['ip']})</span>"
        )
        info.setTextFormat(Qt.RichText)
        hl.addWidget(info, 1)

        # Switch On/Off à 2 lampes couleurs : Bleu vs Rouge (1 vs 1 exclusif)
        b_bleu = QPushButton("● BLEU (ANP)")
        b_bleu.setObjectName("btn_bleu_on" if camp == "blue" else "btn_bleu_off")
        b_bleu.setCursor(Qt.PointingHandCursor)

        b_rouge = QPushButton("● ROUGE (FH)")
        b_rouge.setObjectName("btn_rouge_on" if camp == "red" else "btn_rouge_off")
        b_rouge.setCursor(Qt.PointingHandCursor)

        cid = pc["client_id"]
        b_bleu.clicked.connect(lambda _=False, c=cid, cur=camp: self.serveur.assigner_camp(
            c, None if cur == "blue" else Camp.BLEU))
        b_rouge.clicked.connect(lambda _=False, c=cid, cur=camp: self.serveur.assigner_camp(
            c, None if cur == "red" else Camp.ROUGE))

        hl.addWidget(b_bleu)
        hl.addWidget(b_rouge)
        return carte

    def _rafraichir_pcs(self) -> None:
        pcs = self.serveur.lobby_clients()
        sig = [(p["client_id"], p["identifiant"], p["pc_nom"], p["ip"], p["camp"]) for p in pcs]
        if sig == self._signature_lobby:
            return
        self._signature_lobby = sig

        self._vider_slots()
        nb_slots = max(2, len(pcs))
        for i in range(nb_slots):
            pc = pcs[i] if i < len(pcs) else None
            self.slots_layout.addWidget(self._creer_carte_joueur(pc, i))

        nb_bleu = sum(1 for c in pcs if c["camp"] == "blue")
        nb_rouge = sum(1 for c in pcs if c["camp"] == "red")
        pret = (nb_bleu == 1 and nb_rouge == 1)
        self.b_lancer.setEnabled(pret)

        if len(pcs) < 2:
            self.lbl_statut_pcs.setText(
                f"<span style='color:#f59e0b'>● {len(pcs)}/2 joueur(s) connecté(s) — "
                f"en attente des deux joueurs pour lancer (1 vs 1 requis).</span>"
            )
        elif pret:
            self.lbl_statut_pcs.setText(
                "<span style='color:#22c55e'><b>✔ Prêt : 1 Équipe Bleue vs 1 Équipe Rouge.</b></span>"
            )
        else:
            self.lbl_statut_pcs.setText(
                f"<span style='color:#f59e0b'>● {len(pcs)} joueurs connectés — "
                f"désignez 1 BLEU et 1 ROUGE (actuel : {nb_bleu} Bleu, {nb_rouge} Rouge).</span>"
            )
        self.lbl_statut_pcs.setTextFormat(Qt.RichText)

    def _maj_etat_comptes(self) -> None:
        from wargame.securite import COMPTES_INITIAUX, ETAT_ACTIF
        a_faire = [i for i, (role, _) in COMPTES_INITIAUX.items()
                   if role == "joueur" and self.serveur.comptes.etat(i) != ETAT_ACTIF]
        self.lbl_comptes.setText("" if not a_faire else
                                 f"⚠ Mot de passe à définir pour : {', '.join(a_faire)} — ces comptes ne peuvent pas "
                                 "se connecter tant que l'Arbitre ne l'a pas fait (bouton 🔑).")

    def _gerer_comptes(self) -> None:
        from wargame.ui.comptes_dialog import ComptesJoueursDialog
        ComptesJoueursDialog(self.serveur.comptes, self).exec()
        self._maj_etat_comptes()

    def _inverser_equipes(self) -> None:
        pcs = self.serveur.lobby_clients()
        bleu = next((p for p in pcs if p["camp"] == "blue"), None)
        rouge = next((p for p in pcs if p["camp"] == "red"), None)
        if bleu and rouge:
            self.serveur.assigner_camp(bleu["client_id"], None)
            self.serveur.assigner_camp(rouge["client_id"], Camp.BLEU)
            self.serveur.assigner_camp(bleu["client_id"], Camp.ROUGE)
        elif bleu:
            self.serveur.assigner_camp(bleu["client_id"], Camp.ROUGE)
        elif rouge:
            self.serveur.assigner_camp(rouge["client_id"], Camp.BLEU)
        elif len(pcs) == 2:
            self.serveur.assigner_camp(pcs[0]["client_id"], Camp.BLEU)
            self.serveur.assigner_camp(pcs[1]["client_id"], Camp.ROUGE)

    def _lancer(self) -> None:
        pcs = self.serveur.lobby_clients()
        nb_bleu = sum(1 for c in pcs if c["camp"] == "blue")
        nb_rouge = sum(1 for c in pcs if c["camp"] == "red")
        if nb_bleu != 1 or nb_rouge != 1:
            QMessageBox.warning(
                self, "Configuration incomplète",
                "Le combat nécessite exactement 1 Équipe Bleue et 1 Équipe Rouge (1 vs 1).")
            return
        sc_path: Path | None = self.cb_scenario.currentData()
        if not sc_path or not sc_path.exists():
            QMessageBox.warning(self, "Scénario", "Aucun scénario valide sélectionné.")
            return
        self.config_choisie = {
            "scenario_path": sc_path,
            "tour_max": self.sp_tours.value(),
            "minutes_par_tour": self.sp_minutes.value(),
            "delai_decision_s": self.sp_delai.value(),
            "posture_roe": self.cb_roe.currentData(),
        }
        self._timer.stop()
        self.accept()

    def closeEvent(self, e) -> None:
        self._timer.stop()
        self.serveur.sur_lobby_change = None
        super().closeEvent(e)

    def reject(self) -> None:
        self._timer.stop()
        self.serveur.sur_lobby_change = None
        super().reject()
