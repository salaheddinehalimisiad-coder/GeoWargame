"""Outils partagés des tests P0 : comptes de test aux mots de passe générés (jamais de secret en dur),
attente active bornée et client HTTP minimal pour le serveur web joueurs."""
from __future__ import annotations

import json
import secrets
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from wargame.securite import COMPTES_INITIAUX, GestionnaireComptes, JournalAudit


_TLS: dict = {}


def tls_de_test():
    """(contexte serveur, contexte client, dossier) TLS de test : AC et certificat serveur pour 127.0.0.1 et
    localhost, générés une fois par session dans un dossier temporaire. Le contexte client VALIDE réellement le
    certificat (chaîne et adresse) : aucun test ne désactive la vérification."""
    if not _TLS:
        from wargame.reseau.tls import FICHIER_CA, contexte_client, contexte_serveur
        dossier = Path(tempfile.mkdtemp(prefix="alqarar_tls_test_"))
        _TLS["serveur"] = contexte_serveur(["127.0.0.1", "localhost"], dossier)
        _TLS["client"] = contexte_client(dossier / FICHIER_CA)
        _TLS["dossier"] = dossier
    return _TLS["serveur"], _TLS["client"], _TLS["dossier"]


def connexion_tls_brute(port: int, timeout: float = 2.0):
    """Socket TLS brut vers le serveur de test (certificat vérifié), pour envoyer des messages à la main."""
    import socket
    return tls_de_test()[1].wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=timeout),
                                        server_hostname="127.0.0.1")


class HorlogeFactice:
    """Horloge monotone pilotée par le test (verrouillages, expirations de session)."""

    def __init__(self, t0: float = 1000.0):
        self.t = t0

    def __call__(self) -> float:
        return self.t

    def avancer(self, s: float) -> None:
        self.t += s


def comptes_de_test(dossier, horloge=time.monotonic) -> tuple[GestionnaireComptes, dict[str, str]]:
    """Gestionnaire de comptes dans `dossier`, chaque compte initialisé avec un mot de passe aléatoire."""
    g = GestionnaireComptes(dossier / "comptes.json", journal=JournalAudit(dossier / "audit_securite.jsonl"),
                            horloge=horloge)
    mdps = {ident: "T-" + secrets.token_urlsafe(12) for ident in COMPTES_INITIAUX}
    for ident, mdp in mdps.items():
        g.definir_mot_de_passe(ident, mdp)
    return g, mdps


def attendre(cond, timeout: float = 3.0, pas: float = 0.02) -> bool:
    fin = time.time() + timeout
    while time.time() < fin:
        if cond():
            return True
        time.sleep(pas)
    return bool(cond())


class ClientHttp:
    """Requêtes JSON en HTTPS vers le serveur web joueurs (certificat vérifié) ; le jeton de session passe par
    l'en-tête X-Session."""

    def __init__(self, port: int, contexte=None):
        self.base = f"https://127.0.0.1:{port}"
        self.contexte = contexte or tls_de_test()[1]

    def _req(self, methode: str, chemin: str, corps=None, jeton: str | None = None):
        headers = {"Content-Type": "application/json"}
        if jeton:
            headers["X-Session"] = jeton
        data = json.dumps(corps).encode("utf-8") if corps is not None else None
        req = urllib.request.Request(self.base + chemin, data=data, headers=headers, method=methode)
        try:
            with urllib.request.urlopen(req, timeout=4, context=self.contexte) as r:
                brut = r.read()
                return r.status, (json.loads(brut) if brut and r.headers.get_content_type() == "application/json"
                                  else brut.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            brut = e.read()
            try:
                return e.code, json.loads(brut)
            except ValueError:
                return e.code, brut.decode("utf-8", "replace")

    def get(self, chemin: str, jeton: str | None = None):
        return self._req("GET", chemin, jeton=jeton)

    def post(self, chemin: str, corps: dict, jeton: str | None = None):
        return self._req("POST", chemin, corps, jeton=jeton)
