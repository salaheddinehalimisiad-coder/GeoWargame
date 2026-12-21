"""Lot P0 — vérifications complémentaires : sessions révoquées, accès inter-camp, pistes pseudonymes, absence de
vérité terrain dans tout ce que reçoit un poste joueur, aperçus et What-if sans fuite ni effet de bord, mots de
passe (algorithme, sels, migration, sauvegarde), menace perçue identique en solo et en réseau.

Aucun mot de passe historique n'apparaît ici : les comptes de test reçoivent des secrets aléatoires."""
import copy
import json
import os
import shutil
import subprocess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from tests.outils_p0 import ClientHttp, HorlogeFactice, attendre, comptes_de_test, tls_de_test
from tests.test_partie import connaitre, nouvelle
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.menace import carte_menace_estimee, pistes_depuis_unites_message, pistes_du_camp
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.reseau.client import ClientCommandant
from wargame.reseau.protocole import etat_percu_vers_message, identifiant_piste
from wargame.reseau.serveur import SESSION_INACTIVITE_S, ServeurArbitre
from wargame.securite import (ALGORITHME, ETAT_A_CHANGER, ETAT_ACTIF, ITERATIONS, GestionnaireComptes, JournalAudit,
                              empreinte_mot_de_passe)
from wargame.sig.hexgrid import Axial

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()
CARTE = OUTPUT_DIR / "carte_wargame.gpkg"


# ================================================================ sessions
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
    code, r = http.post("/api/login", {"identifiant": ident, "mot_de_passe": mdp})
    assert code == 200, r
    return r["token"]


def test_session_revoquee_par_deconnexion_ne_peut_pas_etre_reprise(web):
    s, w, http, mdps, _ = web
    t = _login(http, "joueur1", mdps["joueur1"])
    assert http.post("/api/logout", {}, jeton=t)[0] == 200
    assert http.post("/api/resume", {}, jeton=t)[0] == 401
    assert http.get("/api/poll?since=0", jeton=t)[0] == 401


def test_session_remplacee_ne_peut_pas_etre_reprise_ni_en_web_ni_en_tcp(web):
    s, w, http, mdps, _ = web
    ancien = _login(http, "joueur1", mdps["joueur1"])
    _login(http, "joueur1", mdps["joueur1"])                            # nouvelle connexion : ancienne révoquée
    assert http.post("/api/resume", {}, jeton=ancien)[0] == 401
    ok, _ = ClientCommandant("127.0.0.1", s.port, "auto", tls=TLS_CLIENT).reprendre(ancien)
    assert not ok


def test_jeton_expire_refuse_et_poste_retire_du_lobby(web):
    s, w, http, mdps, h = web
    t = _login(http, "joueur1", mdps["joueur1"])
    h.avancer(SESSION_INACTIVITE_S - 5)
    assert http.get("/api/poll?since=0", jeton=t)[0] == 200             # l'activité prolonge la session
    h.avancer(SESSION_INACTIVITE_S - 5)
    assert http.get("/api/poll?since=0", jeton=t)[0] == 200
    h.avancer(SESSION_INACTIVITE_S + 1)
    assert http.get("/api/poll?since=0", jeton=t)[0] == 401
    assert http.post("/api/resume", {}, jeton=t)[0] == 401
    assert s.lobby_clients() == []


# ================================================================ accès inter-camp
def test_un_camp_ne_peut_ni_ordonner_ni_previsualiser_pour_l_autre(web):
    s, w, http, mdps, _ = web
    tb, _ = _login(http, "joueur1", mdps["joueur1"]), _login(http, "joueur2", mdps["joueur2"])
    pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
    s.assigner_camp(pcs["joueur1"], Camp.BLEU)
    s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
    p, ids = nouvelle(1)
    w._graphe_cache, w._carte_cache = p.graphe, {"bounds": [0, 0, 1, 1], "cells": []}
    s.lancer_combat(p, "Inter-camp")
    assert attendre(lambda: http.get("/api/poll?since=0", jeton=tb)[1]["events"])
    # Bleu ordonne à une unité rouge : ignoré par l'Arbitre
    http.post("/api/submit_orders", {"ordres": [{"unite_id": "r1", "type": "mouvement",
                                                 "cible_hex": ids[Axial(4, 0)]}]}, jeton=tb)
    assert attendre(lambda: s.camps_ayant_transmis() == {Camp.BLEU})
    assert "r1" not in p.ordres
    # aperçus et zone atteignable d'une unité qui n'est pas la sienne : aucun résultat
    assert http.post("/api/portee", {"unite_id": "r1"}, jeton=tb)[1]["cellules"] == []
    assert http.post("/api/preview_move", {"unite_id": "r1", "cible_hex": ids[Axial(4, 0)]}, jeton=tb)[1]["ok"] is False
    assert http.post("/api/preview_attack", {"unite_id": "r1", "cible_hex": ids[Axial(0, 0)]},
                     jeton=tb)[1]["cible"] is None


