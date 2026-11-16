"""Temps et événements (CdC § 8, § 11, § 13, § 15) et lecture du rejeu (§ 14)."""
import os
from pathlib import Path

import pytest

from tests.test_partie import nouvelle
from wargame.moteur.evenements import EvenementScenario, charger_evenements
from wargame.moteur.journal import TypeEvt
from wargame.moteur.roe import LigneArretDefinie, PostureROE
from wargame.moteur.temps import MinuteurDecision, ParametresTemps, minutes_depuis_hhmm
from wargame.sig.hexgrid import Axial


# ------------------------------------------------------------------ horloge
def test_horloge_configurable():
    p, _ = nouvelle()
    assert p.heure == "J+0 00h00"                              # défaut inchangé
    p.heure_debut_min = minutes_depuis_hhmm("06:00")
    assert p.heure == "J+0 06h00"
    p.jouer_tour()
    assert p.heure == "J+0 06h30"
    t = ParametresTemps.depuis_dict({"minutes_par_tour": 15, "heure_debut": "22:30", "delai_decision_s": 90})
    assert (t.minutes_par_tour, t.heure_debut_min, t.delai_decision_s, t.expiration) == (15, 1350, 90.0, "alerte")
    with pytest.raises(ValueError):
        ParametresTemps.depuis_dict({"expiration": "ignorer"})


def test_minuteur_decision():
    t = [100.0]
    m = MinuteurDecision(60, horloge=lambda: t[0])
    assert m.restant() is None and not m.expire()
    m.demarrer()
    t[0] = 130.0
    assert m.restant() == 30.0 and MinuteurDecision.format(m.restant()) == "00:30"
    t[0] = 161.0
    assert m.expire() and m.premiere_expiration() and not m.premiere_expiration()   # signalé une fois
    m.demarrer()
    assert not m.expire()
    assert MinuteurDecision(None).restant() is None                                # pas de délai configuré


# ------------------------------------------------------------------ événements
def _evts(*defs):
    return charger_evenements(list(defs))


def test_evenement_planifie_une_seule_fois():
    p, _ = nouvelle()
    p.evenements_scenario = _evts({"id": "e", "nom": "Point de situation", "declencheur": {"tour": 2},
                                   "effets": [{"message": "Point de situation", "camp": "blue"}]})
    p.evaluer_evenements()
    assert not any(e.type == TypeEvt.EVENEMENT for e in p.journal.evenements)
    p.jouer_tour()
    p.jouer_tour()
    evts = [e for e in p.journal.evenements if e.type == TypeEvt.EVENEMENT]
    assert [e.message for e in evts] == ["Événement : Point de situation (déclenchement planifié)", "Point de situation"]
    assert evts[0].tour == 2 and evts[1].camp == "blue"


def test_evenement_conditionnel_lad_et_destruction():
    p, ids = nouvelle()
    p.lad = LigneArretDefinie(territoire=frozenset(ids[Axial(q, r)] for q in range(3) for r in range(6)))
    p.evenements_scenario = _evts(
        {"id": "inc", "nom": "Incursion", "declencheur": {"lad_franchie_par": "red"}},
        {"id": "kia", "nom": "Perte", "declencheur": {"unite_detruite": "red"}},
        {"id": "obj", "nom": "Objectif", "declencheur": {"objectif_tenu_par": "blue"}})
    assert p.evaluer_evenements() == []
    p.unites["r1"].hex_id = ids[Axial(2, 0)]
    assert [e.id for e in p.evaluer_evenements()] == ["inc"]
    assert p.evaluer_evenements() == []                        # non répétable
    p.unites["r1"].stats["Santé"] = 0
    p.unites["b1"].hex_id = ids[Axial(3, 0)]                   # sur l'objectif
    assert {e.id for e in p.evaluer_evenements()} == {"kia", "obj"}


def test_evenement_manuel_arbitre_et_posture():
    p, _ = nouvelle()
    p.evenements_scenario = _evts(
        {"id": "roe3", "nom": "Feu libre", "declencheur": {"manuel": True},
         "effets": [{"posture_roe": "ROE_3_FEU_LIBRE"}]},
        {"id": "roe2", "nom": "Retour ROE 2", "declencheur": {"manuel": True}, "repetable": True,
         "effets": [{"posture_roe": "ROE_2_RIPOSTE_GRADUEE"}]})
    p.jouer_tour()
    assert p.posture_roe == PostureROE.ROE_2_RIPOSTE_GRADUEE   # jamais déclenché automatiquement
    assert p.declencher_evenement("roe3") and p.posture_roe == PostureROE.ROE_3_FEU_LIBRE
    assert not p.declencher_evenement("roe3")                  # non répétable
    assert p.declencher_evenement("roe2") and p.declencher_evenement("roe2")   # répétable
    assert not p.declencher_evenement("inconnu")
    causes = [e.donnees.get("cause") for e in p.journal.evenements if e.type == TypeEvt.EVENEMENT and "cause" in e.donnees]
    assert causes[0] == "événement externe (arbitre)"


