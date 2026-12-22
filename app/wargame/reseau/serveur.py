"""Serveur Arbitre : détient l'état réel (ground truth) de la partie, reçoit les ordres des camps
Bleu et Rouge, résout le tour en WEGO (mouvement simultané) une fois les deux camps prêts, et
diffuse à chacun son état perçu, filtré par le brouillard de guerre.

Aucune logique de filtrage ne doit jamais fuir côté client : tout le calcul (visibilité, contacts)
reste ici, dans le processus de l'Arbitre, qui est le seul à connaître la vérité terrain.

Fil d'exécution : toute lecture ou modification de la partie passe par `executer` (par défaut un
appel direct). La fenêtre Arbitre y branche un relais Qt pour que le moteur ne soit JAMAIS modifié
depuis un thread réseau pendant que l'IHM le lit.

Sécurité des connexions (lot P0) :
- Mode lobby (serveur créé sans partie, flux « page de connexion ») : toute connexion est authentifiée
  (`auth` identifiant + mot de passe, ou `reprise` avec un jeton de session) ; `hello` est refusé.
- Mode historique (serveur créé avec une partie, `--role arbitre`) : `hello` n'est accepté que depuis la
  boucle locale (127.0.0.1 / ::1), pour `launch_all_local.bat` ; toute connexion distante est refusée.
- Sessions : un jeton aléatoire par connexion authentifiée, renouvelé à chaque reprise, révoqué quand le même
  compte se reconnecte ailleurs, expiré après `SESSION_INACTIVITE_S` sans activité (connexion fermée ou web
  sans interrogation) ou `SESSION_DUREE_MAX_S` au total. Une seule session active par compte.
- Chaque message d'une connexion est rattaché à SA session : une connexion révoquée, remplacée ou antérieure au
  lancement du combat ne peut plus donner d'ordres (`_boucle_lecture_client`, `get_camp`).
- Chiffrement (Q8) : TOUTE connexion est en TLS (`tls` obligatoire, voir `wargame.reseau.tls`) ; la poignée de
  main a lieu dans le fil de la connexion, bornée par `DELAI_POIGNEE_TLS_S`.
"""
from __future__ import annotations

import ipaddress
import secrets
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from wargame.config import CONFIG_DIR
from wargame.moteur.bilan import rapport_de_force
from wargame.moteur.delai_decision import GestionnaireDelais, appliquer_resultat, journaliser_expirations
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

# Refus neutre d'un ordre envoyé après l'expiration du délai (aucune information sur l'adversaire)
MESSAGE_DELAI_EXPIRE = ("Délai de décision expiré : la demande de ce tour est close, aucun ordre ne peut plus être "
                        "transmis. Attendez la résolution du tour décidée par l'Arbitre.")
MESSAGE_PARTIE_TERMINEE = "La partie est terminée : aucun ordre ne peut plus être transmis."

ROLE_VERS_CAMP = {"bleu": Camp.BLEU, "rouge": Camp.ROUGE}
# Politique de session (paramètres de sécurité, pas des coefficients de simulation)
SESSION_INACTIVITE_S = 15 * 60        # reprise possible pendant 15 min après une coupure ou sans interrogation web
SESSION_DUREE_MAX_S = 12 * 3600       # durée de vie maximale d'une session (une séance d'exercice)
DELAI_POIGNEE_TLS_S = 10.0            # un poste muet ne bloque pas indéfiniment un fil du serveur


@dataclass
class _Session:
    jeton: str
    identifiant: str
    camp: Camp | None
    cree: float
    activite: float
    revoquee: bool = False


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
    session: _Session | None = None


@dataclass
class ResultatConnexion:
    """Issue d'une authentification ou d'une reprise de session (web)."""
    ok: bool
    erreur: str = ""
    client_id: str | None = None
    camp: str | None = None
    jeton: str | None = None
    identifiant: str | None = None
    bloque: bool = False
    infos: dict = field(default_factory=dict)


