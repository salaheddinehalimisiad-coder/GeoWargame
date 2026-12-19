"""Serveur Web intégré pour les 2 postes joueurs : un simple navigateur + un lien suffisent
(aucun dossier de code, Python ou carte à copier sur les autres PC)."""
from __future__ import annotations

import json
import math
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.aide_decision import evaluer_options_deplacement, evaluer_prediction_combat
from wargame.moteur.deplacement import Graphe, calculer_carte_menace
from wargame.moteur.unites import Camp, Unite
from wargame.reseau.serveur import ServeurArbitre
from wargame.sig.carte import Carte

HTML_PATH = Path(__file__).with_name("web_client.html")
ICONS_DIR = APP_DIR / "assets" / "icons"


def _num(val, default: float = 0.0, ndigits: int = 1) -> float:
    try:
        v = float(val)
        return round(v, ndigits) if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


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
                 host: str = "0.0.0.0", port: int = 8080):
        self.serveur = serveur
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

    def demarrer(self) -> int:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _send_json(self, data: dict, code: int = 200) -> None:
                raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict:
                n = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(n) if n > 0 else b"{}"
                return json.loads(raw.decode("utf-8"))

            def do_GET(self):
                u = urlparse(self.path)
                if u.path in ("/", "/index.html"):
                    raw = HTML_PATH.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

                if u.path.startswith("/icons/"):
                    nom = Path(u.path).name
                    p = ICONS_DIR / nom
                    if p.exists() and p.is_file():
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
                token = (qs.get("token") or [""])[0]
                sess = bridge._sessions.get(token)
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
                    since = int((qs.get("since") or ["0"])[0] or "0")
                    with sess.lock:
                        evts = sess.events[since:]
                        total = len(sess.events)
                        camp = sess.camp
                    started = bool(bridge.serveur.partie is not None and camp in ("blue", "red"))
                    self._send_json({"ok": True, "since": total, "camp": camp,
                                     "match_started": started, "events": evts})
                    return

                self.send_error(HTTPStatus.NOT_FOUND)

            def do_POST(self):
                u = urlparse(self.path)
                try:
                    body = self._read_json()
                except ValueError:
                    self._send_json({"ok": False, "erreur": "JSON invalide."}, 400)
                    return

                if u.path == "/api/login":
                    ident = str(body.get("identifiant", "")).strip().lower()
                    mdp = str(body.get("mot_de_passe", ""))
                    pc_nom = str(body.get("pc_nom", "")).strip() or f"Navigateur ({self.client_address[0]})"
                    token = secrets.token_urlsafe(24)
                    sess = _SessionWeb(token, ident)
                    ok, err, cid, camp = bridge.serveur.authentifier_web(
                        ident, mdp, pc_nom, self.client_address[0], sess.push)
                    if not ok:
                        self._send_json({"ok": False, "erreur": err}, 401)
                        return
                    sess.client_id = cid
                    sess.camp = camp
                    with bridge._lock:
                        bridge._sessions[token] = sess
                    self._send_json({"ok": True, "token": token, "identifiant": ident, "camp": camp})
                    return

                token = str(body.get("token", ""))
                sess = bridge._sessions.get(token)
                if sess is None:
                    self._send_json({"ok": False, "erreur": "Session expirée."}, 401)
                    return

                if u.path == "/api/logout":
                    if sess.client_id:
                        bridge.serveur.deconnecter_web(sess.client_id)
                    with bridge._lock:
                        bridge._sessions.pop(token, None)
                    self._send_json({"ok": True})
                    return

                if u.path == "/api/submit_orders":
                    ordres = body.get("ordres", [])
                    ok, err = bridge.serveur.soumettre_ordres_web(sess.client_id or "", ordres)
                    self._send_json({"ok": ok, "erreur": err}, 200 if ok else 400)
                    return

                if u.path == "/api/portee":
                    _, graphe = bridge._assurer_carte()
                    etat = sess.dernier_etat or {}
                    uid = str(body.get("unite_id", ""))
                    ud = next((x for x in etat.get("unites", []) if x["id"] == uid), None)
                    if not graphe or not ud:
                        self._send_json({"ok": True, "cellules": []})
                        return
                    uo = _unite_depuis_dict(ud)
                    zone = graphe.portee(uo.hex_id, uo.points_mouvement_effectifs, uo.mobilite)
                    self._send_json({"ok": True, "cellules": list(zone.keys())})
                    return

                if u.path == "/api/preview_move":
                    _, graphe = bridge._assurer_carte()
                    etat = sess.dernier_etat or {}
                    uid = str(body.get("unite_id", ""))
                    cible_hex = int(body.get("cible_hex", -1))
                    unites_list = etat.get("unites", [])
                    ud = next((x for x in unites_list if x["id"] == uid), None)
                    if not graphe or not ud or cible_hex not in graphe.cells:
                        self._send_json({"ok": False, "erreur": "Paramètres invalides."})
                        return
                    uo = _unite_depuis_dict(ud)
                    if not graphe.a_etoile(uo.hex_id, cible_hex, uo.mobilite).trouve:
                        self._send_json({"ok": False, "erreur": "Aucun itinéraire praticable pour ce type d'unité."})
                        return
                    camp_adv = Camp.ROUGE if uo.camp == Camp.BLEU else Camp.BLEU
                    ennemis = [_unite_depuis_dict(x) for x in unites_list if x["camp"] != ud["camp"]]
                    menace = calculer_carte_menace(ennemis, graphe, camp_adv)
                    analyse = evaluer_options_deplacement(uo, cible_hex, graphe, menace)
                    self._send_json({"ok": True, "analyse": analyse.en_dict()})
                    return

                if u.path == "/api/preview_attack":
                    _, graphe = bridge._assurer_carte()
                    etat = sess.dernier_etat or {}
                    uid = str(body.get("unite_id", ""))
                    cible_hex = int(body.get("cible_hex", -1))
                    unites_list = etat.get("unites", [])
                    ud = next((x for x in unites_list if x["id"] == uid), None)
                    cd = next((x for x in unites_list if x["hex_id"] == cible_hex and x["camp"] != (ud or {}).get("camp")
                               and x.get("stats", {}).get("Santé", 100) > 0), None)
                    if not graphe or not ud or not cd:
                        self._send_json({"ok": True, "cible": None})
                        return
                    pred = evaluer_prediction_combat(
                        _unite_depuis_dict(ud), _unite_depuis_dict(cd),
                        cell_cible=graphe.cells.get(cible_hex, {}))
                    self._send_json({
                        "ok": True,
                        "cible": {
                            "id": cd["id"], "nom": cd["nom"], "type": cd["type"],
                            "precision_cellules": cd.get("precision_cellules", 1),
                        },
                        "prediction": {
                            "rapport": pred.rapport,
                            "probabilite_succes": pred.probabilite_succes,
                            "niveau": pred.niveau,
                            "pertes_att_min": pred.pertes_att_min,
                            "pertes_att_max": pred.pertes_att_max,
                            "pertes_def_min": pred.pertes_def_min,
                            "pertes_def_max": pred.pertes_def_max,
                            "recommandation": pred.recommandation,
                        },
                    })
                    return

                self.send_error(HTTPStatus.NOT_FOUND)

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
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


def _unite_depuis_dict(u: dict) -> Unite:
    return Unite(
        u["id"], u["nom"], Camp(u["camp"]), u["type"], int(u["hex_id"]),
        float(u.get("points_mouvement", 10.0) or 10.0),
        stats=dict(u.get("stats") or {}),
        sous_systemes=dict(u.get("sous_systemes") or {}),
        capacites=dict(u.get("capacites") or {}),
    )
