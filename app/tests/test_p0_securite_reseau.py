"""Lot P0 — sécurité des comptes, des connexions et des sessions (réseau TCP et web).

Chaque test reproduit une anomalie constatée lors de l'audit (S1, S2, S4, S5, S6, S7, S8, S9, #6)
et sert de non-régression après correction. Aucun mot de passe n'est écrit en dur : les comptes de
test reçoivent des secrets aléatoires (`tests.outils_p0.comptes_de_test`)."""
import json
import os
import socket
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from tests.outils_p0 import ClientHttp, HorlogeFactice, attendre, comptes_de_test, connexion_tls_brute, tls_de_test
from tests.test_partie import nouvelle
from wargame.moteur.unites import Camp
from wargame.reseau.client import ClientCommandant
from wargame.reseau.protocole import encoder
from wargame.reseau.serveur import SESSION_INACTIVITE_S, ServeurArbitre
from wargame.securite import (BLOCAGE_S, COMPTES_INITIAUX, ECHECS_MAX, ETAT_A_CHANGER, ETAT_A_DEFINIR, ETAT_ACTIF,
                              GestionnaireComptes, ITERATIONS, JournalAudit, empreinte_mot_de_passe)

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()


# ---------------------------------------------------------------- comptes (S1, S2)
def test_s1_aucun_mot_de_passe_initial_utilisable(tmp_path):
    g = GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "a.jsonl"))
    for ident, valeur in COMPTES_INITIAUX.items():
        assert len(valeur) == 2, "aucun mot de passe ne doit figurer dans le code"
        assert g.etat(ident) == ETAT_A_DEFINIR
        res = g.authentifier(ident, "nimporte-quoi-123", ip="10.0.0.9")
        assert not res.ok and res.raison == ETAT_A_DEFINIR
    brut = (tmp_path / "comptes.json").read_text(encoding="utf-8")
    assert '"empreinte": null' in brut


def test_s1_migration_ancien_fichier_impose_le_changement(tmp_path):
    sel = os.urandom(16)
    ancien = "Ancien-" + os.urandom(6).hex()
    (tmp_path / "comptes.json").write_text(json.dumps({"version": 1, "comptes": {
        "joueur1": {"role": "joueur", "nom": "Joueur 1", "iterations": ITERATIONS, "sel": sel.hex(),
                    "empreinte": empreinte_mot_de_passe(ancien, sel)}}}), encoding="utf-8")
    g = GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "a.jsonl"))
    assert g.etat("joueur1") == ETAT_A_CHANGER
    distant = g.authentifier("joueur1", ancien, ip="10.0.0.9", distant=True)
    assert not distant.ok and distant.raison == ETAT_A_CHANGER          # un poste distant ne peut plus l'utiliser
    local = g.authentifier("joueur1", ancien, ip="local", distant=False)
    assert local.ok and local.compte["doit_changer"]                    # le poste Arbitre force le changement
    g.definir_mot_de_passe("joueur1", "Nouveau-" + os.urandom(6).hex())
    assert g.etat("joueur1") == ETAT_ACTIF


def test_s1_mot_de_passe_trop_court_ou_egal_a_l_identifiant(tmp_path):
    g, _ = comptes_de_test(tmp_path)
    with pytest.raises(ValueError):
        g.definir_mot_de_passe("joueur1", "court")
    with pytest.raises(ValueError):
        g.definir_mot_de_passe("joueur1", "xxJoueur1xx")                # contient l'identifiant


def test_s2_verrouillage_par_compte_et_par_ip(tmp_path):
    h = HorlogeFactice()
    g, mdps = comptes_de_test(tmp_path, horloge=h)
    for _ in range(ECHECS_MAX):
        assert not g.authentifier("joueur1", "mauvais", ip="10.0.0.5").ok
    bloque = g.authentifier("joueur1", mdps["joueur1"], ip="10.0.0.6")
    assert not bloque.ok and bloque.raison == "bloque"                  # compte bloqué, même depuis une autre IP
    par_ip = g.authentifier("joueur2", mdps["joueur2"], ip="10.0.0.5")
    assert not par_ip.ok and par_ip.raison == "bloque"                  # IP bloquée, même pour un autre compte
    assert g.authentifier("joueur2", mdps["joueur2"], ip="10.0.0.7").ok
    h.avancer(BLOCAGE_S + 1)
    assert g.authentifier("joueur1", mdps["joueur1"], ip="10.0.0.5").ok


def test_s2_journal_de_securite_sans_secret(tmp_path):
    g, mdps = comptes_de_test(tmp_path)
    g.authentifier("joueur1", "mauvais-secret-xyz", ip="10.0.0.5")
    g.authentifier("joueur1", mdps["joueur1"], ip="10.0.0.5")
    texte = (tmp_path / "audit_securite.jsonl").read_text(encoding="utf-8")
    assert "auth" in texte and "joueur1" in texte
    assert "mauvais-secret-xyz" not in texte and mdps["joueur1"] not in texte
    assert all(m not in texte for m in mdps.values())


