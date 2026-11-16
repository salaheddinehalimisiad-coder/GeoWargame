"""Serveur Arbitre : détient l'état réel (ground truth) de la partie, reçoit les ordres des camps
Bleu et Rouge, résout le tour en WEGO (mouvement simultané) une fois les deux camps prêts, et
diffuse à chacun son état perçu, filtré par le brouillard de guerre.

Aucune logique de filtrage ne doit jamais fuir côté client : tout le calcul (visibilité, contacts)
reste ici, dans le processus de l'Arbitre, qui est le seul à connaître la vérité terrain.

Fil d'exécution : toute lecture ou modification de la partie passe par `executer` (par défaut un
appel direct). La fenêtre Arbitre y branche un relais Qt pour que le moteur ne soit JAMAIS modifié
depuis un thread réseau pendant que l'IHM le lit.
"""
from __future__ import annotations

import socket
import threading
from typing import Callable

from wargame.moteur.partie import Partie, Phase
from wargame.moteur.roe import ViolationROE
from wargame.moteur.unites import Camp
from wargame.reseau.protocole import (decoder, dict_vers_ordre, encoder, etat_percu_vers_message,
                                      message_erreur, message_hello_ok, message_hello_refus,
                                      message_orders_ack, message_ordres_refuses)

ROLE_VERS_CAMP = {"bleu": Camp.BLEU, "rouge": Camp.ROUGE}


