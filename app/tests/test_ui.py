"""Test de l'interface sans écran (QT_QPA_PLATFORM=offscreen)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tests.test_pipeline import _sources, P
from wargame.sig import pipeline
from wargame.ui import thematique as th
from wargame.ui.main_window import MainWindow


def test_fenetre_carte_et_fiche(tmp_path):
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    assert len(w.view.items_by_id) == 12
    hid = int(w.carte.hex["id"].iloc[0])
    w.view.select(hid)
    assert w.fiche.item(0, 1).text() == str(hid)
    assert w.fiche.item(3, 1).text() == "foret"
    for i in range(w.mode_box.count()):                                   # tous les thèmes s'appliquent
        w.mode_box.setCurrentIndex(i)
    for k in ("aretes", "flux", "ids", "grille"):
        w.view.show_layer(k, True)
    w.close()


def test_rampe_couleurs():
    assert th.ramp(0, 0, 10, ["#000000", "#ffffff"]).name() == "#000000"
    assert th.ramp(10, 0, 10, ["#000000", "#ffffff"]).name() == "#ffffff"


def test_partie_dans_l_interface(tmp_path):
    import json
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "Test", "turnLimit": 5, "units": [
        {"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
        {"hexId": int(ids[-1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    assert w.open_scenario(tmp_path / "sc.json") == 2
    w._choisir_unite("blue0")
    w._on_right(int(ids[1]), False)
    assert w.partie.ordres["blue0"].cible_hex == int(ids[1])
    for _ in range(5):
        w._phase()
    assert w.partie.tour == 2
    assert w.partie.unites["blue0"].hex_id == int(ids[1])
    w.dock_partie.vue.setCurrentIndex(1)                       # vue Bleu : brouillard actif
    assert w.vue_camp == "blue"
    w.close()


def test_rejeu_et_ia(tmp_path):
    import json
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "T", "turnLimit": 5, "objectives": [{"hexId": int(ids[5]), "value": 20}], "units": [
        {"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
        {"hexId": int(ids[-1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    for _ in range(10):
        w._phase()
    assert w.partie.journal.filtrer(camp="red")                  # l'IA a donné des ordres
    assert w.dock_rejeu.curseur.maximum() == len(w.partie.historique) - 1
    w.dock_rejeu.curseur.setValue(0)
    assert "tour 1" in w.dock_rejeu.titre.text()
    w.dock_rejeu.curseur.setValue(w.dock_rejeu.curseur.maximum())
    assert "présent" in w.dock_rejeu.titre.text()
    w.close()


def test_i18n_bilingue_et_rtl():
    from wargame.ui import i18n
    assert i18n.t("menu_fichier", "fr") == "&Fichier"
    assert "ملف" in i18n.t("menu_fichier", "ar")
    assert "مدرعة" in i18n.t("tank", "ar")
    i18n.definir_langue("ar")
    assert i18n.LANGUE_COURANTE == "ar"
    i18n.definir_langue("fr")
    assert i18n.LANGUE_COURANTE == "fr"


def test_overwatch_ui_bouton_et_annulation(tmp_path):
    """Le bouton Veille (Overwatch) apparaît dans le panneau Détails en phase ORDRES
    et donne/annule l'ordre de veille sur l'unité sélectionnée."""
    import json
    from PySide6.QtWidgets import QPushButton
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "OW", "turnLimit": 5, "units": [
        {"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
        {"hexId": int(ids[-1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    # Sélectionner b1 — doit afficher le bouton Veille en phase ORDRES
    w._choisir_unite("blue0")
    btns = [w.unite_box.layout().itemAt(i).widget() for i in range(w.unite_box.layout().count())
            if isinstance(w.unite_box.layout().itemAt(i).widget(), QPushButton)]
    assert any("veille" in (b.text() or "").lower() or "overwatch" in (b.text() or "").lower() for b in btns), \
        "Le bouton Veille doit être présent en phase ORDRES"
    # Donner l'ordre de veille via la méthode
    w._donner_ordre_veille("blue0")
    assert w.partie.ordres.get("blue0") is not None
    assert w.partie.ordres["blue0"].type == "veille"
    # Deuxième appel : doit annuler la veille
    w._donner_ordre_veille("blue0")
    assert w.partie.ordres.get("blue0") is None
    w.close()


def test_cone_radar_set_et_clear(tmp_path):
    """set_cone_radar() crée des items graphiques dans la scène ; clear_cone_radar() les supprime."""
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    # Nombre d'items avant
    n_before = len(w.view.scene().items())
    # Dessiner un cône radar fictif
    w.view.set_cone_radar([{"hex_id": int(ids[0]), "azimut_deg": 0.0, "ouverture_deg": 120.0,
                            "portee_cellules": 3}])
    n_after = len(w.view.scene().items())
    assert n_after > n_before, "set_cone_radar doit ajouter des items graphiques"
    w.view.clear_cone_radar()
    assert len(w.view.scene().items()) == n_before, "clear_cone_radar doit retirer les cônes"
    w.close()

