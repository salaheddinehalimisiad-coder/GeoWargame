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


def vpc_unite(u) -> float:
    """VPC effectif d'une unité (tient compte du moral équipage et de l'état de l'armement)."""
    return vpc(u.type, u.stats_effectifs()) * u.facteur_armement


def resoudre_overwatch(veilleur, cible, cell_cible: dict, rng: random.Random) -> Resultat:
    """Tir réflexe d'opportunité : puissance réduite (×0,7) car tir en réaction sur cible mobile."""
    return resoudre(vpc_unite(veilleur) * 0.7, vpc_unite(cible), cell_cible, rng)


def resoudre_tir_indirect(cell_cible: dict, rng: random.Random, proba_touche: float = 0.7) -> tuple[bool, float]:
    """Feu indirect (artillerie) : pas de riposte directe, atténuation par le couvert de la cellule."""
    if rng.random() > proba_touche:
        return False, 0.0
    couvert = float(cell_cible.get("couvert", 0) or 0)
    pertes = round(rng.uniform(8, 20) * (1 - 0.4 * couvert), 1)
    return True, pertes


def resoudre_attaque_combinee(attaquants: list, cible, cell_cible: dict,
                              rng: random.Random) -> tuple[bool, Resultat | None]:
    """Concentration de feux de plusieurs unités : bonus de précision (+15 %/unité suppl.) et de
    dégâts (+10 %/unité suppl.), sur une probabilité de base de 65 %."""
    extra = len(attaquants) - 1
    p_touche = min(0.98, max(0.1, 0.65 * (1.0 + 0.15 * extra)))
    if rng.random() >= p_touche:
        return False, None
    bonus_degats = 1.0 + 0.10 * extra
    total_vpc = sum(vpc_unite(a) for a in attaquants)
    res = resoudre(total_vpc * bonus_degats, vpc_unite(cible), cell_cible, rng)
    return True, res
