"""Résolution d'un engagement : potentiel (VPC), rapport de forces R, terrain, aléa."""
from __future__ import annotations

import random
from dataclasses import dataclass

# Potentiel de base par type (paramètres abstraits, valeurs synthétiques).
POTENTIEL: dict[str, float] = {"infantry": 40, "mech_infantry": 60, "tank": 100, "artillery": 70,
                               "defense": 50, "observation": 15, "supply": 10, "ew": 20, "fort": 60, "air": 80}


def vpc(type_: str, stats: dict, sous_systemes: dict | None = None) -> float:
    """VPC = potentiel du type × santé × moral × munitions, modulé par les sous-systèmes."""
    f = lambda k: max(0.0, min(1.0, float(stats.get(k, 100)) / 100))
    val = POTENTIEL.get(type_, 40) * f("Santé") * (0.5 + 0.5 * f("Morale")) * (0.3 + 0.7 * f("Munitions"))
    if sous_systemes:
        k_arm = 0.3 + 0.7 * max(0.0, min(1.0, float(sous_systemes.get("armement", 100)) / 100))
        k_opt = 0.7 + 0.3 * max(0.0, min(1.0, float(sous_systemes.get("optique", 100)) / 100))
        k_eq = 0.6 + 0.4 * max(0.0, min(1.0, float(sous_systemes.get("equipage", 100)) / 100))
        val *= k_arm * k_opt * k_eq
    return round(val, 2)


def bonus_defense(cell: dict) -> float:
    """Le terrain favorise le défenseur : couvert, pente, bâti."""
    return 1.0 + 0.5 * float(cell.get("couvert", 0) or 0) + min(0.3, float(cell.get("slope_deg", 0) or 0) / 50) \
        + 0.4 * float(cell.get("part_urbain", 0) or 0)


@dataclass
class Resultat:
    rapport: float
    pertes_attaquant: float
    pertes_defenseur: float


def resoudre(vpc_att: float, vpc_def: float, cell_def: dict, rng: random.Random) -> Resultat:
    r = vpc_att / max(1e-6, vpc_def * bonus_defense(cell_def))
    alea = rng.uniform(0.8, 1.2)
    pertes_def = min(40.0, 12.0 * r * alea)
    pertes_att = min(40.0, 12.0 / max(r, 0.2) * (2.0 - alea))
    return Resultat(round(r, 2), round(pertes_att, 1), round(pertes_def, 1))
