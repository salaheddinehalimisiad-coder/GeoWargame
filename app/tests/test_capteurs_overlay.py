"""Calque SIG des portées capteurs/radar (halos semi-transparents affichés sur la carte)."""
from wargame.moteur.capteurs_overlay import halos_camp
from wargame.moteur.unites import Camp, Unite
from wargame.moteur.visibilite import CAPTEURS
from tests.test_visibilite import terrain


def test_halo_couvre_la_portee_et_decroit_avec_la_distance():
    t = terrain()
    radar = Unite("b1", "Radar", Camp.BLEU, "defense", t.id_by_qr[(1, 1)])
    halo = halos_camp([radar], t, Camp.BLEU)
    portee = CAPTEURS["radar"].portee_cellules
    assert halo[t.id_by_qr[(1, 1)]] == 1.0                        # intensité max au centre
    voisin = t.id_by_qr[(2, 1)]
    assert 0.0 < halo[voisin] < 1.0
    hors_portee = t.id_by_qr[(1 + portee + 3, 1)] if (1 + portee + 3) <= 8 else None
    if hors_portee is not None:
        assert hors_portee not in halo


def test_seules_les_plateformes_capteur_dedie_produisent_un_halo():
    t = terrain()
    tank = Unite("b1", "Char", Camp.BLEU, "tank", t.id_by_qr[(1, 1)])   # capteur « defaut », pas dédié
    assert halos_camp([tank], t, Camp.BLEU) == {}


def test_le_halo_ne_couvre_que_le_camp_demande():
    t = terrain()
    uav_bleu = Unite("b1", "UAV Bleu", Camp.BLEU, "air", t.id_by_qr[(1, 1)])
    assert halos_camp([uav_bleu], t, Camp.ROUGE) == {}


def test_unite_detruite_ne_produit_pas_de_halo():
    t = terrain()
    ew = Unite("b1", "EW", Camp.BLEU, "ew", t.id_by_qr[(1, 1)], stats={"Santé": 0})
    assert halos_camp([ew], t, Camp.BLEU) == {}
