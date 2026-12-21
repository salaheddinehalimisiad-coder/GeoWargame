"""Lot P0 — brouillard de guerre (FOW) côté réseau, SIAD réseau, chrono et lancement.

Anomalies couvertes : A2 (menace vide côté clients), A3a (identifiant et type réels des contacts),
A3b (journal confidentiel diffusé aux deux camps), A3c (message ROE révélant une unité cachée),
A3d (nom réel de la cible dans le journal de l'attaquant), #1 (aperçu d'attaque web), #2 (client Qt),
T1 (chrono réseau), A6 (`--scenario`), #3 (script e2e exécuté à l'import)."""
import importlib.util
import json
import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from tests.outils_p0 import ClientHttp, HorlogeFactice, attendre, comptes_de_test
from tests.test_partie import connaitre, nouvelle
from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.evenements import charger_evenements
from wargame.moteur.menace import carte_menace_estimee, pistes_depuis_unites_message, pistes_du_camp
from wargame.moteur.partie import Ordre
from wargame.moteur.roe import LigneArretDefinie, PostureROE, ViolationROE
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.reseau.protocole import etat_percu_vers_message
from wargame.reseau.serveur import ServeurArbitre
from wargame.sig.hexgrid import Axial
from tests.outils_p0 import tls_de_test

TLS_SERVEUR, TLS_CLIENT, _ = tls_de_test()

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"


def _app():
    return QApplication.instance() or QApplication([])


def _avec_contact(precision=0, confiance=90.0):
    p, ids = nouvelle(1)
    r1 = p.unites["r1"]
    p.percu[Camp.BLEU].contacts = {"r1": Contact("r1", r1.hex_id, p.tour, precision, source="b1", confiance=confiance)}
    return p, ids


# ---------------------------------------------------------------- A2 : menace côté clients réseau
def test_a2_menace_reseau_non_nulle_et_egale_au_solo_a_perception_identique():
    p, ids = _avec_contact()
    msg = etat_percu_vers_message(p, Camp.BLEU, 0)
    m_reseau = carte_menace_estimee(pistes_depuis_unites_message(msg["unites"], "blue"), p.graphe)
    m_solo = carte_menace_estimee(pistes_du_camp(p, Camp.BLEU), p.graphe)
    assert sum(m_reseau.values()) > 0
    assert m_reseau == m_solo


def test_a2_menace_independante_de_la_verite_terrain():
    p, ids = _avec_contact()
    avant = carte_menace_estimee(pistes_depuis_unites_message(etat_percu_vers_message(p, Camp.BLEU, 0)["unites"],
                                                              "blue"), p.graphe)
    r1 = p.unites["r1"]
    r1.hex_id = ids[Axial(5, 5)]                                         # déplacement réel, sans nouvelle observation
    r1.stats["Santé"] = 5
    r1.stats["Munitions"] = 0
    apres = carte_menace_estimee(pistes_depuis_unites_message(etat_percu_vers_message(p, Camp.BLEU, 0)["unites"],
                                                              "blue"), p.graphe)
    assert avant == apres
    assert carte_menace_estimee(pistes_du_camp(p, Camp.BLEU), p.graphe) == avant


def test_a2_options_alpha_bravo_voient_la_menace_cote_client():
    from wargame.moteur.aide_decision import evaluer_options_deplacement
    p, ids = _avec_contact()
    msg = etat_percu_vers_message(p, Camp.BLEU, 0)
    menace = carte_menace_estimee(pistes_depuis_unites_message(msg["unites"], "blue"), p.graphe)
    analyse = evaluer_options_deplacement(p.unites["b1"], ids[Axial(4, 0)], p.graphe, menace)
    assert analyse.alpha.exposition > 0


# ---------------------------------------------------------------- A3a : pistes pseudonymes
def test_a3a_contact_pseudonyme_stable_et_type_selon_precision():
    p, _ = _avec_contact(precision=1, confiance=60.0)
    m1 = etat_percu_vers_message(p, Camp.BLEU, 0)
    m2 = etat_percu_vers_message(p, Camp.BLEU, 0)
    cont = [u for u in m1["unites"] if u.get("contact")][0]
    assert cont["id"] != "r1" and cont["type"] == "inconnu"
    assert cont["id"] == [u for u in m2["unites"] if u.get("contact")][0]["id"]
    assert m1["contacts"][0]["unite_id"] == cont["id"]
    assert '"r1"' not in json.dumps({"u": m1["unites"], "c": m1["contacts"]})
    p.percu[Camp.BLEU].contacts["r1"].precision_cellules = 0
    precis = [u for u in etat_percu_vers_message(p, Camp.BLEU, 0)["unites"] if u.get("contact")][0]
    assert precis["type"] == "infantry" and precis["id"] == cont["id"]


