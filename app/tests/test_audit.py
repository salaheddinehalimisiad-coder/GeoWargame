"""Non-régression des défauts relevés par l'audit (docs/AUDIT.md) — une sonde par défaut."""
import json
import os
import socket
import time
from pathlib import Path

import pytest

from tests.test_partie import connaitre, nouvelle
from wargame.moteur.partie import Ordre, Phase
from wargame.moteur.roe import LigneArretDefinie, PostureROE, ViolationROE
from wargame.moteur.unites import Camp, Unite
from wargame.moteur.journal import TypeEvt
from wargame.moteur.visibilite import Contact
from wargame.sig.hexgrid import Axial
from tests.outils_p0 import connexion_tls_brute, tls_de_test

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()

APP = Path(__file__).parents[1]


def _contact(p, camp, u):
    p.percu[camp].contacts[u.id] = Contact(u.id, u.hex_id, p.tour, 0)


def _deux_bleus(p, ids):
    p.unites["b1"].hex_id = ids[Axial(3, 0)]
    p.unites["b2"] = Unite("b2", "Bleu 2", Camp.BLEU, "tank", ids[Axial(2, 0)])
    p.unites["r1"].hex_id = ids[Axial(5, 0)]


# ------------------------------------------------------------------ C1 tir combiné
def test_c1_tir_combine_soumis_aux_roe():
    p, ids = nouvelle()
    _deux_bleus(p, ids)
    _contact(p, Camp.BLEU, p.unites["r1"])
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_1_SURVEILLANCE
    with pytest.raises(ViolationROE):
        p.attaque_combinee(["b1", "b2"], "r1")
    assert p.unites["b1"].stats["Munitions"] == 100
    from wargame.moteur.pedagogie import tentatives_violation_roe
    assert tentatives_violation_roe(p, "blue") == 1


def test_c1_tir_combine_roe2_autorisation_et_un_seul_par_tour():
    p, ids = nouvelle()
    _deux_bleus(p, ids)
    _contact(p, Camp.BLEU, p.unites["r1"])
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.lad = LigneArretDefinie(axe="q", valeur=9, sens_hostile=-1)        # cible non franchie
    with pytest.raises(ViolationROE):
        p.attaque_combinee(["b1", "b2"], "r1")
    p.attaque_combinee(["b1", "b2"], "r1", autorisation_commandement=True)
    assert p.unites["b1"].stats["Munitions"] == 85
    assert p.attaque_combinee(["b1", "b2"], "r1", autorisation_commandement=True) == (False, 0.0)
    assert p.unites["b1"].stats["Munitions"] == 85                       # pas de second tir ce tour


def test_c1_tir_combine_phase_portee_et_cible_identifiee():
    p, ids = nouvelle()
    _deux_bleus(p, ids)
    assert p.attaque_combinee(["b1", "b2"], "r1") == (False, 0.0)       # cible non détectée
    _contact(p, Camp.BLEU, p.unites["r1"])
    p.unites["b2"].hex_id = ids[Axial(0, 0)]                             # hors de portée
    assert p.attaque_combinee(["b1", "b2"], "r1") == (False, 0.0)
    p.unites["b2"].hex_id = ids[Axial(2, 0)]
    p.phase_suivante()
    assert p.attaque_combinee(["b1", "b2"], "r1") == (False, 0.0)       # hors phase « ordres »
    assert p.unites["b1"].stats["Munitions"] == 100


# ------------------------------------------------------------------ C2 Overwatch
def test_c2_veille_respecte_roe1():
    p, ids = nouvelle()
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_1_SURVEILLANCE
    p.unites["b1"].hex_id = ids[Axial(2, 0)]
    p.donner_ordre(Ordre("b1", "veille", None))
    p.donner_ordre(Ordre("r1", "mouvement", ids[Axial(3, 0)]))
    p.jouer_tour()
    assert not [e for e in p.journal.evenements if e.donnees.get("overwatch") and e.camp == "blue"]
    assert any(e.donnees.get("roe_veille") for e in p.journal.evenements)


def test_c2_veille_un_tir_par_cible_et_par_tour():
    p, ids = nouvelle()
    p.unites["b1"].hex_id = ids[Axial(2, 1)] if Axial(2, 1) in ids else ids[Axial(2, 0)]
    p.donner_ordre(Ordre("b1", "veille", None))
    p.donner_ordre(Ordre("r1", "mouvement", ids[Axial(0, 0)]))
    p.jouer_tour()
    tirs = [e for e in p.journal.evenements if e.donnees.get("overwatch")]
    assert len(tirs) <= 1


# ------------------------------------------------------------------ m1, m3, m4, M4 (moteur)
def test_m1_partie_terminee_ne_continue_pas():
    p, _ = nouvelle()
    p.tour_max = 1
    p.jouer_tour()
    assert p.terminee()
    p.jouer_tour()
    assert p.tour == 2


