"""Tests du maillage du relief 3D (wargame.ui.board3d_geometry) : pur calcul géométrique, sans
dépendance GPU — s'exécute dans n'importe quel environnement, y compris Qt « offscreen »."""
from PySide6.QtGui import QColor

from wargame.ui.board3d_geometry import (COMPOSANTES_PAR_SOMMET, STRIDE_OCTETS, CelluleRelief,
                                          construire_maillage)

FLOAT_SIZE = 4
# Par hexagone extrudé : face du dessus (centre + 6 sommets de bord) + 6 faces latérales
# (4 sommets propres par face, pour des normales plates non partagées) = 7 + 24 = 31 sommets ;
# 6 triangles pour le dessus + 2 triangles × 6 faces latérales = 18 triangles.
SOMMETS_PAR_HEX = 31
TRIANGLES_PAR_HEX = 18


def _cellule(hex_id=1, cx=0.0, cy=0.0, altitude=100.0, rayon=10.0, couleur="#8a6040") -> CelluleRelief:
    return CelluleRelief(hex_id, cx, cy, altitude, rayon, QColor(couleur))


def test_maillage_vide_sans_cellule():
    sommets, index, b_min, b_max = construire_maillage([], altitude_min=0.0)
    assert sommets == b""
    assert index == b""


def test_maillage_une_cellule_tailles_attendues():
    sommets, index, b_min, b_max = construire_maillage([_cellule()], altitude_min=0.0)
    assert len(sommets) == SOMMETS_PAR_HEX * STRIDE_OCTETS
    assert len(index) == TRIANGLES_PAR_HEX * 3 * FLOAT_SIZE  # index en uint32 = 4 octets


def test_maillage_plusieurs_cellules_tailles_proportionnelles():
    cellules = [_cellule(hex_id=i, cx=float(i) * 20, altitude=100.0 + i * 10) for i in range(5)]
    sommets, index, b_min, b_max = construire_maillage(cellules, altitude_min=100.0)
    assert len(sommets) == 5 * SOMMETS_PAR_HEX * STRIDE_OCTETS
    assert len(index) == 5 * TRIANGLES_PAR_HEX * 3 * FLOAT_SIZE


def test_altitude_min_ramene_le_point_le_plus_bas_a_zero():
    # Une seule cellule, altitude 250 ; altitude_min = 200 => hauteur extrudée = (250-200)*exag.
    sommets, index, b_min, b_max = construire_maillage([_cellule(altitude=250.0)], altitude_min=200.0)
    # Composante Y (hauteur) du tampon de sommets : indices 1, 11, 21... (position = (x,y,z) en tête
    # de chaque bloc de COMPOSANTES_PAR_SOMMET floats)
    import numpy as np
    arr = np.frombuffer(sommets, dtype=np.float32).reshape(-1, COMPOSANTES_PAR_SOMMET)
    hauteurs = arr[:, 1]
    # Le socle (base du prisme) doit toucher 0, le sommet du relief doit être strictement positif.
    assert hauteurs.min() == 0.0
    assert hauteurs.max() > 0.0


def test_bornes_englobent_toutes_les_cellules():
    import math
    # Hexagone plat-en-haut (sommets aux angles 30°,90°,...) : l'extension horizontale (X) d'un
    # sommet est rayon*cos(30°), pas le rayon plein (atteint seulement sur l'axe Y/profondeur).
    demi_largeur = 10.0 * math.cos(math.pi / 6.0)
    cellules = [_cellule(hex_id=1, cx=-50.0, cy=-50.0, altitude=100.0, rayon=10.0),
                _cellule(hex_id=2, cx=50.0, cy=50.0, altitude=300.0, rayon=10.0)]
    _, _, b_min, b_max = construire_maillage(cellules, altitude_min=100.0)
    assert b_min.x() <= -50.0 - demi_largeur + 1e-6
    assert b_max.x() >= 50.0 + demi_largeur - 1e-6
    assert b_min.z() <= -50.0 - 10.0 + 1e-6
    assert b_max.z() >= 50.0 + 10.0 - 1e-6
    assert b_max.y() > 0.0   # le relief le plus haut dépasse le plancher


def test_couleur_face_laterale_assombrie_par_rapport_au_dessus():
    sommets, index, b_min, b_max = construire_maillage([_cellule(couleur="#808080")], altitude_min=0.0)
    import numpy as np
    arr = np.frombuffer(sommets, dtype=np.float32).reshape(-1, COMPOSANTES_PAR_SOMMET)
    couleur_dessus = arr[0, 6:9]      # premier sommet = centre de la face du dessus
    couleur_cote = arr[7, 6:9]        # premier sommet d'une face latérale (après les 7 du dessus)
    assert couleur_cote.sum() < couleur_dessus.sum()
