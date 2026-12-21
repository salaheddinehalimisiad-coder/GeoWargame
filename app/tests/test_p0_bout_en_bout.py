"""Lot P0 — parcours de bout en bout AUTOMATISÉS (un seul poste, 127.0.0.1, TLS avec certificats vérifiés).

Ce ne sont ni des tests navigateur ni des essais sur plusieurs ordinateurs : la fenêtre Qt est réelle mais hors
écran (`QT_QPA_PLATFORM=offscreen`) et le « navigateur » est un client HTTPS Python qui suit le même protocole
que `web_client.html`."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from tests.outils_p0 import ClientHttp, HorlogeFactice, comptes_de_test, tls_de_test
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp
from wargame.reseau.client import ClientCommandant
from wargame.reseau.serveur import SESSION_INACTIVITE_S, ServeurArbitre

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()
CARTE = OUTPUT_DIR / "carte_wargame.gpkg"


def _attendre_qt(cond, timeout=6.0):
    app = QApplication.instance()
    fin = time.time() + timeout
    while time.time() < fin:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(cond())


@pytest.fixture
def partie_reelle():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    yield w.partie
    w.close()


def _cible_mouvement(p, uid):
    u = p.unites[uid]
    zone = p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
    return next(h for h in zone if h != u.hex_id and p.occupant(h) is None)


# ---------------------------------------------------------------- client Qt
def test_client_qt_bout_en_bout(tmp_path, partie_reelle):
    from wargame.ui.client_window import ClientWindow
    p = partie_reelle
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    port = s.demarrer()
    try:
        # connexion authentifiée en TLS (comme la page de connexion) puis attribution du camp par l'Arbitre
        c = ClientCommandant("127.0.0.1", port, "auto", tls=TLS_CLIENT)
        assert c.connecter_auth("joueur1", mdps["joueur1"], "PC-Bleu")[0]
        rouge = ClientCommandant("127.0.0.1", port, "auto", tls=TLS_CLIENT)
        assert rouge.connecter_auth("joueur2", mdps["joueur2"], "PC-Rouge")[0]
        assert _attendre_qt(lambda: len(s.lobby_clients()) == 2)
        pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        assert _attendre_qt(lambda: c.camp == "blue")
        s.lancer_combat(p, "E2E Qt")
        # démarrage de la fenêtre du poste Bleu sur cette connexion
        w = ClientWindow(CARTE, "127.0.0.1", port, "bleu", client=c)
        assert w.tls is TLS_CLIENT
        assert _attendre_qt(lambda: w.dernier_etat is not None and w.dernier_etat.get("tour") == 1)
        assert w.bouton_valider.isEnabled()
        # transmission d'un ordre
        uid = next(u["id"] for u in w.dernier_etat["unites"] if u["camp"] == "blue" and not u.get("contact"))
        w.ordres_en_cours[uid] = Ordre(uid, "mouvement", _cible_mouvement(p, uid))
        w._transmettre_ordres()
        assert _attendre_qt(lambda: uid in p.ordres and s.camps_ayant_transmis() == {Camp.BLEU})
        # déconnexion (coupure de liaison) puis reconnexion automatique par jeton
        ancien_jeton = c.jeton
        c.fermer()
        assert _attendre_qt(lambda: w.minuteur_reconnexion.isActive())
        assert not w.bouton_valider.isEnabled()
        w._reconnecter()                                         # tick du minuteur de reconnexion
        assert w.client is not c and w.client.connecte and w.client.camp == "blue"
        assert w.client.jeton and w.client.jeton != ancien_jeton
        assert not w.minuteur_reconnexion.isActive()
        # restauration de session : état perçu renvoyé, ordres déjà transmis reconnus, journal resynchronisé
        assert _attendre_qt(lambda: w.dernier_etat is not None and w.dernier_etat.get("ordres_transmis") is True)
        assert not w.bouton_valider.isEnabled() and "transmis" in w.statut.text()
        assert w.journal.count() >= 1
        # le tour se résout quand Rouge transmet ; le poste Bleu reçoit le tour suivant
        rouge.envoyer_ordres([])
        assert _attendre_qt(lambda: w.dernier_etat.get("tour") == 2)
        assert w.bouton_valider.isEnabled()
        w.client.fermer(); rouge.fermer(); w.close()
    finally:
        s.arreter()


# ---------------------------------------------------------------- client web (protocole de web_client.html)
def test_client_web_bout_en_bout(tmp_path, partie_reelle):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    p = partie_reelle
    h = HorlogeFactice()
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, horloge=h, tls=TLS_SERVEUR)
    s.demarrer()
    web = ServeurWebJoueur(s, carte_path=CARTE, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    port_web = web.demarrer()
    http = ClientHttp(port_web)
    try:
        # connexion
        code, b = http.post("/api/login", {"identifiant": "joueur1", "mot_de_passe": mdps["joueur1"]})
        code2, r = http.post("/api/login", {"identifiant": "joueur2", "mot_de_passe": mdps["joueur2"]})
        assert code == code2 == 200
        pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        s.lancer_combat(p, "E2E Web")
        code, carte = http.get("/api/carte", jeton=b["token"])
        assert code == 200 and len(carte["cells"]) == len(p.graphe.cells)
        # F5 : reprise de session (nouveau jeton, ancien révoqué, état renvoyé)
        code, rep = http.post("/api/resume", {}, jeton=b["token"])
        assert code == 200 and rep["camp"] == "blue"
        jb = rep["token"]
        code, poll = http.get("/api/poll?since=0", jeton=jb)
        etats = [e for e in poll["events"] if e["type"] == "perceived_state"]
        assert etats and etats[-1]["tour"] == 1
        # perte de liaison : le service web s'interrompt (les requêtes échouent) puis revient sur le même port ;
        # la session est conservée par l'Arbitre et la liaison reprend sans nouvelle connexion
        web.arreter()
        with pytest.raises(OSError):
            http.get("/api/poll?since=0", jeton=jb)
        web2 = ServeurWebJoueur(s, carte_path=CARTE, host="127.0.0.1", port=port_web, tls=TLS_SERVEUR)
        web2._sessions = web._sessions                           # même processus Arbitre : sessions conservées
        web2.demarrer()
        web = web2
        assert http.get("/api/poll?since=0", jeton=jb)[0] == 200
        # transmission d'un ordre
        uid = next(u["id"] for u in etats[-1]["unites"] if u["camp"] == "blue" and not u.get("contact"))
        cible = _cible_mouvement(p, uid)
        code, rep = http.post("/api/submit_orders", {"ordres": [{"unite_id": uid, "type": "mouvement",
                                                                 "cible_hex": cible}]}, jeton=jb)
        assert code == 200 and rep["ok"]
        t0 = time.time()
        while s.camps_ayant_transmis() != {Camp.BLEU} and time.time() - t0 < 4:
            time.sleep(0.02)
        assert uid in p.ordres and s.camps_ayant_transmis() == {Camp.BLEU}
        # expiration : sans activité, la session expire et toute requête est refusée
        h.avancer(SESSION_INACTIVITE_S + 1)
        assert http.get("/api/poll?since=0", jeton=jb)[0] == 401
        assert http.post("/api/resume", {}, jeton=jb)[0] == 401
    finally:
        web.arreter()
        s.arreter()
