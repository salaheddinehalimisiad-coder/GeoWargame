"""Tests du flux Login (3 comptes) -> Lobby Arbitre -> Affectation Bleu/Rouge (1v1 strict) -> Lancement simultané -> Arrêt anticipé."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tests.test_partie import nouvelle
from wargame.moteur.unites import Camp
from wargame.reseau.client import ClientCommandant
from wargame.reseau.serveur import ServeurArbitre
from wargame.securite import GestionnaireComptes
from wargame.ui.attente_dialog import AttenteDialog
from wargame.ui.lobby_arbitre import LobbyArbitreDialog
from wargame.ui.login_dialog import LoginDialog


def _app():
    return QApplication.instance() or QApplication([])


def _attendre(cond, timeout=2.5, pas=0.02):
    fin = time.time() + timeout
    while time.time() < fin:
        if cond():
            return True
        time.sleep(pas)
    return cond()


def test_comptes_preexistants_et_verification(tmp_path):
    g = GestionnaireComptes(tmp_path / "comptes.json")
    assert g.verifier("arbitre", "Arbitre@2026")["role"] == "arbitre"
    assert g.verifier("joueur1", "Joueur1@2026")["role"] == "joueur"
    assert g.verifier("joueur2", "Joueur2@2026")["role"] == "joueur"
    assert g.verifier("joueur1", "mauvais") is None
    assert g.verifier("inconnu", "Joueur1@2026") is None


def test_lobby_auth_assignation_lancement_et_arret(tmp_path):
    comptes = GestionnaireComptes(tmp_path / "comptes.json")
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes)
    port = s.demarrer()
    try:
        c_bad = ClientCommandant("127.0.0.1", port, role="auto")
        ok, err = c_bad.connecter_auth("joueur1", "faux", "PC-BAD")
        assert not ok and "incorrect" in err.lower()

        c1 = ClientCommandant("127.0.0.1", port, role="auto")
        c2 = ClientCommandant("127.0.0.1", port, role="auto")
        assert c1.connecter_auth("joueur1", "Joueur1@2026", "PC-1")[0]
        assert c2.connecter_auth("joueur2", "Joueur2@2026", "PC-2")[0]
        assert _attendre(lambda: len(s.lobby_clients()) == 2)
        # Aucun camp auto-assigné : l'Arbitre décide
        assert c1.camp is None and c2.camp is None

        # L'Arbitre désigne joueur1 -> Bleu et joueur2 -> Rouge, et ne peut pas avoir 2 Bleus
        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.BLEU)  # retire Bleu à joueur1 (jamais 2 Bleus)
        assert _attendre(lambda: c2.camp == "blue" and c1.camp is None)

        s.assigner_camp(pcs["joueur1"], Camp.ROUGE)
        assert _attendre(lambda: c1.camp == "red" and c2.camp == "blue")

        # Lancement simultané
        msgs1, msgs2 = [], []
        c1.sur_message = lambda m: msgs1.append(m)
        c2.sur_message = lambda m: msgs2.append(m)
        partie, _ = nouvelle(graine=1)
        s.lancer_combat(partie, "Test Lobby")
        assert _attendre(lambda: any(m.get("type") == "match_start" for m in msgs1)
                         and any(m.get("type") == "match_start" for m in msgs2))
        assert _attendre(lambda: c1.dernier_etat is not None and c2.dernier_etat is not None)

        # Arrêt anticipé par l'Arbitre
        s.terminer_partie("Fin immédiate")
        assert partie.terminee()
        assert _attendre(lambda: any(m.get("type") == "match_terminated" for m in msgs1)
                         and any(m.get("type") == "match_terminated" for m in msgs2))
        c1.fermer()
        c2.fermer()
    finally:
        s.arreter()


def test_ui_login_lobby_attente_instantiation(tmp_path):
    app = _app()
    comptes = GestionnaireComptes(tmp_path / "comptes.json")
    dlg = LoginDialog(comptes=comptes)
    dlg.ed_user.setText("arbitre")
    dlg.ed_pass.setText("Arbitre@2026")
    dlg._valider()
    assert dlg.resultat_role == "arbitre"
    dlg.close()

    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes)
    port = s.demarrer()
    try:
        lobby = LobbyArbitreDialog(s, "127.0.0.1", port, port_web=8080)
        assert lobby.cb_scenario.count() >= 1
        assert not lobby.b_lancer.isEnabled()  # bloqué tant que 1v1 non prêt

        c1 = ClientCommandant("127.0.0.1", port, role="auto")
        c2 = ClientCommandant("127.0.0.1", port, role="auto")
        assert c1.connecter_auth("joueur1", "Joueur1@2026", "PC-UI-1")[0]
        assert c2.connecter_auth("joueur2", "Joueur2@2026", "PC-UI-2")[0]
        assert _attendre(lambda: len(s.lobby_clients()) == 2)

        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        lobby._rafraichir_pcs()
        assert lobby.b_lancer.isEnabled()  # débloqué en 1v1

        att = AttenteDialog(c1, "joueur1")
        assert "L'arbitre est en train de régler" in att.lbl_msg.text()
        att.close()
        lobby.close()
        app.processEvents()
        c1.fermer()
        c2.fermer()
    finally:
        s.arreter()


def test_serveur_web_joueur_flux_complet(tmp_path):
    import json
    import urllib.error
    import urllib.request
    from wargame.reseau.web_joueur import ServeurWebJoueur
    from wargame.sig.hexgrid import Axial

    comptes = GestionnaireComptes(tmp_path / "comptes.json")
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes)
    s.demarrer()
    web = ServeurWebJoueur(s, host="127.0.0.1", port=0)
    port_web = web.demarrer()
    base = f"http://127.0.0.1:{port_web}"

    def post(path, data):
        req = urllib.request.Request(
            base + path,
            data=json.dumps(data).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def get(path):
        with urllib.request.urlopen(base + path, timeout=3) as r:
            return r.status, r.read().decode("utf-8")

    try:
        code, html = get("/")
        assert code == 200 and "Al Qarar" in html

        code, res = post("/api/login", {"identifiant": "joueur1", "mot_de_passe": "faux"})
        assert code == 401 and not res["ok"]

        code, b = post("/api/login", {"identifiant": "joueur1", "mot_de_passe": "Joueur1@2026", "pc_nom": "Web-1"})
        assert code == 200 and b["ok"] and b["camp"] is None
        code, r = post("/api/login", {"identifiant": "joueur2", "mot_de_passe": "Joueur2@2026", "pc_nom": "Web-2"})
        assert code == 200 and r["ok"] and r["camp"] is None
        assert len(s.lobby_clients()) == 2

        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)

        partie, ids = nouvelle(graine=1)
        s.lancer_combat(partie, "Match Web")

        _, poll_b = get(f"/api/poll?token={b['token']}&since=0")
        evts_b = json.loads(poll_b)["events"]
        assert any(e["type"] == "match_start" for e in evts_b)
        assert any(e["type"] == "perceived_state" for e in evts_b)

        post("/api/submit_orders", {"token": b["token"], "ordres": [{"unite_id": "b1", "type": "mouvement", "cible_hex": ids[Axial(1, 0)]}]})
        post("/api/submit_orders", {"token": r["token"], "ordres": []})
        assert _attendre(lambda: partie.tour == 2)

        s.terminer_partie("Fin Web")
        _, poll_b2 = get(f"/api/poll?token={b['token']}&since={len(evts_b)}")
        assert any(e["type"] == "match_terminated" for e in json.loads(poll_b2)["events"])
    finally:
        web.arreter()
        s.arreter()
