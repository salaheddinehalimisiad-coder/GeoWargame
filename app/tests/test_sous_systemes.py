"""Sous-systèmes d'unités : dégradation de la mobilité, de la détection et de la puissance de feu."""
from wargame.moteur import combat
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp, SEUIL_PANNE, Unite
from wargame.moteur.visibilite import capteur_de
from wargame.sig.hexgrid import Axial
from tests.test_partie import connaitre, nouvelle


def test_valeurs_par_defaut_sans_impact():
    u = Unite("x", "X", Camp.BLEU, "tank", 0)
    assert u.points_mouvement_effectifs == u.points_mouvement
    assert u.facteur_consommation == u.facteur_detection == u.facteur_armement == 1.0
    assert u.malus_moral_equipage == 0.0
    assert u.stats_effectifs() == u.stats


def test_chenilles_touchees_divisent_le_mouvement():
    u = Unite("x", "X", Camp.BLEU, "tank", 0, points_mouvement=10.0)
    u.sous_systemes["chenilles"] = SEUIL_PANNE - 1
    assert u.points_mouvement_effectifs == 5.0


def test_chenilles_detruites_immobilisent():
    u = Unite("x", "X", Camp.BLEU, "tank", 0, points_mouvement=10.0)
    u.sous_systemes["chenilles"] = 0.0
    assert u.points_mouvement_effectifs == 0.0


def test_unite_non_motorisee_insensible_aux_sous_systemes():
    u = Unite("x", "X", Camp.BLEU, "infantry", 0, points_mouvement=6.0)
    u.sous_systemes["chenilles"] = 0.0
    assert u.points_mouvement_effectifs == 6.0       # pas motorisée : aucun effet


def test_moteur_touche_double_la_consommation():
    u = Unite("x", "X", Camp.BLEU, "tank", 0)
    u.sous_systemes["moteur"] = 10.0
    assert u.facteur_consommation == 2.0


def test_optique_touchee_reduit_la_portee_de_detection():
    u = Unite("x", "X", Camp.BLEU, "observation", 0)
    base = capteur_de(Unite("y", "Y", Camp.BLEU, "observation", 0))
    u.sous_systemes["optique"] = 10.0
    cap = capteur_de(u)
    assert cap.portee_cellules == max(1, round(base.portee_cellules * 0.5))


def test_armement_touche_reduit_le_vpc():
    u = Unite("x", "X", Camp.BLEU, "tank", 0)
    plein = combat.vpc(u.type, u.stats_effectifs())
    u.sous_systemes["armement"] = 10.0
    reduit = combat.vpc(u.type, u.stats_effectifs()) * u.facteur_armement
    assert reduit == plein * 0.4


def test_equipage_touche_penalise_le_moral_effectif():
    u = Unite("x", "X", Camp.BLEU, "tank", 0)
    u.sous_systemes["equipage"] = 10.0
    assert u.stats_effectifs()["Morale"] == u.stats["Morale"] - 40.0


def test_mouvement_bloque_si_chenilles_detruites():
    p, ids = nouvelle()
    p.unites["b1"].sous_systemes["chenilles"] = 0.0
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.jouer_tour()
    assert p.unites["b1"].hex_id == ids[Axial(0, 0)]      # n'a pas bougé


def test_tir_cible_degrade_un_sous_systeme():
    touche = 0
    for g in range(15):
        p, ids = nouvelle(g)
        p.unites["r1"].type = "tank"                       # cible motorisée
        p.unites["r1"].hex_id = ids[Axial(1, 0)]
        connaitre(p, Camp.BLEU, "r1")                                  # lot P0 : un tir exige une cible connue
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(1, 0)], cible_systeme="armement"))
        p.jouer_tour()
        touche += p.unites["r1"].sous_systemes["armement"] < 100
    assert touche >= 3                                      # ~60 % de réussite attendue
