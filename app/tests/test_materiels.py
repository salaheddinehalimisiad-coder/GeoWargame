"""Matériels réels : catalogue sourcé et conversion des grandeurs physiques dans le moteur."""
import json
from pathlib import Path

import pytest

from tests.test_partie import connaitre, nouvelle
from wargame.moteur.aide_decision import evaluer_prediction_combat
from wargame.moteur.journal import TypeEvt
from wargame.moteur.materiels import (CATALOGUE_DEFAUT, CHAMPS_NUMERIQUES, appliquer_materiel, capacites_moteur,
                                      charger_catalogue, pas_km_de_graphe)
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp, Mobilite, Unite
from wargame.moteur.visibilite import Contact, capteur_de, est_brouille
from wargame.sig.hexgrid import Axial

CAT = charger_catalogue()


def test_chaque_valeur_est_sourcee():
    """Aucune valeur sans source : tout champ renseigné figure dans les champs d'au moins une source."""
    brut = json.loads(Path(CATALOGUE_DEFAUT).read_text(encoding="utf-8"))["materiels"]
    for nom, m in brut.items():
        sources = m["sources"]
        assert sources, nom
        couverts = {c for s in sources for c in s["champs"]}
        for s in sources:
            assert s["url"].startswith("https://") and s["ref"], (nom, s)
        for champ in CHAMPS_NUMERIQUES + ("mobilite",):
            if m.get(champ) is not None:
                assert champ in couverts, f"{nom}.{champ} sans source"


def test_materiels_anp_presents():
    for nom in ("T-90SA", "BMP-2M Berezhok", "BTR-80", "PLZ-45", "BM-30 Smerch", "Pantsir-S1", "CH-4B", "Krasukha-4"):
        assert "ANP" in CAT[nom].utilisateurs, nom


def test_conversions_documentees():
    t90 = capacites_moteur(CAT["T-90SA"], Mobilite.CHENILLES, pas_km=5.0, minutes_par_tour=30)
    assert t90["portee_tir"] == 1                         # 6 km / 5 km
    assert t90["points_mouvement"] == 9.0                 # 60 km/h × 0,5 h / 5 km × 1,5 (route plate chenillé)
    assert t90["conso_pct_cellule"] == round(100 * 5 / 550, 3)
    smerch = capacites_moteur(CAT["BM-30 Smerch"], Mobilite.ROUES, 5.0, 30)
    assert smerch["portee_tir"] == 14 and smerch["portee_tir_min"] == 4     # 70 km / 20 km
    assert capacites_moteur(CAT["Tor-M2"], Mobilite.ROUES, 5.0, 30)["portee_tir"] == 0
    assert capacites_moteur(CAT["CH-4B"], Mobilite.ROUES, 5.0, 30)["endurance_tours"] == 80   # 40 h
    assert capacites_moteur(CAT["Pantsir-S1"], Mobilite.ROUES, 5.0, 30)["portee_capteur"] == 6  # 32 km
    k4 = capacites_moteur(CAT["Krasukha-4"], Mobilite.ROUES, 5.0, 30)
    assert k4["brouillage"] == 30 and k4["cibles_brouillage"] == ["radar", "uav"]
    # champs non sourcés : aucune capacité inventée
    assert "points_mouvement" not in capacites_moteur(CAT["Pantsir-S1"], Mobilite.ROUES, 5.0, 30)
    assert "portee_tir" not in capacites_moteur(CAT["BTR-80"], Mobilite.ROUES, 5.0, 30)


def test_vitesse_routiere_respectee():
    """Sur route plate, le chenillé parcourt exactement sa vitesse publiée pendant un tour."""
    from wargame.moteur.unites import PROFILS
    cap = capacites_moteur(CAT["T-90SA"], Mobilite.CHENILLES, 5.0, 30)
    cellules = cap["points_mouvement"] / (2.0 * PROFILS[Mobilite.CHENILLES].bonus_route)
    assert cellules * 5.0 == pytest.approx(60 * 0.5)


def _avec(p, uid, nom):
    appliquer_materiel(p.unites[uid], CAT[nom], pas_km_de_graphe(p.graphe), p.minutes_par_tour)
    return p.unites[uid]


