"""Point d'entrée.

Sans argument : page de connexion (Arbitre ou joueur) puis salle de préparation multi-postes.

Mode autonome (1 poste) — `--scenario` sans `--role` ouvre le mode solo :
    python main.py [carte.gpkg] --scenario fichier.json

Mode réseau multi-postes (Arbitre, Bleu, Rouge — même LAN/Wi-Fi, 1, 2 ou 3 PC) :
    python main.py --role arbitre --port 8765 --host 0.0.0.0 --scenario scenarios/mookow2025.json  [carte.gpkg]
    python main.py --role bleu    --connect 127.0.0.1:8765     # mode historique SANS authentification :
    python main.py --role rouge   --connect 127.0.0.1:8765     # réservé au poste local (launch_all_local.bat)
    Sur plusieurs PC, utiliser la page de connexion (sans argument) : comptes et mots de passe obligatoires.
    python main.py --role solo    --scenario scenarios/mookow2025.json      # équivalent au mode autonome
"""
import argparse
import socket
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QMessageBox

from wargame.config import OUTPUT_DIR
from wargame.ui.main_window import MainWindow


def adresse_ip_locale() -> str:
    """Adresse IPv4 de ce poste sur le réseau local, à communiquer aux commandants Bleu et Rouge.

    1) `socket.gethostbyname(socket.gethostname())` ;
    2) si le résultat est une boucle locale (127.x), repli sur l'interface de sortie par défaut
       (connexion UDP « à blanc » : aucun paquet n'est émis) ;
    3) à défaut, 127.0.0.1."""
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except OSError:
        ip = "127.0.0.1"
    if ip.startswith("127."):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                ip = s.getsockname()[0]
        except OSError:
            pass
    return ip


def _lancer_solo(app: QApplication, carte: Path | None, scenario: Path | None) -> int:
    w = MainWindow(carte)
    if scenario:
        w.open_scenario(scenario)
    w.show()
    return app.exec()


class _RelaisQt(QObject):
    """Exécute dans le thread Qt une fonction émise depuis un thread réseau."""
    appel = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.appel.connect(self._executer, Qt.QueuedConnection)

    @Slot(object)
    def _executer(self, f) -> None:
        f()


def _contexte_tls_serveur(parent=None):
    """Contexte TLS du poste Arbitre (AC locale créée au premier lancement, certificat couvrant ses adresses)."""
    from wargame.reseau.tls import ErreurTLS, contexte_serveur
    try:
        return contexte_serveur()
    except (ErreurTLS, OSError, ValueError) as exc:
        QMessageBox.critical(parent, "Chiffrement TLS", f"Impossible de préparer le chiffrement TLS : {exc}\n\n"
                             "Aucune connexion réseau non chiffrée n'est possible : l'Arbitre ne démarre pas.")
        return None


def _lancer_arbitre(app: QApplication, carte: Path | None, scenario: Path | None, host: str, port: int) -> int:
    from wargame.reseau.serveur import ServeurArbitre

    w = MainWindow(carte)
    if scenario:
        w.open_scenario(scenario)
    if not w.partie:
        QMessageBox.critical(w, "Arbitre", "Un scénario est requis pour démarrer l'Arbitre (--scenario).")
        return 1
    # Toute action réseau sur la partie est rejouée dans le thread Qt (aucune modification concurrente
    # du moteur pendant que la fenêtre Arbitre le lit).
    relais = _RelaisQt(w)
    tls = _contexte_tls_serveur(w)
    if tls is None:
        return 1
    serveur = ServeurArbitre(w.partie, host=host, port=port, executer=relais.appel.emit, tls=tls)
    w.brancher_serveur(serveur)               # Rouge humain, chrono relancé et transmis aux postes
    w._rafraichir()
    try:
        port_reel = serveur.demarrer()
    except OSError as exc:
        QMessageBox.critical(w, "Arbitre", f"Le port {port} est déjà utilisé par un autre programme ({exc}).\n\n"
                             "Fermez ce programme, ou lancez l'Arbitre sur un autre port :\n"
                             "python main.py --role arbitre --port 8770 --scenario …")
        return 1
    ip = adresse_ip_locale() if host in ("0.0.0.0", "", "::") else host
    adresse = f"{ip}:{port_reel}"
    # balise de découverte : les postes Bleu / Rouge du même Wi-Fi trouvent l'Arbitre sans saisir d'IP
    from wargame.reseau.decouverte import Balise
    balise = Balise(port_reel, lambda: {"ip": ip, "scenario": getattr(w, "nom_scenario", "partie"),
                                        "places": serveur.places_libres()})
    balise.demarrer()
    print(f"Arbitre écoute sur {adresse}  (mode historique : postes Bleu/Rouge sur CE poste uniquement)")
    w.statusBar().showMessage(f"Arbitre écoute sur {adresse} — en attente des commandants Bleu et Rouge.")
    w.setWindowTitle(f"{w.windowTitle()} — Arbitre écoute sur {adresse}")

    minuteur = QTimer(w)

    def _tick():
        n = serveur.nb_clients_connectes()
        w.statusBar().showMessage(
            f"Arbitre écoute sur {adresse} · {n}/2 commandant(s) connecté(s)" if n < 2
            else f"Arbitre écoute sur {adresse} · Bleu et Rouge connectés")
        serveur.diffuser_si_nouveau()         # actions d'arbitrage, ROE, événements → postes informés
        if w._reseau_dirty:
            w._reseau_dirty = False
            w._rafraichir()

    minuteur.timeout.connect(_tick)
    minuteur.start(300)
    w.show()
    code = app.exec()
    balise.arreter()
    serveur.arreter()
    return code


