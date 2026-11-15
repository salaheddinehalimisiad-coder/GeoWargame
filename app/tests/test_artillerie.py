from wargame.moteur.journal import TypeEvt
from wargame.moteur.partie import Ordre
from wargame.moteur.unites import Camp
from wargame.moteur.visibilite import Contact
from wargame.sig.hexgrid import Axial
from tests.test_partie import nouvelle


def prep(graine=3):
    p, ids = nouvelle(graine)
    p.unites["b1"].type = "artillery"
    p.unites["r1"].hex_id = ids[Axial(4, 0)]
    return p, ids


def test_tir_refuse_sans_contact():
    p, ids = prep()
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(4, 0)]))
    p.percu[Camp.BLEU].contacts.clear()
    p.phase_suivante(); p.percu[Camp.BLEU].contacts.clear(); p.phase_suivante(); p.percu[Camp.BLEU].contacts.clear(); p.phase_suivante()
    assert any("aucun contact" in e.message for e in p.journal.filtrer(TypeEvt.ENGAGEMENT))
    assert p.unites["r1"].stats["Santé"] == 100


def test_tir_sur_contact_a_portee():
    touche = 0
    for g in range(10):
        p, ids = prep(g)
        p.donner_ordre(Ordre("b1", "attaque", ids[Axial(4, 0)]))
        p.phase_suivante(); p.phase_suivante()                 # mouvement, capteurs
        p.percu[Camp.BLEU].contacts["r1"] = Contact("r1", ids[Axial(4, 0)], p.tour, 0)
        p.phase_suivante()                                     # combat
        touche += p.unites["r1"].stats["Santé"] < 100
    assert 3 <= touche <= 10                                   # environ 70 % de coups au but


def test_hors_portee():
    p, ids = prep()
    p.PORTEE_ARTILLERIE = {"artillery": 2}
    p.donner_ordre(Ordre("b1", "attaque", ids[Axial(4, 0)]))
    p.jouer_tour()
    assert any("hors de portée" in e.message for e in p.journal.evenements)