def test_m3_unite_detruite_en_manoeuvre():
    for g in range(60):
        p, ids = nouvelle(g)
        p.unites["b1"].hex_id = ids[Axial(2, 0)]
        p.unites["r1"].stats["Santé"] = 3
        p.donner_ordre(Ordre("b1", "veille", None))
        p.donner_ordre(Ordre("r1", "mouvement", ids[Axial(3, 0)]))
        p.jouer_tour()
        if p.unites["r1"].stats["Santé"] <= 0:
            assert not [e for e in p.journal.evenements if e.donnees.get("unite") == "r1" and "arrive en" in e.message]
            assert p.unites["r1"].stats.get("Carburant", 100) == 100
            return
    pytest.skip("aucune destruction obtenue")


def test_m4_validation_des_ordres():
    p, ids = nouvelle()
    for o in (Ordre("b1", "mouvement", 987654), Ordre("b1", "mouvement", None), Ordre("zz", "mouvement", 1),
              Ordre("b1", "danse", ids[Axial(1, 0)])):
        with pytest.raises(RuntimeError):
            p.donner_ordre(o)
    p.unites["b1"].stats["Santé"] = 0
    with pytest.raises(RuntimeError):
        p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(1, 0)]))


def test_m2_ia_utilise_son_itineraire_risque():
    from wargame.moteur import ia
    p, _ = nouvelle()
    ordres = ia.planifier(p, Camp.ROUGE)
    assert ordres and all(o.itineraire for o in ordres if o.type == "mouvement")


# ------------------------------------------------------------------ protocole (M2, M3, M4)
def test_m2_protocole_transporte_autorisation_et_veille():
    from wargame.reseau.protocole import dict_vers_ordre, ordre_vers_dict
    o = dict_vers_ordre(ordre_vers_dict(Ordre("b1", "attaque", 5, autorisation_commandement=True)))
    assert o.autorisation_commandement
    assert dict_vers_ordre(ordre_vers_dict(Ordre("b1", "veille", None))).cible_hex is None
    with pytest.raises(ValueError):
        dict_vers_ordre({"unite_id": "b1", "type": "attaque", "cible_hex": "abc"})


def test_m3_protocole_ne_transmet_que_le_percu():
    from wargame.reseau.protocole import etat_percu_vers_message
    p, ids = nouvelle()
    r1 = p.unites["r1"]
    p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", ids[Axial(4, 0)], 1, 1)
    msg = etat_percu_vers_message(p, Camp.BLEU, 0)
    # lot P0 (Q2) : la piste porte un pseudonyme, jamais l'identifiant réel de l'unité
    vu = next(u for u in msg["unites"] if u.get("contact"))
    assert vu["id"] != "r1" and vu["id"].startswith("piste-")
    assert vu["hex_id"] == ids[Axial(4, 0)] != r1.hex_id
    assert vu["stats"] == {} and vu["sous_systemes"] == {} and vu["nom"] != r1.nom
    assert msg["roe"]["soumis"] is False


# ------------------------------------------------------------------ serveur (M2, M4, m1)
def _serveur(p):
    from wargame.reseau.serveur import ServeurArbitre
    s = ServeurArbitre(p, "127.0.0.1", 0, tls=TLS_SERVEUR)
    return s, s.demarrer()


def _client(port, role):
    c = connexion_tls_brute(port)
    c.sendall(json.dumps({"type": "hello", "role": role}).encode() + b"\n")
    f = c.makefile("r", encoding="utf-8")
    f.readline(); f.readline()                      # hello_ok + état initial
    return c, f


def _envoyer(c, ordres):
    c.sendall(json.dumps({"type": "submit_orders", "ordres": ordres}).encode() + b"\n")


def test_m4_serveur_resiste_aux_ordres_mal_formes():
    p, ids = nouvelle()
    s, port = _serveur(p)
    try:
        c, f = _client(port, "bleu")
        for o in ({"unite_id": "b1", "type": "veille", "cible_hex": None},
                  {"unite_id": "b1", "type": "attaque", "cible_hex": "abc"},
                  {"unite_id": "b1", "type": "mouvement", "cible_hex": 987654}):
            _envoyer(c, [o])
        c.sendall(b"pas du json\n")
        time.sleep(0.5)
        assert s.nb_clients_connectes() == 1
        assert p.phase == Phase.ORDRES
    finally:
        s.arreter()


def test_m2_serveur_alerte_roe2_puis_autorisation():
    p, ids = nouvelle()
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.lad = LigneArretDefinie(axe="q", valeur=9, sens_hostile=-1)
    connaitre(p, Camp.BLEU, "r1")                                # lot P0 : un tir exige une cible connue
    s, port = _serveur(p)
    try:
        c, f = _client(port, "bleu")
        o = {"unite_id": "b1", "type": "attaque", "cible_hex": ids[Axial(5, 0)]}
        _envoyer(c, [o])
        refus = json.loads(f.readline())
        assert refus["type"] == "ordres_refuses" and refus["en_attente"] and refus["refus"][0]["requiert_autorisation"]
        _envoyer(c, [dict(o, autorisation_commandement=True)])
        assert json.loads(f.readline())["type"] == "orders_ack"
        assert "b1" in p.ordres
    finally:
        s.arreter()