def _lancer_client(app: QApplication, carte: Path | None, role: str, connect: str) -> int:
    from wargame.ui.client_window import ClientWindow

    if not carte:
        carte = OUTPUT_DIR / "carte_wargame.gpkg"
    if not Path(carte).exists():
        QMessageBox.critical(None, "Carte manquante",
                             f"Aucune carte à {carte}. Le poste {role} a besoin du même fichier de carte "
                             "que l'Arbitre (géométrie uniquement — aucune donnée de partie n'y est stockée).")
        return 1
    if not connect:
        from wargame.ui.connexion_dialog import ConnexionDialog
        d = ConnexionDialog(role)
        d.show()
        d.chercher()
        if d.exec() != ConnexionDialog.Accepted:
            return 0
        role, connect = d.resultat()
        if ":" not in connect and connect:
            connect += ":8765"
    try:
        host, port_s = connect.rsplit(":", 1)
        port = int(port_s)
    except ValueError:
        QMessageBox.critical(None, "Connexion", "Format attendu pour --connect : hôte:port (ex. 192.168.1.50:8765)")
        return 1
    from wargame.reseau.tls import ErreurTLS, ca_client_par_defaut, contexte_client
    ca = ca_client_par_defaut()
    try:
        tls = contexte_client(ca) if ca else None
    except ErreurTLS as exc:
        tls, ca = None, None
        QMessageBox.critical(None, "Chiffrement TLS", str(exc))
    if tls is None:
        QMessageBox.critical(None, "Chiffrement TLS",
                             "Certificat de l'Arbitre introuvable (config/tls). Le mode historique n'est possible que "
                             "sur le poste Arbitre lui-même ; sur un autre PC, utilisez la page de connexion.")
        return 1
    w = ClientWindow(Path(carte), host, port, role, tls=tls)
    w.show()
    return app.exec()


