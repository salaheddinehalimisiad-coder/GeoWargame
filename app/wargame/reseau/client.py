"""Client réseau Bleu/Rouge : se connecte à l'Arbitre, transmet ses ordres, reçoit son état perçu.

Ne détient jamais l'état réel du jeu — seulement le dernier message `perceived_state` reçu — donc
il est structurellement impossible pour ce client de « voir » une unité adverse non détectée : le
filtrage du brouillard de guerre est fait une fois pour toutes côté Arbitre.
"""
from __future__ import annotations

import socket
import threading
from typing import Callable

from wargame.moteur.partie import Ordre
from wargame.reseau.protocole import decoder, encoder, message_hello, message_submit_orders


class ClientCommandant:
    """Connexion au serveur Arbitre pour le camp `role` ("bleu" | "rouge")."""

    def __init__(self, host: str, port: int, role: str):
        if role not in ("bleu", "rouge"):
            raise ValueError("role doit être 'bleu' ou 'rouge'")
        self.host, self.port, self.role = host, port, role
        self.camp: str | None = None
        self.tour_max: int = 0
        self.connecte = False
        self.dernier_etat: dict | None = None
        self._sock: socket.socket | None = None
        self._fichier = None
        self._verrou = threading.RLock()
        self._thread: threading.Thread | None = None
        # rappels optionnels (branchés par l'IHM cliente)
        self.sur_etat: Callable[[dict], None] | None = None
        self.sur_message: Callable[[dict], None] | None = None     # ordres_refuses, orders_ack, erreur
        self.sur_deconnexion: Callable[[], None] | None = None

    def connecter(self, timeout: float = 5.0) -> tuple[bool, str]:
        """Établit la connexion et la poignée de main initiale. Renvoie (succès, message d'erreur)."""
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=timeout)
        except OSError as exc:
            return False, str(exc)
        self._sock.settimeout(None)
        self._fichier = self._sock.makefile("r", encoding="utf-8", newline="\n")
        try:
            self._sock.sendall(encoder(message_hello(self.role)))
            ligne = self._fichier.readline()
        except OSError as exc:
            return False, str(exc)
        if not ligne:
            return False, "connexion fermée par l'arbitre"
        reponse = decoder(ligne)
        if reponse.get("type") == "hello_refus":
            return False, reponse.get("raison", "connexion refusée")
        if reponse.get("type") != "hello_ok":
            return False, "réponse inattendue de l'arbitre"
        self.camp = reponse["camp"]
        self.tour_max = reponse.get("tour_max", 0)
        self.connecte = True
        self._thread = threading.Thread(target=self._ecoute, daemon=True)
        self._thread.start()
        return True, ""

    def _ecoute(self) -> None:
        try:
            for ligne in self._fichier:
                if not ligne.strip():
                    continue
                msg = decoder(ligne)
                if msg.get("type") == "perceived_state":
                    with self._verrou:
                        self.dernier_etat = msg
                    if self.sur_etat:
                        self.sur_etat(msg)
                elif self.sur_message:
                    self.sur_message(msg)
        except (OSError, ValueError):
            pass
        finally:
            self.connecte = False
            if self.sur_deconnexion:
                self.sur_deconnexion()

    def envoyer_ordres(self, ordres: list[Ordre]) -> None:
        if not self.connecte or self._sock is None:
            raise RuntimeError("non connecté à l'arbitre")
        self._sock.sendall(encoder(message_submit_orders(ordres)))

    def fermer(self) -> None:
        self.connecte = False
        try:
            if self._sock:
                # shutdown réveille le thread d'écoute bloqué en lecture (fermer le fichier tampon depuis
                # ce thread-ci attendrait le verrou qu'il détient : interblocage)
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                self._sock.close()
        except OSError:
            pass
