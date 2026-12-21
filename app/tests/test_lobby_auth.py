"""Tests du flux Login (3 comptes) -> Lobby Arbitre -> Affectation Bleu/Rouge (1v1 strict) -> Lancement simultané -> Arrêt anticipé.

Les comptes de test reçoivent des mots de passe aléatoires (aucun secret en dur, lot P0)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tests.outils_p0 import ClientHttp, attendre as _attendre, comptes_de_test
from tests.test_partie import nouvelle
from wargame.moteur.unites import Camp
from wargame.reseau.client import ClientCommandant
from wargame.reseau.serveur import ServeurArbitre
from wargame.securite import ETAT_A_CHANGER, ETAT_ACTIF, GestionnaireComptes, JournalAudit
from wargame.ui.attente_dialog import AttenteDialog
from wargame.ui.lobby_arbitre import LobbyArbitreDialog
from wargame.ui.login_dialog import LoginDialog
from tests.outils_p0 import tls_de_test

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()


def _app():
    return QApplication.instance() or QApplication([])


def test_comptes_preexistants_et_verification(tmp_path):
    g, mdps = comptes_de_test(tmp_path)
    assert g.verifier("arbitre", mdps["arbitre"])["role"] == "arbitre"
    assert g.verifier("joueur1", mdps["joueur1"])["role"] == "joueur"
    assert g.verifier("joueur2", mdps["joueur2"])["role"] == "joueur"
    assert g.verifier("joueur1", "mauvais") is None
    assert g.verifier("inconnu", mdps["joueur1"]) is None


def test_lobby_auth_assignation_lancement_et_arret(tmp_path):
    comptes, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes, tls=TLS_SERVEUR)
    port = s.demarrer()
    try:
        c_bad = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        ok, err = c_bad.connecter_auth("joueur1", "faux", "PC-BAD")
        assert not ok and "incorrect" in err.lower()

        c1 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        c2 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert c1.connecter_auth("joueur1", mdps["joueur1"], "PC-1")[0]
        assert c2.connecter_auth("joueur2", mdps["joueur2"], "PC-2")[0]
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
    comptes, mdps = comptes_de_test(tmp_path)
    dlg = LoginDialog(comptes=comptes)
    dlg.ed_user.setText("arbitre")
    dlg.ed_pass.setText(mdps["arbitre"])
    dlg._valider()
    assert dlg.resultat_role == "arbitre"
    dlg.close()

    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes, tls=TLS_SERVEUR)
    port = s.demarrer()
    try:
        lobby = LobbyArbitreDialog(s, "127.0.0.1", port, port_web=8080)
        assert lobby.cb_scenario.count() >= 1
        assert not lobby.b_lancer.isEnabled()  # bloqué tant que 1v1 non prêt
        assert lobby.lbl_comptes.text() == ""   # mots de passe joueurs définis

        c1 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        c2 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert c1.connecter_auth("joueur1", mdps["joueur1"], "PC-UI-1")[0]
        assert c2.connecter_auth("joueur2", mdps["joueur2"], "PC-UI-2")[0]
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
        lobby.close()
        app.processEvents()
        c1.fermer()
        c2.fermer()
    finally:
        s.arreter()


def test_ui_premier_lancement_definit_le_mot_de_passe_arbitre(tmp_path, monkeypatch):
    _app()
    g = GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "a.jsonl"))
    dlg = LoginDialog(comptes=g)
    demandes = []

    def _definir(ident, motif):
        demandes.append(ident)
        g.definir_mot_de_passe(ident, "Arb-" + os.urandom(6).hex())
        return True

    monkeypatch.setattr(dlg, "_demander_mot_de_passe", _definir)
    dlg.ed_user.setText("arbitre")
    dlg._valider()
    assert demandes == ["arbitre"] and dlg.resultat_role == "arbitre"
    assert g.etat("arbitre") == ETAT_ACTIF
    dlg.close()


def test_ui_mot_de_passe_initial_arbitre_impose_le_changement(tmp_path, monkeypatch):
    _app()
    g, mdps = comptes_de_test(tmp_path)
    data = (tmp_path / "comptes.json").read_text(encoding="utf-8").replace('"doit_changer": false',
                                                                           '"doit_changer": true')
    (tmp_path / "comptes.json").write_text(data, encoding="utf-8")
    assert g.etat("arbitre") == ETAT_A_CHANGER
    dlg = LoginDialog(comptes=g)
    monkeypatch.setattr(dlg, "_demander_mot_de_passe", lambda ident, motif: False)   # l'Arbitre refuse
    dlg.ed_user.setText("arbitre")
    dlg.ed_pass.setText(mdps["arbitre"])
    dlg._valider()
    assert dlg.resultat_role is None                     # pas d'accès sans changement
    dlg.close()


def test_serveur_web_joueur_flux_complet(tmp_path):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    from wargame.sig.hexgrid import Axial

    comptes, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=comptes, tls=TLS_SERVEUR)
    s.demarrer()
    web = ServeurWebJoueur(s, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    http = ClientHttp(web.demarrer())

    try:
        code, html = http.get("/")
        assert code == 200 and "Al Qarar" in html

        code, res = http.post("/api/login", {"identifiant": "joueur1", "mot_de_passe": "faux"})
        assert code == 401 and not res["ok"]

        code, b = http.post("/api/login", {"identifiant": "joueur1", "mot_de_passe": mdps["joueur1"], "pc_nom": "Web-1"})
        assert code == 200 and b["ok"] and b["camp"] is None
        code, r = http.post("/api/login", {"identifiant": "joueur2", "mot_de_passe": mdps["joueur2"], "pc_nom": "Web-2"})
        assert code == 200 and r["ok"] and r["camp"] is None
        assert len(s.lobby_clients()) == 2

        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)

        partie, ids = nouvelle(graine=1)
        s.lancer_combat(partie, "Match Web")

        _, poll_b = http.get("/api/poll?since=0", jeton=b["token"])
        evts_b = poll_b["events"]
        assert any(e["type"] == "match_start" for e in evts_b)
        assert any(e["type"] == "perceived_state" for e in evts_b)

        http.post("/api/submit_orders", {"ordres": [{"unite_id": "b1", "type": "mouvement",
                                                     "cible_hex": ids[Axial(1, 0)]}]}, jeton=b["token"])
        http.post("/api/submit_orders", {"ordres": []}, jeton=r["token"])
        assert _attendre(lambda: partie.tour == 2)

        s.terminer_partie("Fin Web")
        _, poll_b2 = http.get(f"/api/poll?since={len(evts_b)}", jeton=b["token"])
        assert any(e["type"] == "match_terminated" for e in poll_b2["events"])
    finally:
        web.arreter()
        s.arreter()