def _identite_windows() -> None:
    """Sous Windows, une identité d'application propre pour que la barre des tâches affiche le logo Al Qarar."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EMP.AlQarar.Wargame")
        except (AttributeError, OSError):
            pass


def _lancer_avec_login(app: QApplication, carte: Path | None, host: str, port: int) -> int:
    """Flux complet : page de connexion -> Lobby Arbitre (ou Attente Joueur) -> lancement simultané."""
    from wargame.moteur.temps import MinuteurDecision
    from wargame.reseau.decouverte import Balise
    from wargame.reseau.serveur import ServeurArbitre
    from wargame.ui.attente_dialog import AttenteDialog
    from wargame.ui.client_window import ClientWindow
    from wargame.ui.lobby_arbitre import LobbyArbitreDialog
    from wargame.ui.login_dialog import LoginDialog

    dlg = LoginDialog()
    if dlg.exec() != LoginDialog.Accepted:
        return 0

    if dlg.resultat_role == "arbitre":
        from wargame.reseau.web_joueur import ServeurWebJoueur

        from wargame.reseau.tls import DOSSIER_TLS, FICHIER_CA, PORT_AMORCE, PORT_HTTPS
        from wargame.reseau.web_joueur import ServeurAmorce

        w = MainWindow(carte)
        relais = _RelaisQt(w)
        tls = _contexte_tls_serveur()
        if tls is None:
            return 1
        serveur = ServeurArbitre(None, host=host, port=port, executer=relais.appel.emit, tls=tls)
        try:
            port_reel = serveur.demarrer()
        except OSError as exc:
            QMessageBox.critical(None, "Arbitre", f"Port {port} déjà utilisé : {exc}")
            return 1
        web_srv = ServeurWebJoueur(serveur, carte_path=carte, host=host, port=PORT_HTTPS, tls=tls)
        try:
            port_web = web_srv.demarrer()
        except OSError:
            web_srv = ServeurWebJoueur(serveur, carte_path=carte, host=host, port=0, tls=tls)
            port_web = web_srv.demarrer()
        ip = adresse_ip_locale() if host in ("0.0.0.0", "", "::") else host
        url_web = f"https://{ip}:{port_web}"
        amorce = ServeurAmorce(DOSSIER_TLS / FICHIER_CA, url_web, host=host, port=PORT_AMORCE)
        try:
            port_amorce = amorce.demarrer()
        except OSError:
            amorce = ServeurAmorce(DOSSIER_TLS / FICHIER_CA, url_web, host=host, port=0)
            port_amorce = amorce.demarrer()
        balise = Balise(port_reel, lambda: {
            "ip": ip,
            "scenario": getattr(w, "nom_scenario", "Lobby Arbitre"),
            "places": serveur.places_libres(),
        })
        balise.demarrer()

        lobby = LobbyArbitreDialog(serveur, ip, port_reel, port_web=port_web, port_amorce=port_amorce,
                                   empreinte=amorce.empreinte)
        if lobby.exec() != LobbyArbitreDialog.Accepted or not lobby.config_choisie:
            balise.arreter()
            amorce.arreter()
            web_srv.arreter()
            serveur.arreter()
            return 0

        cfg = lobby.config_choisie
        w.open_scenario(cfg["scenario_path"])
        if not w.partie:
            balise.arreter()
            amorce.arreter()
            web_srv.arreter()
            serveur.arreter()
            return 1
        w.partie.tour_max = cfg["tour_max"]
        w.partie.minutes_par_tour = cfg["minutes_par_tour"]
        w.params_temps.delai_decision_s = cfg["delai_decision_s"] or None
        w.minuteur = MinuteurDecision(w.params_temps.delai_decision_s)
        w.minuteur.demarrer()
        w._changer_roe(cfg["posture_roe"])

        w.brancher_serveur(serveur)            # Rouge humain, chrono relancé et transmis aux postes
        serveur.lancer_combat(w.partie, getattr(w, "nom_scenario", ""))
        w._rafraichir()

        w.setWindowTitle(f"{w.windowTitle()} — Arbitre ({url_web})")
        minuteur = QTimer(w)

        def _tick():
            n = serveur.nb_clients_connectes()
            w.statusBar().showMessage(
                f"Lien joueurs : {url_web} · {n}/2 joueur(s) connecté(s)" if n < 2
                else f"Lien joueurs : {url_web} · Bleu et Rouge connectés")
            serveur.diffuser_si_nouveau()
            if w._reseau_dirty:
                w._reseau_dirty = False
                w._rafraichir()

        minuteur.timeout.connect(_tick)
        minuteur.start(300)
        w.show()
        code = app.exec()
        balise.arreter()
        amorce.arreter()
        web_srv.arreter()
        serveur.arreter()
        return code

    # Joueur : attente bloquante avec roulette jusqu'au lancement simultané par l'Arbitre
    client = dlg.client_connecte
    assert client is not None
    attente = AttenteDialog(client, dlg.identifiant_valide or "joueur")
    if attente.exec() != AttenteDialog.Accepted or not client.camp:
        client.fermer()
        return 0
    carte_path = carte or (OUTPUT_DIR / "carte_wargame.gpkg")
    if not Path(carte_path).exists():
        QMessageBox.critical(None, "Carte manquante", f"Aucune carte trouvée à {carte_path}.")
        client.fermer()
        return 1
    w = ClientWindow(Path(carte_path), client.host, client.port, client.role, client=client)
    w.show()
    return app.exec()


def main() -> int:
    ap = argparse.ArgumentParser(description="Al Qarar — entraînement à la prise de décision")
    ap.add_argument("carte", nargs="?", type=Path, help="carte hexagonale (.gpkg)")
    ap.add_argument("--scenario", type=Path, help="scénario (.json) — Arbitre/solo uniquement")
    ap.add_argument("--role", choices=("login", "solo", "arbitre", "bleu", "rouge"), default=None,
                    help="login (défaut : connexion + lobby 3 PC ; solo si --scenario est donné) | solo | arbitre "
                         "| bleu/rouge (mode historique, poste local uniquement)")
    ap.add_argument("--host", default="0.0.0.0", help="adresse d'écoute de l'Arbitre (défaut : toutes)")
    ap.add_argument("--port", type=int, default=8765, help="port TCP de l'Arbitre")
    ap.add_argument("--connect", metavar="HOTE:PORT", help="adresse de l'Arbitre (mode bleu/rouge)")
    a = ap.parse_args()
    if a.role is None:
        # `--scenario` seul ouvre directement la partie (mode solo) au lieu d'être ignoré par la page de connexion
        a.role = "solo" if a.scenario else "login"

    _identite_windows()
    app = QApplication(sys.argv)
    from PySide6.QtGui import QIcon
    from wargame.config import LOGO_ICO, NOM_SYSTEME
    app.setApplicationName(NOM_SYSTEME)
    app.setApplicationDisplayName(NOM_SYSTEME)
    if LOGO_ICO.exists():
        app.setWindowIcon(QIcon(str(LOGO_ICO)))
    if a.role == "login":
        return _lancer_avec_login(app, a.carte, a.host, a.port)
    if a.role == "solo":
        return _lancer_solo(app, a.carte, a.scenario)
    if a.role == "arbitre":
        return _lancer_arbitre(app, a.carte, a.scenario, a.host, a.port)
    return _lancer_client(app, a.carte, a.role, a.connect)   # sans --connect : découverte automatique


if __name__ == "__main__":
    sys.exit(main())
