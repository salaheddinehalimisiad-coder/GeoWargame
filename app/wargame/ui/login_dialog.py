"""Page de connexion unique au lancement d'Al Qarar (3 comptes pré-existants, sans inscription)."""
from __future__ import annotations

import socket
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

from wargame.config import CONFIG_DIR
from wargame.reseau.client import ClientCommandant
from wargame.reseau.decouverte import chercher_arbitres
from wargame.securite import GestionnaireComptes
from wargame.ui import style


class LoginDialog(QDialog):
    """Écran de connexion initial :
    - `arbitre` : vérifié localement, ouvre la salle de configuration Arbitre ;
    - `bleu` / `rouge` (ou autre compte joueur) : authentifié auprès du serveur Arbitre sur le Wi-Fi.
    """

    _arbitres_trouves = Signal(list)

    def __init__(self, parent=None, comptes: GestionnaireComptes | None = None):
        super().__init__(parent)
        self.setWindowTitle("Al Qarar (القرار) — Connexion")
        self.setMinimumWidth(460)
        self.setStyleSheet(style.QSS)
        self.comptes = comptes or GestionnaireComptes(CONFIG_DIR / "comptes.json")
        self.resultat_role: str | None = None
        self.client_connecte: ClientCommandant | None = None
        self.identifiant_valide: str | None = None
        self._ferme = threading.Event()

        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        titre = QLabel("<h2>Al Qarar (القرار)</h2><span style='color:#64748b'>"
                       "Connexion sécurisée — accès réservé aux comptes autorisés</span>")
        titre.setTextFormat(Qt.RichText)
        lay.addWidget(titre)

        form_box = QGroupBox("Identifiants")
        form = QFormLayout(form_box)
        self.ed_user = QLineEdit()
        self.ed_user.setMinimumHeight(32)
        self.ed_user.setPlaceholderText("arbitre, joueur1 ou joueur2")
        self.ed_pass = QLineEdit()
        self.ed_pass.setMinimumHeight(32)
        self.ed_pass.setEchoMode(QLineEdit.Password)
        self.ed_pass.setPlaceholderText("Mot de passe")
        form.addRow("Identifiant :", self.ed_user)
        form.addRow("Mot de passe :", self.ed_pass)
        lay.addWidget(form_box)

        self.net_box = QGroupBox("Connexion au poste Arbitre (pour les joueurs)")
        net_lay = QVBoxLayout(self.net_box)
        row = QHBoxLayout()
        self.cb_arbitres = QComboBox()
        self.cb_arbitres.setEditable(True)
        self.cb_arbitres.setPlaceholderText("Adresse IP:port de l'Arbitre (ex. 192.168.43.1:8765)")
        self.b_scan = QPushButton("🔍 Chercher sur le Wi-Fi")
        self.b_scan.clicked.connect(self.rechercher_wifi)
        row.addWidget(self.cb_arbitres, 1)
        row.addWidget(self.b_scan)
        net_lay.addLayout(row)
        self.lbl_scan = QLabel("Recherche automatique sur le Wi-Fi… (ou saisissez l'IP:port de l'Arbitre)",
                               objectName="sous_titre")
        net_lay.addWidget(self.lbl_scan)
        lay.addWidget(self.net_box)

        self.lbl_err = QLabel("", objectName="sous_titre")
        self.lbl_err.setStyleSheet(f"color: {style.ROUGE_HOSTILE}; font-weight: 600;")
        self.lbl_err.setWordWrap(True)
        lay.addWidget(self.lbl_err)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.b_quitter = QPushButton("Quitter")
        self.b_quitter.clicked.connect(self.reject)
        self.b_ok = QPushButton("Se connecter", objectName="primaire")
        self.b_ok.setDefault(True)
        self.b_ok.clicked.connect(self._valider)
        btns.addWidget(self.b_quitter)
        btns.addWidget(self.b_ok)
        lay.addLayout(btns)

        self.ed_user.textChanged.connect(self._maj_visibilite_reseau)
        self._arbitres_trouves.connect(self._afficher_arbitres)
        self.rechercher_wifi()

    def _maj_visibilite_reseau(self, texte: str) -> None:
        est_arbitre = texte.strip().lower() == "arbitre"
        self.net_box.setVisible(not est_arbitre)

    def rechercher_wifi(self) -> None:
        self.b_scan.setEnabled(False)
        self.lbl_scan.setText("Recherche d'un Arbitre sur le Wi-Fi local…")

        def _scan():
            res = chercher_arbitres(duree=1.8)
            if not self._ferme.is_set():
                try:
                    self._arbitres_trouves.emit(res)
                except RuntimeError:
                    pass

        threading.Thread(target=_scan, daemon=True).start()

    def done(self, r: int) -> None:
        self._ferme.set()
        super().done(r)

    def closeEvent(self, e) -> None:
        self._ferme.set()
        super().closeEvent(e)

    def _afficher_arbitres(self, arbitres: list[dict]) -> None:
        self.b_scan.setEnabled(True)
        actuel = self.cb_arbitres.currentText().strip()
        self.cb_arbitres.clear()
        for a in arbitres:
            adr = f"{a['hote']}:{a['port']}"
            self.cb_arbitres.addItem(f"{adr}  ({a.get('scenario', 'Lobby Arbitre')})", adr)
        if not arbitres:
            self.lbl_scan.setText("Aucun Arbitre détecté automatiquement — saisissez son IP:port (ex. 192.168.43.1:8765).")
            if actuel:
                self.cb_arbitres.setEditText(actuel)
        else:
            self.lbl_scan.setText(f"{len(arbitres)} Arbitre(s) détecté(s) sur le réseau.")

    def _valider(self) -> None:
        self.lbl_err.setText("")
        ident = self.ed_user.text().strip().lower()
        mdp = self.ed_pass.text()
        if not ident or not mdp:
            self.lbl_err.setText("Veuillez saisir votre identifiant et votre mot de passe.")
            return

        if ident == "arbitre":
            compte = self.comptes.verifier(ident, mdp)
            if not compte or compte["role"] != "arbitre":
                self.lbl_err.setText("Identifiant ou mot de passe Arbitre incorrect.")
                return
            self.resultat_role = "arbitre"
            self.identifiant_valide = ident
            self.accept()
            return

        # Joueur : authentification auprès du serveur Arbitre sur le réseau
        idx = self.cb_arbitres.currentIndex()
        cible = (self.cb_arbitres.itemData(idx) if idx >= 0 and self.cb_arbitres.itemText(idx) == self.cb_arbitres.currentText()
                 else self.cb_arbitres.currentText()).strip()
        if not cible:
            self.lbl_err.setText("Veuillez sélectionner ou saisir l'adresse IP:port de l'Arbitre.")
            return
        if ":" not in cible:
            cible += ":8765"
        try:
            host, port_s = cible.rsplit(":", 1)
            port = int(port_s)
        except ValueError:
            self.lbl_err.setText("Format d'adresse invalide (attendu : IP:port, ex. 192.168.43.1:8765).")
            return

        self.b_ok.setEnabled(False)
        client = ClientCommandant(host, port, role="auto")
        ok, err = client.connecter_auth(ident, mdp, pc_nom=socket.gethostname(), timeout=4.0)
        self.b_ok.setEnabled(True)
        if not ok:
            self.lbl_err.setText(f"Connexion refusée : {err}")
            return
        self.resultat_role = "joueur"
        self.client_connecte = client
        self.identifiant_valide = ident
        self.accept()
