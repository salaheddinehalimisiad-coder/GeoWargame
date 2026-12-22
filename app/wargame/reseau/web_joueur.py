"""Serveur Web intégré pour les 2 postes joueurs : un simple navigateur + un lien suffisent
(aucun dossier de code, Python ou carte à copier sur les autres PC).

Sécurité (lot P0) :
- le jeton de session circule dans l'en-tête `X-Session` (jamais dans l'URL : il finirait dans l'historique,
  les journaux et les en-têtes Referer) ; le navigateur le garde en `sessionStorage` pour survivre à F5 ;
- `/api/resume` reprend une session après actualisation (nouveau jeton, ancien révoqué) ; une nouvelle
  connexion du même compte remplace la session précédente ; les sessions expirent (voir `serveur.py`) ;
- toutes les entrées sont validées (types, bornes, taille du corps) ; une erreur ne révèle aucun détail interne ;
- les aperçus (déplacement, attaque, portée) ne lisent QUE l'état perçu déjà transmis au camp ;
- chiffrement (Q8) : le serveur de jeu n'écoute QU'EN HTTPS (contexte `tls` obligatoire) ; un serveur d'amorçage
  HTTP séparé (`ServeurAmorce`) ne sert que la page d'import du certificat de l'AC locale et son empreinte.
"""
from __future__ import annotations

import html
import json
import math
import ssl
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.aide_decision import evaluer_options_deplacement, evaluer_prediction_combat
from wargame.moteur.deplacement import Graphe
from wargame.moteur.menace import carte_menace_estimee, pistes_depuis_unites_message
from wargame.moteur.unites import Camp, Unite
from wargame.reseau.serveur import ServeurArbitre
from wargame.sig.carte import Carte

HTML_PATH = Path(__file__).with_name("web_client.html")
ICONS_DIR = APP_DIR / "assets" / "icons"
TAILLE_MAX_CORPS = 256 * 1024           # octets : un lot d'ordres ou un identifiant n'en demande pas davantage
EN_TETE_JETON = "X-Session"


class RequeteInvalide(ValueError):
    """Paramètre client invalide : réponse 400 avec un message générique."""


def _num(val, default: float = 0.0, ndigits: int = 1) -> float:
    try:
        v = float(val)
        return round(v, ndigits) if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _entier(val, nom: str, minimum: int | None = None) -> int:
    """Entier strict (refuse booléens, flottants non entiers, NaN/Inf et chaînes non numériques)."""
    if isinstance(val, bool):
        raise RequeteInvalide(nom)
    if isinstance(val, str):
        val = val.strip()
        if not val.lstrip("-").isdigit():
            raise RequeteInvalide(nom)
        val = int(val)
    elif isinstance(val, float):
        if not math.isfinite(val) or not val.is_integer():
            raise RequeteInvalide(nom)
        val = int(val)
    elif not isinstance(val, int):
        raise RequeteInvalide(nom)
    if minimum is not None and val < minimum:
        raise RequeteInvalide(nom)
    return val


def _chaine(val, nom: str, longueur_max: int = 64) -> str:
    if not isinstance(val, str) or not val or len(val) > longueur_max:
        raise RequeteInvalide(nom)
    return val


def _serialiser_carte(carte: Carte) -> dict:
    """Extrait la géométrie des hexagones (coordonnées scène x, -y) et les attributs terrain."""
    cells = []
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    for _, row in carte.hex.iterrows():
        coords = [(float(x), float(-y)) for x, y in row.geometry.exterior.coords]
        for x, y in coords:
            min_x, max_x = min(min_x, x), max(max_x, x)
            min_y, max_y = min(min_y, y), max(max_y, y)
        obj_val = _num(row.get("objective", 0), 0.0, 0)
        cells.append({
            "id": int(row["id"]),
            "q": int(row["q"]),
            "r": int(row["r"]),
            "poly": [[round(x, 1), round(y, 1)] for x, y in coords[:-1]],
            "terrain": str(row.get("terrain_type", "default") or "default"),
            "z": _num(row.get("z_mean", 0), 0.0, 1),
            "slope": _num(row.get("slope_deg", 0), 0.0, 1),
            "couvert": _num(row.get("couvert", 0), 0.0, 2),
            "eau": _num(row.get("water_part", 0), 0.0, 2),
            "obj": int(obj_val),
        })
    return {
        "bounds": [round(min_x, 1), round(min_y, 1), round(max_x, 1), round(max_y, 1)],
        "cells": cells,
    }