def test_declencheur_invalide():
    with pytest.raises(ValueError):
        EvenementScenario.depuis_dict({"id": "x", "declencheur": {"meteo": "pluie"}})
    with pytest.raises(ValueError):
        EvenementScenario.depuis_dict({"id": "x", "declencheur": {"tour": 1, "manuel": True}})


def test_scenario_bouclier_temps_et_evenements():
    from wargame.scenario import Scenario
    sc = Scenario.load(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    t = ParametresTemps.depuis_dict(sc.temps)
    assert t.heure_debut_min == 360 and t.delai_decision_s == 180
    evts = charger_evenements(sc.evenements)
    assert {e.id for e in evts} >= {"opord", "incursion", "feu_libre"}
    assert next(e for e in evts if e.id == "feu_libre").manuel


# ------------------------------------------------------------------ IHM
@pytest.fixture
def fenetre():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from wargame.config import OUTPUT_DIR
    if not (OUTPUT_DIR / "carte_wargame.gpkg").exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.open_scenario(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    yield w
    w.close()


def test_ihm_horloge_evenements_arbitre(fenetre):
    w = fenetre
    p = w.partie
    assert p.heure == "J+0 06h00" and p.minutes_par_tour == 30
    assert any(e.donnees.get("evenement") == "opord" for e in p.journal.evenements)    # tour 1
    assert w.declencher_evenement("feu_libre")
    assert p.posture_roe == PostureROE.ROE_3_FEU_LIBRE and w.roe_box.currentData() == PostureROE.ROE_3_FEU_LIBRE


def test_ihm_mode_accelere_et_pas_a_pas(fenetre):
    w = fenetre
    w.ia_rouge.setChecked(False)
    w.b_auto.setChecked(True)
    assert w._minuteur_auto.isActive() and w.b_auto.text() == "⏸ Pause"
    phase0 = w.partie.phase
    w._tic_auto()
    assert w.partie.phase != phase0
    w.vitesse_auto.setCurrentIndex(2)
    assert w._minuteur_auto.interval() == 500
    w.b_auto.setChecked(False)
    assert not w._minuteur_auto.isActive()


def test_ihm_delai_decision_validation_auto(fenetre):
    w = fenetre
    w.ia_rouge.setChecked(False)
    t = [0.0]
    w.params_temps.expiration = "validation_auto"
    w.minuteur = MinuteurDecision(10, horloge=lambda: t[0])
    w.minuteur.demarrer()
    w._tic_delai()
    assert w.delai_lbl.text() == "⏳ 00:10" and w._act_delai.isVisible()
    t[0] = 11.0
    w._tic_delai()
    assert any(e.donnees.get("delai_depasse") for e in w.partie.journal.evenements)
    assert w.partie.phase.value != "ordres"                    # ordres validés automatiquement


def test_ihm_lecture_rejeu(fenetre):
    w = fenetre
    w.ia_rouge.setChecked(False)
    for _ in range(5):
        w._phase()
    w.curseur.setValue(0)
    w.b_lecture.setChecked(True)
    assert w._minuteur_rejeu.isActive()
    w._tic_rejeu()
    assert w.curseur.value() == 1
    w.vitesse_rejeu.setCurrentIndex(3)
    assert w._minuteur_rejeu.interval() == 250
    w.curseur.setValue(w.curseur.maximum())
    w._tic_rejeu()                                             # fin du rejeu : arrêt automatique
    assert not w.b_lecture.isChecked() and not w._minuteur_rejeu.isActive()


def test_ihm_espace_fait_avancer_la_phase(fenetre):
    """Régression (test de bout en bout) : Espace doit passer la phase même après changement du libellé
    du bouton (setText effaçait le raccourci du bouton)."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    w = fenetre
    w.ia_rouge.setChecked(False)
    w.show()
    w.activateWindow()
    QTest.qWait(100)
    phases = []
    for _ in range(3):
        avant = w.partie.phase
        QTest.keyClick(QApplication.focusWidget() or w.view, Qt.Key_Space)
        phases.append(w.partie.phase != avant)
    assert all(phases), phases
