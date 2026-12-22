"""Client réseau Bleu/Rouge : se connecte à l'Arbitre, transmet ses ordres, reçoit son état perçu.

Ne détient jamais l'état réel du jeu — seulement le dernier message `perceived_state` reçu — donc
il est structurellement impossible pour ce client de « voir » une unité adverse non détectée : le
filtrage du brouillard de guerre est fait une fois pour toutes côté Arbitre.

Chiffrement (Q8) : la connexion est TOUJOURS en TLS, avec vérification du certificat de l'Arbitre (chaîne vers
l'AC importée et adresse contactée) — voir `wargame.reseau.tls`. Sans contexte TLS, aucune connexion n'est tentée.
"""
from __future__ import annotations

import socket
import ssl
import threading
from typing import Callable

from wargame.moteur.partie import Ordre
from wargame.reseau.protocole import (decoder, encoder, message_auth, message_hello, message_reprise,
                                      message_submit_orders)


class ClientCommandant:
    """Connexion au serveur Arbitre pour un joueur (`role` = 'bleu' | 'rouge' | 'auto')."""

    def __init__(self, host: str, port: int, role: str = "auto", tls: ssl.SSLContext | None = None):
        if role not in ("bleu", "rouge", "auto"):
            raise ValueError("role doit être 'bleu', 'rouge' ou 'auto'")
        self.host, self.port, self.role = host, port, role
        self.tls = tls
        self.identifiant: str | None = None
        self.jeton: str | None = None          # jeton de session (reprise authentifiée après une coupure)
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

    def _connexion_tls(self, timeout: float) -> str:
        """Ouvre la connexion TCP puis la poignée de main TLS (certificat vérifié). Renvoie "" ou l'erreur."""
        from wargame.reseau.tls import message_erreur_tls
        if not isinstance(self.tls, ssl.SSLContext):
            return ("certificat de l'Arbitre absent : importez-le (bouton « Importer le certificat de l'Arbitre ») "
                    "— aucune connexion non chiffrée n'est possible")
        try:
            brut = socket.create_connection((self.host, self.port), timeout=timeout)
        except OSError as exc:
            return str(exc)
        try:
            self._sock = self.tls.wrap_socket(brut, server_hostname=self.host)
        except (ssl.SSLError, OSError) as exc:
            try:
                brut.close()
            except OSError:
                pass
            return message_erreur_tls(exc)
        return ""

    def connecter(self, timeout: float = 5.0) -> tuple[bool, str]:
        """Mode historique (`hello`, poste local) : connexion TLS puis poignée de main. Renvoie (succès, erreur)."""
        erreur = self._connexion_tls(timeout)
        if erreur:
            return False, erreur
        self._sock.settimeout(None)
        self._fichier = self._sock.makefile("r", encoding="utf-8", newline="\n")
        try:
            self._sock.sendall(encoder(message_hello(self.role)))
            ligne = self._fichier.readline()
        except OSError as exc:
            return False, str(exc)
        if not ligne:
            return False, "connexion fermée par l'arbitre"
        try:
            reponse = decoder(ligne)
        except ValueError:
            self.fermer()
            return False, ("réponse inattendue : un autre programme utilise ce port "
                           "(vérifiez l'adresse et le port de l'Arbitre)")
        if not isinstance(reponse, dict):
            self.fermer()
            return False, "réponse inattendue de l'arbitre"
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

    def connecter_auth(self, identifiant: str, mot_de_passe: str, pc_nom: str = "",
                       timeout: float = 5.0) -> tuple[bool, str]:
        """Connexion authentifiée en mode Lobby (page de login -> attente de l'Arbitre)."""
        return self._ouvrir(message_auth(identifiant, mot_de_passe, pc_nom), timeout)

    def reprendre(self, jeton: str, pc_nom: str = "", timeout: float = 5.0) -> tuple[bool, str]:
        """Reconnexion authentifiée avec le jeton de la session précédente (sans ressaisir le mot de passe).
        L'Arbitre restaure le camp, renvoie l'état perçu et remet un nouveau jeton ; l'ancien est révoqué."""
        if not jeton:
            return False, "aucune session à reprendre"
        return self._ouvrir(message_reprise(jeton, pc_nom), timeout)

    def _ouvrir(self, premier_message: dict, timeout: float) -> tuple[bool, str]:
        erreur = self._connexion_tls(timeout)
        if erreur:
            return False, erreur
        self._fichier = self._sock.makefile("r", encoding="utf-8", newline="\n")
        try:
            self._sock.sendall(encoder(premier_message))
            ligne = self._fichier.readline()
        except OSError as exc:
            self.fermer()
            return False, str(exc)
        self._sock.settimeout(None)
        if not ligne:
            self.fermer()
            return False, "connexion fermée par l'arbitre"
        try:
            reponse = decoder(ligne)
        except ValueError:
            self.fermer()
            return False, "réponse inattendue de l'arbitre"
        if not isinstance(reponse, dict):
            self.fermer()
            return False, "réponse inattendue de l'arbitre"
        if reponse.get("type") == "auth_refus":
            self.fermer()
            return False, reponse.get("raison", "identifiants invalides")
        if reponse.get("type") != "auth_ok":
            self.fermer()
            return False, "réponse inattendue de l'arbitre"
        self.identifiant = reponse.get("identifiant")
        self.jeton = reponse.get("jeton")
        self.camp = reponse.get("camp")
        if self.camp in ("blue", "red"):
            self.role = "bleu" if self.camp == "blue" else "rouge"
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
                t = msg.get("type")
                if t == "match_start":
                    self.camp = msg.get("camp")
                    self.tour_max = msg.get("tour_max", 0)
                    if self.camp in ("blue", "red"):
                        self.role = "bleu" if self.camp == "blue" else "rouge"
                elif t == "lobby_status" and msg.get("camp") in ("blue", "red", None):
                    self.camp = msg.get("camp")
                    if self.camp in ("blue", "red"):
                        self.role = "bleu" if self.camp == "blue" else "rouge"
                if t == "perceived_state":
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

    def acquitter_expiration(self) -> None:
        """Le décideur a pris connaissance de l'alerte de délai expiré (ce n'est pas une décision)."""
        if not self.connecte or self._sock is None:
            raise RuntimeError("non connecté à l'arbitre")
        from wargame.reseau.protocole import message_acquitter_expiration
        self._sock.sendall(encoder(message_acquitter_expiration()))

    def acquitter_resultat(self) -> None:
        """Le décideur a pris connaissance du résultat final (ne modifie pas le résultat)."""
        if not self.connecte or self._sock is None:
            raise RuntimeError("non connecté à l'arbitre")
        from wargame.reseau.protocole import message_acquitter_resultat
        self._sock.sendall(encoder(message_acquitter_resultat()))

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
