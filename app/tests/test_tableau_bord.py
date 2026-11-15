"""Tableau de bord C4ISR : synthèses (brouillard de guerre respecté) et espaces de travail de l'IHM."""
import json
import os

import pytest

from tests.test_partie import nouvelle
from wargame.moteur import synthese
from wargame.moteur.partie import Ordre
from wargame.moteur.roe import LigneArretDefinie, PostureROE, ViolationROE
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.sig.hexgrid import Axial


def test_synthese_forces_arbitre():
    p, _ = nouvelle()
    s = synthese.synthese_forces(p, "blue")
    assert not s["estime"] and s["unites_total"] == 1 and s["unites_vivantes"] == 1
    assert s["categories"]["blindes"] == {"libelle": "Blindés", "vivantes": 1, "total": 1, "sante": 100.0}
    assert s["potentiel_pct"] == 100.0 and s["logistique_pct"] == 100.0
    p.unites["b1"].stats["Santé"] = 50
    assert synthese.synthese_forces(p, "blue")["potentiel_pct"] == 50.0


def test_synthese_forces_brouillard():
    p, ids = nouvelle()
    s = synthese.synthese_forces(p, "red", vue_camp="blue")       # adversaire vu par le Bleu
    assert s["estime"] and s["contacts"] == 0 and s["categories"] == {} and s["vpc"] == 0
    p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", ids[Axial(5, 0)], 1, 0)
    s = synthese.synthese_forces(p, "red", vue_camp="blue")
    assert s["contacts"] == 1 and s["vpc"] > 0 and s["unites_total"] is None   # composition non révélée


def test_serie_potentiel_et_brouillard():
    p, _ = nouvelle()
    p.jouer_tour()
    arb = synthese.serie_potentiel(p)
    assert set(arb) == {"blue", "red"} and arb["blue"][0] == (1, 100.0)
    assert set(synthese.serie_potentiel(p, vue_camp="blue")) == {"blue"}  # courbe adverse masquée


def test_controle_objectifs_et_pertes():
    p, ids = nouvelle()
    assert synthese.controle_objectifs(p, "blue") == 0.0
    p.unites["b1"].hex_id = ids[Axial(3, 0)]                       # sur l'objectif
    assert synthese.controle_objectifs(p, "blue") == 100.0
    p.arbitre_detruire_unite("r1")
    assert synthese.pertes(p, "red") == 1
    assert synthese.pertes(p, "red", vue_camp="blue") == 1           # destruction constatée (BDA)


def test_alertes_contient_refus_roe():
    p, ids = nouvelle()
    p.camp_roe, p.posture_roe = Camp.BLEU, PostureROE.ROE_1_SURVEILLANCE
    with pytest.raises(ViolationROE):
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(5, 0)]))
    al = synthese.alertes(p, "blue")
    assert al and al[0]["niveau"] == "critique" and "ROE" in al[0]["titre"] + al[0]["detail"]
    assert all(a["heure"].count("h") == 1 for a in al)
    assert synthese.alertes(p, "red") == [] or all("ROE" not in a["titre"] for a in synthese.alertes(p, "red"))


def test_journaliser_decision():
    p, _ = nouvelle()
    p.journaliser_decision(Camp.BLEU, "B1 — Option Bravo", unite="b1", option="bravo")
    e = p.journal.evenements[-1]
    assert e.message.startswith("Décision validée") and e.donnees["decision"] and e.camp == "blue"


