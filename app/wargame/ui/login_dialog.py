"""Page de connexion unique au lancement d'Al Qarar (3 comptes pré-existants, sans inscription)."""
from __future__ import annotations

import queue
import socket
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QVBoxLayout)

from wargame.config import CONFIG_DIR
from wargame.reseau.client import ClientCommandant
from wargame.reseau.decouverte import chercher_arbitres
from wargame.securite import ETAT_A_DEFINIR, GestionnaireComptes
from wargame.ui import style


class LoginDialog(QDialog):
    """Écran de connexion initial :
    - `arbitre` : vérifié localement, ouvre la salle de configuration Arbitre ;
    - `bleu` / `rouge` (ou autre compte joueur) : authentifié auprès du serveur Arbitre sur le Wi-Fi.
    """

    def __init__(self, parent=None, comptes: GestionnaireComptes | None = None, dossier_tls=None):
        super().__init__(parent)
        self.setWindowTitle("Al Qarar (القرار) — Connexion")
        self.setMinimumWidth(460)
        self.setStyleSheet(style.QSS)
        self.comptes = comptes or GestionnaireComptes(CONFIG_DIR / "comptes.json")
        from wargame.reseau.tls import DOSSIER_TLS
        self.dossier_tls = dossier_tls or DOSSIER_TLS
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
        row_tls = QHBoxLayout()
        self.lbl_tls = QLabel("", objectName="sous_titre")
        self.lbl_tls.setWordWrap(True)
        self.b_importer = QPushButton("🔐 Importer le certificat de l'Arbitre")
        self.b_importer.clicked.connect(self.importer_certificat)
        row_tls.addWidget(self.lbl_tls, 1)
        row_tls.addWidget(self.b_importer)
        net_lay.addLayout(row_tls)
        self._maj_etat_tls()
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
        # Le fil de recherche ne touche JAMAIS un objet Qt : il dépose son résultat dans une file, relevée par un
        # minuteur appartenant à la fenêtre (détruit avec elle). Émettre un signal Qt depuis ce fil après la
        # destruction de la fenêtre provoquait une violation d'accès.
        self._resultats_scan: queue.Queue = queue.Queue()
        self._timer_scan = QTimer(self)
        self._timer_scan.setInterval(150)
        self._timer_scan.timeout.connect(self._relever_scan)
        self.rechercher_wifi()

    def _maj_visibilite_reseau(self, texte: str) -> None:
        est_arbitre = texte.strip().lower() == "arbitre"
        self.net_box.setVisible(not est_arbitre)

    def rechercher_wifi(self) -> None:
        self.b_scan.setEnabled(False)
        self.lbl_scan.setText("Recherche d'un Arbitre sur le Wi-Fi local…")

        file_resultats, ferme = self._resultats_scan, self._ferme

        def _scan():
            res = chercher_arbitres(duree=1.8)
            if not ferme.is_set():
                file_resultats.put(res)

        threading.Thread(target=_scan, daemon=True).start()
        self._timer_scan.start()

    def _relever_scan(self) -> None:
        try:
            res = self._resultats_scan.get_nowait()
        except queue.Empty:
            return
        self._timer_scan.stop()
        self._afficher_arbitres(res)

    def done(self, r: int) -> None:
        self._ferme.set()
        self._timer_scan.stop()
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

    # ---------------------------------------------------------------- chiffrement TLS (poste joueur)
    def _maj_etat_tls(self) -> None:
        from wargame.reseau.tls import ca_client_par_defaut, empreinte_courte, empreinte_sha256
        ca = ca_client_par_defaut(self.dossier_tls)
        self.lbl_tls.setText(f"Connexion chiffrée (TLS) — certificat de l'Arbitre : {empreinte_courte(empreinte_sha256(ca))}…"
                             if ca else "Certificat de l'Arbitre non importé : connexion impossible tant qu'il ne "
                                        "l'est pas (bouton ci-contre).")

    def _cible(self) -> tuple[str, int] | None:
        idx = self.cb_arbitres.currentIndex()
        cible = (self.cb_arbitres.itemData(idx) if idx >= 0 and self.cb_arbitres.itemText(idx) == self.cb_arbitres.currentText()
                 else self.cb_arbitres.currentText()).strip()
        if not cible:
            return None
        if ":" not in cible:
            cible += ":8765"
        try:
            host, port_s = cible.rsplit(":", 1)
            return host, int(port_s)
        except ValueError:
            return None

    def _telecharger_ca(self, host: str) -> bytes:
        """Certificat public de l'AC de l'Arbitre, servi par sa page d'amorçage (non chiffrée : d'où la
        vérification obligatoire de l'empreinte par l'utilisateur)."""
        import urllib.request
        from wargame.reseau.tls import PORT_AMORCE
        with urllib.request.urlopen(f"http://{host}:{PORT_AMORCE}/ca.crt", timeout=4) as r:
            return r.read(64 * 1024)

    def _confirmer_empreinte(self, empreinte: str) -> bool:
        """Vérification hors bande (remplaçable dans les tests)."""
        from PySide6.QtWidgets import QMessageBox
        return QMessageBox.question(
            self, "Vérifier le certificat de l'Arbitre",
            "Empreinte SHA-256 du certificat reçu :\n\n" + empreinte + "\n\nEst-elle IDENTIQUE à celle affichée sur "
            "l'écran du poste Arbitre ? Si elle diffère, répondez Non et prévenez l'Arbitre.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def importer_certificat(self) -> bool:
        from wargame.reseau.tls import ErreurTLS, importer_autorite, verifier_pem_autorite
        cible = self._cible()
        if cible is None:
            self.lbl_err.setText("Saisissez d'abord l'adresse IP:port de l'Arbitre.")
            return False
        try:
            pem = self._telecharger_ca(cible[0])
            empreinte = verifier_pem_autorite(pem)
        except (OSError, ErreurTLS) as exc:
            self.lbl_err.setText(f"Import du certificat impossible : {exc}")
            return False
        if not self._confirmer_empreinte(empreinte):
            self.lbl_err.setText("Certificat refusé : empreinte non confirmée. Rien n'a été enregistré.")
            return False
        importer_autorite(pem, self.dossier_tls)
        self.lbl_err.setText("")
        self._maj_etat_tls()
        return True

    def _demander_mot_de_passe(self, identifiant: str, motif: str) -> bool:
        """Fenêtre de définition d'un nouveau mot de passe (remplaçable dans les tests)."""
        from wargame.ui.comptes_dialog import NouveauMotDePasseDialog
        return NouveauMotDePasseDialog.demander(self.comptes, identifiant, motif, self)

    def _valider(self) -> None:
        self.lbl_err.setText("")
        ident = self.ed_user.text().strip().lower()
        mdp = self.ed_pass.text()
        if ident == "arbitre" and self.comptes.etat("arbitre") == ETAT_A_DEFINIR:
            # premier lancement : aucun mot de passe n'est livré avec le logiciel, l'Arbitre définit le sien
            if not self._demander_mot_de_passe("arbitre", "Premier lancement : définissez le mot de passe du compte "
                                                          "Arbitre (il protège la salle de préparation)."):
                return
            self.resultat_role = "arbitre"
            self.identifiant_valide = ident
            self.accept()
            return
        if not ident or not mdp:
            self.lbl_err.setText("Veuillez saisir votre identifiant et votre mot de passe.")
            return

        if ident == "arbitre":
            res = self.comptes.authentifier(ident, mdp, ip="local", distant=False)
            if not res.ok or res.compte["role"] != "arbitre":
                self.lbl_err.setText(res.message or "Identifiant ou mot de passe Arbitre incorrect.")
                return
            if res.compte["doit_changer"] and not self._demander_mot_de_passe(
                    "arbitre", "Ce mot de passe est un mot de passe initial publié : choisissez-en un nouveau "
                               "avant de continuer."):
                self.lbl_err.setText("Changement du mot de passe Arbitre requis.")
                return
            self.resultat_role = "arbitre"
            self.identifiant_valide = ident
            self.accept()
            return

        # Joueur : authentification auprès du serveur Arbitre sur le réseau, en TLS (certificat vérifié)
        if not self.cb_arbitres.currentText().strip():
            self.lbl_err.setText("Veuillez sélectionner ou saisir l'adresse IP:port de l'Arbitre.")
            return
        cible = self._cible()
        if cible is None:
            self.lbl_err.setText("Format d'adresse invalide (attendu : IP:port, ex. 192.168.43.1:8765).")
            return
        host, port = cible
        from wargame.reseau.tls import ErreurTLS, ca_client_par_defaut, contexte_client
        ca = ca_client_par_defaut(self.dossier_tls)
        if ca is None:
            self.lbl_err.setText("Certificat de l'Arbitre non importé : cliquez « Importer le certificat de "
                                 "l'Arbitre » et vérifiez son empreinte. Aucune connexion non chiffrée n'est possible.")
            return
        try:
            tls = contexte_client(ca)
        except ErreurTLS as exc:
            self.lbl_err.setText(str(exc))
            return

        self.b_ok.setEnabled(False)
        client = ClientCommandant(host, port, role="auto", tls=tls)
        ok, err = client.connecter_auth(ident, mdp, pc_nom=socket.gethostname(), timeout=4.0)
        self.b_ok.setEnabled(True)
        if not ok:
            self.lbl_err.setText(f"Connexion refusée : {err}")
            return
        self.resultat_role = "joueur"
        self.client_connecte = client
        self.identifiant_valide = ident
        self.accept()
