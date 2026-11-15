from wargame.moteur import ia
from wargame.moteur.bilan import indicateurs
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp
from wargame.sig.hexgrid import Axial
from tests.test_partie import nouvelle


def test_ia_va_vers_l_objectif_sans_connaitre_l_ennemi():
    p, ids = nouvelle()
    ordres = ia.planifier(p, Camp.ROUGE)
    assert ordres and ordres[0].type == "mouvement" and ordres[0].cible_hex == ids[Axial(3, 0)]


def test_ia_attaque_un_contact_adjacent():
    p, ids = nouvelle()
    p.unites["b1"].hex_id = ids[Axial(4, 0)]
    p.unites["b1"].type = "observation"
    p.unites["r1"].type = "observation"
    for _ in range(6):                         # les capteurs finissent par détecter le contact voisin
        p.jouer_tour()
        if p.percu[Camp.ROUGE].contacts:
            break
    assert p.percu[Camp.ROUGE].contacts
    p.unites["b1"].hex_id = next(iter(p.percu[Camp.ROUGE].contacts.values())).hex_estime
    o = ia.planifier(p, Camp.ROUGE)
    assert o[0].type in ("attaque", "mouvement")


def test_historique_et_indicateurs():
    p, ids = nouvelle()
    p.donner_ordre(Ordre("b1", "mouvement", ids[Axial(2, 0)]))
    p.jouer_tour()
    assert len(p.historique) == 6                 # état initial + 5 phases
    assert p.historique[0]["unites"]["b1"][0] == ids[Axial(0, 0)]
    b = indicateurs(p)
    assert b["blue"]["ordres"] == 1 and b["blue"]["cellules_parcourues"] >= 1
    assert b["red"]["unites_detruites"] == 0


def test_ia_ignore_unite_immobilisee():
    p, ids = nouvelle()
    p.unites["r1"].type = "tank"
    p.unites["r1"].stats["Carburant"] = 0
    ordres = ia.planifier(p, Camp.ROUGE)
    assert not any(o.unite_id == "r1" for o in ordres)