# ------------------------------------------------------------------ IHM
def _fenetre(tmp_path, doctrine=None):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from tests.test_pipeline import P, _sources
    from wargame.sig import pipeline
    from wargame.ui.main_window import MainWindow
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "TB", "turnLimit": 5, "description": "Tenir la cote d'essai.",
          "objectives": [{"hexId": int(ids[5]), "value": 10, "description": "Cote d'essai"}],
          "units": [{"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
                    {"hexId": int(ids[-1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    if doctrine:
        sc["doctrine"] = doctrine
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    return w, ids


def test_espaces_de_travail(tmp_path):
    w, _ = _fenetre(tmp_path)
    assert list(w.nav_boutons) == ["situation", "planification", "simulation", "decision", "analyse", "rapports"]
    assert "Tenir la cote" in w.aide.mission_txt.text()
    assert "Tour 1/5" in w.statut_sim.text()
    w.naviguer("analyse")
    assert w._pile_vues.currentWidget() is w.page_analyse and w.nav_boutons["analyse"].isChecked()
    assert w.kpi_analyse["tours"].valeur.text() == "0/5"
    w.naviguer("rapports")
    assert w._pile_vues.currentWidget() is w.page_rapports and "TB" in w.rapport_meta.text()
    w.naviguer("simulation")
    assert w.onglets_suivi.currentWidget() is w.curseur.parentWidget()
    w.naviguer("planification")
    assert w.sec_couches.entete.isChecked() and w._pile_vues.currentWidget() is w.view
    w.naviguer("situation")
    assert w.sec_forces.entete.isChecked() and w.onglets_suivi.currentIndex() == 0
    w.close()


def test_tableau_bord_et_brouillard(tmp_path):
    w, _ = _fenetre(tmp_path)
    assert not w.forces.cartes["red"].barre.isHidden()             # Arbitre : vérité terrain
    w.dock_partie.vue.setCurrentIndex(1)                           # vue Bleu
    assert "brouillard" in w.forces.cartes["red"].note.text()
    assert [s[0] for s in w.graphe_resultats.series] == ["Forces amies (ANP)"]
    w.close()


def test_valider_decision_trace_au_journal(tmp_path):
    w, ids = _fenetre(tmp_path)
    w._choisir_unite("blue0")
    w._on_right(int(ids[-2]), False)
    assert w.aide.btn_valider.isEnabled()
    w.aide.btn_valider.click()
    assert any(e.message.startswith("Décision validée") for e in w.partie.journal.evenements)
    assert not w.aide.btn_valider.isEnabled()
    assert w.alertes.nb >= 1                                       # la décision apparaît dans les alertes
    w.naviguer("rapports")
    assert any("Décision validée" in w.chrono_rapport.item(i).text() for i in range(w.chrono_rapport.count()))
    w.close()


def test_carte_recadree_et_habillage(tmp_path):
    w, _ = _fenetre(tmp_path)
    w.resize(1200, 800)
    w.show()
    from PySide6.QtWidgets import QApplication
    QApplication.processEvents()
    r = w.view.mapFromScene(w.view.scene().itemsBoundingRect()).boundingRect()
    vp = w.view.viewport().rect()
    assert r.width() > vp.width() * 0.5 or r.height() > vp.height() * 0.5   # carte réellement cadrée
    w.view.zoomer(1.25)
    assert not w.view._auto_fit
    w.controles_carte.boutons["centre"].click()
    assert w.view._auto_fit
    w.close()


def test_decision_complete_cdc_paragraphe_9(tmp_path):
    """Une décision comprend situation perçue, informations, options, choix, heures et résultat (CdC § 9)."""
    from wargame.moteur.decisions import liste_decisions
    from wargame.moteur.journal import TypeEvt
    w, ids = _fenetre(tmp_path)
    w._choisir_unite("blue0")
    w._on_right(int(ids[1]), False)
    w.aide.btn_valider.click()
    e = [x for x in w.partie.journal.evenements if x.type == TypeEvt.DECISION][-1]
    d = e.donnees
    for cle in ("situation_percue", "informations", "options", "choix", "heure_debut", "heure_validation"):
        assert cle in d, cle
    assert len(d["options"]) == 2 and d["situation_percue"]["unites_amies_actives"] == 1
    assert d["duree_reflexion_s"] is not None and d["duree_reflexion_s"] >= 0
    assert liste_decisions(w.partie)[0]["resultat"] == "en attente de résolution du tour"
    w.ia_rouge.setChecked(False)
    for _ in range(5):
        w._phase()
    assert liste_decisions(w.partie)[0]["resultat"] == f"destination {int(ids[1])} atteinte"
    w.close()