# ---------------------------------------------------------------- hello (S4) et commandes sans partie (#6)
def test_s4_hello_reserve_a_la_boucle_locale():
    assert ServeurArbitre._hello_autorise("127.0.0.1")
    assert ServeurArbitre._hello_autorise("::1")
    assert not ServeurArbitre._hello_autorise("192.168.1.20")
    assert not ServeurArbitre._hello_autorise("10.0.0.3")


def test_s4_hello_refuse_en_mode_lobby(tmp_path):
    g, _ = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    port = s.demarrer()
    try:
        c = connexion_tls_brute(port, 2)
        f = c.makefile("r", encoding="utf-8")
        c.sendall(encoder({"type": "hello", "role": "bleu"}))
        rep = json.loads(f.readline())
        assert rep["type"] == "hello_refus"
        c.close()
        assert s.places_libres() == {"bleu": True, "rouge": True}
    finally:
        s.arreter()


def test_6_ordres_sans_partie_renvoient_une_erreur(tmp_path):
    g, _ = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    envoyes = []
    s._envoyer = lambda camp, msg: envoyes.append(msg)
    s._recevoir_ordres(Camp.BLEU, [])                                   # ne doit lever aucune exception
    assert envoyes and envoyes[-1]["type"] == "erreur"


# ---------------------------------------------------------------- connexions périmées (S5) et reprise (S9)
def _lobby_pret(tmp_path, horloge=time.monotonic):
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, horloge=horloge, tls=TLS_SERVEUR)
    port = s.demarrer()
    return s, port, mdps


def test_s5_ancienne_connexion_revoquee_ne_peut_plus_ordonner(tmp_path):
    s, port, mdps = _lobby_pret(tmp_path)
    try:
        ancien = connexion_tls_brute(port, 2)
        fa = ancien.makefile("r", encoding="utf-8")
        ancien.sendall(encoder({"type": "auth", "identifiant": "joueur1", "mot_de_passe": mdps["joueur1"],
                                "pc_nom": "PC-ancien"}))
        assert json.loads(fa.readline())["type"] == "auth_ok"
        assert attendre(lambda: len(s.lobby_clients()) == 1)
        s.assigner_camp(s.lobby_clients()[0]["client_id"], Camp.BLEU)
        c2 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert c2.connecter_auth("joueur2", mdps["joueur2"], "PC-2")[0]
        assert attendre(lambda: len(s.lobby_clients()) == 2)
        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        partie, ids = nouvelle(1)
        s.lancer_combat(partie, "S5")

        # le même compte se reconnecte depuis un autre poste : la session précédente est révoquée
        nouveau = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert nouveau.connecter_auth("joueur1", mdps["joueur1"], "PC-nouveau")[0]
        assert nouveau.camp == "blue"                                    # camp restauré
        assert attendre(lambda: nouveau.dernier_etat is not None)
        cible = next(iter(ids.values()))
        try:
            ancien.sendall(encoder({"type": "submit_orders",
                                    "ordres": [{"unite_id": "b1", "type": "mouvement", "cible_hex": cible}]}))
        except OSError:
            pass                                                         # socket déjà fermé par le serveur : correct
        time.sleep(0.4)
        assert "b1" not in partie.ordres
        assert not s._ordres_recus.get(Camp.BLEU)
        assert len([p for p in s.lobby_clients() if p["identifiant"] == "joueur1"]) == 1
        nouveau.fermer(); c2.fermer(); ancien.close()
    finally:
        s.arreter()


def test_s9_reprise_tcp_par_jeton_restaure_le_camp_et_revoque_l_ancien(tmp_path):
    s, port, mdps = _lobby_pret(tmp_path)
    try:
        c1 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        c2 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert c1.connecter_auth("joueur1", mdps["joueur1"], "PC-1")[0]
        assert c2.connecter_auth("joueur2", mdps["joueur2"], "PC-2")[0]
        assert attendre(lambda: len(s.lobby_clients()) == 2)
        pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        s.lancer_combat(nouvelle(1)[0], "Reprise")
        jeton = c1.jeton
        assert jeton
        c1.fermer()
        assert attendre(lambda: Camp.BLEU not in s._clients)

        r = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        ok, err = r.reprendre(jeton)
        assert ok, err
        assert r.camp == "blue" and r.jeton and r.jeton != jeton          # jeton renouvelé
        assert attendre(lambda: r.dernier_etat is not None)
        assert attendre(lambda: Camp.BLEU in s._clients)

        rejeu = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        ok2, _ = rejeu.reprendre(jeton)                                   # ancien jeton : révoqué
        assert not ok2
        r.fermer(); c2.fermer()
    finally:
        s.arreter()


