"""Phase 1 — défauts de crédibilité démontrés, reproduits ici :
- caméra des tirs : une rafale laissait la carte bloquée en gros plan (vue mémorisée déjà zoomée) ;
- (les autres défauts de la phase 1 sont testés dans les sections suivantes).
Tests automatisés hors écran : ils ne remplacent pas une vérification visuelle humaine."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from wargame.config import APP_DIR, OUTPUT_DIR

CARTE = OUTPUT_DIR / "carte_wargame.gpkg"
SCENARIO = APP_DIR / "scenarios" / "bouclier_anp2025.json"


@pytest.fixture
def fenetre():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    w = MainWindow(CARTE)
    w.resize(1600, 900)
    w.show()
    w.open_scenario(SCENARIO)
    QTest.qWait(200)
    yield w
    w.close()


# ================================================================ caméra des tirs
def _vue(v):
    c = v.mapToScene(v.viewport().rect().center())
    return v.transform().m11(), c.x(), c.y()


def _attendre_fin(v, maxi_ms=8000):
    t = 0
    while v.animations_tir_en_cours and t < maxi_ms:
        QTest.qWait(50)
        t += 50
    QTest.qWait(50)
    assert v.animations_tir_en_cours == 0


def _tirs(v, n, decalage=0):
    ids = list(v.items_by_id)
    for k in range(n):
        v.declencher_tir(ids[100 + decalage + k], ids[110 + decalage + k], "tank", True)


def _egal(a, b):
    return all(abs(x - y) <= 1e-3 * max(1.0, abs(y)) for x, y in zip(a, b))


def test_tir_isole_zoom_temporaire_puis_vue_restauree(fenetre):
    v = fenetre.view
    avant = _vue(v)
    _tirs(v, 1)
    QTest.qWait(150)
    assert v.transform().m11() > avant[0] * 2          # gros plan sur l'impact pendant le tir isolé
    _attendre_fin(v)
    assert _egal(_vue(v), avant)


@pytest.mark.parametrize("n", [3, 20])
def test_rafale_sans_mouvement_de_camera_et_vue_identique(fenetre, n):
    v = fenetre.view
    avant = _vue(v)
    _tirs(v, n)
    for _ in range(6):                                 # pendant la rafale : la caméra ne bouge pas
        QTest.qWait(80)
        assert _egal(_vue(v), avant)
    _attendre_fin(v)
    assert _egal(_vue(v), avant)                       # avant correction : échelle 0.32 -> 5.40


def test_animations_qui_se_chevauchent_une_seule_restauration(fenetre):
    v = fenetre.view
    avant = _vue(v)
    _tirs(v, 1)                                        # tir isolé : gros plan…
    QTest.qWait(100)
    _tirs(v, 3, decalage=5)                            # …rejoint par d'autres tirs avant sa fin
    QTest.qWait(950)                                   # le premier tir est terminé, pas les suivants
    assert v.animations_tir_en_cours > 0
    _attendre_fin(v)
    assert _egal(_vue(v), avant)


def test_zoom_utilisateur_pendant_la_sequence_est_respecte(fenetre):
    v = fenetre.view
    _tirs(v, 4)
    QTest.qWait(100)
    v.zoomer(1.5)                                      # l'utilisateur agit : sa vue prime
    voulu = _vue(v)
    _attendre_fin(v)
    assert _egal(_vue(v), voulu)


def test_fin_de_partie_apres_tours_avec_nombreux_tirs(fenetre):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox
    import wargame.ui.main_window as mw
    from wargame.moteur.partie import Ordre, Phase
    from wargame.moteur.unites import Camp
    w, p = fenetre, fenetre.partie
    mw.QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    v = w.view
    avant = _vue(v)
    tirs_animes = 0
    for _ in range(200):
        if p.terminee():
            break
        if p.phase == Phase.ORDRES:
            for u in [x for x in p.vivantes() if x.camp == Camp.BLEU and x.portee_tir > 0]:
                c = next((c for c in p.percu[Camp.BLEU].contacts.values()
                          if p.terrain.distance(u.hex_id, c.hex_estime) <= u.portee_tir), None)
                if c is not None:
                    w._donner_ordre_tir(Ordre(u.id, "attaque", c.hex_estime))
        QTest.keyClick(w, Qt.Key_Space)
        tirs_animes = max(tirs_animes, v.animations_tir_en_cours)
        QTest.qWait(20)
    assert p.terminee() and tirs_animes >= 3
    _attendre_fin(v)
    assert _egal(_vue(v), avant)


# ================================================================ SIAD Alpha / Bravo : recommandation qualifiée
from tests.test_partie import nouvelle  # noqa: E402
from wargame.moteur.aide_decision import (CRITERES, TOLERANCE_SCORE, OptionDeplacement, _qualifier,  # noqa: E402
                                          evaluer_options_deplacement, poids_ahp)
from wargame.sig.hexgrid import Axial  # noqa: E402

POIDS, _CR = poids_ahp()


def _option(code, score, contrib, expo=10.0, pm=4.0, carb=5.0):
    o = OptionDeplacement(code, f"Option {code.capitalize()} — test", 0.0, [1, 2, 3])
    o.score, o.contributions, o.exposition, o.cout_pm, o.carburant = score, dict(contrib), expo, pm, carb
    return o


def test_itineraires_identiques_equivalentes_sans_recommandation():
    p, ids = nouvelle()
    a = evaluer_options_deplacement(p.unites["b1"], ids[Axial(3, 0)], p.graphe, {})
    assert a.alpha.cellules == a.bravo.cellules
    assert a.statut == "equivalentes" and not a.est_recommandation
    assert a.recommandee == "alpha"                         # option posée inchangée (par défaut)


def test_difference_significative_recommandee_avec_critere_explique():
    p, ids = nouvelle()
    menace = {hid: 0.0 for hid in p.graphe.cells}
    for q in (1, 2):
        menace[ids[Axial(q, 0)]] = 40.0
    a = evaluer_options_deplacement(p.unites["b1"], ids[Axial(3, 0)], p.graphe, menace)
    assert a.recommandee == "bravo" and a.statut == "recommandee" and a.est_recommandation
    assert a.ecart_score >= TOLERANCE_SCORE and a.critere_decisif == "securite"
    assert "sécurité" in a.justification and "Option Bravo recommandée" in a.justification
    for o in (a.alpha, a.bravo):                            # les contributions reconstituent le score affiché
        assert abs(sum(o.contributions.values()) - o.score) < 0.06


def test_scores_identiques_itineraires_differents_jamais_silencieux():
    c = {"securite": 50.0, "rapidite": 25.0, "economie": 10.0}
    statut, critere, texte = _qualifier(_option("bravo", 85.0, c), _option("alpha", 85.0, c), POIDS)
    assert statut == "equivalentes" and critere is None
    assert texte.startswith("Options équivalentes — aucun avantage opérationnel significatif identifié")


def test_scores_tres_proches_avec_compromis_equivalentes():
    # Alpha retenue (+0.4 pt) mais Bravo meilleure sur le critère prioritaire (sécurité) : compromis, pas de préférence
    r = _option("alpha", 80.4, {"securite": 40.0, "rapidite": 30.0, "economie": 10.4})
    autre = _option("bravo", 80.0, {"securite": 45.0, "rapidite": 25.0, "economie": 10.0})
    statut, critere, texte = _qualifier(r, autre, POIDS)
    assert statut == "equivalentes" and "Option Bravo est meilleure en sécurité" in texte
    assert "posée par défaut" in texte


def test_scores_tres_proches_departages_par_le_critere_prioritaire():
    r = _option("bravo", 80.5, {"securite": 46.0, "rapidite": 24.5, "economie": 10.0})
    autre = _option("alpha", 80.0, {"securite": 45.0, "rapidite": 25.0, "economie": 10.0})
    statut, critere, texte = _qualifier(r, autre, POIDS)
    assert statut == "departage" and critere == "securite"
    assert "non significatif" in texte and "sécurité" in texte


def test_ecart_compare_sur_scores_non_arrondis():
    # 80.6 et 79.5 s'affichent 81 et 80 (écart affiché 1) ; l'écart réel 1.1 dépasse la tolérance
    r = _option("alpha", 80.6, {"securite": 46.0, "rapidite": 24.6, "economie": 10.0})
    autre = _option("bravo", 79.5, {"securite": 45.0, "rapidite": 24.5, "economie": 10.0})
    assert _qualifier(r, autre, POIDS)[0] == "recommandee"
    r.score = 80.4                                          # affichés 80 et 80 ; écart réel 0.9 < 1
    assert _qualifier(r, autre, POIDS)[0] == "departage"


def test_affichage_coherent_badge_texte_option_posee(fenetre):
    from wargame.moteur.unites import Camp
    w, p = fenetre, fenetre.partie
    u = next(x for x in p.vivantes() if x.camp == Camp.BLEU and x.type == "tank")
    w._choisir_unite(u.id)
    voisin = next(h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
                  if h != u.hex_id and not p.occupant(h))
    w._on_right(int(voisin), False)
    a = w.aide.analyse
    marques = {code: [lbl.text() for lbl in carte.findChildren(type(w.aide.entete))
                      if lbl.text().startswith(("★", "◆", "◇"))] for code, carte in w.aide.cartes.items()}
    retenue = a.recommandee
    assert p.ordres[u.id].itineraire == list(a.options[retenue].cellules)      # ordre posé = option retenue
    autre = "bravo" if retenue == "alpha" else "alpha"
    assert marques[autre] == []
    if a.est_recommandation:
        assert marques[retenue][0].startswith(("★", "◆"))
    else:
        assert marques[retenue] == ["◇ PAR DÉFAUT"]
        textes = " ".join(l.text() for l in w.aide.findChildren(type(w.aide.entete)))
        assert "Options équivalentes — aucun avantage opérationnel significatif identifié" in textes
        assert "Recommandation :" not in textes


# ================================================================ navigation haut / bas : source de vérité unique
def test_onglet_bas_toujours_celui_de_la_page_principale(fenetre):
    from wargame.ui.main_window import ONGLET_BAS_PAR_ESPACE
    w = fenetre
    ordre = ["simulation", "rapports", "planification", "analyse", "simulation", "situation", "decision", "rapports"]
    for cle in ordre:                                   # dont Simulation (Rejeu) -> Rapports : Rejeu ne reste pas actif
        w.naviguer(cle)
        attendu = w._onglet_bas(ONGLET_BAS_PAR_ESPACE[cle][0])
        assert w.onglets_suivi.currentWidget() is attendu, cle
        assert w.panneau_bas.entete.onglets.currentIndex() == w.onglets_suivi.currentIndex(), cle
    assert set(ONGLET_BAS_PAR_ESPACE) == {"situation", "planification", "simulation", "decision", "analyse", "rapports"}


# ================================================================ périodes des indicateurs
def test_objectif_de_fin_d_exercice_provisoire_pendant_la_partie(fenetre):
    from wargame.moteur.pedagogie import analyser_ecarts
    p = fenetre.partie
    res = {r["id"]: r for r in analyser_ecarts(p, p.objectifs_pedagogiques)}
    assert res["maghnia"]["periode"] == "fin" and res["maghnia"]["provisoire"]       # jamais ✔ au tour 1
    assert "phase(s) d'ordres" in res["delais"]["contexte"]                          # dénominateur explicite
    p.force_terminee = True
    try:
        res = {r["id"]: r for r in analyser_ecarts(p, p.objectifs_pedagogiques)}
        assert not res["maghnia"]["provisoire"]                                       # évaluée en fin de partie
    finally:
        p.force_terminee = False


def test_cumul_plafonne_depasse_definitivement_manque():
    from wargame.moteur.pedagogie import _provisoire
    p, _ = nouvelle()
    assert _provisoire(p, "delais_depasses", "<=", atteint=True)          # 0 dépassement : encore en cours
    assert not _provisoire(p, "delais_depasses", "<=", atteint=False)     # seuil franchi : définitivement manqué


def test_tour_au_dela_du_dernier_affiche_fin_de_l_exercice():
    from wargame.moteur.journal import Evenement, TypeEvt, etiquette_tour, texte_pour
    e = Evenement(16, "ordres", TypeEvt.SYSTEME, None, "Tour 16 (J+0 13h30)")
    assert texte_pour(e, None, 15) == "Fin de l'exercice : 15 tours joués (J+0 13h30)"
    assert etiquette_tour(e, 15) == "FIN" and e.tour == 16                # numéro interne inchangé
    e2 = Evenement(7, "ordres", TypeEvt.SYSTEME, None, "Tour 7 (J+0 09h00)")
    assert texte_pour(e2, None, 15) == "Tour 7 (J+0 09h00)" and etiquette_tour(e2, 15) == "T07"


def test_libelle_controle_instantane(fenetre):
    from PySide6.QtWidgets import QLabel
    textes = [l.text() for l in fenetre.findChildren(QLabel)]
    assert any("Contrôle instantané" in t for t in textes)


# ================================================================ débriefing : brouillard de guerre en vue filtrée
def test_debriefing_vue_bleu_ne_revele_pas_la_verite_rouge(fenetre):
    from wargame.moteur.bilan import indicateurs
    from wargame.ui.pages_siad import INDICATEURS
    w, p = fenetre, fenetre.partie
    w.vue.setCurrentIndex(1)                            # Bleu — état perçu
    w._maj_debrief()
    reel = indicateurs(p)["red"]
    assert set(w._lignes_debrief) == {k for k, _ in INDICATEURS}             # tous les indicateurs conservés
    for k, i in w._lignes_debrief.items():
        txt = w.debrief.item(i, 2).text()
        if k == "unites_detruites":
            assert txt.endswith("(constatées)")
        else:
            assert txt == "Non connu", (k, txt, reel[k])
        assert w.debrief.item(i, 1).text() == str(indicateurs(p)["blue"][k])       # propre camp : réel
    assert w.debrief.horizontalHeaderItem(2).text() == "Rouge (perçu)"
    w.vue.setCurrentIndex(0)                            # Arbitre : données complètes inchangées
    w._maj_debrief()
    assert w.debrief.item(w._lignes_debrief["unites_initiales"], 2).text() ==         str(indicateurs(p)["red"]["unites_initiales"])
    assert w.debrief.horizontalHeaderItem(2).text() == "Rouge"


def test_pages_plein_ecran_panneau_bas_reste_reduit(fenetre):
    w = fenetre
    for cle in ("simulation", "analyse", "rapports", "situation", "rapports"):
        w.naviguer(cle)
        QTest.qWait(50)
        if cle in ("analyse", "rapports"):
            assert w.panneau_bas.etat == "reduit" and not w.panneau_bas.contenu_visible, cle
            assert w.dock_suivi.height() <= 40, (cle, w.dock_suivi.height())