def test_ordre_tcp_pour_une_unite_adverse_ignore():
    p, ids = nouvelle(1)
    s = ServeurArbitre(p, host="127.0.0.1", port=0)
    s._clients = {Camp.BLEU: None}
    envoyes = []
    s._envoyer = lambda camp, msg: envoyes.append(msg)
    s._recevoir_ordres(Camp.BLEU, [{"unite_id": "r1", "type": "mouvement", "cible_hex": ids[Axial(4, 0)]}])
    assert "r1" not in p.ordres


# ================================================================ pistes pseudonymes
def test_pistes_pseudonymes_propres_au_camp_et_a_la_partie_et_inutilisables_comme_ordres():
    p1, ids = nouvelle(1)
    p2, _ = nouvelle(1)
    a = identifiant_piste(p1, Camp.BLEU, "r1")
    assert a == identifiant_piste(p1, Camp.BLEU, "r1")                  # stable dans la partie
    assert a != identifiant_piste(p1, Camp.ROUGE, "r1")                 # propre au camp
    assert a != identifiant_piste(p2, Camp.BLEU, "r1")                  # sel propre à la partie
    import hashlib
    assert "r1" not in a and hashlib.sha256(b"blue:r1").hexdigest()[:10] not in a
    with pytest.raises(RuntimeError):                                   # un pseudonyme ne désigne aucune unité
        p1.donner_ordre(Ordre(a, "mouvement", ids[Axial(1, 0)]))


# ================================================================ aucune information cachée transmise
def test_le_poste_ne_recoit_aucune_verite_terrain_sur_plusieurs_tours():
    """Bleu suit une piste IMPRÉCISE sur r1 ; r2 (lointaine) n'est jamais détectée. Sur plusieurs tours, le message
    reçu par Bleu ne contient ni identifiant, ni nom, ni type, ni position réelle d'une unité rouge."""
    from wargame.moteur.unites import Unite
    p, ids = nouvelle(3)
    p.unites["r2"] = Unite("r2", "Bataillon rouge cache", Camp.ROUGE, "artillery", ids[Axial(5, 5)])
    p.percu = {c: type(p.percu[c])(c) for c in p.percu}
    controles = 0
    for _ in range(4):
        r1 = p.unites["r1"]
        voisin = p.graphe.voisins[r1.hex_id][0]
        p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", voisin, p.tour, 1, confiance=60.0)   # piste imprécise
        p.percu[Camp.BLEU].contacts.pop("r2", None)
        msg = etat_percu_vers_message(p, Camp.BLEU, 0)
        texte = json.dumps(msg, ensure_ascii=False)
        for interdit in ('"r1"', '"r2"', "Bataillon rouge", '"infantry"', '"artillery"',
                         f'"hex_id": {r1.hex_id},', f'"hex_id": {p.unites["r2"].hex_id},'):
            assert interdit not in texte, interdit
        pistes = [u for u in msg["unites"] if u.get("contact")]
        assert len(pistes) == 1 and pistes[0]["type"] == "inconnu" and pistes[0]["hex_id"] == voisin
        assert pistes[0]["stats"] == {} and pistes[0]["sous_systemes"] == {} and pistes[0]["capacites"] == {}
        controles += 1
        p.jouer_tour()
    assert controles == 4


