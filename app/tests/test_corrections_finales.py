"""Corrections finales après la revue de validation (anomalies A1, A2, A3, A4, A5, A6, C1) :
- A1 : exports (REX / JSON / scénario) et superposition « vérité terrain » soumis au contrôle d'accès Arbitre en vue
  filtrée ; refus : aucun dialogue de fichier, aucun fichier créé ni écrasé, case décochée ;
- A2 : en vue filtrée, la force adverse estimée ne dépend que des pistes (potentiel nominal du type perçu) ;
- A3 : objectif sans donnée = « non évaluable » en fin d'exercice (jamais 0), exclu du taux d'atteinte ;
- A4 / A6 : poste joueur — panneaux rouvrables depuis le menu Affichage, pas de bouton de validation fictif ;
- A5 : une option par défaut n'est jamais tracée comme recommandation ; statut SIAD tracé ;
- C1 : aucune dérive de la caméra après des restaurations répétées, largeur de vue paire ou impaire.
Tests automatisés hors écran : ils ne remplacent pas une vérification humaine."""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDockWidget

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.journal import TypeEvt
from wargame.moteur.unites import Camp

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
SCENARIO = APP_DIR / "scenarios" / "bouclier_anp2025.json"


def _fenetre():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.resize(1600, 900)
    w.show()
    w.open_scenario(SCENARIO)
    QTest.qWait(100)
    return w


@pytest.fixture
def fenetre():
    w = _fenetre()
    yield w
    w.close()


@pytest.fixture(scope="module")
def partie_jouee():
    """Fenêtre après quelques tours (IA rouge, Bleu passif) : historique de rejeu et contacts disponibles."""
    w = _fenetre()
    for _ in range(25):
        w._phase()
    yield w
    w.close()


def _refuser_arbitre(w):
    """Protection Arbitre configurée et non déverrouillée : refus immédiat, sans boîte de mot de passe."""
    w.acces.autorise = lambda: False
    w.acces.bloque = lambda: 1.0


def _vue(w, camp):
    w.vue.setCurrentIndex([k for _l, k in __import__("wargame.ui.main_window", fromlist=["VUES"]).VUES].index(camp))
    QTest.qWait(20)
    assert w.vue_camp == camp


# ================================================================ A1 — exports et superposition
@pytest.mark.parametrize("camp", ["blue", "red"])
def test_a1_exports_refuses_en_vue_filtree_sans_fichier(fenetre, tmp_path, monkeypatch, camp):
    import wargame.ui.main_window as mw
    w = fenetre
    _vue(w, camp)
    _refuser_arbitre(w)
    existant = tmp_path / "rapport.html"
    existant.write_text("ORIGINAL", encoding="utf-8")
    dialogues = []
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: dialogues.append(a) or (str(existant), "")))
    for export in (w._exporter_journal, w._exporter_json, w._enregistrer_scenario):
        export()
        assert "refusé" in w.statusBar().currentMessage()
    assert dialogues == []                                              # refus AVANT le choix du fichier
    assert existant.read_text(encoding="utf-8") == "ORIGINAL"          # rien d'écrasé
    assert sorted(p.name for p in tmp_path.iterdir()) == ["rapport.html"]   # rien de créé
    assert w.vue_camp == camp


def test_a1_exports_autorises_pour_l_arbitre(fenetre, tmp_path, monkeypatch):
    import wargame.ui.main_window as mw
    w = fenetre
    _vue(w, "blue")                                    # protection non configurée : l'accès Arbitre est accordé
    html, js = tmp_path / "rex.html", tmp_path / "journal.json"
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(html), "")))
    w._exporter_journal()
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(js), "")))
    w._exporter_json()
    assert html.exists() and js.exists()
    _vue(w, None)                                       # vue Arbitre : export direct
    html.unlink()
    monkeypatch.setattr(mw.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(html), "")))
    w._exporter_journal()
    assert html.exists()


def test_a1_superposition_verite_terrain_refusee_puis_autorisee(partie_jouee):
    w = partie_jouee
    _vue(w, None)
    _vue(w, "blue")
    w.naviguer("simulation")
    w.curseur.setValue(max(0, w.curseur.maximum() - 2))
    autorise, bloque = w.acces.autorise, w.acces.bloque
    _refuser_arbitre(w)
    try:
        w.cb_verite.setChecked(True)
        QTest.qWait(20)
        assert not w.cb_verite.isChecked()                              # refusée et décochée
        assert w.view._verite == [] and "réelle" not in w.rejeu_ecart.text()
        assert "refusé" in w.statusBar().currentMessage()
    finally:
        w.acces.autorise, w.acces.bloque = autorise, bloque
    w.cb_verite.setChecked(True)                                         # accès accordé : superposition affichée
    QTest.qWait(20)
    assert w.cb_verite.isChecked() and w.view._verite
    _vue(w, None)
    _vue(w, "red")                                                       # retour en vue filtrée : case décochée
    assert not w.cb_verite.isChecked() and w.view._verite == []


