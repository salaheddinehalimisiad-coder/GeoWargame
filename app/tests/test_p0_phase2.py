"""Phase 2 (préparation de la démonstration) — non-régression :
- P0-1 : un `cible_systeme` mal formé est refusé aux frontières (protocole ET logique métier) et ne peut plus
  faire échouer la résolution d'un tour ;
- P1-1 : sous ROE 2, l'issue d'un ordre de tir (accepté / alerte) ne dépend que de ce que le camp tireur a perçu,
  jamais de la position réelle de l'unité adverse."""
import pytest

from tests.outils_p0 import comptes_de_test
from tests.test_partie import connaitre, nouvelle
from wargame.moteur.partie import Ordre, Phase
from wargame.moteur.roe import ALERTE_LAD, LigneArretDefinie, PostureROE, ViolationROE, evaluer_roe
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.reseau.protocole import dict_vers_ordre
from wargame.reseau.serveur import ServeurArbitre
from wargame.sig.hexgrid import Axial

INVALIDES = [{}, [1], 5, 2.5, True, "inexistant", "CHENILLES"]


# ================================================================ P0-1 : cible_systeme
@pytest.mark.parametrize("valeur", INVALIDES)
def test_protocole_refuse_un_sous_systeme_mal_forme(valeur):
    with pytest.raises(ValueError):
        dict_vers_ordre({"unite_id": "b1", "type": "attaque", "cible_hex": 3, "cible_systeme": valeur})


@pytest.mark.parametrize("valeur,attendu", [(None, None), ("", None), ("chenilles", "chenilles"),
                                            ("armement", "armement"), ("optique", "optique")])
def test_protocole_accepte_les_sous_systemes_valides(valeur, attendu):
    o = dict_vers_ordre({"unite_id": "b1", "type": "attaque", "cible_hex": 3, "cible_systeme": valeur})
    assert o.cible_systeme == attendu


def test_protocole_refuse_un_ordre_qui_n_est_pas_un_objet():
    for d in ([], "ordre", 3, None):
        with pytest.raises(ValueError):
            dict_vers_ordre(d)


@pytest.mark.parametrize("valeur", INVALIDES)
def test_moteur_refuse_un_sous_systeme_mal_forme(valeur):
    p, _ = nouvelle()
    connaitre(p, Camp.BLEU, "r1")
    with pytest.raises(RuntimeError):
        p.donner_ordre(Ordre("b1", "attaque", p.unites["r1"].hex_id, cible_systeme=valeur))
    assert "b1" not in p.ordres


def test_moteur_refuse_un_sous_systeme_sur_un_ordre_qui_n_est_pas_un_tir():
    p, ids = nouvelle()
    with pytest.raises(RuntimeError):
        p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(1, 0)], cible_systeme="optique"))


def test_tir_cible_valide_toujours_accepte():
    p, _ = nouvelle()
    connaitre(p, Camp.BLEU, "r1")
    p.donner_ordre(Ordre("b1", "attaque", p.unites["r1"].hex_id, cible_systeme="armement"))
    assert p.ordres["b1"].cible_systeme == "armement"


def test_serveur_ordre_mal_forme_ne_bloque_pas_la_resolution(tmp_path):
    """Avant correction, `cible_systeme = {}` sur une cible motorisée levait TypeError en pleine résolution
    (tour à moitié joué, ordres jamais remis à zéro)."""
    p, _ = nouvelle()
    p.unites["r1"].type = "tank"                     # cible motorisée : chemin qui plantait
    connaitre(p, Camp.BLEU, "r1")
    g, _ = comptes_de_test(tmp_path)
    s = ServeurArbitre(p, host="127.0.0.1", port=0, comptes=g)
    cible = p.unites["r1"].hex_id
    s._recevoir_ordres(Camp.BLEU, [{"unite_id": "b1", "type": "attaque", "cible_hex": cible,
                                    "cible_systeme": {"x": 1}}])
    assert "b1" not in p.ordres                       # l'ordre fautif est rejeté à la frontière
    s._recevoir_ordres(Camp.ROUGE, [])
    assert p.tour == 2 and p.phase == Phase.ORDRES    # le tour a été résolu normalement
    assert s.camps_ayant_transmis() == set()


# ================================================================ P1-1 : neutralité de la ROE 2
def _roe2(p, ids):
    p.posture_roe = PostureROE.ROE_2_RIPOSTE_GRADUEE
    p.camp_roe = Camp.BLEU
    # LAD droite q = 6 : toutes les cellules q <= 6 de la carte de test sont « franchies » (côté national)
    p.lad = LigneArretDefinie("q", 6, 1)


def _statut(p, cible_hex):
    return evaluer_roe(p, p.unites["b1"], cible_hex).statut


def test_roe2_issue_identique_que_l_unite_reelle_soit_sur_la_cellule_ou_non():
    """Même piste perçue (cellule estimée, précision, confiance) : l'issue ne doit pas changer selon que l'unité
    réelle s'y trouve ou s'en est écartée."""
    resultats = []
    for decalage in (0, 1):
        p, ids = nouvelle()
        _roe2(p, ids)
        estime = ids[Axial(5, 0)]
        p.unites["r1"].hex_id = ids[Axial(5 - decalage, 0)]          # vérité terrain : sur la cellule ou à côté
        p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", estime, p.tour, 0, confiance=95.0)
        resultats.append(_statut(p, estime))
    assert resultats[0] == resultats[1]


def test_roe2_sans_piste_sur_la_cellule_alerte_meme_si_une_unite_reelle_y_est():
    p, ids = nouvelle()
    _roe2(p, ids)
    p.percu[Camp.BLEU].contacts.clear()
    assert _statut(p, p.unites["r1"].hex_id) == ALERTE_LAD


def test_roe2_identification_insuffisante_si_la_piste_est_imprecise():
    p, ids = nouvelle()
    _roe2(p, ids)
    h = p.unites["r1"].hex_id
    p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", h, p.tour, 1, confiance=95.0)   # IFF 70 % < 80 %
    assert _statut(p, h) == ALERTE_LAD


def test_roe2_ordre_refuse_avec_message_neutre():
    p, ids = nouvelle()
    _roe2(p, ids)
    p.percu[Camp.BLEU].contacts.clear()
    with pytest.raises(ViolationROE) as exc:
        p.donner_ordre(Ordre("b1", "attaque", p.unites["r1"].hex_id))
    msg = exc.value.evaluation.message_joueur
    assert "r1" not in msg and "Bataillon rouge" not in msg