# ================================================================ aperçus et What-if
def test_apercus_identiques_cellule_vide_ou_unite_cachee_et_sans_effet_de_bord(web):
    s, w, http, mdps, _ = web
    tb, _ = _login(http, "joueur1", mdps["joueur1"]), _login(http, "joueur2", mdps["joueur2"])
    pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
    s.assigner_camp(pcs["joueur1"], Camp.BLEU)
    s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
    p, ids = nouvelle(1)
    p.unites["r1"].hex_id = ids[Axial(2, 0)]                           # unité rouge NON détectée
    p.percu[Camp.BLEU].contacts = {}
    w._graphe_cache, w._carte_cache = p.graphe, {"bounds": [0, 0, 1, 1], "cells": []}
    s.lancer_combat(p, "What-if")
    assert attendre(lambda: http.get("/api/poll?since=0", jeton=tb)[1]["events"])
    p.percu[Camp.BLEU].contacts = {}
    avant = (copy.deepcopy({u.id: (u.hex_id, dict(u.stats), dict(u.sous_systemes)) for u in p.unites.values()}),
             len(p.journal.evenements), dict(p.ordres), p.tour, p.phase, p.rng.getstate())
    cachee = http.post("/api/preview_attack", {"unite_id": "b1", "cible_hex": ids[Axial(2, 0)]}, jeton=tb)
    vide = http.post("/api/preview_attack", {"unite_id": "b1", "cible_hex": ids[Axial(2, 2)]}, jeton=tb)
    assert cachee == vide == (200, {"ok": True, "cible": None})
    m1 = http.post("/api/preview_move", {"unite_id": "b1", "cible_hex": ids[Axial(3, 0)]}, jeton=tb)
    p.unites["r1"].hex_id = ids[Axial(3, 1)]                           # l'unité cachée se déplace
    avant = (avant[0] | {"r1": (ids[Axial(3, 1)],) + avant[0]["r1"][1:]},) + avant[1:]
    m2 = http.post("/api/preview_move", {"unite_id": "b1", "cible_hex": ids[Axial(3, 0)]}, jeton=tb)
    assert m1 == m2                                                    # l'aperçu ignore la vérité terrain
    for _ in range(20):                                                # What-if répétés
        http.post("/api/preview_move", {"unite_id": "b1", "cible_hex": ids[Axial(4, 2)]}, jeton=tb)
        http.post("/api/preview_attack", {"unite_id": "b1", "cible_hex": ids[Axial(2, 0)]}, jeton=tb)
        http.post("/api/portee", {"unite_id": "b1"}, jeton=tb)
    apres = ({u.id: (u.hex_id, dict(u.stats), dict(u.sous_systemes)) for u in p.unites.values()},
             len(p.journal.evenements), dict(p.ordres), p.tour, p.phase, p.rng.getstate())
    assert apres == avant                                              # aucun effet sur la partie réelle


def test_refus_de_tir_identique_cellule_vide_ou_unite_cachee():
    p, ids = nouvelle(1)
    p.unites["r1"].hex_id = ids[Axial(2, 0)]
    p.percu[Camp.BLEU].contacts = {}
    s = ServeurArbitre(p, host="127.0.0.1", port=0)
    s._clients = {Camp.BLEU: None}
    envoyes = []
    s._envoyer = lambda camp, msg: envoyes.append(msg)
    for hx in (ids[Axial(2, 0)], ids[Axial(2, 2)]):
        s._recevoir_ordres(Camp.BLEU, [{"unite_id": "b1", "type": "attaque", "cible_hex": hx}])
    erreurs = [m["message"] for m in envoyes if m["type"] == "erreur"]
    assert len(erreurs) == 2 and erreurs[0] == erreurs[1]
    p.jouer_tour()                                                     # aucun tir n'a lieu, aucune trace
    bleu = json.dumps(etat_percu_vers_message(p, Camp.BLEU, 0), ensure_ascii=False)
    assert "engage" not in bleu and p.unites["b1"].stats["Santé"] == 100


def test_tir_sur_contact_toujours_possible():
    p, ids = nouvelle(1)
    p.unites["r1"].hex_id = ids[Axial(1, 0)]
    connaitre(p, Camp.BLEU, "r1")
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)]))
    p.jouer_tour()
    assert p.unites["r1"].stats["Santé"] < 100


# ================================================================ menace : solo et réseau à perception identique
def test_menace_solo_et_reseau_identiques_sur_le_scenario_reel():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from PySide6.QtWidgets import QApplication
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    p = w.partie
    rouges = [u for u in p.vivantes(Camp.ROUGE)][:3]
    p.percu[Camp.BLEU].contacts = {u.id: Contact(u.id, u.hex_id, p.tour, k % 2, confiance=60.0 + 10 * k)
                                   for k, u in enumerate(rouges)}
    w._set_vue("blue")
    solo = w._carte_menace_percue(Camp.BLEU)
    reseau = carte_menace_estimee(pistes_depuis_unites_message(etat_percu_vers_message(p, Camp.BLEU, 0)["unites"],
                                                               "blue"), p.graphe)
    assert solo == reseau and sum(solo.values()) > 0
    assert solo == carte_menace_estimee(pistes_du_camp(p, Camp.BLEU), p.graphe)
    w.close()