def test_m1_serveur_ne_resout_plus_apres_la_fin():
    p, _ = nouvelle()
    p.tour_max = 1
    s, _port = _serveur(p)
    try:
        for _ in range(3):
            s.forcer_resolution()
        assert p.tour == 2
    finally:
        s.arreter()


def test_serveur_rediffuse_les_actions_d_arbitrage():
    p, ids = nouvelle()
    s, port = _serveur(p)
    try:
        c, f = _client(port, "bleu")
        p.changer_posture_roe(PostureROE.ROE_3_FEU_LIBRE) if p.camp_roe else p._log(TypeEvt.SYSTEME, None, "action")
        s.diffuser_si_nouveau()
        assert json.loads(f.readline())["type"] == "perceived_state"
    finally:
        s.arreter()


# ------------------------------------------------------------------ IHM (C3, C4, M1, m5)
@pytest.fixture
def fenetre():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    from wargame.config import OUTPUT_DIR
    if not (OUTPUT_DIR / "carte_wargame.gpkg").exists():
        pytest.skip("carte absente")
    QApplication.instance() or QApplication([])
    from wargame.ui import main_window as mw
    from wargame.ui.cible_dialog import SubsystemTargetDialog
    pre = (QMessageBox.question, QMessageBox.warning, SubsystemTargetDialog.demander)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    SubsystemTargetDialog.demander = staticmethod(lambda *a, **k: (True, None))
    w = mw.MainWindow()
    w.open_scenario(APP / "scenarios" / "bouclier_anp2025.json")
    yield w
    w.close()
    QMessageBox.question, QMessageBox.warning, SubsystemTargetDialog.demander = pre


def _vue_bleu(w):
    w.dock_partie.vue.setCurrentIndex(next(i for i in range(w.dock_partie.vue.count())
                                           if w.dock_partie.vue.itemData(i) == "blue"))


def test_c3_analyse_pre_tir_ne_perce_pas_le_brouillard(fenetre):
    w, p = fenetre, fenetre.partie
    _vue_bleu(w)
    bleu = p.vivantes(Camp.BLEU)[0]
    rouge = next(u for u in p.vivantes(Camp.ROUGE) if u.id not in p.percu[Camp.BLEU].contacts)
    w._choisir_unite(bleu.id)
    w._on_right(rouge.hex_id, True)
    from PySide6.QtWidgets import QLabel
    assert rouge.nom not in " ".join(l.text() for l in w.aide.findChildren(QLabel))


def test_c3_tir_combine_sur_unite_non_detectee(fenetre):
    w, p = fenetre, fenetre.partie
    _vue_bleu(w)
    bleus = p.vivantes(Camp.BLEU)[:2]
    rouge = next(u for u in p.vivantes(Camp.ROUGE) if u.id not in p.percu[Camp.BLEU].contacts)
    w._selection_combinee = [b.id for b in bleus]
    w._on_right(rouge.hex_id, True)
    assert [b.stats["Munitions"] for b in bleus] == [100, 100]


def test_c4_fenetre_arbitre_reseau(fenetre):
    from wargame.reseau.serveur import ServeurArbitre
    w = fenetre
    s = ServeurArbitre(w.partie, "127.0.0.1", 0, tls=TLS_SERVEUR)
    w.serveur = s
    port = s.demarrer()
    try:
        c, f = _client(port, "bleu")
        w._phase()                                              # Espace = forcer la résolution, diffusée
        assert json.loads(f.readline())["tour"] == 2
        w.open_scenario(APP / "scenarios" / "bouclier_anp2025.json")
        assert s.partie is w.partie
    finally:
        w.serveur = None
        s.arreter()


def test_m1_sauvegarde_rechargeable(fenetre, tmp_path):
    from wargame.scenario import Scenario
    w, p = fenetre, fenetre.partie
    p.jouer_tour()
    n = len(p.vivantes())
    w.sauvegarder_scenario(tmp_path / "s.json")
    sc = Scenario.load(tmp_path / "s.json")
    assert len(sc.units) == n
    assert sc.doctrine.get("lad") and sc.orbat and sc.evenements and sc.objectifs_pedagogiques
    assert sum(1 for u in sc.units if u.get("materiel")) > 0
    assert w.open_scenario(tmp_path / "s.json") == n


def test_m5_scenario_vide_signale(fenetre):
    from PySide6.QtWidgets import QMessageBox
    vus = []
    QMessageBox.warning = staticmethod(lambda *a, **k: vus.append(a) or QMessageBox.Ok)
    assert fenetre.open_scenario(APP / "scenarios" / "demo_scenario.json") == 0
    assert vus