# ---------------------------------------------------------------- A3b : visibilité du journal
def test_a3b_evenements_confidentiels_non_diffuses_a_l_adversaire():
    p, _ = nouvelle(1)
    p.evenements_scenario = charger_evenements([
        {"id": "secret", "nom": "Incursion secrète", "declencheur": {"manuel": True},
         "effets": [{"message": "Alerte réservée au Bleu", "camp": "blue"}]},
        {"id": "pub", "nom": "Communiqué public", "visibilite": "public", "declencheur": {"manuel": True},
         "effets": [{"message": "Message pour tous"}]},
    ])
    p.declencher_evenement("secret")
    p.declencher_evenement("pub")
    rouge = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.ROUGE, 0)["journal"])
    bleu = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.BLEU, 0)["journal"])
    assert "Incursion secrète" not in rouge and "Alerte réservée au Bleu" not in rouge
    assert "Début de partie" not in rouge and "unités" not in rouge     # effectif total : réservé à l'Arbitre
    assert "Alerte réservée au Bleu" in bleu and "Incursion secrète" not in bleu
    assert "Communiqué public" in rouge and "Message pour tous" in rouge and "Message pour tous" in bleu


# ---------------------------------------------------------------- A3c : message ROE neutre
def _partie_roe2():
    p, ids = nouvelle(1)
    p.camp_roe = Camp.BLEU
    p.posture_roe = PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.lad = LigneArretDefinie(axe="q", valeur=1, sens_hostile=1)
    p.unites["r1"].hex_id = ids[Axial(2, 0)]                             # unité rouge NON détectée
    p.percu[Camp.BLEU].contacts = {}
    return p, ids


def test_a3c_message_roe_identique_cellule_vide_ou_unite_cachee():
    p, ids = _partie_roe2()
    msgs = {}
    for lib, hx in (("cachee", ids[Axial(2, 0)]), ("vide", ids[Axial(1, 1)])):
        with pytest.raises(ViolationROE) as exc:
            p.donner_ordre(Ordre("b1", "attaque", hx))
        msgs[lib] = exc.value.evaluation
    assert msgs["cachee"].message_joueur == msgs["vide"].message_joueur
    # phase 2 (P1-1) : l'évaluation d'un ordre ne lit que les pistes du camp ; statut ET explication sont donc
    # identiques, que la cellule soit vide ou occupée par une unité non détectée (aucune issue révélatrice)
    assert msgs["cachee"].statut == msgs["vide"].statut
    assert msgs["cachee"].message == msgs["vide"].message


def test_a3c_reponse_reseau_et_journal_du_joueur_sans_detail_revelateur():
    p, ids = _partie_roe2()
    s = ServeurArbitre(p, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    envoyes = []
    s._envoyer = lambda camp, msg: envoyes.append(msg)
    for hx in (ids[Axial(2, 0)], ids[Axial(1, 1)]):
        s._recevoir_ordres(Camp.BLEU, [{"unite_id": "b1", "type": "attaque", "cible_hex": hx}])
    refus = [m["refus"][0]["message"] for m in envoyes if m["type"] == "ordres_refuses"]
    assert len(refus) == 2 and refus[0] == refus[1]
    journal_bleu = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.BLEU, 0)["journal"])
    assert "aucune cible identifiée" not in journal_bleu and "n'a pas franchi" not in journal_bleu


# ---------------------------------------------------------------- A3d : journal de combat de l'attaquant
def test_a3d_journal_de_l_attaquant_sans_nom_reel_de_la_cible():
    p, ids = nouvelle(1)
    p.unites["r1"].hex_id = ids[Axial(1, 0)]
    connaitre(p, Camp.BLEU, "r1")                                # le tireur connaît sa cible (piste)
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)]))
    p.jouer_tour()
    bleu = " | ".join(e["message"] for e in etat_percu_vers_message(p, Camp.BLEU, 0)["journal"])
    assert "attaque" in bleu or "engage" in bleu
    assert "Bataillon rouge" not in bleu
    assert any("Bataillon rouge" in e.message for e in p.journal.evenements)   # vue Arbitre : détail conservé