# ================================================================ A2 — jauge de rapport de force
def test_a2_force_estimee_ne_depend_que_des_pistes(partie_jouee):
    from wargame.moteur.combat import POTENTIEL
    from wargame.moteur.menace import Piste, force_estimee
    pistes = [Piste(1, "tank", 0, 80.0), Piste(2, None, 2, None)]
    assert force_estimee(pistes) == POTENTIEL["tank"] + 40             # nominal ; type inconnu : défaut du moteur
    assert force_estimee([]) == 0


@pytest.mark.parametrize("camp", ["blue", "red"])
def test_a2_jauge_identique_a_perception_identique_etats_reels_differents(partie_jouee, camp):
    w, p = partie_jouee, partie_jouee.partie
    ami = Camp(camp)
    assert p.percu[ami].contacts, "le scénario doit fournir des contacts pour ce test"
    _vue(w, camp)
    w._maj_rapport_force()
    avant = w.lbl_combat_pct.text()
    adverses = [u for u in p.unites.values() if u.camp != ami]
    sauvegarde = {u.id: dict(u.stats) for u in adverses}
    try:
        for u in adverses:                               # états réels très différents, perceptions inchangées
            u.stats.update({"Santé": 5, "Morale": 5, "Munitions": 0})
        w._maj_rapport_force()
        assert w.lbl_combat_pct.text() == avant
        _vue(w, None)                                    # vue Arbitre : calcul réel conservé (il change)
        reel_endommage = w.lbl_combat_pct.text()
    finally:
        for u in adverses:
            u.stats.clear()
            u.stats.update(sauvegarde[u.id])
    w._maj_rapport_force()
    assert w.lbl_combat_pct.text() != reel_endommage


# ================================================================ A3 — objectifs non évaluables
OBJECTIFS = [
    {"id": "analyse", "intitule": "Analyser avant de décider", "indicateur": "decisions_analysees_pct",
     "comparateur": ">=", "seuil": 50},
    {"id": "delais", "intitule": "Délais", "indicateur": "delais_depasses", "comparateur": "<=", "seuil": 0},
    {"id": "obj", "intitule": "Objectif tenu", "indicateur": "objectif_tenu", "comparateur": ">=", "seuil": 1},
    {"id": "moy", "intitule": "Délai moyen", "indicateur": "delai_decision_moyen_s", "comparateur": "<=", "seuil": 60},
    {"id": "roe", "intitule": "ROE", "indicateur": "tentatives_violation_roe", "comparateur": "<=", "seuil": 0},
]


def _analyse(p):
    from wargame.moteur.pedagogie import analyser_ecarts, charger_objectifs
    return {r["id"]: r for r in analyser_ecarts(p, charger_objectifs(OBJECTIFS))}


def test_a3_sans_donnee_en_fin_d_exercice_non_evaluable_et_exclu_du_taux():
    from tests.test_partie import nouvelle
    from wargame.moteur.pedagogie import taux_atteinte
    p, _ = nouvelle()
    p.objectifs = {}                                     # aucun objectif de terrain, aucun ordre, aucune décision
    p.force_terminee = True
    res = _analyse(p)
    for cle in ("analyse", "delais", "obj", "moy"):
        r = res[cle]
        assert r["non_evaluable"] and r["valeur"] is None and r["ecart"] is None and not r["atteint"]
        assert r["raison_non_evaluable"] and r["contexte"].startswith("Non évaluable")
    assert not res["roe"]["non_evaluable"] and res["roe"]["atteint"]      # mesure réelle : 0 tentative
    assert taux_atteinte(list(res.values())) == 100.0                       # 1 évaluable sur 1, atteint


def test_a3_sans_donnee_en_cours_de_partie_reste_en_cours():
    from tests.test_partie import nouvelle
    p, _ = nouvelle()
    res = _analyse(p)
    assert res["moy"]["provisoire"] and not res["moy"]["non_evaluable"] and res["moy"]["valeur"] is None
    assert not res["moy"]["atteint"]                                        # jamais « atteint » sans mesure
    assert "phase(s) d'ordres" in res["delais"]["contexte"]


