"""Panneau inférieur « style VS Code » et console de journal colorée."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from tests.test_pipeline import P, _sources
from wargame.moteur.journal import Evenement, TypeEvt
from wargame.sig import pipeline
from wargame.ui.panneau_bas import (AMBRE, BLEU_CIEL, HAUTEUR_REDUITE, ROUGE_DOUX, VERT, DelegueHtml,
                                    couleur_evenement, ligne_journal)


def test_couleurs_du_journal():
    ev = lambda t, m="x": Evenement(1, "combat", t, "blue", m)
    assert couleur_evenement(ev(TypeEvt.ENGAGEMENT)) == ROUGE_DOUX
    assert couleur_evenement(ev(TypeEvt.PERTE)) == ROUGE_DOUX
    assert couleur_evenement(ev(TypeEvt.DETECTION)) == AMBRE
    assert couleur_evenement(ev(TypeEvt.MOUVEMENT)) == BLEU_CIEL
    assert couleur_evenement(ev(TypeEvt.ORDRE)) == BLEU_CIEL
    assert couleur_evenement(ev(TypeEvt.SYSTEME, "Ravitaillement : S1 approvisionne B1")) == VERT
    assert couleur_evenement(ev(TypeEvt.SYSTEME, "SIAD/ROE : ordre de tir refusé")) == AMBRE
    brut, riche = ligne_journal(Evenement(3, "mouvement", TypeEvt.MOUVEMENT, "blue", "B1 <arrive>"))
    assert brut == "[T03·MOUV] B1 <arrive>"
    assert "#64748b" in riche and "Consolas" in riche and "&lt;arrive&gt;" in riche


def test_panneau_vs_code(tmp_path):
    from wargame.ui.main_window import MainWindow
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    app = QApplication.instance() or QApplication([])
    w = MainWindow(out)
    w.resize(1400, 900)
    w.show()
    app.processEvents()
    pb = w.panneau_bas
    # onglets déplacés dans l'en-tête et synchronisés
    assert w.onglets_suivi.tabBar().isHidden()
    assert pb.entete.onglets.count() == 4                     # Tableau de bord, Journal, Rejeu, Débriefing
    pb.entete.onglets.setCurrentIndex(2)
    assert w.onglets_suivi.currentIndex() == 2
    # — : réduction aux seuls onglets
    pb.entete.b_min.click()
    app.processEvents()
    assert pb.etat == "reduit" and not pb.contenu_visible
    assert w.dock_suivi.height() <= HAUTEUR_REDUITE + 2
    assert w.dock_suivi.width() >= w.width() - 4                 # toujours sur toute la largeur
    w.onglets_suivi.setCurrentIndex(0)                         # changer d'onglet rouvre le panneau
    assert pb.etat == "normal" and pb.contenu_visible
    # □ / ❐ : agrandir puis restaurer
    pb.entete.b_max.click()
    app.processEvents()
    assert pb.etat == "agrandi" and pb.entete.b_max.text() == "❐"
    assert w.dock_suivi.height() > 300
    pb.entete.b_max.click()
    assert pb.etat == "normal"
    # ✕ puis Ctrl+J (et bouton de la barre d'état)
    pb.entete.b_fermer.click()
    assert w.dock_suivi.isHidden() and "masqué" in w.btn_suivi.text()
    w.act_panneau_bas.trigger()
    assert not w.dock_suivi.isHidden() and "Ctrl+J" in w.btn_suivi.text()
    w.btn_suivi.click()
    assert w.dock_suivi.isHidden()
    w.btn_suivi.click()
    assert not w.dock_suivi.isHidden()
    assert w.act_panneau_bas.shortcut().toString() == "Ctrl+J"
    w.close()


def test_journal_html_dans_la_console(tmp_path):
    import json

    from wargame.ui.main_window import MainWindow
    out = pipeline.run(p=P, src=_sources(tmp_path), cache=tmp_path / "c", out=tmp_path / "carte.gpkg")
    QApplication.instance() or QApplication([])
    w = MainWindow(out)
    ids = list(w.carte.hex["id"])
    sc = {"name": "J", "turnLimit": 5, "units": [
        {"hexId": int(ids[0]), "side": "blue", "typeKey": "tank", "name": "B1", "stats": {}},
        {"hexId": int(ids[-1]), "side": "red", "typeKey": "infantry", "name": "R1", "stats": {}}]}
    (tmp_path / "sc.json").write_text(json.dumps(sc), encoding="utf-8")
    w.open_scenario(tmp_path / "sc.json")
    it = w.journal.item(0)
    assert it.text().startswith("[T01·")                        # texte brut conservé
    assert "<span" in it.data(DelegueHtml.ROLE_HTML)
    w.close()
