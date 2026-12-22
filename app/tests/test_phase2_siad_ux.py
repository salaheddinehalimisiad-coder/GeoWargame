"""Mission SIAD / UX — causes racines corrigées, reproduites ici :
- panneaux détachables : un double-clic transformait « Aide à la décision » en petite fenêtre native (Alpha/Bravo) ;
- poste joueur : « Sélectionner » une option appelait une méthode inexistante (AttributeError) ;
- comparaison Alpha/Bravo intégrée : sélection distincte de la recommandation, ordre posé = option sélectionnée ;
- analyse d'une autre unité refermée au changement d'unité ; disposition des fiches selon la largeur ;
- barres de commande à 1280 px : actions principales jamais en débordement ;
- débriefing en sections, chronologie reliée au rejeu, graphique à un seul point.
Tests hors écran : ils ne remplacent pas une vérification visuelle humaine."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDockWidget, QLabel

from wargame.config import APP_DIR, OUTPUT_DIR
from wargame.moteur.aide_decision import evaluer_options_deplacement
from wargame.moteur.journal import TypeEvt
from wargame.moteur.unites import Camp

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
    QTest.qWait(150)
    yield w
    w.close()


def _char(p, rang=0):
    return [u for u in p.vivantes() if u.camp == Camp.BLEU and u.type == "tank"][rang]


def _destination_libre(p, u, loin=False):
    zone = [h for h in p.graphe.portee(u.hex_id, u.points_mouvement_effectifs, u.mobilite)
            if h != u.hex_id and not p.occupant(h)]
    return int(zone[-1] if loin else zone[0])


def _menace_forcee(w, menace_hex):
    """Menace perçue artificielle sur une cellule : Alpha et Bravo divergent (contournement)."""
    w._carte_menace_percue = lambda camp: {menace_hex: 60.0}


def _textes(widget):
    return [l.text() for l in widget.findChildren(QLabel)]


# ================================================================ panneaux non détachables (cause racine)
def test_panneaux_non_detachables_double_clic_sans_fenetre_flottante(fenetre):
    w = fenetre
    for d in w.findChildren(QDockWidget):
        assert not (d.features() & QDockWidget.DockWidgetFloatable), d.windowTitle()
    QTest.mouseDClick(w.dock_details, Qt.LeftButton, pos=QPoint(40, 10))
    QTest.qWait(100)
    assert not w.dock_details.isFloating()
    assert all(not d.isFloating() for d in w.findChildren(QDockWidget))


# ================================================================ comparaison Alpha / Bravo intégrée
def test_alpha_bravo_integres_dans_le_panneau_aide(fenetre):
    w, p = fenetre, fenetre.partie
    u = _char(p)
    w._choisir_unite(u.id)
    w._on_right(_destination_libre(p, u), False)
    assert set(w.aide.cartes) == {"alpha", "bravo"}
    for carte in w.aide.cartes.values():
        assert carte.window() is w and not carte.isWindow()            # pas de fenêtre indépendante
        textes = " ".join(_textes(carte))
        for attendu in ("Cellules", "Coût PM", "Carb. %", "Expo. /100", "Durée tours", "Score /100"):
            assert attendu in textes, attendu


def test_selection_bravo_distincte_de_la_recommandation_et_ordre_pose(fenetre):
    w, p = fenetre, fenetre.partie
    u = _char(p)
    dest = _destination_libre(p, u, loin=True)
    a0 = evaluer_options_deplacement(u, dest, p.graphe, {})
    if len(a0.alpha.cellules) > 2:
        _menace_forcee(w, a0.alpha.cellules[1])                       # force deux itinéraires distincts
    w._choisir_unite(u.id)
    w._on_right(dest, False)
    a = w.aide.analyse
    retenue_siad = a.recommandee
    autre = "bravo" if retenue_siad == "alpha" else "alpha"
    w.aide.cartes[autre].bouton.click()                                # le commandant retient l'AUTRE option
    QTest.qWait(50)
    assert p.ordres[u.id].itineraire == list(a.options[autre].cellules)    # ordre posé = option sélectionnée
    assert w.aide.cartes[autre].bouton.text() == "✓ Sélectionnée"
    assert w.aide.cartes[retenue_siad].bouton.text() == "Sélectionner"
    assert w.aide.analyse.recommandee == retenue_siad                  # la recommandation n'a pas changé
    textes = " ".join(_textes(w.aide))
    assert "Option sélectionnée" in textes
    if a.est_recommandation:
        assert "différente de la recommandation du SIAD" in textes
    w.aide.btn_valider.click()                                         # validation : décision tracée
    dec = [e for e in p.journal.evenements if e.type == TypeEvt.DECISION][-1]
    assert autre.capitalize() in dec.message


def test_changement_d_unite_referme_l_analyse_de_l_autre_unite(fenetre):
    w, p = fenetre, fenetre.partie
    u1, u2 = _char(p, 0), _char(p, 1)
    w._choisir_unite(u1.id)
    w._on_right(_destination_libre(p, u1), False)
    ordre_u1 = p.ordres[u1.id]
    w._choisir_unite(u2.id)
    assert w.aide.mode == "vide" and w._analyse_dep is None
    assert p.ordres[u1.id] is ordre_u1                                 # ordre de la première unité conservé


def test_changement_de_tour_efface_l_analyse(fenetre):
    w, p = fenetre, fenetre.partie
    u = _char(p)
    w._choisir_unite(u.id)
    w._on_right(_destination_libre(p, u), False)
    QTest.keyClick(w, Qt.Key_Space)                                   # passe à la phase suivante
    assert w.aide.mode == "vide"


def test_remplacement_d_une_analyse_par_une_nouvelle(fenetre):
    w, p = fenetre, fenetre.partie
    u = _char(p)
    w._choisir_unite(u.id)
    w._on_right(_destination_libre(p, u), False)
    premiere = w.aide.analyse
    w._on_right(_destination_libre(p, u, loin=True), False)
    assert w.aide.analyse is not premiere and len(w.aide.cartes) == 2
    assert p.ordres[u.id].cible_hex == _destination_libre(p, u, loin=True)


def test_fiches_cote_a_cote_ou_empilees_selon_la_largeur(fenetre):
    from PySide6.QtWidgets import QBoxLayout
    w, p = fenetre, fenetre.partie
    u = _char(p)
    w._choisir_unite(u.id)
    w._on_right(_destination_libre(p, u), False)
    w.aide.resize(220, w.aide.height())
    w.aide._adapter_disposition()
    assert w.aide._ligne_options.direction() == QBoxLayout.TopToBottom
    w.aide.resize(900, w.aide.height())
    w.aide._adapter_disposition()
    assert w.aide._ligne_options.direction() == QBoxLayout.LeftToRight


# ================================================================ barres de commande adaptatives
@pytest.mark.parametrize("largeur", [1280, 1536, 1880])
def test_actions_principales_jamais_en_debordement(fenetre, largeur):
    w = fenetre
    w.resize(largeur, 800)
    QTest.qWait(80)
    for wd in (w.b_terminer, w.bouton, w.horloge, w.phase_lbl, w.vue, w.roe_box):
        assert wd.isVisible(), (largeur, wd.objectName() or wd.__class__.__name__)
    assert w._largeur_requise(w._barre_entete) <= w.width()
    assert w._largeur_requise(w._barre_situation) <= w.width()


# ================================================================ débriefing, chronologie, graphiques
def test_debriefing_structure_en_sections_avec_periode(fenetre):
    from wargame.ui.pages_siad import DEFINITIONS_INDICATEURS, INDICATEURS, SECTIONS_DEBRIEF
    w = fenetre
    w._maj_debrief()
    titres = {w.debrief.item(r, 0).text() for r in range(w.debrief.rowCount())}
    assert {t.upper() for t, _ in SECTIONS_DEBRIEF} <= titres
    assert set(DEFINITIONS_INDICATEURS) == {k for k, _ in INDICATEURS}
    for k, r in w._lignes_debrief.items():
        assert w.debrief.item(r, 3).text() == DEFINITIONS_INDICATEURS[k][1]          # période affichée
        assert "Source" in w.debrief.item(r, 0).toolTip()
    assert "partie en cours" in w.debrief_mission.text() and "Victoire" not in w.debrief_mission.text()


def test_chronologie_synthetique_et_retour_au_rejeu(fenetre):
    w, p = fenetre, fenetre.partie
    for _ in range(6):
        QTest.keyClick(w, Qt.Key_Space)
    w.naviguer("rapports")
    chrono = w.page_rapports.chrono
    assert chrono.count() > 0
    it = chrono.item(chrono.count() - 1)
    assert " — " in it.text() and "[T" not in it.text()                # libellé lisible, détail en info-bulle
    assert "Détail technique" in it.toolTip()
    indice = int(it.data(Qt.UserRole))
    w._rejouer_evenement(indice)
    k = w.curseur.value()
    assert w.espace == "simulation"
    assert p.historique[k]["n_evt"] > indice                           # instantané postérieur à l'événement
    assert k == 0 or p.historique[k - 1]["n_evt"] <= indice              # …et le premier qui le contient


def test_graphique_un_seul_point_etat_explicite():
    from wargame.ui.tableau_bord import GraphiqueLignes
    QApplication.instance() or QApplication([])
    g = GraphiqueLignes()
    g.definir([("Bleu", "#3b82f6", [(1, 100.0)])])
    assert g.etat_insuffisant().startswith("Historique en cours de constitution — 1 tour disponible")
    g.definir([("Bleu", "#3b82f6", [(1, 100.0), (2, 90.0)])])
    assert g.etat_insuffisant() is None
    g.grab()                                                           # rendu sans erreur


# ================================================================ poste joueur : sélection d'option
def test_poste_joueur_selection_option_sans_erreur():
    if not CARTE.exists():
        pytest.skip("carte absente")
    from tests.test_poste_joueur import _ClientFactice
    from wargame.reseau.protocole import etat_percu_vers_message
    from wargame.ui.client_window import ClientWindow
    from wargame.ui.main_window import MainWindow
    QApplication.instance() or QApplication([])
    arb = MainWindow(CARTE)
    arb.open_scenario(SCENARIO)
    try:
        w = ClientWindow(CARTE, "127.0.0.1", 1, "bleu", client=_ClientFactice("blue"))
        msg = etat_percu_vers_message(arb.partie, Camp.BLEU, 0)
        w._afficher_etat(msg)
        u = next(x for x in msg["unites"] if not x.get("contact") and x["camp"] == "blue" and x["type"] == "tank")
        w._choisir_unite(u["id"])
        uo = w._unite_obj(u)
        dest = [h for h in w.graphe.portee(uo.hex_id, uo.points_mouvement_effectifs, uo.mobilite) if h != uo.hex_id][-1]
        w._on_right(int(dest), False)
        a = w.aide.analyse
        autre = "bravo" if a.recommandee == "alpha" else "alpha"
        w.aide.cartes[autre].bouton.click()                            # avant : AttributeError (marquer_active)
        assert w.ordres_en_cours[u["id"]].itineraire == list(a.options[autre].cellules)
        assert w.aide.cartes[autre].bouton.text() == "✓ Sélectionnée"
        assert w._statuts_ordres[u["id"]] == "pret"
        w.close()
    finally:
        arb.close()


def test_pages_plein_ecran_liberent_la_largeur_et_chronologie_lisible(fenetre):
    w = fenetre
    w.naviguer("rapports")
    assert w.dock_details.isHidden()                                   # « Aide à la décision » sans objet ici
    assert w.page_rapports.chrono.itemDelegate().retour_ligne and w.page_rapports.chrono.wordWrap()
    w.naviguer("situation")
    assert not w.dock_details.isHidden()


def test_fiches_cote_a_cote_dans_le_panneau_par_defaut(fenetre):
    from PySide6.QtWidgets import QBoxLayout
    w, p = fenetre, fenetre.partie
    u = _char(p)
    w._choisir_unite(u.id)
    w._on_right(_destination_libre(p, u), False)
    QTest.qWait(50)
    besoin = sum(c.minimumSizeHint().width() for c in w.aide.cartes.values()) + w.aide._ligne_options.spacing()
    attendu = QBoxLayout.LeftToRight if w.aide.width() >= besoin else QBoxLayout.TopToBottom
    assert w.aide._ligne_options.direction() == attendu