def test_a3_avec_donnees_comportement_inchange():
    from tests.test_partie import nouvelle
    from wargame.moteur.partie import Ordre
    p, ids = nouvelle()
    u = p.unites["b1"]
    voisin = next(h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite) if h != u.hex_id)
    p.donner_ordre(Ordre("b1", "mouvement", voisin))
    p.journaliser_decision(u.camp, "b1 — Option Alpha", duree_reflexion_s=12.0)
    p.jouer_tour()
    p.force_terminee = True
    res = _analyse(p)
    assert not any(r["non_evaluable"] for r in res.values())
    assert res["analyse"]["valeur"] == 100.0 and res["analyse"]["atteint"]
    assert res["moy"]["valeur"] == 12.0 and res["moy"]["atteint"]
    assert res["obj"]["valeur"] in (0.0, 1.0) and res["delais"]["valeur"] == 0.0


def test_a3_rex_affiche_non_evaluable_avec_raison(tmp_path):
    from tests.test_partie import nouvelle
    from wargame.moteur.pedagogie import charger_objectifs
    from wargame.moteur.rapport_rex import generer_rapport_rex
    p, _ = nouvelle()
    p.objectifs = {}
    p.force_terminee = True
    sortie = generer_rapport_rex(p, tmp_path / "rex.html", objectifs_pedagogiques=charger_objectifs(OBJECTIFS))
    html = Path(sortie).read_text(encoding="utf-8")
    assert "Non évaluable : aucune décision validée dans le SIAD" in html
    assert "4 non évaluable(s)" in html and "1/1 objectif(s) évaluable(s)" in html
    seul = charger_objectifs([o for o in OBJECTIFS if o["id"] == "moy"])         # rien d'évaluable : pas de « 0 % »
    html = Path(generer_rapport_rex(p, tmp_path / "rex2.html", objectifs_pedagogiques=seul)).read_text(encoding="utf-8")
    assert "Aucun objectif évaluable" in html and "atteints définitivement : <b>0 %" not in html


# ================================================================ A4 / A6 — poste joueur
@pytest.fixture
def poste(fenetre):
    from tests.test_poste_joueur import _ClientFactice
    from wargame.reseau.protocole import etat_percu_vers_message
    from wargame.ui.client_window import ClientWindow
    c = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=_ClientFactice("blue"))
    c.show()
    msg = etat_percu_vers_message(fenetre.partie, Camp.BLEU, 0)
    c._afficher_etat(msg)
    yield c, msg
    c.close()


def test_a6_poste_joueur_sans_validation_fictive(poste):
    from PySide6.QtWidgets import QPushButton
    c, msg = poste
    uu = next(x for x in msg["unites"] if not x.get("contact") and x["camp"] == "blue" and x["type"] == "tank")
    c._choisir_unite(uu["id"])
    uo = c._unite_obj(uu)
    dest = next(h for h in c.graphe.portee(uo.hex_id, uo.points_mouvement_effectifs, uo.mobilite) if h != uo.hex_id)
    c._on_right(int(dest), False)
    assert c.aide.analyse is not None                                       # l'analyse Alpha/Bravo reste disponible
    assert c.aide.btn_valider is None
    assert not [b for b in c.aide.findChildren(QPushButton) if "Valider la décision" in b.text()]
    assert [b for b in c.aide.findChildren(QPushButton) if "Sélection" in b.text()]   # choix d'option conservé
    assert uu["id"] in c.ordres_en_cours                                  # l'ordre est préparé pour TRANSMETTRE


def test_a6_poste_principal_garde_la_validation(fenetre):
    w, p = fenetre, fenetre.partie
    u = next(x for x in p.vivantes() if x.camp == Camp.BLEU and x.type == "tank")
    w._choisir_unite(u.id)
    h = next(h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
             if h != u.hex_id and not p.occupant(h))
    w._on_right(int(h), False)
    assert w.aide.btn_valider is not None and w.aide.btn_valider.isEnabled()


