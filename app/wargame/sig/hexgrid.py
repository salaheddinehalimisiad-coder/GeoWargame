"""Géométrie de la grille hexagonale (coordonnées axiales, hexagones « pointe en haut »).

Conventions (cours SIG, §07) :
- a  : côté de l'hexagone (m)
- aire        A = (3√3 / 2)·a²
- pas voisins d = √3·a
- distance en cellules = max(|Δx|, |Δy|, |Δz|) en coordonnées cubiques (x + y + z = 0)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterator

from shapely.geometry import Polygon

from wargame.config import GridParams

SQRT3 = math.sqrt(3.0)

# Les six voisins en axial (q, r) — même ordre que WarGameQt.
AXIAL_DIRECTIONS: tuple[tuple[int, int], ...] = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1))


@dataclass(frozen=True, slots=True)
class Axial:
    q: int
    r: int

    def neighbors(self) -> list["Axial"]:
        return [Axial(self.q + dq, self.r + dr) for dq, dr in AXIAL_DIRECTIONS]

    def distance(self, other: "Axial") -> int:
        dq, dr = self.q - other.q, self.r - other.r
        return max(abs(dq), abs(dr), abs(dq + dr))


def hex_area(side: float) -> float:
    return 1.5 * SQRT3 * side * side


def center_utm(cell: Axial, p: GridParams) -> tuple[float, float]:
    """Centre UTM (x, y) d'une cellule. Formule reprise du pipeline WarGameQt."""
    x = p.x0 + p.spacing_m * ((cell.q - p.q_ref) + (cell.r - p.r_ref) / 2.0)
    y = p.y0 + p.spacing_m * (SQRT3 / 2.0) * (cell.r - p.r_ref)
    return x, y


def polygon_utm(cell: Axial, p: GridParams) -> Polygon:
    """Hexagone réel en mètres UTM (pas en coordonnées d'écran)."""
    cx, cy = center_utm(cell, p)
    a = p.side_m
    pts = [(cx + a * math.cos(math.pi / 6 + k * math.pi / 3),
            cy + a * math.sin(math.pi / 6 + k * math.pi / 3)) for k in range(6)]
    return Polygon(pts)


def iter_cells(p: GridParams) -> Iterator[Axial]:
    """Parcours dans l'ordre de WarGameQt (r puis q) : indispensable pour retrouver les mêmes id."""
    for r in range(p.r_min, p.r_max + 1):
        for q in range(p.q_min, p.q_max + 1):
            yield Axial(q, r)


def assign_ids(p: GridParams, fixed: dict[tuple[int, int], int]) -> dict[Axial, int]:
    """Attribue les identifiants comme WarGameQt : ceux du scénario d'abord, puis un compteur dès 2000."""
    used = set(fixed.values())
    counter = 2000
    ids: dict[Axial, int] = {}
    for cell in iter_cells(p):
        hid = fixed.get((cell.q, cell.r))
        if hid is None:
            while counter in used:
                counter += 1
            hid = counter
            counter += 1
        used.add(hid)
        ids[cell] = hid
    return ids
