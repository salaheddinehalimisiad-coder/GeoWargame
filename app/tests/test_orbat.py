"""Ordre de bataille : hiérarchie, traçabilité (source / hypothèse), indicateurs agrégés (CdC § 5.3, § 10)."""
import os
from pathlib import Path

from tests.test_partie import nouvelle
from wargame.moteur.orbat import (charger_orbat, formation_de, indicateurs_formation, iter_formations, verifier)
from wargame.scenario import Scenario

SC = Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json"

BLOC = {"blue": {"id": "a", "nom": "Armée", "echelon": "armee",
                 "source": {"ref": "réf", "url": "https://exemple.org"},
                 "enfants": [{"id": "g", "nom": "Groupement", "echelon": "groupement", "hypothese": "scénario",
                              "unites": ["Bataillon bleu"]}]},
        "red": {"id": "f", "nom": "FH", "echelon": "armee", "hypothese": "générique", "unites": ["Bataillon rouge"]}}


def test_hierarchie_et_chemin():
    o = charger_orbat(BLOC)
    g = formation_de(o, "Bataillon bleu")
    assert g.id == "g" and [f.id for f in g.chemin()] == ["a", "g"]
    assert o["blue"].toutes_unites() == ["Bataillon bleu"]
    assert [f.id for f in iter_formations(o["blue"])] == ["a", "g"]


def test_verification_coherence():
    p, _ = nouvelle()
    assert verifier(charger_orbat(BLOC), p.unites.values()) == []
    mauvais = {"blue": {"id": "a", "nom": "A", "unites": ["Bataillon rouge", "Inconnu"]}}
    err = verifier(charger_orbat(mauvais), p.unites.values())
    assert any("appartient au camp red" in e for e in err)
    assert any("absente du scénario" in e for e in err)
    assert any("Bataillon bleu sans formation" in e for e in err)


def test_indicateurs_agreges():
    p, _ = nouvelle()
    o = charger_orbat(BLOC)
    par_nom = {u.nom: u for u in p.unites.values()}
    ind = indicateurs_formation(o["blue"], par_nom)
    assert ind["total"] == 1 and ind["disponibilite_pct"] == 100.0 and ind["potentiel_pct"] == 100.0
    p.unites["b1"].stats["Santé"] = 40
    assert indicateurs_formation(o["blue"], par_nom)["potentiel_pct"] == 40.0
    p.unites["b1"].stats["Santé"] = 0
    ind = indicateurs_formation(o["blue"], par_nom)
    assert ind["actives"] == 0 and ind["disponibilite_pct"] == 0.0


def test_orbat_bouclier_complet_et_trace():
    sc = Scenario.load(SC)
    o = charger_orbat(sc.orbat)
    noms = {u["name"] for u in sc.units}
    for camp in ("blue", "red"):
        rattachees = o[camp].toutes_unites()
        assert len(rattachees) == len(set(rattachees))
        assert set(rattachees) == {u["name"] for u in sc.units if u["side"] == camp}
        assert set(rattachees) <= noms
    # chaque formation est soit sourcée (fait public), soit déclarée hypothèse de scénario
    for racine in o.values():
        for f in iter_formations(racine):
            assert f.source or f.hypothese, f.id
            if f.source:
                assert f.source["url"].startswith("https://")
    rm2 = next(f for f in iter_formations(o["blue"]) if f.id == "rm2")
    assert rm2.echelon == "region" and "Oran" in rm2.nom and rm2.source


def test_arbre_orbat_ihm_et_brouillard(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from wargame.config import OUTPUT_DIR
    if not (OUTPUT_DIR / "carte_wargame.gpkg").exists():
        return
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.open_scenario(SC)
    assert w._erreurs_orbat == []
    racines = [w.arbre_orbat.topLevelItem(i).text(0) for i in range(w.arbre_orbat.topLevelItemCount())]
    assert racines[0].startswith("Armée nationale populaire") and any("Force hostile" in r for r in racines)
    w.dock_partie.vue.setCurrentIndex(1)                         # vue Bleu : ORBAT adverse masqué
    racines = [w.arbre_orbat.topLevelItem(i).text(0) for i in range(w.arbre_orbat.topLevelItemCount())]
    assert len(racines) == 1 and racines[0].startswith("Armée nationale populaire")
    # clic sur un bataillon : sélection de l'unité
    items = list(w._items_arbre(w.arbre_orbat))
    bataillon = next(it for it in items if it.data(0, 0x0100))
    w.arbre_orbat.itemClicked.emit(bataillon, 0)
    assert w.unite_sel == bataillon.data(0, 0x0100)
    w.close()