# ================================================================ mots de passe
def test_algorithme_sels_uniques_et_iterations(tmp_path):
    g, mdps = comptes_de_test(tmp_path)
    data = json.loads((tmp_path / "comptes.json").read_text(encoding="utf-8"))["comptes"]
    sels = [c["sel"] for c in data.values()]
    assert all(c["algorithme"] == ALGORITHME and c["iterations"] == ITERATIONS >= 200_000 for c in data.values())
    assert len(set(sels)) == len(sels) and all(len(bytes.fromhex(s)) == 16 for s in sels)
    ancien = data["joueur1"]["sel"]
    g.definir_mot_de_passe("joueur1", "Rotation-" + os.urandom(6).hex())
    assert json.loads((tmp_path / "comptes.json").read_text(encoding="utf-8"))["comptes"]["joueur1"]["sel"] != ancien
    brut = (tmp_path / "comptes.json").read_text(encoding="utf-8")
    assert all(m not in brut for m in mdps.values())                  # jamais de mot de passe en clair


def _fichier_v1(chemin, mdp):
    sel = os.urandom(16)
    chemin.write_text(json.dumps({"version": 1, "comptes": {
        "joueur1": {"role": "joueur", "nom": "Joueur 1", "iterations": ITERATIONS, "sel": sel.hex(),
                    "empreinte": empreinte_mot_de_passe(mdp, sel)}}}), encoding="utf-8")


def test_migration_sauvegarde_et_anciens_identifiants_inutilisables(tmp_path):
    ancien = "Hist-" + os.urandom(6).hex()                            # mot de passe « historique » de test
    _fichier_v1(tmp_path / "comptes.json", ancien)
    original = (tmp_path / "comptes.json").read_bytes()
    g = GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "audit.jsonl"))
    sauvegarde = tmp_path / "comptes.json.avant_v2"
    assert sauvegarde.read_bytes() == original                        # sauvegarde fidèle, jamais réécrite
    assert g.etat("joueur1") == ETAT_A_CHANGER
    assert not g.authentifier("joueur1", ancien, ip="10.1.1.1", distant=True).ok
    nouveau = "Neuf-" + os.urandom(6).hex()
    g.definir_mot_de_passe("joueur1", nouveau)
    assert not g.authentifier("joueur1", ancien, ip="10.1.1.2", distant=True).ok
    assert not g.authentifier("joueur1", ancien, ip="local", distant=False).ok
    assert g.authentifier("joueur1", nouveau, ip="10.1.1.3", distant=True).ok
    GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "audit.jsonl"))
    assert sauvegarde.read_bytes() == original                        # pas écrasée par un nouveau lancement
    # restaurer la sauvegarde (erreur de manipulation) ne rend PAS l'ancien mot de passe utilisable à distance
    shutil.copy(sauvegarde, tmp_path / "comptes.json")
    g2 = GestionnaireComptes(tmp_path / "comptes.json", journal=JournalAudit(tmp_path / "audit.jsonl"))
    assert g2.etat("joueur1") == ETAT_A_CHANGER
    assert not g2.authentifier("joueur1", ancien, ip="10.1.1.4", distant=True).ok
    journal = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert ancien not in journal and nouveau not in journal


def test_algorithme_inconnu_refuse(tmp_path):
    g, mdps = comptes_de_test(tmp_path)
    data = json.loads((tmp_path / "comptes.json").read_text(encoding="utf-8"))
    data["comptes"]["joueur1"]["algorithme"] = "md5"
    (tmp_path / "comptes.json").write_text(json.dumps(data), encoding="utf-8")
    assert not g.authentifier("joueur1", mdps["joueur1"], ip="10.2.2.2").ok


def test_fichiers_de_comptes_et_sauvegarde_jamais_versionnes():
    for nom in ("comptes.json", "comptes.json.avant_v2", "audit_securite.jsonl"):
        r = subprocess.run(["git", "check-ignore", "-q", str(APP_DIR / "config" / nom)], cwd=APP_DIR)
        assert r.returncode == 0, nom


def test_etat_actif_apres_definition(tmp_path):
    g, _ = comptes_de_test(tmp_path)
    assert all(g.etat(i) == ETAT_ACTIF for i in ("arbitre", "joueur1", "joueur2"))