class ServeurArbitre:
    """Serveur TCP tenant la partie réelle et arbitrant le lobby puis la résolution WEGO des tours."""

    def __init__(self, partie: Partie | None = None, host: str = "0.0.0.0", port: int = 8765,
                 executer: Callable[[Callable[[], None]], None] | None = None,
                 comptes: GestionnaireComptes | None = None, horloge=time.monotonic,
                 tls: ssl.SSLContext | None = None):
        self.partie = partie
        self._tls = tls
        self.host, self.port = host, port
        self.comptes = comptes or GestionnaireComptes(CONFIG_DIR / "comptes.json")
        self.horloge = horloge
        # mode lobby (connexions authentifiées) si le serveur démarre sans partie ; sinon mode historique local
        self._mode_lobby = partie is None
        self._match_lance = partie is not None
        self._sock: socket.socket | None = None
        self._clients: dict[Camp, socket.socket | None] = {}
        self._web_senders: dict[Camp, Callable[[dict], None]] = {}
        self._fichiers: dict[Camp, object] = {}
        self._lobby: dict[str, _ClientLobby] = {}
        self._sessions: dict[str, _Session] = {}
        self._conns_hello: dict[socket.socket, Camp] = {}
        # camp attribué par l'Arbitre à chaque compte pour le combat en cours (reconnexion après expiration)
        self._camps_par_compte: dict[str, Camp] = {}
        self._ordres_recus: dict[Camp, bool] = {}
        # demandes de décision et expirations du délai (source de vérité) ; alertes ROE 2 en attente par camp
        self.delais = GestionnaireDelais()
        self.phase_cloturee_auto = False               # dernière expiration : phase clôturée automatiquement ?
        self._roe_en_attente: dict[Camp, bool] = {}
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
        # chrono de décision fourni par la fenêtre Arbitre : () -> (secondes restantes | None, délai total | None)
        self.fournisseur_delai: Callable[[], tuple[float | None, float | None]] | None = None

    # ------------------------------------------------------------------ cycle de vie
    def demarrer(self) -> int:
        """Ouvre le socket d'écoute et lance la boucle d'acceptation en arrière-plan. Renvoie le port réel."""
        if not isinstance(self._tls, ssl.SSLContext):
            raise RuntimeError("TLS obligatoire : fournir le contexte serveur (wargame.reseau.tls.contexte_serveur)")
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

    @staticmethod
    def _fermer_socket(conn: socket.socket | None) -> None:
        if conn is None:
            return
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass

    def arreter(self) -> None:
        self._arret.set()
        with self._verrou:
            for conn in list(self._clients.values()) + list(self._conns_hello):
                self._fermer_socket(conn)
            for lc in list(self._lobby.values()):
                self._fermer_socket(lc.conn)
            for s in self._sessions.values():
                s.revoquee = True
            self._clients.clear()
            self._web_senders.clear()
            self._lobby.clear()
            self._conns_hello.clear()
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
    @staticmethod
    def _hello_autorise(ip: str) -> bool:
        """Le mode historique `hello` (sans authentification) est réservé à la boucle locale."""
        try:
            adr = ipaddress.ip_address(str(ip).split("%")[0])
        except ValueError:
            return False
        if isinstance(adr, ipaddress.IPv6Address) and adr.ipv4_mapped is not None:
            adr = adr.ipv4_mapped
        return adr.is_loopback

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

    def _gerer_client(self, brut: socket.socket) -> None:
        try:
            brut.settimeout(DELAI_POIGNEE_TLS_S)
            conn = self._tls.wrap_socket(brut, server_side=True)      # échec : client sans TLS ou AC refusée
            conn.settimeout(None)
        except (OSError, ssl.SSLError):
            self._fermer_socket(brut)
            return
        f = conn.makefile("r", encoding="utf-8", newline="\n")
        try:
            ip = conn.getpeername()[0]
        except OSError:
            ip = "?"
        try:
            ligne = f.readline()
            if not ligne:
                return
            salut = decoder(ligne)
        except (OSError, ValueError):
            self._fermer_socket(conn)
            return
        type_salut = salut.get("type") if isinstance(salut, dict) else None
        if type_salut not in ("hello", "auth", "reprise"):
            self._refuser(conn, message_erreur("premier message attendu : auth (ou reprise de session)"))
            return
        if type_salut == "auth":
            self._gerer_client_auth(conn, f, salut, ip)
            return
        if type_salut == "reprise":
            self._gerer_client_reprise(conn, f, salut, ip)
            return
        # ---- mode historique « hello » : sans authentification, poste local uniquement
        if self._mode_lobby:
            self._refuser(conn, message_hello_refus("connexion non authentifiée refusée : utilisez la page de "
                                                    "connexion (identifiant et mot de passe)"))
            return
        if not self._hello_autorise(ip):
            self._refuser(conn, message_hello_refus("mode sans authentification réservé au poste local "
                                                    "(127.0.0.1) : utilisez la page de connexion"))
            return
        camp = ROLE_VERS_CAMP.get(salut.get("role"))
        with self._verrou:
            if camp is None:
                self._refuser(conn, message_hello_refus("rôle inconnu (attendu : bleu | rouge)"))
                return
            if camp in self._clients:
                self._refuser(conn, message_hello_refus(f"le camp {camp.value} est déjà connecté"))
                return
            self._clients[camp] = conn
            self._fichiers[camp] = f
            self._conns_hello[conn] = camp
            self._n_evt_envoyes[camp] = 0          # (re)connexion : le poste reçoit tout l'historique
            # l'état « ordres transmis » du tour en cours est CONSERVÉ : ses ordres sont déjà enregistrés
        tour_max = self.partie.tour_max if self.partie else 15
        self._envoyer(camp, message_hello_ok(camp.value, tour_max))
        if self.sur_connexion:
            self.sur_connexion(camp)
        if self.partie:
            self._executer(lambda: self._envoyer_etat(camp))
        # une connexion « hello » n'agit que tant qu'elle reste LA connexion de son camp
        self._boucle_lecture_client(conn, f, lambda: camp if self._clients.get(camp) is conn else None)

    def _refuser(self, conn: socket.socket, msg: dict) -> None:
        try:
            conn.sendall(encoder(msg))
        except OSError:
            pass
        self._fermer_socket(conn)

    # ------------------------------------------------------------------ sessions
    def _maintenant(self) -> float:
        return float(self.horloge())

    def _session_utilisable(self, s: _Session | None) -> bool:
        if s is None or s.revoquee:
            return False
        t = self._maintenant()
        return t - s.activite <= SESSION_INACTIVITE_S and t - s.cree <= SESSION_DUREE_MAX_S

    def _purger(self) -> None:
        """Révoque les sessions expirées ; une connexion TCP ouverte maintient sa session active."""
        with self._verrou:
            t = self._maintenant()
            for lc in list(self._lobby.values()):
                if lc.conn is not None and lc.session is not None and not lc.session.revoquee:
                    lc.session.activite = t
            for lc in list(self._lobby.values()):
                if not self._session_utilisable(lc.session):
                    self._revoquer_client(lc)
            for jeton, s in list(self._sessions.items()):
                if not self._session_utilisable(s):
                    s.revoquee = True
                    del self._sessions[jeton]

    def _revoquer_client(self, lc: _ClientLobby) -> None:
        """Retire un poste du lobby : session révoquée, liaison de camp supprimée, socket fermé."""
        if self._lobby.get(lc.client_id) is lc:
            self._lobby.pop(lc.client_id, None)
        if lc.session is not None:
            lc.session.revoquee = True
            self._sessions.pop(lc.session.jeton, None)
        if lc.camp is not None:
            if lc.conn is not None and self._clients.get(lc.camp) is lc.conn:
                self._clients.pop(lc.camp, None)
                self._fichiers.pop(lc.camp, None)
            if lc.envoyer_fn is not None and self._web_senders.get(lc.camp) is lc.envoyer_fn:
                self._web_senders.pop(lc.camp, None)
                self._clients.pop(lc.camp, None)
        self._fermer_socket(lc.conn)

    def _lier_camp(self, lc: _ClientLobby) -> None:
        """Rattache le camp du poste à la partie lancée (envoi de l'état perçu à CE poste uniquement)."""
        camp = lc.camp
        self._clients[camp] = lc.conn
        if lc.fichier is not None:
            self._fichiers[camp] = lc.fichier
        if lc.envoyer_fn is not None:
            self._web_senders[camp] = lc.envoyer_fn
        else:
            self._web_senders.pop(camp, None)
        self._n_evt_envoyes[camp] = 0
        # l'état « ordres transmis » du tour en cours est conservé (reconnexion) ; il est remis à zéro à la
        # résolution du tour ou au lancement du combat

    def _ouvrir_session(self, ident: str, pc_nom: str, ip: str, conn, fichier, envoyer_fn,
                        herite: _Session | None = None) -> _ClientLobby:
        """Crée la session d'un compte authentifié. Une session antérieure du même compte est révoquée et
        sa connexion fermée ; le camp déjà attribué par l'Arbitre est conservé."""
        with self._verrou:
            self._purger()
            camp = herite.camp if herite is not None else None
            if herite is not None:
                herite.revoquee = True
                self._sessions.pop(herite.jeton, None)
            ancien = next((x for x in self._lobby.values() if x.identifiant == ident), None)
            if ancien is not None:
                camp = camp if camp is not None else ancien.camp
                self._revoquer_client(ancien)
            for jeton, s in list(self._sessions.items()):
                if s.identifiant == ident:               # une seule session par compte
                    camp = camp if camp is not None else s.camp
                    s.revoquee = True
                    del self._sessions[jeton]
            if camp is None and self._match_lance:
                camp = self._camps_par_compte.get(ident)
            t = self._maintenant()
            session = _Session(secrets.token_urlsafe(32), ident, camp, t, t)
            cid = f"{ident}@{ip}:{secrets.token_hex(4)}"
            lc = _ClientLobby(cid, ident, pc_nom, ip, conn, fichier, camp, envoyer_fn, session)
            self._lobby[cid] = lc
            self._sessions[session.jeton] = session
            if self._match_lance and self.partie is not None and camp is not None:
                self._lier_camp(lc)
        if self.sur_lobby_change:
            self.sur_lobby_change()
        return lc

    def _get_camp_lobby(self, lc: _ClientLobby):
        """Camp au nom duquel la connexion de `lc` peut agir — None si elle a été révoquée ou remplacée."""
        def get_camp():
            if self._lobby.get(lc.client_id) is not lc or not self._session_utilisable(lc.session):
                return None
            if self._match_lance and lc.camp is not None and lc.conn is not None \
                    and self._clients.get(lc.camp) is not lc.conn:
                return None
            return lc.camp
        return get_camp

    def _annoncer_session(self, lc: _ClientLobby) -> None:
        """Après authentification ou reprise : accusé (avec jeton) puis, si le combat est lancé, son état."""
        self._envoyer_lobby(lc, message_auth_ok(lc.identifiant, lc.camp.value if lc.camp else None, lc.session.jeton))
        if self._match_lance and self.partie is not None and lc.camp is not None:
            self._envoyer_lobby(lc, message_match_start(lc.camp.value, self.partie.tour_max))
            self._executer(lambda c=lc.camp: self._envoyer_etat(c))

    def _gerer_client_auth(self, conn: socket.socket, f, salut: dict, ip: str) -> None:
        ident = str(salut.get("identifiant", "")).strip().lower()
        mdp = str(salut.get("mot_de_passe", ""))
        pc_nom = str(salut.get("pc_nom", "")).strip()[:64] or "PC distant"
        res = self.comptes.authentifier(ident, mdp, ip=ip, distant=True)
        if not res.ok:
            self._refuser(conn, message_auth_refus(res.message))
            return
        if res.compte["role"] == "arbitre":
            self._refuser(conn, message_auth_refus("Le compte Arbitre ne peut pas rejoindre en tant que joueur."))
            return
        lc = self._ouvrir_session(ident, pc_nom, ip, conn, f, None)
        self._annoncer_session(lc)
        self._boucle_lecture_client(conn, f, self._get_camp_lobby(lc), lobby_id=lc.client_id, session=lc.session)

    def _gerer_client_reprise(self, conn: socket.socket, f, salut: dict, ip: str) -> None:
        jeton = str(salut.get("jeton", ""))
        with self._verrou:
            self._purger()
            s = self._sessions.get(jeton)
            valide = self._session_utilisable(s)
        if not valide:
            self._refuser(conn, message_auth_refus("Session expirée ou révoquée : reconnectez-vous avec votre "
                                                   "identifiant et votre mot de passe."))
            return
        pc_nom = str(salut.get("pc_nom", "")).strip()[:64] or "PC distant"
        lc = self._ouvrir_session(s.identifiant, pc_nom, ip, conn, f, None, herite=s)
        self.comptes.journal.consigner("securite", "reprise_session", "ok", identifiant=s.identifiant, ip=ip)
        self._annoncer_session(lc)
        self._boucle_lecture_client(conn, f, self._get_camp_lobby(lc), lobby_id=lc.client_id, session=lc.session)

    def _boucle_lecture_client(self, conn: socket.socket, f, get_camp, lobby_id: str | None = None,
                               session: _Session | None = None) -> None:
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
                if not isinstance(msg, dict):
                    continue
                camp = get_camp()                        # vérifié à CHAQUE message : session et connexion courantes
                if camp is None:
                    if session is not None and (session.revoquee or self._lobby.get(lobby_id) is None):
                        break                            # connexion révoquée : on cesse de l'écouter
                    continue
                if session is not None:
                    session.activite = self._maintenant()
                self._executer(lambda m=msg, c=camp: self._traiter_message(c, m))
        except OSError:
            pass
        finally:
            camp = get_camp()
            with self._verrou:
                self._conns_hello.pop(conn, None)
                if session is not None:
                    session.activite = self._maintenant()   # le délai de reprise court à partir de la coupure
                lc = self._lobby.get(lobby_id) if lobby_id else None
                if lc is not None and lc.conn is conn:
                    self._lobby.pop(lobby_id, None)
                if camp is not None and self._clients.get(camp) is conn:
                    self._clients.pop(camp, None)
                    self._fichiers.pop(camp, None)
            self._fermer_socket(conn)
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
            elif msg.get("type") == "acquitter_expiration":
                self.acquitter_expiration(camp)
            elif msg.get("type") == "acquitter_resultat":
                self.acquitter_resultat(camp)
        except Exception as exc:  # noqa: BLE001 — un message fautif ne doit jamais tuer la session
            self._envoyer(camp, message_erreur(f"message refusé : {exc}"))

    # ------------------------------------------------------------------ ordres et résolution WEGO
    def _recevoir_ordres(self, camp: Camp, ordres_json: list[dict]) -> None:
        with self._verrou:
            if self.partie is None:
                self._envoyer(camp, message_erreur("aucune partie en cours : attendez le lancement du combat"))
                return
            if self.partie.phase != Phase.ORDRES or self.partie.terminee():
                self._envoyer(camp, message_erreur("ordres hors de la phase « ordres » ou partie terminée"))
                return
            if self.delais.est_expiree(self.partie.tour, self.partie.phase.value, camp):
                # demande close : aucun ordre (ni retransmission après alerte ROE 2) n'est plus accepté ; les ordres
                # acceptés AVANT l'expiration conservent leur statut
                self._envoyer(camp, message_erreur(MESSAGE_DELAI_EXPIRE))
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
                    # message neutre pour le joueur : il ne doit révéler aucune unité qu'il n'a pas détectée
                    refus.append({"unite_id": o.unite_id, "cible_hex": o.cible_hex, "statut": ev.statut,
                                  "message": getattr(ev, "message_joueur", "") or ev.message,
                                  "requiert_autorisation": ev.requiert_autorisation})
                except RuntimeError as exc:
                    self._envoyer(camp, message_erreur(f"ordre de {u.nom} refusé : {exc}"))
            # Une alerte ROE 2 laisse le camp en phase d'ordres : le commandant doit obtenir (ou non)
            # la confirmation du Commandement de Région Militaire puis retransmettre ses ordres.
            en_attente = any(r["requiert_autorisation"] for r in refus)
            if refus:
                self._envoyer(camp, message_ordres_refuses(refus, en_attente))
            self._roe_en_attente[camp] = en_attente
            if en_attente:
                return
            self.delais.marquer_transmise(self.partie.tour, self.partie.phase.value, camp)
            self._ordres_recus[camp] = True
            self._envoyer(camp, message_orders_ack())
            if self._ordres_recus.get(Camp.BLEU) and self._ordres_recus.get(Camp.ROUGE):
                self._resoudre_tour()

    def camps_ayant_transmis(self) -> set[Camp]:
        """Camps ayant transmis leurs ordres pour le tour en cours (supervision, dépassements de délai)."""
        with self._verrou:
            return {c for c, ok in self._ordres_recus.items() if ok}

    # ------------------------------------------------------------------ expiration du délai de décision
    def signaler_expiration(self, camps, delai_s: float | None = None, suite: str = "alerte au décideur") -> list:
        """Le délai de décision (minuteur de l'Arbitre) est écoulé : les demandes des camps qui n'avaient pas transmis
        sont closes et comptées (une fois chacune). Renvoie les demandes NOUVELLEMENT expirées (idempotent).

        Puis, dans cet ordre : 3e expiration -> forfait (les deux compteurs évalués ENSEMBLE : double forfait si les
        deux camps atteignent le seuil à cette phase) ; sinon, si les deux camps ont expiré sans transmettre, la phase
        est clôturée automatiquement par le mécanisme WEGO normal (`_resoudre_tour`). Aucun ordre n'est jamais créé,
        aucun camp n'est considéré comme ayant transmis."""
        self.phase_cloturee_auto = False
        resoudre = False
        with self._verrou:
            p = self.partie
            if p is None or p.phase != Phase.ORDRES or p.terminee():
                return []
            transmis = {c for c, ok in self._ordres_recus.items() if ok}
            attente = [c for c in camps if c not in transmis]
            motifs = {c.value: ("autorisation ROE 2 en attente" if self._roe_en_attente.get(c) else "non transmis")
                      for c in attente}
            tour, phase = p.tour, p.phase.value
            nouvelles = self.delais.expirer(tour, phase, attente, motifs)
            if not nouvelles:
                return []
            resultat = self.delais.prononcer(tour, phase, [d.camp for d in nouvelles])
            journaliser_expirations(p, self.delais, nouvelles, delai_s, suite)
            if resultat is not None:
                appliquer_resultat(p, resultat)
            elif self.delais.phase_doublement_expiree(tour, phase):
                resoudre = True
        if resoudre:
            self.phase_cloturee_auto = True
            with self._verrou:
                self._resoudre_tour()                  # progression WEGO normale, sans aucun ordre des deux camps
        elif self.delais.resultat is not None:
            self._diffuser_etat()                      # fin de partie : les deux postes reçoivent le résultat
        else:
            for d in nouvelles:
                self._envoyer_etat(Camp(d.camp))       # le poste concerné reçoit aussitôt l'état d'expiration
        return nouvelles

    def acquitter_resultat(self, camp: Camp) -> str:
        """Consultation du résultat final par un poste : horodatée, journalisée une fois ; ne change pas le résultat."""
        with self._verrou:
            if self.partie is None:
                return "sans_objet"
            statut = self.delais.reconnaitre_resultat(camp)
            if statut == "nouvelle":
                r = self.delais.resultat
                self.partie._log(TypeEvt.SYSTEME, camp, "Résultat final consulté par le décideur",
                                 reconnaissance_resultat=True, resultat=r.id, reconnu_a=r.reconnu_a.get(camp.value))
        if statut != "sans_objet":
            self._envoyer_etat(camp)
        return statut

    def acquitter_resultat_web(self, client_id: str) -> tuple[bool, str]:
        with self._verrou:
            lc = self._lobby.get(client_id)
            if not lc or lc.camp is None or not self._session_utilisable(lc.session):
                return False, "Aucune équipe assignée."
            camp = lc.camp
        statut = [None]
        self._executer(lambda: statut.__setitem__(0, self.acquitter_resultat(camp)))
        return True, statut[0] or ""

    def acquitter_expiration(self, camp: Camp) -> str:
        """Le décideur a pris connaissance de l'alerte. Ce n'est PAS une décision : aucun ordre, aucun changement du
        statut de transmission. Idempotent : « nouvelle », « deja » ou « sans_objet »."""
        with self._verrou:
            if self.partie is None:
                return "sans_objet"
            # l'alerte reconnue est la dernière non reconnue (éventuellement d'une phase déjà clôturée)
            cible = self.delais.alerte_non_reconnue(camp) or self.delais.derniere_expiree(camp)
            tour, phase = (cible.tour, cible.phase) if cible else (self.partie.tour, self.partie.phase.value)
            statut = self.delais.reconnaitre(tour, phase, camp)
            if statut == "nouvelle":
                d = self.delais.existante(tour, phase, camp)
                # événement visible du seul camp concerné et de l'Arbitre
                self.partie._log(TypeEvt.SYSTEME, camp, "Alerte de délai expiré reconnue par le décideur "
                                 "(aucune décision transmise)", reconnaissance_expiration=True, demande=d.id,
                                 expiree_a=d.expiree_a, reconnue_a=d.reconnue_a)
        if statut != "sans_objet":
            self._envoyer_etat(camp)
        return statut

    def acquitter_expiration_web(self, client_id: str) -> tuple[bool, str]:
        with self._verrou:
            lc = self._lobby.get(client_id)
            if not lc or lc.camp is None or not self._session_utilisable(lc.session):
                return False, "Aucune équipe assignée."
            camp = lc.camp
        statut = [None]
        self._executer(lambda: statut.__setitem__(0, self.acquitter_expiration(camp)))
        return True, statut[0] or ""

    def forcer_resolution(self) -> None:
        """L'arbitre peut forcer la résolution du tour même si un camp n'a pas transmis ses ordres."""
        with self._verrou:
            if self.partie is None:
                return
            self._resoudre_tour()

    def _resoudre_tour(self) -> None:
        if not self.partie.terminee():
            self.partie.jouer_tour()      # mouvement + capteurs + combat + fin de tour, en une passe (WEGO)
        self._ordres_recus = {}
        self._roe_en_attente = {}
        # rappel AVANT la diffusion : la fenêtre Arbitre relance le chrono, dont le délai part avec l'état perçu
        if self.sur_tour_resolu:
            self.sur_tour_resolu(self.partie)
        self._diffuser_etat()

    # ------------------------------------------------------------------ diffusion de l'état perçu
    def _delai(self) -> tuple[float | None, float | None]:
        if self.fournisseur_delai is None:
            return None, None
        try:
            return self.fournisseur_delai()
        except Exception:  # noqa: BLE001 — le chrono est informatif : jamais bloquant
            return None, None

    def _envoyer_etat(self, camp: Camp) -> None:
        if camp not in self._clients or self.partie is None:
            return
        msg = etat_percu_vers_message(self.partie, camp, self._n_evt_envoyes.get(camp, 0), delai=self._delai(),
                                      ordres_transmis=self._ordres_recus.get(camp, False),
                                      demande_decision=self.delais.etat_pour(self.partie.tour,
                                                                             self.partie.phase.value, camp),
                                      resultat_final=self._resultat_pour(camp),
                                      alerte_expiration=self._alerte_pour(camp))
        self._n_evt_envoyes[camp] = len(self.partie.journal.evenements)
        self._envoyer(camp, msg)

    def _resultat_pour(self, camp: Camp) -> dict | None:
        """Résultat final vu par `camp`, avec le bilan du combat filtré pour ce camp (brouillard de guerre)."""
        if self.delais.resultat is None:
            return None
        from wargame.ui.resultats_combat import bilan_vue
        res = self.delais.resultat.pour_le_camp(camp)
        res["bilan"] = bilan_vue(self.partie, camp.value, self.delais.compteurs())
        return res

    def _alerte_pour(self, camp: Camp) -> dict | None:
        d = self.delais.alerte_non_reconnue(camp)
        return {**d.pour_le_camp(), "expirations": self.delais.compteur(camp)} if d is not None else None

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

    def diffuser_etat(self) -> None:
        """Rediffusion explicite de l'état perçu (nouveau tour, chrono relancé)."""
        if self.partie is not None:
            self._diffuser_etat()

    # ------------------------------------------------------------------ lobby & lancement simultané
    def lobby_clients(self) -> list[dict]:
        self._purger()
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
                        if autre.session is not None:
                            autre.session.camp = None
                        self._envoyer_lobby(autre, message_lobby_status(
                            "L'arbitre réajuste la répartition des équipes…", None))
            cible.camp = camp
            if cible.session is not None:
                cible.session.camp = camp
            msg = (f"Équipe assignée : {'Bleu (ANP)' if camp == Camp.BLEU else 'Rouge (Force hostile)'}"
                   if camp else "En attente d'affectation par l'Arbitre…")
            self._envoyer_lobby(cible, message_lobby_status(msg, camp.value if camp else None))
        if self.sur_lobby_change:
            self.sur_lobby_change()

    def lancer_combat(self, partie: Partie, nom_scenario: str = "") -> None:
        """Démarre la partie et envoie simultanément `match_start` + état initial aux deux postes.
        Toute connexion non authentifiée encore ouverte est fermée : elle ne garde aucun droit."""
        with self._verrou:
            self.partie = partie
            self._match_lance = True
            self._ordres_recus = {}
            self.delais = GestionnaireDelais()         # compteurs d'expirations propres à CETTE partie
            self._roe_en_attente = {}
            self._n_evt_envoyes = {Camp.BLEU: 0, Camp.ROUGE: 0}
            for conn in list(self._conns_hello):
                self._refuser(conn, message_erreur("combat lancé : connexion non authentifiée fermée"))
            self._conns_hello.clear()
            self._clients.clear()
            self._fichiers.clear()
            self._web_senders.clear()
            self._camps_par_compte = {lc.identifiant: lc.camp for lc in self._lobby.values() if lc.camp is not None}
            for lc in self._lobby.values():
                if lc.camp is not None:
                    self._lier_camp(lc)
                    self._envoyer(lc.camp, message_match_start(lc.camp.value, partie.tour_max, nom_scenario))
            self._diffuser_etat()

    # ------------------------------------------------------------------ postes web
    def authentifier_web(self, identifiant: str, mot_de_passe: str, pc_nom: str, ip: str,
                         envoyer_fn: Callable[[dict], None]) -> ResultatConnexion:
        """Authentifie un joueur depuis son navigateur et ouvre sa session (remplace la précédente)."""
        ident = str(identifiant or "").strip().lower()
        res = self.comptes.authentifier(ident, mot_de_passe or "", ip=ip, distant=True)
        if not res.ok:
            return ResultatConnexion(False, res.message, bloque=res.raison == "bloque")
        if res.compte["role"] == "arbitre":
            return ResultatConnexion(False, "Le compte Arbitre doit être utilisé sur le PC Arbitre.")
        lc = self._ouvrir_session(ident, (pc_nom or f"Navigateur ({ip})")[:64], ip, None, None, envoyer_fn)
        self._annoncer_session_web(lc)
        return ResultatConnexion(True, "", lc.client_id, lc.camp.value if lc.camp else None, lc.session.jeton, ident)

    def reprendre_web(self, jeton: str, ip: str, envoyer_fn: Callable[[dict], None]) -> ResultatConnexion:
        """Reprise d'une session web (actualisation de la page) : nouveau jeton, ancien révoqué, camp conservé."""
        with self._verrou:
            self._purger()
            s = self._sessions.get(str(jeton or ""))
            if not self._session_utilisable(s):
                return ResultatConnexion(False, "Session expirée ou révoquée : reconnectez-vous.")
            ancien = next((x for x in self._lobby.values() if x.session is s), None)
            pc_nom = ancien.pc_nom if ancien is not None else f"Navigateur ({ip})"
        lc = self._ouvrir_session(s.identifiant, pc_nom, ip, None, None, envoyer_fn, herite=s)
        self.comptes.journal.consigner("securite", "reprise_session", "ok", identifiant=s.identifiant, ip=ip)
        self._annoncer_session_web(lc)
        return ResultatConnexion(True, "", lc.client_id, lc.camp.value if lc.camp else None, lc.session.jeton,
                                 s.identifiant)

    def _annoncer_session_web(self, lc: _ClientLobby) -> None:
        if self._match_lance and self.partie is not None and lc.camp is not None:
            self._envoyer_lobby(lc, message_match_start(lc.camp.value, self.partie.tour_max))
            self._executer(lambda c=lc.camp: self._envoyer_etat(c))

    def session_valide(self, jeton: str, toucher: bool = True) -> str | None:
        """client_id de la session web `jeton` si elle est utilisable (et rafraîchit son activité), sinon None."""
        with self._verrou:
            self._purger()
            s = self._sessions.get(str(jeton or ""))
            if not self._session_utilisable(s):
                return None
            lc = next((x for x in self._lobby.values() if x.session is s), None)
            if lc is None:
                return None
            if toucher:
                s.activite = self._maintenant()
            return lc.client_id

    def deconnecter_web(self, client_id: str) -> None:
        with self._verrou:
            lc = self._lobby.get(client_id)
            if lc is not None:
                self._revoquer_client(lc)
        if self.sur_lobby_change:
            self.sur_lobby_change()
        if lc is not None and lc.camp is not None and self.sur_deconnexion:
            self.sur_deconnexion(lc.camp)

    def soumettre_ordres_web(self, client_id: str, ordres_json: list[dict]) -> tuple[bool, str]:
        with self._verrou:
            lc = self._lobby.get(client_id)
            if not lc or lc.camp is None or not self._session_utilisable(lc.session):
                return False, "Aucune équipe assignée."
            if self.partie is None or not self._match_lance:
                return False, "Le combat n'est pas encore lancé."
            camp = lc.camp
            if self.partie.terminee():
                return False, MESSAGE_PARTIE_TERMINEE   # forfait / fin de partie : plus aucune transmission
            if self.delais.est_expiree(self.partie.tour, self.partie.phase.value, camp):
                return False, MESSAGE_DELAI_EXPIRE      # appel direct à l'API : refus explicite, rien n'est enregistré
        self._executer(lambda: self._recevoir_ordres(camp, ordres_json))
        return True, ""

    def terminer_partie(self, raison: str = "Arrêt anticipé décidé par l'Arbitre") -> None:
        """Termine immédiatement la partie en cours et diffuse le résultat final aux deux postes."""
        with self._verrou:
            if not self.partie or self.delais.resultat is not None:
                return                                 # un forfait déjà prononcé n'est jamais remplacé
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
