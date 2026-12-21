"""Règles d'engagement (ROE) de la doctrine ANP : blocage, LAD/IFF, feu libre, impact sur le SIAD."""
import json
import os

import pytest

from tests.test_partie import connaitre, nouvelle
from wargame.moteur.aide_decision import evaluer_prediction_combat
from wargame.moteur.journal import TypeEvt
from wargame.moteur.partie import Ordre
from wargame.moteur.roe import (ALERTE_LAD, AUTORISE, RESTRICTION_ROE_1, LigneArretDefinie, PostureROE,
                                ViolationROE, confiance_iff, evaluer_roe)
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.sig.hexgrid import Axial

# Grille de test : bleu en (0,0), rouge en (5,0). LAD sur q = 3 ; territoire hostile côté q > 3.
LAD = LigneArretDefinie(axe="q", valeur=3, sens_hostile=+1)


def doctrine(posture, lad=LAD):
    p, ids = nouvelle()
    p.camp_roe, p.posture_roe, p.lad = Camp.BLEU, posture, lad
    return p, ids


def identifier(p, uid="r1", precision=0, age=0):
    u = p.unites[uid]
    p.percu[Camp.BLEU].contacts[uid] = Contact(uid, u.hex_id, p.tour - age, precision)


def coup_de_feu_rouge(p):
    """Le rouge ouvre le feu sur le blindé bleu (événement d'engagement au tour courant)."""
    p._log(TypeEvt.ENGAGEMENT, Camp.ROUGE, "R1 ouvre le feu", attaquant="r1", defenseur="b1", pertes_def=5)


# ------------------------------------------------------------------ défauts
def test_posture_par_defaut_et_scenario_sans_doctrine():
    p, ids = nouvelle()
    assert p.posture_roe == PostureROE.ROE_2_RIPOSTE_GRADUEE
    assert p.camp_roe is None                                    # aucun camp soumis : moteur historique
    connaitre(p, Camp.BLEU, "r1")                                # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    assert p.ordres["b1"].type == "attaque"


def test_lad_geometrie():
    assert LAD.a_franchi(3, 0) and LAD.a_franchi(1, 2)            # sur la ligne / côté ami
    assert not LAD.a_franchi(4, 0)                                # côté hostile
    lad_r = LigneArretDefinie(axe="r", valeur=19, sens_hostile=-1)
    assert lad_r.a_franchi(0, 22) and not lad_r.a_franchi(0, 15)
    assert LigneArretDefinie.depuis_dict({"axe": "s", "valeur": -2}).coord(1, 1) == -2
    assert LigneArretDefinie.depuis_dict(None) is None


def test_confiance_iff():
    p, _ = doctrine(PostureROE.ROE_2_RIPOSTE_GRADUEE)
    assert confiance_iff(p, Camp.BLEU, p.unites["r1"]) == 0.0
    identifier(p, precision=0)
    assert confiance_iff(p, Camp.BLEU, p.unites["r1"]) == 95.0
    identifier(p, precision=1)
    assert confiance_iff(p, Camp.BLEU, p.unites["r1"]) == 70.0
    identifier(p, precision=0, age=2)
    assert confiance_iff(p, Camp.BLEU, p.unites["r1"]) == 75.0


# ------------------------------------------------------------------ ROE 1
def test_roe1_bloque_le_tir_offensif():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    identifier(p)
    with pytest.raises(ViolationROE) as exc:
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    assert "Violation ROE 1 : Tir offensif non autorisé" in str(exc.value)
    assert exc.value.evaluation.statut == RESTRICTION_ROE_1
    assert "b1" not in p.ordres
    assert any("refusé" in e.message for e in p.journal.evenements)     # tracé pour le REX
    # même une autorisation du commandement ne lève pas une interdiction ROE 1
    with pytest.raises(ViolationROE):
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)], autorisation_commandement=True))


def test_roe1_autorise_la_legitime_defense():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    coup_de_feu_rouge(p)
    # phase 2 (P1-1) : la légitime défense s'apprécie sur la PISTE que le camp situe sur la cellule ;
    # sans piste, aucune cible n'est identifiée (et le tir serait de toute façon impossible, lot P0)
    assert evaluer_roe(p, p.unites["b1"], ids[Axial(5, 0)]).statut == RESTRICTION_ROE_1
    connaitre(p, Camp.BLEU, "r1")
    ev = evaluer_roe(p, p.unites["b1"], ids[Axial(5, 0)])
    assert ev.statut == AUTORISE and ev.legitime_defense
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    assert p.ordres["b1"].type == "attaque"


def test_roe1_legitime_defense_expire_apres_un_tour():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    coup_de_feu_rouge(p)
    p.tour += 2
    assert evaluer_roe(p, p.unites["b1"], ids[Axial(5, 0)]).statut == RESTRICTION_ROE_1


