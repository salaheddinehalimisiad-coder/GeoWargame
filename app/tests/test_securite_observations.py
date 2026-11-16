"""Observations (CdC § 6), indicateurs de capacité (§ 10) et sécurité (§ 20)."""
import json
import os
from pathlib import Path

import pytest

from tests.test_partie import nouvelle
from wargame.moteur.journal import TypeEvt
from wargame.moteur.synthese import capacite_observation_pct, mobilite_relative_pct, synthese_forces
from wargame.moteur.unites import Camp
from wargame.securite import (ECHECS_MAX, AccesRefuse, GestionnaireAcces, JournalAudit, empreinte_fichier, peut)
from wargame.sig.hexgrid import Axial


# ------------------------------------------------------------------ § 6 observations
def test_observation_porte_source_et_confiance():
    p, ids = nouvelle()
    p.unites["b1"].hex_id = ids[Axial(4, 0)]                  # au contact : détection quasi certaine
    for _ in range(6):
        p.jouer_tour()
        if p.percu[Camp.BLEU].contacts:
            break
    c = p.percu[Camp.BLEU].contacts["r1"]
    assert c.source == "b1" and c.capteur == "defaut" and 0 < c.confiance <= 100
    det = next(e for e in p.journal.evenements if e.type == TypeEvt.DETECTION and e.camp == "blue")
    for cle in ("source", "capteur", "confiance", "precision", "hex", "persistant"):
        assert cle in det.donnees, cle
    assert "confiance" in det.message and "source" in det.message


# ------------------------------------------------------------------ § 10 indicateurs
def test_capacite_observation_et_mobilite():
    p, ids = nouvelle()
    assert capacite_observation_pct(p, "blue") == 0.0         # aucune phase capteurs encore jouée
    p.jouer_tour()
    assert capacite_observation_pct(p, "blue") > 0
    assert mobilite_relative_pct(p, "blue") == 100.0
    p.unites["b1"].sous_systemes["chenilles"] = 30            # chenilles endommagées : PM / 2
    assert mobilite_relative_pct(p, "blue") == 50.0
    p.unites["b1"].stats["Carburant"] = 0                     # panne sèche : immobilisé
    assert mobilite_relative_pct(p, "blue") == 0.0
    s = synthese_forces(p, "blue")
    assert {"observation_pct", "mobilite_pct", "disponibilite_pct"} <= set(s)
    assert synthese_forces(p, "red", vue_camp="blue")["observation_pct"] is None      # brouillard


def test_indicateurs_debriefing_complets():
    from wargame.moteur.bilan import indicateurs
    p, _ = nouvelle()
    p.jouer_tour()
    ind = indicateurs(p)["blue"]
    assert ind["disponibilite_pct"] == 100.0 and 0 < ind["observation_pct"] <= 100 and ind["mobilite_pct"] == 100.0


# ------------------------------------------------------------------ § 20 sécurité
def test_roles_et_permissions():
    assert peut("arbitre", "voir_etat_reel") and peut("arbitre", "modifier_etat")
    for camp in ("bleu", "rouge"):
        assert peut(camp, "donner_ordres") and not peut(camp, "voir_etat_reel")
        assert not peut(camp, "modifier_etat") and not peut(camp, "declencher_evenement")
    assert not peut("inconnu", "voir_etat_percu")


def test_mot_de_passe_jamais_en_clair(tmp_path):
    g = GestionnaireAcces(tmp_path / "securite.json")
    assert not g.configure and g.autorise()                    # protection inactive tant que non configurée
    with pytest.raises(ValueError):
        g.definir_mot_de_passe("court")
    g.definir_mot_de_passe("Arbitre-2026!")
    contenu = (tmp_path / "securite.json").read_text(encoding="utf-8")
    assert "Arbitre-2026!" not in contenu
    d = json.loads(contenu)
    assert d["algorithme"] == "pbkdf2_sha256" and d["iterations"] >= 100_000 and len(d["sel"]) == 32
    g.verrouiller()
    assert not g.autorise()
    assert not g.deverrouiller("mauvais") and g.deverrouiller("Arbitre-2026!") and g.autorise()
    with pytest.raises(AccesRefuse):
        g.definir_mot_de_passe("Nouveau-2026", actuel="faux-mot-de-passe")
    g.definir_mot_de_passe("Nouveau-2026", actuel="Arbitre-2026!")
    assert g.verifier("Nouveau-2026") and not g.verifier("Arbitre-2026!")


