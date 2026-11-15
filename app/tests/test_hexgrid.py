import math

from wargame.config import GridParams
from wargame.sig.hexgrid import Axial, assign_ids, center_utm, hex_area, iter_cells, polygon_utm

P = GridParams()


def test_six_voisins_a_meme_distance():
    c = Axial(3, 20)
    cx, cy = center_utm(c, P)
    d = [math.dist((cx, cy), center_utm(n, P)) for n in c.neighbors()]
    assert all(abs(x - P.spacing_m) < 1e-6 for x in d)          # d = √3·a


def test_aire_et_cote():
    poly = polygon_utm(Axial(0, 10), P)
    assert abs(poly.area - hex_area(P.side_m)) / poly.area < 1e-9  # A = 3√3/2 · a²
    assert abs(P.side_m * math.sqrt(3) - P.spacing_m) < 1e-9


def test_pavage_sans_trou_ni_chevauchement():
    a, b = polygon_utm(Axial(0, 10), P), polygon_utm(Axial(1, 10), P)
    shared = a.intersection(b)
    assert a.intersection(b).area < 1e-3                          # pas de chevauchement
    assert abs(shared.length - P.side_m) < 1e-3                   # une arête entière en commun


def test_distance_en_cellules():
    assert Axial(0, 0).distance(Axial(3, -1)) == 3
    assert Axial(0, 0).distance(Axial(-2, -2)) == 4


def test_ids_compatibles_wargameqt():
    ids = assign_ids(P, {(1, 19): 1742})
    assert len(ids) == len(list(iter_cells(P))) == 1275
    assert ids[Axial(1, 19)] == 1742
    assert len(set(ids.values())) == 1275
    assert ids[Axial(P.q_min, P.r_min)] == 2000                   # compteur de WarGameQt
