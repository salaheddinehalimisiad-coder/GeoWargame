"""Point d'entrée.

Mode autonome (1 poste, comme avant) :
    python main.py [carte.gpkg] [--scenario fichier.json]

Mode réseau multi-postes (Arbitre, Bleu, Rouge — même LAN/Wi-Fi, 1, 2 ou 3 PC) :
    python main.py --role arbitre --port 8765 --host 0.0.0.0 --scenario scenarios/mookow2025.json  [carte.gpkg]
    python main.py --role bleu    --connect 192.168.1.50:8765
    python main.py --role rouge   --connect 192.168.1.50:8765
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
    serveur = ServeurArbitre(w.partie, host=host, port=port, executer=relais.appel.emit)
    w.serveur = serveur
    w.ia_rouge.setChecked(False)              # Rouge est un commandant humain en multi-postes
    w.ia_rouge.setEnabled(False)
    w.b_auto.setChecked(False)
    w.b_auto.setEnabled(False)
    w._rafraichir()
    port_reel = serveur.demarrer()
    ip = adresse_ip_locale() if host in ("0.0.0.0", "", "::") else host
    adresse = f"{ip}:{port_reel}"
    print(f"Arbitre écoute sur {adresse}  (Bleu/Rouge : python main.py --role bleu --connect {adresse})")
    w._reseau_dirty = False
    serveur.sur_tour_resolu = lambda p: setattr(w, "_reseau_dirty", True)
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
    try:
        host, port_s = connect.rsplit(":", 1)
        port = int(port_s)
    except ValueError:
        QMessageBox.critical(None, "Connexion", "Format attendu pour --connect : hôte:port (ex. 192.168.1.50:8765)")
        return 1
    w = ClientWindow(Path(carte), host, port, role)
    w.show()
    return app.exec()


def main() -> int:
    ap = argparse.ArgumentParser(description="Wargame — entraînement à la prise de décision")
    ap.add_argument("carte", nargs="?", type=Path, help="carte hexagonale (.gpkg)")
    ap.add_argument("--scenario", type=Path, help="scénario (.json) — Arbitre/solo uniquement")
    ap.add_argument("--role", choices=("solo", "arbitre", "bleu", "rouge"), default="solo",
                    help="solo (1 poste, comme avant) | arbitre (serveur) | bleu/rouge (client réseau)")
    ap.add_argument("--host", default="0.0.0.0", help="adresse d'écoute de l'Arbitre (défaut : toutes)")
    ap.add_argument("--port", type=int, default=8765, help="port TCP de l'Arbitre")
    ap.add_argument("--connect", metavar="HOTE:PORT", help="adresse de l'Arbitre (mode bleu/rouge)")
    a = ap.parse_args()

    app = QApplication(sys.argv)
    if a.role == "solo":
        return _lancer_solo(app, a.carte, a.scenario)
    if a.role == "arbitre":
        return _lancer_arbitre(app, a.carte, a.scenario, a.host, a.port)
    if not a.connect:
        print(f"--connect hôte:port est requis pour --role {a.role}", file=sys.stderr)
        return 2
    return _lancer_client(app, a.carte, a.role, a.connect)


if __name__ == "__main__":
    sys.exit(main())