def test_blocage_apres_echecs(tmp_path):
    t = [0.0]
    g = GestionnaireAcces(tmp_path / "s.json", horloge=lambda: t[0])
    g.definir_mot_de_passe("Arbitre-2026!")
    g.verrouiller()
    for _ in range(ECHECS_MAX):
        assert not g.deverrouiller("x")
    assert g.bloque() > 0 and not g.deverrouiller("Arbitre-2026!")      # même le bon mot de passe est refusé
    t[0] = 61.0
    assert g.bloque() == 0 and g.deverrouiller("Arbitre-2026!")


def test_journal_audit_et_empreinte(tmp_path):
    a = JournalAudit(tmp_path / "audit.jsonl")
    a.consigner("arbitre", "modifier_etat", "autorisé", unite="b1")
    a.consigner("arbitre", "voir_etat_reel", "refusé (authentification)")
    lignes = a.lire()
    assert [l["resultat"] for l in lignes] == ["autorisé", "refusé (authentification)"]
    assert lignes[0]["unite"] == "b1" and lignes[0]["horodatage"].endswith("+00:00")
    f = tmp_path / "sc.json"
    f.write_text("{}", encoding="utf-8")
    e1 = empreinte_fichier(f)
    f.write_text("{ }", encoding="utf-8")
    assert len(e1) == 64 and empreinte_fichier(f) != e1      # toute modification du scénario est détectable


def test_ihm_arbitrage_protege(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QInputDialog

    from wargame.config import OUTPUT_DIR
    if not (OUTPUT_DIR / "carte_wargame.gpkg").exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow()
    w.acces = GestionnaireAcces(tmp_path / "securite.json")
    w.audit = JournalAudit(tmp_path / "audit.jsonl")
    w.open_scenario(Path(__file__).parents[1] / "scenarios" / "bouclier_anp2025.json")
    assert any("empreinte_sha256" in e.donnees for e in w.partie.journal.evenements)
    w.acces.definir_mot_de_passe("Arbitre-2026!")
    w.acces.verrouiller()
    w.dock_partie.vue.setCurrentIndex(1)                       # vue Bleu
    # mauvais mot de passe : retour à la vue Arbitre refusé
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("faux", True)))
    w.dock_partie.vue.setCurrentIndex(0)
    assert w.vue_camp == "blue" and w.dock_partie.vue.currentIndex() == 1
    uid = next(u.id for u in w.partie.vivantes() if u.camp.value == "blue")
    w._choisir_unite(uid)
    w._arbitre_detruire()
    assert w.partie.unites[uid].stats["Santé"] > 0             # action d'arbitrage refusée
    # bon mot de passe : accès accordé
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Arbitre-2026!", True)))
    w.dock_partie.vue.setCurrentIndex(0)
    assert w.vue_camp is None
    w._choisir_unite(uid)
    w._arbitre_detruire()
    assert w.partie.unites[uid].stats["Santé"] == 0
    resultats = [l["resultat"] for l in w.audit.lire()]
    assert "refusé (authentification)" in resultats and "autorisé (authentifié)" in resultats
    w.close()


# ------------------------------------------------------------------ § 24 reproductibilité
def test_simulation_reproductible_a_parametres_identiques():
    """CdC § 24 : transitions cohérentes et reproductibles avec paramètres identiques (graine fixe)."""
    from wargame.moteur import ia

    def session(graine):
        p, ids = nouvelle(graine=graine)
        p.unites["b1"].hex_id = ids[Axial(3, 0)]
        for _ in range(6):
            ia.planifier(p, Camp.ROUGE)
            p.jouer_tour()
        return [(e.tour, e.phase, e.type.value, e.message) for e in p.journal.evenements], \
            {u.id: (u.hex_id, round(u.stats["Santé"], 3)) for u in p.unites.values()}

    assert session(7) == session(7)
