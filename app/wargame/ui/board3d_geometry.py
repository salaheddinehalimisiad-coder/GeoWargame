"""Construction du maillage « relief 3D » du plateau : chaque cellule hexagonale du SIG est
extrudée en prisme dont la hauteur suit l'altitude réelle (z_mean), avec une couleur par sommet
reprenant la thématique déjà utilisée en 2D (`wargame.ui.thematique`). Un seul maillage indexé
pour toute la carte (pas un objet 3D par hexagone) : nécessaire pour rester fluide au-delà de
quelques centaines de cellules (la carte de démonstration en compte 1275).

Pur calcul géométrique, sans dépendance à un contexte GPU : testable en environnement offscreen.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtGui import QColor, QVector3D
from PySide6.QtQuick3D import QQuick3DGeometry

# Mise à l'échelle verticale : exagère le relief pour qu'il reste lisible à l'échelle d'une
# carte dont l'emprise horizontale (côté d'hexagone ~ quelques km) dépasse largement l'amplitude
# d'altitude typique (quelques centaines de mètres) — sans quoi le relief semble plat.
EXAGERATION_VERTICALE = 4.0

FLOAT_SIZE = 4
# Position (3) + Normale (3) + Couleur RGBA (4) = 10 floats par sommet.
COMPOSANTES_PAR_SOMMET = 10
STRIDE_OCTETS = COMPOSANTES_PAR_SOMMET * FLOAT_SIZE


@dataclass(frozen=True)
class CelluleRelief:
    """Une cellule hexagonale à extruder : centre en coordonnées plan (mètres, déjà recentrées
    sur l'origine de la carte), altitude réelle, rayon de l'hexagone et couleur thématique."""
    hex_id: int
    cx: float
    cy: float
    altitude: float
    rayon: float
    couleur: QColor


def _sommets_hex(cx: float, cy: float, rayon: float) -> list[tuple[float, float]]:
    """6 sommets d'un hexagone plat-en-haut centré sur (cx, cy), même convention angulaire que
    `board3d._polygone_hex` (pseudo-3D existant) pour rester visuellement cohérent."""
    pts = []
    for i in range(6):
        a = (math.pi / 3.0) * i + math.pi / 6.0
        pts.append((cx + rayon * math.cos(a), cy + rayon * math.sin(a)))
    return pts


def construire_maillage(cellules: list[CelluleRelief], altitude_min: float
                         ) -> tuple[bytes, bytes, QVector3D, QVector3D]:
    """Construit le tampon de sommets (entrelacé position/normale/couleur) et le tampon d'index
    pour l'ensemble des cellules, en une seule passe.

    Chaque hexagone produit un prisme : une face supérieure plate (couleur thématique, normale
    verticale) et six faces latérales (couleur assombrie, une normale par face pour un rendu
    « à facettes » qui souligne les écarts de hauteur entre hexagones voisins — c'est ce qui
    rend le relief lisible, contrairement à un dégradé lissé qui l'estomperait).

    `altitude_min` ramène le point le plus bas de la carte à z = 0 : évite un décalage vertical
    inutile de toute la scène.

    Retourne (octets_sommets, octets_index, borne_min, borne_max) prêts pour
    `QQuick3DGeometry.setVertexData/setIndexData/setBounds`.
    """
    sommets: list[float] = []
    index: list[int] = []
    borne_min = [math.inf, math.inf, math.inf]
    borne_max = [-math.inf, -math.inf, -math.inf]

    def ajouter_sommet(x: float, y: float, z: float, nx: float, ny: float, nz: float,
                        couleur: QColor) -> int:
        i = len(sommets) // COMPOSANTES_PAR_SOMMET
        sommets.extend((x, y, z, nx, ny, nz,
                        couleur.redF(), couleur.greenF(), couleur.blueF(), couleur.alphaF()))
        borne_min[0] = min(borne_min[0], x); borne_max[0] = max(borne_max[0], x)
        borne_min[1] = min(borne_min[1], y); borne_max[1] = max(borne_max[1], y)
        borne_min[2] = min(borne_min[2], z); borne_max[2] = max(borne_max[2], z)
        return i

    for c in cellules:
        hauteur = (c.altitude - altitude_min) * EXAGERATION_VERTICALE
        pts_xy = _sommets_hex(c.cx, c.cy, c.rayon)
        couleur_cote = c.couleur.darker(135)

        # --- face supérieure : éventail de triangles depuis le centre, normale verticale (Y-up)
        centre_i = ajouter_sommet(c.cx, hauteur, c.cy, 0.0, 1.0, 0.0, c.couleur)
        rim_haut = [ajouter_sommet(x, hauteur, y, 0.0, 1.0, 0.0, c.couleur) for x, y in pts_xy]
        for i in range(6):
            a, b = rim_haut[i], rim_haut[(i + 1) % 6]
            index.extend((centre_i, a, b))  # sens direct = face visible vers le haut

        # --- faces latérales : un quad (2 triangles) par arête de l'hexagone, normale radiale
        # propre à chaque face (facettes nettes, pas de lissage entre faces adjacentes)
        base = 0.0
        for i in range(6):
            x0, y0 = pts_xy[i]
            x1, y1 = pts_xy[(i + 1) % 6]
            # normale horizontale sortante, perpendiculaire à l'arête (x0,y0)-(x1,y1)
            dx, dy = x1 - x0, y1 - y0
            longueur = math.hypot(dx, dy) or 1.0
            nx, ny = dy / longueur, -dx / longueur

            h0 = ajouter_sommet(x0, hauteur, y0, nx, 0.0, ny, couleur_cote)
            h1 = ajouter_sommet(x1, hauteur, y1, nx, 0.0, ny, couleur_cote)
            b0 = ajouter_sommet(x0, base, y0, nx, 0.0, ny, couleur_cote)
            b1 = ajouter_sommet(x1, base, y1, nx, 0.0, ny, couleur_cote)
            index.extend((h0, b0, h1))
            index.extend((h1, b0, b1))

    sommets_np = np.array(sommets, dtype=np.float32)
    index_np = np.array(index, dtype=np.uint32)

    if not cellules:
        borne_min = borne_max = [0.0, 0.0, 0.0]

    return (sommets_np.tobytes(), index_np.tobytes(),
            QVector3D(*borne_min), QVector3D(*borne_max))


class TerrainMeshGeometry(QQuick3DGeometry):
    """Géométrie QtQuick3D personnalisée portant le maillage construit par `construire_maillage`.
    Instanciée côté Python (pas depuis QML) et exposée à la scène via une propriété de contexte
    (`Model.geometry: terrainGeometry`) : évite d'enregistrer un module QML pour un seul type."""

    def __init__(self, parent=None):
        super().__init__(parent)

    def set_mesh(self, octets_sommets: bytes, octets_index: bytes,
                 borne_min: QVector3D, borne_max: QVector3D) -> None:
        self.clear()
        self.setVertexData(octets_sommets)
        self.setIndexData(octets_index)
        self.setStride(STRIDE_OCTETS)
        self.setBounds(borne_min, borne_max)
        self.setPrimitiveType(QQuick3DGeometry.PrimitiveType.Triangles)
        self.addAttribute(QQuick3DGeometry.Attribute.IndexSemantic, 0,
                           QQuick3DGeometry.Attribute.ComponentType.U32Type)
        self.addAttribute(QQuick3DGeometry.Attribute.PositionSemantic, 0,
                           QQuick3DGeometry.Attribute.ComponentType.F32Type)
        self.addAttribute(QQuick3DGeometry.Attribute.NormalSemantic, 3 * FLOAT_SIZE,
                           QQuick3DGeometry.Attribute.ComponentType.F32Type)
        self.addAttribute(QQuick3DGeometry.Attribute.ColorSemantic, 6 * FLOAT_SIZE,
                           QQuick3DGeometry.Attribute.ComponentType.F32Type)
        self.update()
