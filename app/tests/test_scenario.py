"""Lecture des scénarios hérités de WarGameQt, y compris les fichiers abîmés."""
from __future__ import annotations

import json

from wargame.scenario import Scenario, _propre


def test_propre_retire_les_caracteres_perdus():
    # Dans les fichiers du prototype, un caractère non-ASCII a été remplacé par U+FFFD
    # suivi d'un « ? » par octet manquant. On retire la séquence sans rien inventer.
    assert _propre("Bataille de Mookow �?? 18 novembre 2025") == "Bataille de Mookow 18 novembre 2025"
    assert _propre("cons�?cutifs") == "conscutifs"
    assert _propre("Leclerc 1") == "Leclerc 1"          # texte sain : inchangé
    assert _propre("  deux   espaces  ") == "deux espaces"


def test_charge_un_scenario_au_format_units(tmp_path):
    p = tmp_path / "sc.json"
    p.write_text(json.dumps({
        "name": "Essai �?? 2025", "turnLimit": 9,
        "units": [{"hexId": 42, "side": "BLUE", "typeKey": "tank", "name": "Leclerc 1",
                   "country": "FR", "stats": {"Santé": 80}}],
        "objectives": [{"hexId": 1742, "value": 20}],
    }, ensure_ascii=False), encoding="utf-8")

    sc = Scenario.load(p)

    assert sc.name == "Essai 2025"                      # le nom est nettoyé
    assert sc.turn_limit == 9
    assert len(sc.units) == 1
    u = sc.units[0]
    assert (u["hexId"], u["side"], u["type"]) == (42, "blue", "tank")   # side normalisé en minuscules
    assert u["stats"]["Santé"] == 80
    assert sc.objectives[0]["hexId"] == 1742


def test_charge_le_format_ancien_par_camp(tmp_path):
    p = tmp_path / "vieux.json"
    p.write_text(json.dumps({
        "name": "Ancien format",
        "blue": [{"id": 10, "type": "infantry", "name": "1re Cie"}],
        "red": [{"id": 20, "type": "artillery", "name": "Batterie"}],
    }, ensure_ascii=False), encoding="utf-8")

    sc = Scenario.load(p)

    assert sc.turn_limit == 15                          # valeur par défaut
    assert [(u["hexId"], u["side"]) for u in sc.units] == [(10, "blue"), (20, "red")]


def test_charge_un_objectif_au_format_blueobjective(tmp_path):
    # Format hérité de WarGameQt (ex. mookow2025_original.json) : un seul objectif par camp,
    # sous "blueObjective" / "redObjective", avec un nombre de tours consécutifs à tenir.
    p = tmp_path / "mookow.json"
    p.write_text(json.dumps({
        "name": "Mookow", "turnLimit": 20,
        "blueObjective": {"objectiveHexId": 1742, "value": 25, "requiredConsecutiveTurns": 8,
                           "description": "Tenir le carrefour"},
    }, ensure_ascii=False), encoding="utf-8")

    sc = Scenario.load(p)

    assert len(sc.objectives) == 1
    o = sc.objectives[0]
    assert (o["hexId"], o["value"], o["camp"], o["tours_requis"]) == (1742, 25, "blue", 8)
    assert o["description"] == "Tenir le carrefour"


def test_objectif_au_format_blueobjective_sans_hexid_est_ignore(tmp_path):
    p = tmp_path / "incomplet.json"
    p.write_text(json.dumps({"name": "Incomplet", "blueObjective": {"value": 10}}), encoding="utf-8")

    sc = Scenario.load(p)

    assert sc.objectives == []
