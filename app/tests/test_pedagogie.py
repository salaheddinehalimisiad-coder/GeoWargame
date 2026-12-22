"""Objectifs pédagogiques et analyse des écarts (CdC § 14, § 15)."""
import os
from pathlib import Path

import pytest

from tests.test_partie import connaitre, nouvelle
from wargame.moteur.pedagogie import (INDICATEURS, ObjectifPedagogique, analyser_ecarts, charger_objectifs,
                                      taux_atteinte)
from wargame.moteur.partie import Ordre
from wargame.moteur.roe import PostureROE, ViolationROE
from wargame.moteur.unites import Camp
from wargame.sig.hexgrid import Axial


def _mesure(p, indicateur, camp="blue"):
    return INDICATEURS[indicateur][2](p, camp)


def test_indicateurs_mesures_sur_les_traces():
    p, ids = nouvelle()
    assert _mesure(p, "tentatives_violation_roe") == 0
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_1_SURVEILLANCE
    with pytest.raises(ViolationROE):
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    assert _mesure(p, "tentatives_violation_roe") == 1
    p.posture_roe = PostureROE.ROE_3_FEU_LIBRE
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    assert _mesure(p, "decisions_analysees_pct") == 0.0
    p.journaliser_decision(Camp.BLEU, "B1 — Option Alpha", unite="b1", duree_reflexion_s=42.0)
    assert _mesure(p, "decisions_analysees_pct") == 100.0
    assert _mesure(p, "delai_decision_moyen_s") == 42.0
    # lot P0 (#25) : un dépassement est attribué au camp en retard ; celui d'un autre camp ne compte pas
    p._log(p.journal.evenements[0].type, Camp.BLEU, "Délai de décision dépassé", delai_depasse=True)
    p._log(p.journal.evenements[0].type, Camp.ROUGE, "Délai de décision dépassé", delai_depasse=True)
    assert _mesure(p, "delais_depasses") == 1
    assert _mesure(p, "objectif_tenu") == 0
    p.unites["b1"].hex_id = ids[Axial(3, 0)]
    assert _mesure(p, "objectif_tenu") == 1
    p.unites["b1"].stats["Santé"] = 0
    assert _mesure(p, "pertes_amies") == 1 and _mesure(p, "potentiel_final_pct") == 0.0
    assert 0 <= _mesure(p, "cda_moyenne") <= 100


def test_analyse_des_ecarts():
    p, ids = nouvelle()
    objs = charger_objectifs([
        {"id": "roe", "intitule": "ROE", "indicateur": "tentatives_violation_roe", "comparateur": "<=", "seuil": 0},
        {"id": "pot", "intitule": "Potentiel", "indicateur": "potentiel_final_pct", "comparateur": ">=", "seuil": 70},
        {"id": "obj", "intitule": "Objectif", "indicateur": "objectif_tenu", "comparateur": ">=", "seuil": 1}])
    p.unites["b1"].stats["Santé"] = 50
    res = {r["id"]: r for r in analyser_ecarts(p, objs)}
    assert res["roe"]["atteint"] and res["roe"]["ecart"] == 0
    assert not res["pot"]["atteint"] and res["pot"]["valeur"] == 50.0 and res["pot"]["ecart"] == -20.0
    assert not res["obj"]["atteint"] and res["obj"]["ecart"] == -1.0
    # phase 1 : pendant la partie, aucun résultat n'est définitif (fin d'exercice, cumul non encore dépassé)
    assert all(r["provisoire"] for r in res.values())
    assert taux_atteinte(list(res.values())) == 0.0
    assert res["pot"]["definition"].startswith("Potentiel de combat restant")
    # en fin de partie, les mêmes mesures deviennent définitives : 1 objectif sur 3 atteint
    p.force_terminee = True
    res = {r["id"]: r for r in analyser_ecarts(p, objs)}
    assert not any(r["provisoire"] for r in res.values())
    assert taux_atteinte(list(res.values())) == pytest.approx(33.3)


def test_objectif_invalide():
    with pytest.raises(ValueError):
        ObjectifPedagogique.depuis_dict({"id": "x", "intitule": "x", "indicateur": "moral_des_troupes", "seuil": 1})
    with pytest.raises(ValueError):
        ObjectifPedagogique.depuis_dict({"id": "x", "intitule": "x", "indicateur": "pertes_amies",
                                         "comparateur": "<>", "seuil": 1})


def test_objectifs_bouclier_declares_a_valider():
    from wargame.scenario import Scenario
    sc = Scenario.load(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    objs = charger_objectifs(sc.objectifs_pedagogiques)
    assert len(objs) >= 5 and all("à valider" in o.statut for o in objs)
    assert {o.indicateur for o in objs} <= set(INDICATEURS)


def test_rex_contient_l_analyse_des_ecarts(tmp_path):
    from wargame.moteur.rapport_rex import generer_rapport_rex
    p, _ = nouvelle()
    p.objectifs_pedagogiques = charger_objectifs([{"id": "roe", "intitule": "Respecter les ROE",
                                                   "indicateur": "tentatives_violation_roe", "seuil": 0}])
    p.jouer_tour()
    txt = generer_rapport_rex(p, tmp_path / "rex.html").read_text(encoding="utf-8")
    assert "Analyse des écarts par rapport aux objectifs pédagogiques" in txt
    assert "Respecter les ROE" in txt and "en cours d'évaluation" in txt      # partie non terminée : provisoire
    p.force_terminee = True
    txt = generer_rapport_rex(p, tmp_path / "rex.html").read_text(encoding="utf-8")
    assert "Objectifs atteints définitivement : <b>100 %</b>" in txt


def test_ihm_page_rapports_objectifs():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from wargame.config import OUTPUT_DIR
    if not (OUTPUT_DIR / "carte_wargame.gpkg").exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.open_scenario(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    w.naviguer("rapports")
    assert w.table_peda.rowCount() >= 5
    assert "atteints" in w.carte_peda.titre.text()
    w.dock_partie.vue.setCurrentIndex(2)                 # vue Rouge : aucun objectif du camp Bleu
    w.naviguer("rapports")
    assert w.table_peda.rowCount() == 0
    w.close()


def test_alerte_roe2_autorisee_n_est_pas_une_violation():
    """Régression (test de bout en bout) : alerte ROE 2 + autorisation du Commandement = procédure correcte."""
    from wargame.moteur.roe import LigneArretDefinie
    p, ids = nouvelle()
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.lad = LigneArretDefinie(axe="q", valeur=3, sens_hostile=+1)
    with pytest.raises(ViolationROE):
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))            # alerte : cible non identifiée
    connaitre(p, Camp.BLEU, "r1")                    # lot P0 : contact établi (la LAD reste non franchie)
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)], autorisation_commandement=True))
    assert _mesure(p, "tentatives_violation_roe") == 0
    with pytest.raises(ViolationROE):                                      # nouvelle alerte, sans autorisation
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(4, 0)]))
    assert _mesure(p, "tentatives_violation_roe") == 1
