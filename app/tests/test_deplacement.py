import math

import geopandas as gpd
from shapely.geometry import Point

from wargame.config import GridParams
from wargame.moteur.deplacement import Graphe
from wargame.moteur.unites import Mobilite, cout_cellule
from wargame.sig.hexgrid import AXIAL_DIRECTIONS, Axial, iter_cells

P = GridParams(q_min=0, q_max=5, r_min=0, r_max=5, spacing_m=1000, x0=0, y0=0, q_ref=0, r_ref=0)


def carte(over=None):
    over = over or {}
    cells = list(iter_cells(P))
    ids = {c: i for i, c in enumerate(cells)}
    rows = []
    for c in cells:
        r = {"id": ids[c], "q": c.q, "r": c.r, "slope_deg": 2.0, "c_trafic": 2.0, "water_part": 0.0,
             "route_principale_m": 0.0, "route_secondaire_m": 0.0, "river_m": 0.0, "geometry": Point(0, 0)}
        r.update(over.get((c.q, c.r), {}))
        rows.append(r)
    edges = [{"src_id": ids[c], "dst_id": ids[Axial(c.q + dq, c.r + dr)]} for c in cells
             for dq, dr in AXIAL_DIRECTIONS if Axial(c.q + dq, c.r + dr) in ids]
    import pandas as pd
    return Graphe(gpd.GeoDataFrame(rows), pd.DataFrame(edges)), ids


def test_chemin_direct_sur_terrain_uniforme():
    g, ids = carte()
    it = g.a_etoile(ids[Axial(0, 0)], ids[Axial(5, 0)], Mobilite.PIED)
    assert len(it.cellules) == 6
    assert math.isclose(it.cout, 5 * g.cout(ids[Axial(1, 0)], Mobilite.PIED))


def test_contourne_un_lac():
    lac = {(q, 0): {"water_part": 1.0} for q in (2, 3)} | {(2, 1): {"water_part": 1.0}}
    g, ids = carte(lac)
    it = g.a_etoile(ids[Axial(0, 0)], ids[Axial(5, 0)], Mobilite.CHENILLES)
    assert it.trouve
    assert not ({ids[Axial(2, 0)], ids[Axial(3, 0)], ids[Axial(2, 1)]} & set(it.cellules))


def test_pente_bloque_les_roues_pas_le_fantassin():
    cell = {"slope_deg": 25.0, "c_trafic": 2.0}
    assert math.isinf(cout_cellule(cell, Mobilite.ROUES))
    assert not math.isinf(cout_cellule(cell, Mobilite.PIED))


def test_route_reduit_le_cout_surtout_pour_les_roues():
    base = {"slope_deg": 0, "c_trafic": 2.0}
    route = base | {"route_principale_m": 800}
    gain_roues = cout_cellule(route, Mobilite.ROUES) / cout_cellule(base, Mobilite.ROUES)
    gain_pied = cout_cellule(route, Mobilite.PIED) / cout_cellule(base, Mobilite.PIED)
    assert gain_roues < gain_pied < 1


def test_astar_egal_dijkstra():
    terrain = {(q, r): {"c_trafic": 2 + (q * 7 + r * 3) % 4} for q in range(6) for r in range(6)}
    g, ids = carte(terrain)
    a, b = ids[Axial(0, 0)], ids[Axial(5, 5)]
    it = g.a_etoile(a, b, Mobilite.PIED)
    assert math.isclose(it.cout, g.portee(a, 1e9, Mobilite.PIED)[b], rel_tol=1e-9)


def test_portee_respecte_le_budget():
    g, ids = carte()
    c = g.cout(ids[Axial(1, 0)], Mobilite.PIED)
    zone = g.portee(ids[Axial(2, 2)], 1.5 * c, Mobilite.PIED)
    assert len(zone) == 7                                           # la cellule + ses 6 voisins


def test_a_etoile_risk_aware_contourne_le_danger():
    g, ids = carte()
    # Menace extrême posée sur les cellules directes (1, 0), (2, 0), (3, 0), (4, 0)
    menace = {ids[Axial(q, 0)]: 100.0 for q in range(1, 5)}
    a, b = ids[Axial(0, 0)], ids[Axial(5, 0)]
    # Alpha = 0 : passe tout droit dans la menace
    it_rapide = g.a_etoile_risque(a, b, Mobilite.PIED, menace, alpha=0.0)
    assert ids[Axial(2, 0)] in it_rapide.cellules
    # Alpha = 2.5 : contourne le secteur dangereux
    it_securise = g.a_etoile_risque(a, b, Mobilite.PIED, menace, alpha=2.5)
    assert ids[Axial(2, 0)] not in it_securise.cellules