def test_roe_ne_contraint_pas_le_camp_adverse():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    connaitre(p, Camp.ROUGE, "b1")                                # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("r1", "attaque", ids[Axial(0, 0)]))       # le camp rouge n'est pas soumis
    assert "r1" in p.ordres


def test_mouvement_jamais_bloque():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    assert p.ordres["b1"].type == "mouvement"


# ------------------------------------------------------------------ ROE 2
def test_roe2_cible_hors_lad_exige_le_commandement():
    p, ids = doctrine(PostureROE.ROE_2_RIPOSTE_GRADUEE)
    identifier(p)                                               # IFF formelle, mais r1 en q=5 > LAD
    with pytest.raises(ViolationROE) as exc:
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    ev = exc.value.evaluation
    assert ev.statut == ALERTE_LAD and ev.requiert_autorisation and ev.lad_franchie is False
    assert "Commandement de Région Militaire" in ev.message
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)], autorisation_commandement=True))
    assert p.ordres["b1"].autorisation_commandement
    assert any("autorisé par le Commandement" in e.message for e in p.journal.evenements)


def test_roe2_franchissement_lad_et_iff_formelle():
    p, ids = doctrine(PostureROE.ROE_2_RIPOSTE_GRADUEE)
    p.unites["r1"].hex_id = ids[Axial(3, 0)]                     # la cible franchit la LAD
    identifier(p, precision=0)
    ev = evaluer_roe(p, p.unites["b1"], ids[Axial(3, 0)])
    assert ev.statut == AUTORISE and ev.lad_franchie and ev.confiance_iff >= 80
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(3, 0)]))
    assert p.ordres["b1"].type == "attaque"


def test_roe2_lad_franchie_mais_iff_insuffisante():
    p, ids = doctrine(PostureROE.ROE_2_RIPOSTE_GRADUEE)
    p.unites["r1"].hex_id = ids[Axial(2, 0)]
    identifier(p, precision=1)                                  # 70 % < 80 %
    ev = evaluer_roe(p, p.unites["b1"], ids[Axial(2, 0)])
    assert ev.statut == ALERTE_LAD and ev.lad_franchie
    assert any("IFF" in d for d in ev.details)


def test_roe2_cible_non_detectee_et_sans_lad():
    p, ids = doctrine(PostureROE.ROE_2_RIPOSTE_GRADUEE, lad=None)
    ev = evaluer_roe(p, p.unites["b1"], ids[Axial(5, 0)])
    assert ev.statut == ALERTE_LAD
    assert any("LAD" in d for d in ev.details) and any("IFF" in d for d in ev.details)


# ------------------------------------------------------------------ ROE 3
def test_roe3_engagement_direct():
    p, ids = doctrine(PostureROE.ROE_3_FEU_LIBRE)
    p.unites["b1"].hex_id = ids[Axial(4, 0)]                    # au contact, cible non identifiée (IFF)
    connaitre(p, Camp.BLEU, "r1", precision=1)                   # lot P0 : piste imprécise, mais connue
    p.percu[Camp.BLEU].contacts["r1"].hex_estime = ids[Axial(5, 0)]
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    sante = p.unites["r1"].stats["Santé"]
    p.jouer_tour()
    assert p.unites["r1"].stats["Santé"] < sante                 # le tir est bien résolu


def test_changement_de_posture_annule_les_tirs_non_conformes():
    p, ids = doctrine(PostureROE.ROE_3_FEU_LIBRE)
    connaitre(p, Camp.BLEU, "r1")                                # lot P0 : un tir exige une cible connue
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    p.changer_posture_roe(PostureROE.ROE_1_SURVEILLANCE)
    assert "b1" not in p.ordres
    assert any("Posture d'engagement" in e.message for e in p.journal.evenements)


def test_ia_renonce_aux_tirs_non_conformes():
    from wargame.moteur import ia
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    p.camp_roe = Camp.ROUGE                                     # rouge soumis à ROE 1
    p.unites["b1"].hex_id = ids[Axial(4, 0)]
    p.percu[Camp.ROUGE].contacts["b1"] = Contact("b1", ids[Axial(4, 0)], p.tour, 0)
    ordres = ia.planifier(p, Camp.ROUGE)                         # ne lève pas d'exception
    assert all(o.type != "attaque" for o in ordres)