# ---------------------------------------------------------------- #1 : aperçu d'attaque web
def test_1_apercu_attaque_web_repond_avec_faisabilite(tmp_path):
    from wargame.reseau.web_joueur import ServeurWebJoueur
    g, mdps = comptes_de_test(tmp_path)
    s = ServeurArbitre(None, host="127.0.0.1", port=0, comptes=g, tls=TLS_SERVEUR)
    s.demarrer()
    w = ServeurWebJoueur(s, carte_path=tmp_path / "absente.gpkg", host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    p, ids = _avec_contact()
    w._graphe_cache, w._carte_cache = p.graphe, {"bounds": [0, 0, 1, 1], "cells": []}
    http = ClientHttp(w.demarrer())
    try:
        jetons = {}
        for ident in ("joueur1", "joueur2"):
            code, r = http.post("/api/login", {"identifiant": ident, "mot_de_passe": mdps[ident]})
            jetons[ident] = r["token"]
        pcs = {x["identifiant"]: x["client_id"] for x in s.lobby_clients()}
        s.assigner_camp(pcs["joueur1"], Camp.BLEU)
        s.assigner_camp(pcs["joueur2"], Camp.ROUGE)
        s.lancer_combat(p, "Apercu")
        assert attendre(lambda: http.get("/api/poll?since=0", jeton=jetons["joueur1"])[1]["events"])
        code, r = http.post("/api/preview_attack", {"unite_id": "b1", "cible_hex": p.unites["r1"].hex_id},
                            jeton=jetons["joueur1"])
        assert code == 200 and r["ok"] and r["cible"] is not None, r
        pred = r["prediction"]
        assert pred["pertes_def_min"] <= pred["pertes_def_max"]
        assert set(r["faisabilite"]) >= {"a_portee", "ligne_de_vue", "distance", "portee"}
        assert r["cible"]["id"] != "r1"
    finally:
        w.arreter()
        s.arreter()


# ---------------------------------------------------------------- #2 : client Qt constructible
@pytest.mark.skipif(not CARTE.exists(), reason="carte absente")
def test_2_client_window_se_construit_et_relie_l_aide_a_la_decision():
    from wargame.ui.client_window import ClientWindow
    _app()

    class FauxClient:
        camp, connecte, host, port, role, jeton, dernier_etat = "blue", True, "127.0.0.1", 1, "bleu", None, None
        sur_etat = sur_message = sur_deconnexion = None

        def fermer(self):
            pass

    w = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=FauxClient())
    w.aide.itineraireApplique.emit("alpha")                             # sans analyse en cours : aucune erreur
    w.close()


# ---------------------------------------------------------------- T1 : chrono de décision en réseau
def test_t1_delai_transmis_dans_l_etat_percu():
    p, _ = nouvelle(1)
    s = ServeurArbitre(p, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    s.fournisseur_delai = lambda: (12.0, 30.0)
    s._clients[Camp.BLEU] = None
    envoyes = []
    s._envoyer = lambda camp, msg: envoyes.append(msg)
    s._envoyer_etat(Camp.BLEU)
    assert envoyes[-1]["delai_restant_s"] == 12.0 and envoyes[-1]["delai_decision_s"] == 30.0


@pytest.mark.skipif(not CARTE.exists(), reason="carte absente")
def test_t1_chrono_relance_apres_chaque_resolution_reseau():
    from wargame.moteur.temps import MinuteurDecision
    from wargame.ui.main_window import MainWindow
    _app()
    w = MainWindow(CARTE)
    w.open_scenario(APP_DIR / "scenarios" / "bouclier_anp2025.json")
    w.serveur = ServeurArbitre(w.partie, host="127.0.0.1", port=0, tls=TLS_SERVEUR)
    h = HorlogeFactice()
    w.minuteur = MinuteurDecision(30.0, horloge=h)
    w.minuteur.demarrer()
    h.avancer(40)
    assert w.minuteur.expire()
    w._phase()                                                           # l'Arbitre force la résolution
    assert w.partie.tour == 2 and w.minuteur.restant() == 30.0
    h.avancer(40)
    w.serveur.forcer_resolution()                                       # résolution déclenchée par les postes
    w._sur_tour_resolu_reseau()
    assert w.partie.tour == 3 and w.minuteur.restant() == 30.0
    w.close()


# ---------------------------------------------------------------- A6 : --scenario
def test_a6_scenario_sans_role_ouvre_le_mode_solo(monkeypatch):
    import main
    app = _app()
    appels = []
    monkeypatch.setattr(main, "QApplication", lambda *_a, **_k: app)
    monkeypatch.setattr(main, "_lancer_solo", lambda a, carte, sc: appels.append(("solo", sc)) or 0)
    monkeypatch.setattr(main, "_lancer_avec_login", lambda a, carte, h, p: appels.append(("login", None)) or 0)
    monkeypatch.setattr("sys.argv", ["main.py", "--scenario", "scenarios/bouclier_anp2025.json"])
    main.main()
    monkeypatch.setattr("sys.argv", ["main.py"])
    main.main()
    assert appels[0] == ("solo", Path("scenarios/bouclier_anp2025.json"))
    assert appels[1] == ("login", None)


# ---------------------------------------------------------------- #3 : script e2e importable sans effet
def test_3_script_bout_en_bout_importable_sans_execution():
    chemin = APP_DIR / "scripts" / "test_bout_en_bout.py"
    spec = importlib.util.spec_from_file_location("script_e2e_sonde", chemin)
    mod = importlib.util.module_from_spec(spec)
    t0 = time.time()
    spec.loader.exec_module(mod)                                         # ne doit ni piloter l'IHM ni appeler sys.exit
    assert callable(getattr(mod, "main", None))
    assert time.time() - t0 < 10
