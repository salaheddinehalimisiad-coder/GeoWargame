import random

from wargame.config import GridParams
from wargame.moteur.unites import Camp, Unite
from wargame.moteur.visibilite import CAPTEURS, EtatPercu, Terrain, hex_line, mettre_a_jour
from wargame.sig.hexgrid import iter_cells

P = GridParams(q_min=0, q_max=8, r_min=0, r_max=3, spacing_m=1000, x0=0, y0=0, q_ref=0, r_ref=0)


def terrain(z=None, couvert=None):
    z, couvert = z or {}, couvert or {}
    cells = {}
    for i, c in enumerate(iter_cells(P)):
        cells[i] = {"q": c.q, "r": c.r, "z_mean": z.get((c.q, c.r), 100.0), "couvert": couvert.get((c.q, c.r), 0.0)}
    return Terrain(cells)


def test_ligne_hexagonale_continue():
    line = hex_line((0, 0), (5, -2))
    assert line[0] == (0, 0) and line[-1] == (5, -2) and len(line) == 6
    for (q1, r1), (q2, r2) in zip(line, line[1:]):
        assert max(abs(q1 - q2), abs(r1 - r2), abs(q1 + r1 - q2 - r2)) == 1


def test_crete_masque_la_vue():
    t = terrain({(3, 1): 400.0})
    a, b = t.id_by_qr[(0, 1)], t.id_by_qr[(6, 1)]
    assert not t.ligne_de_vue(a, b)
    t2 = terrain()
    assert t2.ligne_de_vue(a, b)


def test_point_haut_voit_par_dessus():
    t = terrain({(3, 1): 150.0, (0, 1): 300.0})
    assert t.ligne_de_vue(t.id_by_qr[(0, 1)], t.id_by_qr[(6, 1)])


def test_couvert_reduit_la_detection():
    a = terrain(); b = terrain(couvert={(3, 1): 1.0})
    o, c = a.id_by_qr[(1, 1)], a.id_by_qr[(3, 1)]
    cap = CAPTEURS["observation"]
    assert b.proba_detection(o, c, cap) < a.proba_detection(o, c, cap)
    assert a.proba_detection(o, a.id_by_qr[(8, 1)], CAPTEURS["defaut"]) == 0.0   # hors portée


def test_etat_percu_differe_de_l_etat_reel():
    t = terrain({(4, 1): 500.0})
    bleu = Unite("b1", "Bleu 1", Camp.BLEU, "observation", t.id_by_qr[(1, 1)])
    cache = Unite("r1", "Rouge caché", Camp.ROUGE, "tank", t.id_by_qr[(7, 1)])      # derrière la crête
    vu = Unite("r2", "Rouge vu", Camp.ROUGE, "tank", t.id_by_qr[(2, 1)])
    e = EtatPercu(Camp.BLEU)
    for tour in range(5):
        mettre_a_jour(e, t, [bleu, cache, vu], tour, random.Random(tour))
    assert "r1" not in e.contacts
    assert "r2" in e.contacts


def test_uav_ignore_le_relief_mineur_contrairement_a_un_observateur_au_sol():
    # crête modeste (150 m) : masque un observateur au sol (10 m) mais pas un drone (1500 m d'altitude)
    t = terrain({(3, 1): 150.0})
    a, b = t.id_by_qr[(0, 1)], t.id_by_qr[(6, 1)]
    assert not t.ligne_de_vue(a, b, CAPTEURS["observation"].hauteur_m)
    assert t.ligne_de_vue(a, b, CAPTEURS["uav"].hauteur_m)


def test_les_pistes_anciennes_sont_oubliees():
    t = terrain()
    bleu = Unite("b1", "B", Camp.BLEU, "observation", t.id_by_qr[(1, 1)])
    r = Unite("r1", "R", Camp.ROUGE, "tank", t.id_by_qr[(2, 1)])
    e = EtatPercu(Camp.BLEU)
    for tour in range(3):
        mettre_a_jour(e, t, [bleu, r], tour, random.Random(1))
    assert "r1" in e.contacts
    r.hex_id = t.id_by_qr[(8, 3)]
    bleu.type = "defaut"
    for tour in range(3, 10):
        mettre_a_jour(e, t, [bleu, r], tour, random.Random(tour))
    assert "r1" not in e.contacts


def test_radar_sectoriel_azimut_et_ouverture():
    """Vérifie le filtre sectoriel de Terrain.dans_secteur().

    La grille P a r ∈ [0,3]. On place l'observateur en (3,1) et on teste :
    - cible_nord = (3,3) : dq=0, dr=+2 → azimut 0° (Nord) → dans le secteur 120° orienté 0°. ✓
    - cible_sud  = (3,0) : dq=0, dr=-1 → azimut 180° (Sud) → hors du secteur 120° orienté 0°. ✓
    """
    from wargame.moteur.visibilite import Capteur
    t = terrain()
    obs        = t.id_by_qr[(3, 1)]
    cible_nord = t.id_by_qr[(3, 3)]   # r croissant = Nord dans le repère axial
    cible_sud  = t.id_by_qr[(3, 0)]   # r décroissant = Sud
    cap_nord = Capteur(7, 15.0, 0.9, azimut_deg=0.0, ouverture_deg=120.0)
    assert t.dans_secteur(obs, cible_nord, cap_nord), "Nord doit être dans le secteur"
    assert not t.dans_secteur(obs, cible_sud, cap_nord), "Sud doit être hors secteur"