def test_a4_panneaux_du_poste_rouvrables_depuis_le_menu(poste):
    c, _ = poste
    menu = next(a.menu() for a in c.menuBar().actions() if a.text().replace("&", "") == "Affichage")
    actions = {a.text(): a for a in menu.actions()}
    docks = {"Situation": c.dock_situation, "Commandement": c.dock_commandement, "Suivi": c.dock_suivi}
    assert set(docks) <= set(actions)
    assert [actions[t].shortcut().toString() for t in docks] == ["Ctrl+1", "Ctrl+2", "Ctrl+3"]
    for titre, d in docks.items():                                          # chaque panneau, séparément
        assert d.features() & QDockWidget.DockWidgetClosable and not d.features() & QDockWidget.DockWidgetFloatable
        d.close()
        QTest.qWait(10)
        assert not d.isVisible() and not actions[titre].isChecked()
        actions[titre].trigger()
        QTest.qWait(10)
        assert d.isVisible()
    for d in docks.values():                                                # plusieurs panneaux fermés
        d.close()
    QTest.qWait(10)
    assert not any(d.isVisible() for d in docks.values())
    for titre in docks:
        actions[titre].trigger()
    QTest.qWait(10)
    assert all(d.isVisible() for d in docks.values())


# ================================================================ A5 — statut de recommandation tracé
def test_a5_option_par_defaut_jamais_tracee_comme_recommandee(fenetre):
    from wargame.moteur.aide_decision import AnalyseDeplacement
    w, p = fenetre, fenetre.partie
    u = next(x for x in p.vivantes() if x.camp == Camp.BLEU and x.type == "tank")
    w._choisir_unite(u.id)
    h = next(h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
             if h != u.hex_id and not p.occupant(h))
    w._on_right(int(h), False)
    a: AnalyseDeplacement = w.aide.analyse
    w.aide.btn_valider.click()
    d = [e for e in p.journal.evenements if e.type == TypeEvt.DECISION][-1].donnees
    assert d["statut_siad"] == a.statut
    retenue = next(o for o in d["options"] if o["code"] == a.recommandee)
    assert retenue["recommandee"] is a.est_recommandation
    assert retenue["par_defaut"] is (not a.est_recommandation)
    assert sum(o["selectionnee"] for o in d["options"]) == 1
    assert json.loads(json.dumps(d))["statut_siad"] == a.statut                  # sérialisable (export JSON)
    if a.statut == "equivalentes":                                              # cas de la revue : Alpha par défaut
        assert not any(o["recommandee"] for o in d["options"])


# ================================================================ C1 — dérive de la caméra
@pytest.mark.parametrize("largeur", [1082, 1083])
def test_c1_aucune_derive_apres_restaurations_repetees(fenetre, largeur):
    w, v = fenetre, fenetre.view
    v.setFixedWidth(largeur + (v.width() - v.viewport().width()))
    QTest.qWait(50)
    assert v.viewport().width() == largeur
    v.scale(1.3, 1.3)
    QTest.qWait(20)
    ids = list(v.items_by_id)

    def centre():
        c = v.mapToScene(v.viewport().rect().center())
        return v.transform().m11(), c.x(), c.y()

    avant = centre()
    for k in range(12):                                   # 12 tirs isolés : gros plan puis restauration
        v.declencher_tir(ids[100 + k], ids[110 + k], "tank", True)
        t = 0
        while v.animations_tir_en_cours and t < 5000:
            QTest.qWait(50)
            t += 50
    assert centre() == avant                              # exactement : aucune dérive cumulée


def test_c1_rafale_sans_gros_plan_aucune_restauration(fenetre):
    v = fenetre.view
    appels = []
    v._restaurer_vue = lambda vue: appels.append(vue)
    ids = list(v.items_by_id)
    for k in range(8):                                     # rafale : la caméra ne bouge pas
        v.declencher_tir(ids[100 + k], ids[110 + k], "tank", True)
    t = 0
    while v.animations_tir_en_cours and t < 8000:
        QTest.qWait(50)
        t += 50
    assert v.animations_tir_en_cours == 0 and appels == []


# ================================================================ U1 — fiches Alpha / Bravo entièrement visibles
# Contrat, indépendant des polices de la plateforme : si les fiches PEUVENT tenir dans la hauteur visible du panneau,
# elles sont entièrement visibles, boutons « Sélectionner » compris ; si l'en-tête peut tenir aussi, il reste visible ;
# sans manque de hauteur, aucune compaction (présentation grand écran inchangée). La mesure sur fenêtre réelle à
# 1280 × 800 (panneau de 263 px) est faite par la sonde de validation, hors pytest.
def _mesures(zone, aide):
    from PySide6.QtCore import QPoint
    interne = zone.widget()
    hauts = [c.mapTo(interne, QPoint(0, 0)).y() for c in aide.cartes.values()]
    bas = [c.mapTo(interne, QPoint(0, c.height())).y() for c in aide.cartes.values()]
    boutons = [c.bouton.mapTo(interne, QPoint(0, c.bouton.height())).y() for c in aide.cartes.values()]
    return aide.entete.mapTo(interne, QPoint(0, 0)).y(), min(hauts), max(bas), max(boutons)


