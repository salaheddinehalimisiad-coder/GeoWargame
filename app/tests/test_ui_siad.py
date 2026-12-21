"""Intégration IHM du SIAD : widget d'aide à la décision, Balance of Power, rejeu réel/perçu, REX."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tests.test_pipeline import _sources, P
from wargame.sig import pipeline
from wargame.ui.main_window import MainWindow


def _fenetre(tmp_path):
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "SIAD", "turnLimit": 5, "units": [
        {"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
        {"hexId": int(ids[1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    return w, ids


def test_widget_deplacement_et_application(tmp_path):
    w, ids = _fenetre(tmp_path)
    w._choisir_unite("blue0")
    w._on_right(int(ids[-1]), False)
    assert w.aide.mode == "deplacement" and w.aide.analyse is not None
    reco = w.aide.analyse.recommandee
    assert w.partie.ordres["blue0"].itineraire == w.aide.analyse.options[reco].cellules
    autre = "alpha" if reco == "bravo" else "bravo"
    if w.aide.analyse.options[autre].trouve:
        w.aide.cartes[autre].bouton.click()
        assert w.partie.ordres["blue0"].itineraire == w.aide.analyse.options[autre].cellules
        assert w.aide.option_appliquee == autre
    w.close()


def test_widget_attaque_et_balance(tmp_path):
    w, ids = _fenetre(tmp_path)
    assert w.jauge_force.bleu > w.jauge_force.rouge > 0          # blindé vs infanterie
    w.roe_box.setCurrentIndex(2)                                  # ROE 3 : feu libre (pas de confirmation)
    w._choisir_unite("blue0")
    from tests.test_partie import connaitre
    from wargame.moteur.unites import Camp
    connaitre(w.partie, Camp.BLEU, "red1")                        # lot P0 : un tir exige une cible connue
    w._on_right(int(ids[1]), True)                                # cible infanterie : pas de dialogue
    assert w.aide.mode == "attaque"
    assert w.aide.prediction.probabilite_succes > 50
    assert w.partie.ordres["blue0"].type == "attaque"
    w.dock_partie.vue.setCurrentIndex(1)                          # vue Bleu : force adverse estimée
    assert w.jauge_force.estime and w.aide.mode == "vide"
    w.close()


def test_rejeu_verite_terrain_et_rex(tmp_path):
    w, ids = _fenetre(tmp_path)
    w.ia_rouge.setChecked(False)
    for _ in range(10):
        w._phase()
    w.dock_partie.vue.setCurrentIndex(1)                          # vue Bleu
    w.cb_verite.setChecked(True)
    w.dock_rejeu.curseur.setValue(0)
    assert len(w.view._verite) == 2                               # 1 ennemi : hexagone + symbole fantôme
    assert "Écart réel / perçu" in w.rejeu_ecart.text()
    w.cb_verite.setChecked(False)
    assert w.view._verite == []
    from wargame.moteur.rapport_rex import generer_rapport_rex
    f = generer_rapport_rex(w.partie, tmp_path / "rex.html", nom_scenario=w.nom_scenario)
    assert "SIAD" in f.read_text(encoding="utf-8")
    w.close()