class _SessionWeb:
    def __init__(self, token: str, identifiant: str):
        self.token = token
        self.identifiant = identifiant
        self.client_id: str | None = None
        self.camp: str | None = None
        self.events: list[dict] = []
        self.dernier_etat: dict | None = None
        self.lock = threading.Lock()

    def push(self, msg: dict) -> None:
        with self.lock:
            t = msg.get("type")
            if t == "perceived_state":
                self.dernier_etat = msg
            elif t in ("lobby_status", "match_start") and msg.get("camp") in ("blue", "red", None):
                self.camp = msg.get("camp")
            self.events.append(msg)


class ServeurWebJoueur:
    """Pont HTTP/JSON entre les navigateurs des joueurs et `ServeurArbitre`."""

    def __init__(self, serveur: ServeurArbitre, carte_path: Path | None = None,
                 host: str = "0.0.0.0", port: int = 8443, tls: ssl.SSLContext | None = None):
        self.serveur = serveur
        self._tls = tls
        self.carte_path = Path(carte_path) if carte_path else (OUTPUT_DIR / "carte_wargame.gpkg")
        self.host = host
        self.port = port
        self._sessions: dict[str, _SessionWeb] = {}
        self._lock = threading.RLock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._carte_cache: dict | None = None
        self._graphe_cache: Graphe | None = None

    def _assurer_carte(self) -> tuple[dict | None, Graphe | None]:
        with self._lock:
            if self._carte_cache is None and self.carte_path.exists():
                c = Carte.load(self.carte_path)
                self._carte_cache = _serialiser_carte(c)
                self._graphe_cache = Graphe(c.hex, c.edges)
            return self._carte_cache, self._graphe_cache

    def _session(self, jeton: str) -> _SessionWeb | None:
        """Session web valide pour ce jeton (expiration et révocation vérifiées côté serveur Arbitre)."""
        if not jeton:
            return None
        cid = self.serveur.session_valide(jeton)
        with self._lock:
            sess = self._sessions.get(jeton)
            if cid is None or sess is None or sess.client_id != cid:
                self._sessions.pop(jeton, None)
                return None
            return sess

    def _ouvrir(self, res, push_session: _SessionWeb) -> dict:
        push_session.token = res.jeton
        push_session.client_id = res.client_id
        push_session.camp = res.camp
        push_session.identifiant = res.identifiant or push_session.identifiant
        with self._lock:
            for t, s in list(self._sessions.items()):
                if s.identifiant == push_session.identifiant:      # une seule session par compte
                    self._sessions.pop(t, None)
            self._sessions[res.jeton] = push_session
        return {"ok": True, "token": res.jeton, "identifiant": push_session.identifiant, "camp": res.camp}

    def demarrer(self) -> int:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 30                                  # poignée de main TLS et lectures bornées dans le temps

            def log_message(self, fmt, *args):
                return

            def _send_json(self, data: dict, code: int = 200) -> None:
                raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict:
                try:
                    n = int(self.headers.get("Content-Length", "0") or "0")
                except ValueError as exc:
                    raise RequeteInvalide("Content-Length") from exc
                if n < 0 or n > TAILLE_MAX_CORPS:
                    raise RequeteInvalide("taille du corps")
                raw = self.rfile.read(n) if n > 0 else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError) as exc:
                    raise RequeteInvalide("JSON") from exc
                if not isinstance(data, dict):
                    raise RequeteInvalide("JSON")
                return data

            def _jeton(self, body: dict | None = None) -> str:
                jeton = self.headers.get(EN_TETE_JETON, "") or ""
                if not jeton and body is not None and isinstance(body.get("token"), str):
                    jeton = body["token"]                      # compatibilité POST (corps JSON, jamais l'URL)
                return jeton.strip()

            def _proteger(self, traitement) -> None:
                try:
                    traitement()
                except RequeteInvalide:
                    self._send_json({"ok": False, "erreur": "Requête invalide."}, 400)
                except Exception:  # noqa: BLE001 — aucune trace interne ne doit partir vers le client
                    self._send_json({"ok": False, "erreur": "Erreur interne de l'Arbitre."}, 500)

            def do_GET(self):
                self._proteger(self._get)

            def do_POST(self):
                self._proteger(self._post)

            # ---------------------------------------------------------------- GET
            def _get(self):
                u = urlparse(self.path)
                if u.path in ("/", "/index.html"):
                    raw = HTML_PATH.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                if u.path.startswith("/icons/"):
                    nom = Path(u.path).name
                    p = ICONS_DIR / nom
                    if p.suffix == ".png" and p.exists() and p.is_file():
                        raw = p.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(len(raw)))
                        self.end_headers()
                        self.wfile.write(raw)
                        return
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return

                qs = parse_qs(u.query)
                sess = bridge._session(self._jeton())
                if sess is None:
                    self._send_json({"ok": False, "erreur": "Session expirée."}, 401)
                    return

                if u.path == "/api/carte":
                    carte_json, _ = bridge._assurer_carte()
                    if carte_json is None:
                        self._send_json({"ok": False, "erreur": "Carte introuvable côté Arbitre."}, 500)
                        return
                    self._send_json({"ok": True, **carte_json})
                    return

                if u.path == "/api/poll":
                    brut = (qs.get("since") or ["0"])[0] or "0"
                    since = _entier(brut, "since", minimum=0)
                    with sess.lock:
                        since = min(since, len(sess.events))
                        evts = sess.events[since:]
                        total = len(sess.events)
                        camp = sess.camp
                    started = bool(bridge.serveur.partie is not None and camp in ("blue", "red"))
                    self._send_json({"ok": True, "since": total, "camp": camp,
                                     "match_started": started, "events": evts})
                    return

                self.send_error(HTTPStatus.NOT_FOUND)

            # ---------------------------------------------------------------- POST
            def _post(self):
                u = urlparse(self.path)
                body = self._read_json()

                if u.path == "/api/login":
                    ident = str(body.get("identifiant", "")).strip().lower()[:64]
                    mdp = body.get("mot_de_passe", "")
                    if not isinstance(mdp, str) or len(mdp) > 256:
                        raise RequeteInvalide("mot_de_passe")
                    pc_nom = str(body.get("pc_nom", "")).strip()[:64] or f"Navigateur ({self.client_address[0]})"
                    sess = _SessionWeb("", ident)
                    res = bridge.serveur.authentifier_web(ident, mdp, pc_nom, self.client_address[0], sess.push)
                    if not res.ok:
                        self._send_json({"ok": False, "erreur": res.erreur}, 429 if res.bloque else 401)
                        return
                    self._send_json(bridge._ouvrir(res, sess))
                    return

                if u.path == "/api/resume":
                    jeton = self._jeton(body)
                    sess = _SessionWeb("", "")
                    res = bridge.serveur.reprendre_web(jeton, self.client_address[0], sess.push)
                    if not res.ok:
                        with bridge._lock:
                            bridge._sessions.pop(jeton, None)
                        self._send_json({"ok": False, "erreur": res.erreur}, 401)
                        return
                    with bridge._lock:
                        bridge._sessions.pop(jeton, None)
                    self._send_json(bridge._ouvrir(res, sess))
                    return

                jeton = self._jeton(body)
                sess = bridge._session(jeton)
                if sess is None:
                    self._send_json({"ok": False, "erreur": "Session expirée."}, 401)
                    return

                if u.path == "/api/logout":
                    if sess.client_id:
                        bridge.serveur.deconnecter_web(sess.client_id)
                    with bridge._lock:
                        bridge._sessions.pop(jeton, None)
                    self._send_json({"ok": True})
                    return

                if u.path == "/api/submit_orders":
                    ordres = body.get("ordres", [])
                    if not isinstance(ordres, list) or len(ordres) > 200 \
                            or not all(isinstance(o, dict) for o in ordres):
                        raise RequeteInvalide("ordres")
                    ok, err = bridge.serveur.soumettre_ordres_web(sess.client_id or "", ordres)
                    self._send_json({"ok": ok, "erreur": err}, 200 if ok else 400)
                    return

                if u.path == "/api/acquitter_expiration":
                    # reconnaissance de l'alerte de délai expiré : idempotente, ce n'est PAS une décision
                    ok, statut = bridge.serveur.acquitter_expiration_web(sess.client_id or "")
                    self._send_json({"ok": ok, "statut": statut}, 200 if ok else 400)
                    return

                if u.path == "/api/acquitter_resultat":
                    # consultation du résultat final : idempotente, ne modifie pas le résultat
                    ok, statut = bridge.serveur.acquitter_resultat_web(sess.client_id or "")
                    self._send_json({"ok": ok, "statut": statut}, 200 if ok else 400)
                    return

                if u.path == "/api/portee":
                    _, graphe = bridge._assurer_carte()
                    uid = _chaine(body.get("unite_id"), "unite_id")
                    ud = _unite_du_camp(sess, uid)
                    if not graphe or not ud:
                        self._send_json({"ok": True, "cellules": []})
                        return
                    uo = _unite_depuis_dict(ud)
                    zone = graphe.portee(uo.hex_id, uo.points_mouvement_effectifs, uo.mobilite)
                    self._send_json({"ok": True, "cellules": list(zone.keys())})
                    return

                if u.path == "/api/preview_move":
                    _, graphe = bridge._assurer_carte()
                    uid = _chaine(body.get("unite_id"), "unite_id")
                    cible_hex = _entier(body.get("cible_hex"), "cible_hex")
                    ud = _unite_du_camp(sess, uid)
                    if not graphe or not ud or cible_hex not in graphe.cells:
                        self._send_json({"ok": False, "erreur": "Paramètres invalides."})
                        return
                    uo = _unite_depuis_dict(ud)
                    if not graphe.a_etoile(uo.hex_id, cible_hex, uo.mobilite).trouve:
                        self._send_json({"ok": False, "erreur": "Aucun itinéraire praticable pour ce type d'unité."})
                        return
                    # menace PERÇUE : pistes (contacts) transmises à ce camp, jamais la vérité terrain
                    etat = sess.dernier_etat or {}
                    menace = carte_menace_estimee(pistes_depuis_unites_message(etat.get("unites", []), ud["camp"]),
                                                  graphe)
                    analyse = evaluer_options_deplacement(uo, cible_hex, graphe, menace)
                    self._send_json({"ok": True, "analyse": analyse.en_dict()})
                    return

                if u.path == "/api/preview_attack":
                    _, graphe = bridge._assurer_carte()
                    uid = _chaine(body.get("unite_id"), "unite_id")
                    cible_hex = _entier(body.get("cible_hex"), "cible_hex")
                    ud = _unite_du_camp(sess, uid)
                    etat = sess.dernier_etat or {}
                    cd = next((x for x in etat.get("unites", []) if x.get("contact")
                               and x["hex_id"] == cible_hex and ud is not None and x["camp"] != ud["camp"]), None)
                    if not graphe or not ud or not cd or cible_hex not in graphe.cells:
                        self._send_json({"ok": True, "cible": None})
                        return
                    self._send_json(_apercu_attaque(graphe, ud, cd, cible_hex))
                    return

                self.send_error(HTTPStatus.NOT_FOUND)

        if not isinstance(self._tls, ssl.SSLContext):
            raise RuntimeError("TLS obligatoire : fournir le contexte serveur (wargame.reseau.tls.contexte_serveur)")
        self._httpd = _ServeurHTTPSilencieux((self.host, self.port), Handler)
        # poignée de main différée : réalisée dans le fil de la requête, jamais dans la boucle d'acceptation
        self._httpd.socket = self._tls.wrap_socket(self._httpd.socket, server_side=True,
                                                   do_handshake_on_connect=False)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        threading.Thread(target=self._assurer_carte, daemon=True).start()
        return self.port

    def arreter(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


class _ServeurHTTPSilencieux(ThreadingHTTPServer):
    """Serveur HTTP(S) multi-fils qui n'imprime pas de trace pour une connexion invalide (poignée de main TLS
    refusée, client non chiffré, coupure) : ces cas sont normaux sur un réseau partagé."""
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        return


class ServeurAmorce:
    """Serveur HTTP d'amorçage (sans TLS par construction) : UNIQUEMENT la page d'import de l'AC locale et le
    certificat public de cette AC. Aucune session, aucun identifiant, aucune donnée de partie. Le certificat
    téléchargé n'est digne de confiance qu'après comparaison de son empreinte avec celle affichée sur l'écran
    Arbitre (vérification hors bande, indispensable car cette page n'est pas chiffrée)."""

    def __init__(self, chemin_ca: Path, url_https: str, host: str = "0.0.0.0", port: int = 8080):
        from wargame.reseau.tls import empreinte_sha256
        self.chemin_ca = Path(chemin_ca)
        self.url_https = url_https
        self.host, self.port = host, port
        self.empreinte = empreinte_sha256(self.chemin_ca)
        self._httpd: ThreadingHTTPServer | None = None

    def page(self) -> bytes:
        e = html.escape(self.empreinte)
        u = html.escape(self.url_https)
        return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Al Qarar — certificat</title>
<style>body{{font-family:Segoe UI,sans-serif;background:#0b1220;color:#f1f5f9;max-width:760px;margin:40px auto;
line-height:1.5}} code{{background:#1e293b;padding:2px 6px;border-radius:4px;word-break:break-all}}
a{{color:#93c5fd}}</style></head><body>
<h1>Al Qarar — connexion chiffrée</h1>
<p>Le poste Arbitre chiffre toutes les communications (TLS). Avant la première connexion, installez sur ce poste
le certificat de son autorité de certification locale.</p>
<ol>
<li>Téléchargez <a href="/ca.crt">le certificat de l'Arbitre</a>.</li>
<li><b>Vérifiez son empreinte SHA-256</b> : elle doit être <u>identique</u> à celle affichée sur l'écran Arbitre.
Si elle diffère, n'installez rien et prévenez l'Arbitre.<br><code>{e}</code></li>
<li>Windows (Edge, Chrome) : ouvrez le fichier, « Installer le certificat… », « Utilisateur actuel », placez-le
dans « Autorités de certification racines de confiance ». Firefox : Paramètres ▸ Vie privée et sécurité ▸
Certificats ▸ Afficher les certificats ▸ Autorités ▸ Importer.</li>
<li>Ouvrez <a href="{u}">{u}</a>. Si le navigateur signale un certificat non valide, <b>ne forcez pas l'accès</b> :
reprenez l'étape 3.</li>
</ol></body></html>""".encode("utf-8")

    def demarrer(self) -> int:
        amorce = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 15

            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                chemin = urlparse(self.path).path
                if chemin in ("/", "/index.html"):
                    corps, type_ = amorce.page(), "text/html; charset=utf-8"
                elif chemin == "/ca.crt":
                    corps, type_ = amorce.chemin_ca.read_bytes(), "application/x-x509-ca-cert"
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self.send_response(200)
                self.send_header("Content-Type", type_)
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(corps)

        self._httpd = _ServeurHTTPSilencieux((self.host, self.port), Handler)
        self.port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        return self.port

    def arreter(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


def _unite_du_camp(sess: _SessionWeb, uid: str) -> dict | None:
    """Unité PROPRE du camp de la session (jamais un contact adverse), d'après le dernier état perçu."""
    etat = sess.dernier_etat or {}
    return next((x for x in etat.get("unites", []) if x.get("id") == uid and not x.get("contact")
                 and x.get("camp") == sess.camp), None)


def _apercu_attaque(graphe: Graphe, ud: dict, cd: dict, cible_hex: int) -> dict:
    """Aperçu What-if d'un tir direct à partir de l'état perçu : contact (position estimée, type si identifié),
    faisabilité géométrique (portée, ligne de vue sur le relief connu de la carte) et prédiction de combat.
    La conformité ROE n'est PAS évaluée ici : elle l'est par l'Arbitre au moment de l'ordre, avec un message
    neutre pour le joueur."""
    from wargame.moteur.visibilite import Terrain
    att = _unite_depuis_dict(ud)
    terrain = Terrain(graphe.cells)
    d = terrain.distance(att.hex_id, cible_hex)
    portee = att.portee_tir
    los = d <= 1 or terrain.ligne_de_vue(att.hex_id, cible_hex)
    a_portee = att.portee_tir_min <= d <= portee
    contraintes = []
    if not a_portee:
        contraintes.append(f"hors de portée ({d} cellules pour une portée de {portee})")
    if not los:
        contraintes.append("pas de ligne de vue (relief ou végétation)")
    if (ud.get("stats") or {}).get("Munitions", 100) <= 0:
        contraintes.append("munitions épuisées")
    defenseur = _unite_depuis_dict(cd)
    pred = evaluer_prediction_combat(att, defenseur, cell_def=graphe.cells.get(cible_hex, {}))
    return {
        "ok": True,
        "cible": {"id": cd["id"], "nom": cd["nom"], "type": cd["type"],
                  "precision_cellules": cd.get("precision_cellules", 1)},
        "faisabilite": {"faisable": not contraintes, "a_portee": a_portee, "ligne_de_vue": los,
                        "distance": d, "portee": portee, "contraintes": contraintes},
        "prediction": {
            "rapport": pred.rapport,
            "probabilite_succes": pred.probabilite_succes,
            "niveau": pred.niveau,
            "pertes_att_min": pred.pertes_attaquant[0],
            "pertes_att_max": pred.pertes_attaquant[1],
            "pertes_def_min": pred.pertes_defenseur[0],
            "pertes_def_max": pred.pertes_defenseur[1],
            "recommandation": pred.recommandation,
            "hypothese": "force adverse estimée à son potentiel nominal (état réel inconnu du camp)",
        },
    }


def _unite_depuis_dict(u: dict) -> Unite:
    """Reconstruit une unité depuis l'état perçu. Pour une unité propre, `capacites` porte le matériel, la
    mobilité, la portée et la consommation ; mobilité, PM effectifs et consommation en sont recalculés.
    Pour un contact, aucun état interne n'est connu : valeurs nominales du type estimé."""
    return Unite(
        str(u["id"]), str(u.get("nom", "")), Camp(u["camp"]), str(u.get("type") or "inconnu"),
        int(u["hex_id"]), float(u.get("points_mouvement", 10.0) or 10.0),
        stats=dict(u.get("stats") or {}),
        sous_systemes=dict(u.get("sous_systemes") or {}),
        capacites=dict(u.get("capacites") or {}),
    )
