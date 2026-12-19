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
from dataclasses import dataclass
from typing import Callable

from wargame.config import CONFIG_DIR
from wargame.moteur.bilan import rapport_de_force
from wargame.moteur.journal import TypeEvt
from wargame.moteur.partie import Partie, Phase
from wargame.moteur.roe import ViolationROE
from wargame.moteur.unites import Camp
from wargame.reseau.protocole import (decoder, dict_vers_ordre, encoder, etat_percu_vers_message,
                                      message_auth_ok, message_auth_refus, message_erreur,
                                      message_hello_ok, message_hello_refus, message_lobby_status,
                                      message_match_start, message_match_terminated,
                                      message_orders_ack, message_ordres_refuses)
from wargame.securite import GestionnaireComptes

ROLE_VERS_CAMP = {"bleu": Camp.BLEU, "rouge": Camp.ROUGE}


@dataclass
class _ClientLobby:
    client_id: str
    identifiant: str
    pc_nom: str
    ip: str
    conn: socket.socket | None
    fichier: object | None
    camp: Camp | None = None
    envoyer_fn: Callable[[dict], None] | None = None


class ServeurArbitre:
    """Serveur TCP tenant la partie réelle et arbitrant le lobby puis la résolution WEGO des tours."""

    def __init__(self, partie: Partie | None = None, host: str = "0.0.0.0", port: int = 8765,
                 executer: Callable[[Callable[[], None]], None] | None = None,
                 comptes: GestionnaireComptes | None = None):
        self.partie = partie
        self.host, self.port = host, port
        self.comptes = comptes or GestionnaireComptes(CONFIG_DIR / "comptes.json")
        self._sock: socket.socket | None = None
        self._clients: dict[Camp, socket.socket | None] = {}
        self._web_senders: dict[Camp, Callable[[dict], None]] = {}
        self._fichiers: dict[Camp, object] = {}
        self._lobby: dict[str, _ClientLobby] = {}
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
        self.sur_lobby_change: Callable[[], None] | None = None

    # ------------------------------------------------------------------ cycle de vie
    def demarrer(self) -> int:
        """Ouvre le socket d'écoute et lance la boucle d'acceptation en arrière-plan. Renvoie le port réel."""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows : SO_REUSEADDR y autorise un DEUXIÈME programme sur le même port (et donc des postes
            # qui se connectent au mauvais serveur) ; on exige l'usage exclusif du port.
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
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
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
            for lc in list(self._lobby.values()):
                if lc.conn is not None:
                    try:
                        lc.conn.close()
                    except OSError:
                        pass
            self._clients.clear()
            self._web_senders.clear()
            self._lobby.clear()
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

    def _envoyer_lobby(self, lc: _ClientLobby, msg: dict) -> None:
        if lc.envoyer_fn is not None:
            try:
                lc.envoyer_fn(msg)
            except Exception:
                pass
        elif lc.conn is not None:
            try:
                lc.conn.sendall(encoder(msg))
            except OSError:
                pass

    def _envoyer(self, camp: Camp, msg: dict) -> None:
        web_fn = self._web_senders.get(camp)
        if web_fn is not None:
            try:
                web_fn(msg)
            except Exception:
                pass
            return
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
        if not isinstance(salut, dict) or salut.get("type") not in ("hello", "auth"):
            conn.sendall(encoder(message_erreur("premier message attendu : hello ou auth")))
            conn.close()
            return
        if salut.get("type") == "auth":
            self._gerer_client_auth(conn, f, salut)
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
        tour_max = self.partie.tour_max if self.partie else 15
        self._envoyer(camp, message_hello_ok(camp.value, tour_max))
        if self.sur_connexion:
            self.sur_connexion(camp)
        if self.partie:
            self._executer(lambda: self._envoyer_etat(camp))
        self._boucle_lecture_client(conn, f, lambda: camp)

    def _gerer_client_auth(self, conn: socket.socket, f, salut: dict) -> None:
        ident = str(salut.get("identifiant", "")).strip().lower()
        mdp = str(salut.get("mot_de_passe", ""))
        pc_nom = str(salut.get("pc_nom", "")).strip() or "PC distant"
        compte = self.comptes.verifier(ident, mdp)
        if not compte:
            conn.sendall(encoder(message_auth_refus("Identifiant ou mot de passe incorrect.")))
            conn.close()
            return
        if compte["role"] == "arbitre":
            conn.sendall(encoder(message_auth_refus("Le compte Arbitre ne peut pas rejoindre en tant que joueur.")))
            conn.close()
            return
        try:
            ip = conn.getpeername()[0]
        except OSError:
            ip = "?"
        cid = f"{ident}@{ip}:{id(conn)}"
        with self._verrou:
            if any(lc.identifiant == ident for lc in self._lobby.values()):
                conn.sendall(encoder(message_auth_refus(f"Le compte « {ident} » est déjà connecté.")))
                conn.close()
                return
            camp_auto = None
            lc = _ClientLobby(cid, ident, pc_nom, ip, conn, f, camp=camp_auto)
            self._lobby[cid] = lc
            if self.partie is not None and camp_auto is not None:
                self._clients[camp_auto] = conn
                self._fichiers[camp_auto] = f
                self._n_evt_envoyes[camp_auto] = 0
                self._ordres_recus.pop(camp_auto, None)
        conn.sendall(encoder(message_auth_ok(ident, camp_auto.value if camp_auto else None)))
        if self.sur_lobby_change:
            self.sur_lobby_change()
        if self.partie is not None and camp_auto is not None:
            conn.sendall(encoder(message_match_start(camp_auto.value, self.partie.tour_max)))
            self._executer(lambda c=camp_auto: self._envoyer_etat(c))
        self._boucle_lecture_client(conn, f, lambda: lc.camp, lobby_id=cid)

    def _boucle_lecture_client(self, conn: socket.socket, f, get_camp, lobby_id: str | None = None) -> None:
        try:
            for ligne in f:
                if not ligne.strip():
                    continue
                try:
                    msg = decoder(ligne)
                except ValueError:
                    camp = get_camp()
                    if camp is not None:
                        self._envoyer(camp, message_erreur("message JSON invalide"))
                    continue
                if isinstance(msg, dict):
                    camp = get_camp()
                    if camp is not None:
                        self._executer(lambda m=msg, c=camp: self._traiter_message(c, m))
        except OSError:
            pass
        finally:
            camp = get_camp()
            with self._verrou:
                if lobby_id and self._lobby.get(lobby_id) is not None and self._lobby[lobby_id].conn is conn:
                    self._lobby.pop(lobby_id, None)
                if camp is not None and self._clients.get(camp) is conn:
                    self._clients.pop(camp, None)
                    self._fichiers.pop(camp, None)
            if self.sur_lobby_change:
                self.sur_lobby_change()
            if camp is not None and self.sur_deconnexion:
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
        if not self.partie:
            return
        n = len(self.partie.journal.evenements)
        for camp in list(self._clients):
            if self._n_evt_envoyes.get(camp, 0) < n:
                self._envoyer_etat(camp)

    # ------------------------------------------------------------------ lobby & lancement simultané
    def lobby_clients(self) -> list[dict]:
        with self._verrou:
            return [{"client_id": lc.client_id, "identifiant": lc.identifiant, "pc_nom": lc.pc_nom,
                     "ip": lc.ip, "camp": lc.camp.value if lc.camp else None}
                    for lc in self._lobby.values()]

    def assigner_camp(self, client_id: str, camp: Camp | None) -> None:
        with self._verrou:
            cible = self._lobby.get(client_id)
            if cible is None:
                return
            if camp is not None:
                for autre in self._lobby.values():
                    if autre.client_id != client_id and autre.camp == camp:
                        autre.camp = None
                        self._envoyer_lobby(autre, message_lobby_status(
                            "L'arbitre réajuste la répartition des équipes…", None))
            cible.camp = camp
            msg = (f"Équipe assignée : {'Bleu (ANP)' if camp == Camp.BLEU else 'Rouge (Force hostile)'}"
                   if camp else "En attente d'affectation par l'Arbitre…")
            self._envoyer_lobby(cible, message_lobby_status(msg, camp.value if camp else None))
        if self.sur_lobby_change:
            self.sur_lobby_change()

    def lancer_combat(self, partie: Partie, nom_scenario: str = "") -> None:
        """Démarre la partie et envoie simultanément `match_start` + état initial aux deux postes."""
        with self._verrou:
            self.partie = partie
            self._ordres_recus = {}
            self._n_evt_envoyes = {Camp.BLEU: 0, Camp.ROUGE: 0}
            self._clients.clear()
            self._web_senders.clear()
            for lc in self._lobby.values():
                if lc.camp is not None:
                    self._clients[lc.camp] = lc.conn
                    if lc.fichier is not None:
                        self._fichiers[lc.camp] = lc.fichier
                    if lc.envoyer_fn is not None:
                        self._web_senders[lc.camp] = lc.envoyer_fn
                    self._envoyer(lc.camp, message_match_start(lc.camp.value, partie.tour_max, nom_scenario))
            self._diffuser_etat()

    def authentifier_web(self, identifiant: str, mot_de_passe: str, pc_nom: str, ip: str,
                         envoyer_fn: Callable[[dict], None]) -> tuple[bool, str, str | None, str | None]:
        """Authentifie un joueur depuis son navigateur Web et l'enregistre dans le lobby."""
        ident = str(identifiant or "").strip().lower()
        compte = self.comptes.verifier(ident, mot_de_passe or "")
        if not compte:
            return False, "Identifiant ou mot de passe incorrect.", None, None
        if compte["role"] == "arbitre":
            return False, "Le compte Arbitre doit être utilisé sur le PC Arbitre.", None, None
        cid = f"web:{ident}@{ip}:{id(envoyer_fn)}"
        with self._verrou:
            if any(lc.identifiant == ident for lc in self._lobby.values()):
                return False, f"Le compte « {ident} » est déjà connecté.", None, None
            camp_auto = None
            lc = _ClientLobby(cid, ident, pc_nom or f"Navigateur ({ip})", ip, None, None,
                              camp=camp_auto, envoyer_fn=envoyer_fn)
            self._lobby[cid] = lc
            if self.partie is not None and camp_auto is not None:
                self._clients[camp_auto] = None
                self._web_senders[camp_auto] = envoyer_fn
                self._n_evt_envoyes[camp_auto] = 0
                self._ordres_recus.pop(camp_auto, None)
        if self.sur_lobby_change:
            self.sur_lobby_change()
        if self.partie is not None and camp_auto is not None:
            envoyer_fn(message_match_start(camp_auto.value, self.partie.tour_max))
            self._executer(lambda c=camp_auto: self._envoyer_etat(c))
        return True, "", cid, (camp_auto.value if camp_auto else None)

    def deconnecter_web(self, client_id: str) -> None:
        with self._verrou:
            lc = self._lobby.pop(client_id, None)
            if lc and lc.camp is not None and self._web_senders.get(lc.camp) is lc.envoyer_fn:
                self._web_senders.pop(lc.camp, None)
                self._clients.pop(lc.camp, None)
        if self.sur_lobby_change:
            self.sur_lobby_change()
        if lc and lc.camp is not None and self.sur_deconnexion:
            self.sur_deconnexion(lc.camp)

    def soumettre_ordres_web(self, client_id: str, ordres_json: list[dict]) -> tuple[bool, str]:
        with self._verrou:
            lc = self._lobby.get(client_id)
            if not lc or lc.camp is None:
                return False, "Aucune équipe assignée."
            camp = lc.camp
        self._executer(lambda: self._recevoir_ordres(camp, ordres_json))
        return True, ""

    def terminer_partie(self, raison: str = "Arrêt anticipé décidé par l'Arbitre") -> None:
        """Termine immédiatement la partie en cours et diffuse le résultat final aux deux postes."""
        with self._verrou:
            if not self.partie:
                return
            self.partie.force_terminee = True
            self.partie._log(TypeEvt.SYSTEME, None, f"Fin de partie (Arbitre) : {raison}")
            rf = rapport_de_force(self.partie)
            tot = (rf["blue"] + rf["red"]) or 1.0
            pb = round(100.0 * rf["blue"] / tot, 1)
            pr = round(100.0 * rf["red"] / tot, 1)
            vainqueur = self.partie.objectif_rempli()
            if vainqueur is None:
                vainqueur = "blue" if pb > pr else ("red" if pr > pb else None)
            msg = message_match_terminated(raison, pb, pr, vainqueur)
            for camp in list(self._clients):
                self._envoyer(camp, msg)
            self._diffuser_etat()

    def places_libres(self) -> dict[str, bool]:
        """Rôles encore disponibles (annoncés par la balise de découverte)."""
        with self._verrou:
            return {"bleu": Camp.BLEU not in self._clients, "rouge": Camp.ROUGE not in self._clients}

    def nb_clients_connectes(self) -> int:
        with self._verrou:
            return len(self._clients)
