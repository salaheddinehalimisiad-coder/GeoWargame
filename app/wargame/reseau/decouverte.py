"""Découverte automatique de l'Arbitre sur le réseau local (même Wi-Fi / même point d'accès).

L'Arbitre diffuse chaque seconde une « balise » UDP (broadcast, port 8766) ; les postes Bleu et Rouge
l'écoutent et proposent de s'y connecter sans saisir d'adresse IP. La balise ne contient aucune donnée
de partie : uniquement le nom du service, le port TCP, le nom du scénario et les places libres.

Limite : certains points d'accès publics activent « l'isolation des clients » qui bloque le broadcast ;
on peut alors toujours saisir l'adresse IP de l'Arbitre à la main.
"""
from __future__ import annotations

import json
import socket
import threading
import time

PORT_BALISE = 8766
SERVICE = "al-qarar"


def adresses_locales() -> list[str]:
    """Adresses IPv4 de toutes les cartes réseau du PC (Wi-Fi, Ethernet, cartes virtuelles)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def diffusions() -> list[str]:
    """Adresses de diffusion à viser : globale + une par sous-réseau local (supposé en /24, cas d'un Wi-Fi
    domestique ou d'un partage de connexion), pour que la balise sorte aussi par la carte Wi-Fi."""
    cibles = ["255.255.255.255"]
    for ip in adresses_locales():
        a, b, c, _ = ip.split(".")
        cibles.append(f"{a}.{b}.{c}.255")
    return cibles


class Balise:
    """Annonce périodique de l'Arbitre (thread de fond)."""

    def __init__(self, port_tcp: int, infos: callable, periode: float = 1.0, port_balise: int = PORT_BALISE):
        self.port_tcp, self.infos, self.periode, self.port_balise = port_tcp, infos, periode, port_balise
        self._arret = threading.Event()
        self._thread: threading.Thread | None = None

    def message(self) -> bytes:
        return json.dumps({"service": SERVICE, "version": 1, "port": self.port_tcp, **self.infos()},
                          ensure_ascii=False).encode("utf-8")

    def demarrer(self) -> None:
        self._thread = threading.Thread(target=self._boucle, daemon=True)
        self._thread.start()

    def _boucle(self) -> None:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            while not self._arret.is_set():
                msg = self.message()
                for cible in diffusions():
                    try:
                        s.sendto(msg, (cible, self.port_balise))
                    except OSError:
                        pass                  # carte sans réseau pour l'instant : on réessaiera
                self._arret.wait(self.periode)
        finally:
            s.close()

    def arreter(self) -> None:
        self._arret.set()


def chercher_arbitres(duree: float = 2.5, port_balise: int = PORT_BALISE) -> list[dict]:
    """Écoute les balises pendant `duree` secondes ; renvoie les Arbitres trouvés (hôte, port, infos)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    trouves: dict[tuple[str, int], dict] = {}
    try:
        s.bind(("", port_balise))
        fin = time.monotonic() + duree
        while (reste := fin - time.monotonic()) > 0:
            s.settimeout(reste)
            try:
                data, (hote, _p) = s.recvfrom(4096)
            except (socket.timeout, OSError):
                break
            try:
                msg = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if msg.get("service") != SERVICE or not isinstance(msg.get("port"), int):
                continue
            hote = msg.get("ip") or hote          # adresse annoncée par l'Arbitre (sa carte Wi-Fi)
            trouves[(hote, msg["port"])] = {**msg, "hote": hote}
    finally:
        s.close()
    return list(trouves.values())