def test_s9_reprise_refusee_apres_expiration(tmp_path):
    h = HorlogeFactice()
    s, port, mdps = _lobby_pret(tmp_path, horloge=h)
    try:
        c1 = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT)
        assert c1.connecter_auth("joueur1", mdps["joueur1"], "PC-1")[0]
        jeton = c1.jeton
        c1.fermer()
        assert attendre(lambda: not s.lobby_clients())
        h.avancer(SESSION_INACTIVITE_S + 1)
        ok, _ = ClientCommandant("127.0.0.1", port, role="auto", tls=TLS_CLIENT).reprendre(jeton)
        assert not ok
    finally:
        s.arreter()


# ---------------------------------------------------------------- sessions web (S6, S7, S8)
@pytest.fixture
def web(tmp_path):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    h = HorlogeFactice()
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, horloge=h, tls=TLS_SERVEUR)
    s.demarrer()
    w = ServeurWebJoueur(s, carte_path=tmp_path / "absente.gpkg", host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    http = ClientHttp(w.demarrer())
    yield s, w, http, mdps, h
    w.arreter()
    s.arreter()


def _login(http, ident, mdp):
    code, r = http.post("/api/login", {"identifiant": ident, "mot_de_passe": mdp, "pc_nom": "Web"})
    assert code == 200 and r["ok"], r
    return r["token"]


def test_s7_f5_reprise_de_session_web(web):
    s, w, http, mdps, _ = web
    tb = _login(http, "joueur1", mdps["joueur1"])
    tr = _login(http, "joueur2", mdps["joueur2"])
    pcs = {p["identifiant"]: p["client_id"] for p in s.lobby_clients()}
    s.assigner_camp(pcs["joueur1"], Camp.BLEU)
    s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
    s.lancer_combat(nouvelle(1)[0], "Web")
    # F5 : la page relit son jeton (sessionStorage) et reprend la session
    code, r = http.post("/api/resume", {}, jeton=tb)
    assert code == 200 and r["ok"] and r["camp"] == "blue" and r["token"] != tb
    code, poll = http.get("/api/poll?since=0", jeton=r["token"])
    types = [e["type"] for e in poll["events"]]
    assert code == 200 and "match_start" in types and "perceived_state" in types
    assert http.get("/api/poll?since=0", jeton=tb)[0] == 401             # ancien jeton révoqué
    assert http.get("/api/poll?since=0", jeton=tr)[0] == 200


def test_s7_nouvelle_connexion_du_meme_compte_remplace_la_session(web):
    s, w, http, mdps, _ = web
    t1 = _login(http, "joueur1", mdps["joueur1"])
    t2 = _login(http, "joueur1", mdps["joueur1"])                        # navigateur rouvert sans jeton
    assert t1 != t2
    assert http.get("/api/poll?since=0", jeton=t1)[0] == 401
    assert http.get("/api/poll?since=0", jeton=t2)[0] == 200
    assert len([p for p in s.lobby_clients() if p["identifiant"] == "joueur1"]) == 1


def test_s6_jeton_refuse_dans_l_url_et_session_expiree(web):
    s, w, http, mdps, h = web
    t = _login(http, "joueur1", mdps["joueur1"])
    assert http.get(f"/api/poll?token={t}&since=0")[0] == 401            # jeton dans l'URL : refusé
    assert http.get("/api/poll?since=0", jeton=t)[0] == 200
    h.avancer(SESSION_INACTIVITE_S + 1)
    assert http.get("/api/poll?since=0", jeton=t)[0] == 401
    assert not [p for p in s.lobby_clients() if p["identifiant"] == "joueur1"]


def test_s8_parametres_http_invalides_rejetes_proprement(web):
    s, w, http, mdps, _ = web
    t = _login(http, "joueur1", mdps["joueur1"])
    for since in ("abc", "-1", "1e9x"):
        code, r = http.get(f"/api/poll?since={since}", jeton=t)
        assert code == 400 and r["ok"] is False
    code, r = http.post("/api/preview_attack", {"unite_id": "b1", "cible_hex": "xx"}, jeton=t)
    assert code == 400 and r["ok"] is False
    assert http.get("/api/poll?since=0", jeton=t)[0] == 200              # le serveur reste opérationnel


def test_s2_login_web_bloque_apres_echecs(web):
    s, w, http, mdps, h = web
    for _ in range(ECHECS_MAX):
        assert http.post("/api/login", {"identifiant": "joueur1", "mot_de_passe": "faux"})[0] == 401
    code, r = http.post("/api/login", {"identifiant": "joueur1", "mot_de_passe": mdps["joueur1"]})
    assert code == 429 and "tentatives" in r["erreur"].lower()