# ------------------------------------------------------------------ SIAD
def test_prediction_integre_la_roe():
    p, ids = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    pred = evaluer_prediction_combat(p.unites["b1"], p.unites["r1"], partie=p)
    assert pred.statut_roe == RESTRICTION_ROE_1
    assert pred.recommandation.startswith("Déconseillé : risque de violation du cessez-le-feu / ROE 1")
    assert pred.rapport > 1.0                                    # l'analyse tactique reste disponible

    p.changer_posture_roe(PostureROE.ROE_2_RIPOSTE_GRADUEE)
    pred2 = evaluer_prediction_combat(p.unites["b1"], p.unites["r1"], partie=p)
    assert pred2.statut_roe == ALERTE_LAD and "Commandement de Région Militaire" in pred2.recommandation

    p.changer_posture_roe(PostureROE.ROE_3_FEU_LIBRE)
    pred3 = evaluer_prediction_combat(p.unites["b1"], p.unites["r1"], partie=p)
    assert pred3.statut_roe == AUTORISE and "ROE" not in pred3.recommandation
    assert pred3.en_dict()["posture_roe"] == "ROE_3_FEU_LIBRE"


def test_prediction_sans_partie_inchangee():
    p, _ = doctrine(PostureROE.ROE_1_SURVEILLANCE)
    pred = evaluer_prediction_combat(p.unites["b1"], p.unites["r1"], {})
    assert pred.statut_roe == AUTORISE and pred.posture_roe is None


# ------------------------------------------------------------------ scénario ANP
def test_scenario_bouclier_anp():
    from pathlib import Path

    from wargame.scenario import Scenario
    sc = Scenario.load(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    assert sc.doctrine["camp"] == "blue" and sc.doctrine["roe"] == "ROE_2_RIPOSTE_GRADUEE"
    lad = LigneArretDefinie.depuis_dict(sc.doctrine["lad"])
    assert lad.est_frontiere and lad.source["url"].startswith("https://")      # frontière réelle (OSM)
    assert set(lad.ligne) <= lad.territoire
    # l'ANP est déployée en territoire national, la Force hostile de l'autre côté de la frontière
    assert all(u["hexId"] in lad.territoire for u in sc.units if u["side"] == "blue")
    assert not any(u["hexId"] in lad.territoire for u in sc.units if u["side"] == "red")
    assert sc.objectives[0]["hexId"] in lad.territoire and "Maghnia" in sc.objectives[0]["description"]
    noms = " ".join(u["name"] for u in sc.units if u["side"] == "blue")
    for materiel in ("T-90SA", "BMP-2M Berezhok", "BTR-80", "PLZ-45", "BM-30 Smerch", "Pantsir-S1",
                     "CH-4B", "Krasukha-4"):
        assert materiel in noms
    assert len({u["hexId"] for u in sc.units}) == len(sc.units)   # aucune cellule partagée


def test_lad_frontiere_reelle():
    """LAD sur la frontière : franchie dès que la cible entre en territoire national."""
    p, ids = nouvelle()
    territoire = frozenset(ids[Axial(q, r)] for q in range(0, 3) for r in range(0, 6))   # q ≤ 2 : national
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.lad = LigneArretDefinie(territoire=territoire, ligne=tuple(ids[Axial(2, r)] for r in range(6)))
    identifier(p)
    assert p.lad.franchie_par(ids[Axial(5, 0)], p.graphe) is False
    assert evaluer_roe(p, p.unites["b1"], ids[Axial(5, 0)]).statut == ALERTE_LAD      # hors territoire
    p.unites["r1"].hex_id = ids[Axial(2, 0)]                                           # incursion
    identifier(p)
    assert evaluer_roe(p, p.unites["b1"], ids[Axial(2, 0)]).statut == AUTORISE
    assert p.lad.cellules(p.graphe) == list(p.lad.ligne)
    d = LigneArretDefinie.depuis_dict({"territoire": [1, 2], "ligne": [2]})
    assert d.est_frontiere and d.territoire == frozenset({1, 2})


# ------------------------------------------------------------------ IHM
def test_ihm_selecteur_roe_et_bandeau(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from tests.test_pipeline import P, _sources
    from wargame.sig import pipeline
    from wargame.ui.main_window import MainWindow
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "ROE", "turnLimit": 5, "doctrine": {"camp": "blue", "roe": "ROE_1_SURVEILLANCE"},
          "units": [{"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
                    {"hexId": int(ids[1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    assert w.partie.posture_roe == PostureROE.ROE_1_SURVEILLANCE
    assert w.roe_box.currentData() == PostureROE.ROE_1_SURVEILLANCE
    w._choisir_unite("blue0")
    w._on_right(int(ids[1]), True)                               # ROE 1 : refus, sans dialogue
    assert "blue0" not in w.partie.ordres
    assert "Violation ROE 1" in w.aide.bandeau_roe.text()
    w.roe_box.setCurrentIndex(2)                                 # ROE 3 en un clic
    assert w.partie.posture_roe == PostureROE.ROE_3_FEU_LIBRE
    connaitre(w.partie, Camp.BLEU, "red1")                       # lot P0 : un tir exige une cible connue
    w._on_right(int(ids[1]), True)
    assert w.partie.ordres["blue0"].type == "attaque"
    assert "Conforme ROE" in w.aide.bandeau_roe.text()
    w.close()