def _visibles(zone, aide):
    v, h = zone.verticalScrollBar().value(), zone.viewport().height()
    ent, haut, bas, boutons = _mesures(zone, aide)
    return v <= haut and boutons <= bas <= v + h, v <= ent


def _analyser_char(w, rang=0):
    p = w.partie
    u = [x for x in p.vivantes() if x.camp == Camp.BLEU and x.type == "tank"][rang]
    w._choisir_unite(u.id)
    h = next(h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
             if h != u.hex_id and not p.occupant(h))
    w._on_right(int(h), False)
    QTest.qWait(300)
    return u


def _hauteurs_contraintes(w, zone):
    """Hauteurs de panneau où l'en-tête + fiches (resserrées) tiennent juste, puis où seules les fiches tiennent."""
    from wargame.ui.aide_decision_widget import _terminer_mise_en_page
    zone.setFixedHeight(2000)
    QTest.qWait(50)
    _analyser_char(w)
    for c in w.aide.cartes.values():
        c.compacter()
    _terminer_mise_en_page()
    ent, haut, bas, _b = _mesures(zone, w.aide)
    cadre = zone.height() - zone.viewport().height()
    return bas - ent + 4 + cadre, bas - haut + 4 + cadre


def test_u1_hauteur_suffisante_aucune_compaction(fenetre):
    from PySide6.QtCore import QPoint
    w, zone = fenetre, fenetre.dock_details.widget()
    zone.setFixedHeight(2000)
    QTest.qWait(50)
    _analyser_char(w)
    for c in w.aide.cartes.values():
        assert c.layout().spacing() == 4 and c.layout().contentsMargins().top() == 8
    assert _visibles(zone, w.aide) == (True, True)
    attendu = max(0, w.aide.entete.mapTo(zone.widget(), QPoint(0, 0)).y() - 8)      # comportement d'avant U1
    assert zone.verticalScrollBar().value() == min(attendu, zone.verticalScrollBar().maximum())


def test_u1_hauteur_reduite_fiches_boutons_et_entete_visibles(fenetre):
    w, zone = fenetre, fenetre.dock_details.widget()
    avec_entete, fiches_seules = _hauteurs_contraintes(w, zone)
    zone.setFixedHeight(avec_entete)
    QTest.qWait(50)
    for rang in (0, 1):                                      # changement d'unité : nouvelle analyse, même garantie
        u = _analyser_char(w, rang)
        assert _visibles(zone, w.aide) == (True, True)
        assert w.aide._nom_unite == u.nom
    zone.setFixedHeight(fiches_seules)                       # plus petit : les fiches complètes passent avant l'en-tête
    QTest.qWait(50)
    _analyser_char(w)
    assert _visibles(zone, w.aide)[0]


def test_u1_selection_alpha_puis_bravo_inchangee(fenetre):
    w, zone = fenetre, fenetre.dock_details.widget()
    zone.setFixedHeight(_hauteurs_contraintes(w, zone)[0])
    QTest.qWait(50)
    u = _analyser_char(w)
    a = w.aide.analyse
    for code in ("bravo", "alpha", "bravo"):
        w.aide.cartes[code].bouton.click()
        QTest.qWait(50)
        assert w.partie.ordres[u.id].itineraire == list(a.options[code].cellules)
        assert w.aide.cartes[code].bouton.text() == "✓ Sélectionnée"


def test_u1_poste_joueur_fiches_visibles_et_transmission(poste):
    c, msg = poste
    zone = c.panneau_commandement
    chars = [u for u in msg["unites"] if not u.get("contact") and u["camp"] == "blue" and u["type"] == "tank"][:2]
    for x in chars:
        c._choisir_unite(x["id"])
        uo = c._unite_obj(x)
        dest = next(h for h in c.graphe.portee(uo.hex_id, uo.points_mouvement_effectifs, uo.mobilite) if h != uo.hex_id)
        c._on_right(int(dest), False)
        QTest.qWait(300)
        assert _visibles(zone, c.aide) == (True, True)       # avant : défilement figé avant la fin de la mise en page
        c.aide.cartes["bravo"].bouton.click()
        QTest.qWait(50)
        assert x["id"] in c.ordres_en_cours
    n = len(c.client.envoyes)
    c.bouton_valider.click()
    QTest.qWait(100)
    assert len(c.client.envoyes) == n + 1