class ServeurArbitre:
    """Serveur TCP tenant la partie réelle et arbitrant la résolution WEGO des tours."""

    def __init__(self, partie: Partie, host: str = "0.0.0.0", port: int = 8765,
                 executer: Callable[[Callable[[], None]], None] | None = None):
        self.partie = partie
        self.host, self.port = host, port
        self._sock: socket.socket | None = None
        self._clients: dict[Camp, socket.socket] = {}
        self._fichiers: dict[Camp, object] = {}
        self._ordres_recus: dict[Camp, bool] = {}
        self._n_evt_envoyes: dict[Camp, int] = {Camp.BLEU: 0, Camp.ROUGE: 0}
        self._verrou = threading.RLock()
        self._verrous_envoi: dict[Camp, threading.Lock] = {Camp.BLEU: threading.Lock(), Camp.ROUGE: threading.Lock()}
        self._arret = threading.Event()
        self._thread_accept: threading.Thread | None = None
        self._executer = executer or (lambda f: f())
        # rappels optionnels (branchés par l'IHM pour rafraîchir la fenêtre Arbitre en toute sécurité Qt)
        self.sur_tour_resolu: Callable[[Partie], None] | None = None
        self.sur_connexion: Callable[[Camp], None] | None = None
        self.sur_deconnexion: Callable[[Camp], None] | None = None

    # ------------------------------------------------------------------ cycle de vie
    def demarrer(self) -> int:
        """Ouvre le socket d'écoute et lance la boucle d'acceptation en arrière-plan. Renvoie le port réel."""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.listen(4)
        self.port = self._sock.getsockname()[1]
        self._thread_accept = threading.Thread(target=self._boucle_acceptation, daemon=True)
        self._thread_accept.start()
        return self.port

    def arreter(self) -> None:
        self._arret.set()
        with self._verrou:
            for conn in list(self._clients.values()):
                try:
                    conn.close()
                except OSError:
                    pass
            self._clients.clear()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass

    def changer_partie(self, partie: Partie) -> None:
        """L'Arbitre a ouvert un autre scénario : les commandants basculent sur la nouvelle partie."""
        with self._verrou:
            self.partie = partie
            self._ordres_recus = {}
            self._n_evt_envoyes = {Camp.BLEU: 0, Camp.ROUGE: 0}
        self._diffuser_etat()

    # ------------------------------------------------------------------ réseau
    def _boucle_acceptation(self) -> None:
        while not self._arret.is_set():
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._gerer_client, args=(conn,), daemon=True).start()

    def _envoyer(self, camp: Camp, msg: dict) -> None:
        conn = self._clients.get(camp)
        if conn is None:
            return
        try:
            with self._verrous_envoi[camp]:             # pas d'entrelacement de deux messages sur le fil
                conn.sendall(encoder(msg))
        except OSError:
            pass

    def _gerer_client(self, conn: socket.socket) -> None:
        f = conn.makefile("r", encoding="utf-8", newline="\n")
        try:
            ligne = f.readline()
            if not ligne:
                return
            salut = decoder(ligne)
        except (OSError, ValueError):
            return
        if not isinstance(salut, dict) or salut.get("type") != "hello":
            conn.sendall(encoder(message_erreur("premier message attendu : hello")))
            conn.close()
            return
        camp = ROLE_VERS_CAMP.get(salut.get("role"))
        with self._verrou:
            if camp is None:
                conn.sendall(encoder(message_hello_refus("rôle inconnu (attendu : bleu | rouge)")))
                conn.close()
                return
            if camp in self._clients:
                conn.sendall(encoder(message_hello_refus(f"le camp {camp.value} est déjà connecté")))
                conn.close()
                return
            self._clients[camp] = conn
            self._fichiers[camp] = f
            self._n_evt_envoyes[camp] = 0          # (re)connexion : le poste reçoit tout l'historique
            self._ordres_recus.pop(camp, None)
        self._envoyer(camp, message_hello_ok(camp.value, self.partie.tour_max))
        if self.sur_connexion:
            self.sur_connexion(camp)
        self._executer(lambda: self._envoyer_etat(camp))
        try:
            for ligne in f:
                if not ligne.strip():
                    continue
                try:
                    msg = decoder(ligne)
                except ValueError:
                    self._envoyer(camp, message_erreur("message JSON invalide"))
                    continue
                if isinstance(msg, dict):
                    self._executer(lambda m=msg: self._traiter_message(camp, m))
        except OSError:
            pass
        finally:
            with self._verrou:
                if self._clients.get(camp) is conn:
                    self._clients.pop(camp, None)
                    self._fichiers.pop(camp, None)
            if self.sur_deconnexion:
                self.sur_deconnexion(camp)

    def _traiter_message(self, camp: Camp, msg: dict) -> None:
        try:
            if msg.get("type") == "submit_orders":
                ordres = msg.get("ordres", [])
                if not isinstance(ordres, list):
                    raise ValueError("« ordres » doit être une liste")
                self._recevoir_ordres(camp, ordres)
        except Exception as exc:  # noqa: BLE001 — un message fautif ne doit jamais tuer la session
            self._envoyer(camp, message_erreur(f"message refusé : {exc}"))

    # ------------------------------------------------------------------ ordres et résolution WEGO
    def _recevoir_ordres(self, camp: Camp, ordres_json: list[dict]) -> None:
        with self._verrou:
            if self.partie.phase != Phase.ORDRES or self.partie.terminee():
                self._envoyer(camp, message_erreur("ordres hors de la phase « ordres » ou partie terminée"))
                return
            refus = []
            for d in ordres_json:
                try:
                    o = dict_vers_ordre(d)
                except ValueError as exc:
                    self._envoyer(camp, message_erreur(str(exc)))
                    continue
                u = self.partie.unites.get(o.unite_id)
                # anti-triche : un camp ne peut donner d'ordre qu'à ses propres unités — vérifié
                # côté serveur, jamais fait confiance au client.
                if u is None or u.camp != camp:
                    continue
                try:
                    self.partie.donner_ordre(o)
                except ViolationROE as exc:
                    ev = exc.evaluation
                    refus.append({"unite_id": o.unite_id, "cible_hex": o.cible_hex, "statut": ev.statut,
                                  "message": ev.message, "requiert_autorisation": ev.requiert_autorisation})
                except RuntimeError as exc:
                    self._envoyer(camp, message_erreur(f"ordre de {u.nom} refusé : {exc}"))
            # Une alerte ROE 2 laisse le camp en phase d'ordres : le commandant doit obtenir (ou non)
            # la confirmation du Commandement de Région Militaire puis retransmettre ses ordres.
            en_attente = any(r["requiert_autorisation"] for r in refus)
            if refus:
                self._envoyer(camp, message_ordres_refuses(refus, en_attente))
            if en_attente:
                return
            self._ordres_recus[camp] = True
            self._envoyer(camp, message_orders_ack())
            if self._ordres_recus.get(Camp.BLEU) and self._ordres_recus.get(Camp.ROUGE):
                self._resoudre_tour()

    def forcer_resolution(self) -> None:
        """L'arbitre peut forcer la résolution du tour même si un camp n'a pas transmis ses ordres."""
        with self._verrou:
            self._resoudre_tour()

    def _resoudre_tour(self) -> None:
        if not self.partie.terminee():
            self.partie.jouer_tour()      # mouvement + capteurs + combat + fin de tour, en une passe (WEGO)
        self._ordres_recus = {}
        self._diffuser_etat()
        if self.sur_tour_resolu:
            self.sur_tour_resolu(self.partie)

    # ------------------------------------------------------------------ diffusion de l'état perçu
    def _envoyer_etat(self, camp: Camp) -> None:
        if camp not in self._clients:
            return
        msg = etat_percu_vers_message(self.partie, camp, self._n_evt_envoyes.get(camp, 0))
        self._n_evt_envoyes[camp] = len(self.partie.journal.evenements)
        self._envoyer(camp, msg)

    def _diffuser_etat(self) -> None:
        for camp in list(self._clients):
            self._envoyer_etat(camp)

    def diffuser_si_nouveau(self) -> None:
        """Rediffuse l'état aux postes dont le journal a évolué (action d'arbitrage, changement de ROE,
        événement déclenché…) — appelé périodiquement par la fenêtre Arbitre."""
        n = len(self.partie.journal.evenements)
        for camp in list(self._clients):
            if self._n_evt_envoyes.get(camp, 0) < n:
                self._envoyer_etat(camp)

    def nb_clients_connectes(self) -> int:
        with self._verrou:
            return len(self._clients)