def test_mobilite_sourcee():
    from wargame.moteur.unites import Mobilite
    p, _ = nouvelle()
    smerch = p.unites["b1"]
    smerch.type = "artillery"                                 # type artillerie : chenillé par défaut
    _avec(p, "b1", "BM-30 Smerch")
    assert smerch.mobilite == Mobilite.ROUES                  # source : 8×8 à roues
    assert smerch.points_mouvement == round(60 * 0.5 / pas_km_de_graphe(p.graphe) * 2.0 * 0.55, 2)
    assert CAT["BMP-3"].mobilite is None                      # non explicitement sourcé : valeur par type


def test_portee_minimale_smerch():
    p, ids = nouvelle()
    smerch = p.unites["b1"]
    smerch.type = "artillery"
    _avec(p, "b1", "BM-30 Smerch")
    smerch.capacites["portee_tir_min"] = 6                # grille de test : forcer la cible « trop proche »
    p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", ids[Axial(5, 0)], 1, 0)
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    p.jouer_tour()
    assert any("trop proche" in e.message for e in p.journal.evenements if e.type == TypeEvt.ENGAGEMENT)


def test_tor_sans_tir_sol_sol():
    p, ids = nouvelle()
    tor = p.unites["r1"]
    tor.type = "defense"
    _avec(p, "r1", "Tor-M2")
    tor.hex_id = ids[Axial(1, 0)]
    pred = evaluer_prediction_combat(tor, p.unites["b1"], {}, p.terrain)
    assert not pred.faisable and "aucune capacité de tir sol-sol" in pred.contraintes
    sante = p.unites["b1"].stats["Santé"]
    connaitre(p, Camp.ROUGE, "b1")                                    # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("r1", "attaque", p.unites["b1"].hex_id))
    p.jouer_tour()
    assert p.unites["b1"].stats["Santé"] == sante


def test_consommation_selon_autonomie():
    p, ids = nouvelle()
    t90 = _avec(p, "b1", "T-90SA")
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(1, 0)]))
    p.jouer_tour()
    pas = pas_km_de_graphe(p.graphe)
    attendu = 100 * pas / 550 * (1 / 0.8)                 # 1 cellule plate hors route
    assert 100 - t90.stats["Carburant"] == pytest.approx(round(attendu, 1), abs=0.11)


def test_endurance_drone_et_ravitaillement():
    p, ids = nouvelle()
    ch4 = p.unites["b1"]
    ch4.type = "air"
    _avec(p, "b1", "CH-4B")
    assert ch4.stats["Endurance"] == ch4.endurance_max == int(40 * 60 // p.minutes_par_tour)
    p.jouer_tour()
    assert ch4.stats["Endurance"] == ch4.endurance_max - 1


def test_brouillage_cible_les_radars_seulement():
    p, ids = nouvelle()
    k4 = p.unites["b1"]
    k4.type = "ew"
    _avec(p, "b1", "Krasukha-4")
    radar = Unite("rr", "Radar FH", Camp.ROUGE, "defense", ids[Axial(5, 0)])
    fantassin = p.unites["r1"]
    assert est_brouille(radar, [k4], p.terrain)            # radar sol-air : brouillé
    assert not est_brouille(fantassin, [k4], p.terrain)    # observation optique : non affectée


def test_capteur_pantsir():
    p, ids = nouvelle()
    pantsir = p.unites["b1"]
    pantsir.type = "defense"
    _avec(p, "b1", "Pantsir-S1")
    assert capteur_de(pantsir).portee_cellules == pantsir.capacites["portee_capteur"]


def test_scenario_bouclier_dote_ses_unites():
    from wargame.scenario import Scenario
    sc = Scenario.load(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    bleus = [u for u in sc.units if u["side"] == "blue"]
    assert all(u["materiel"] in CAT for u in bleus)
    sans = [u["name"] for u in sc.units if not u.get("materiel")]
    assert sans == ["FH Drone 1", "FH Drone 2"]             # Lancet : aucune donnée publique consultée
    for u in sc.units:
        if u.get("materiel"):
            assert CAT[u["materiel"]].type == u["type"], u["name"]
