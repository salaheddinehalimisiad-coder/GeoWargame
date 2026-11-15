"""Unités de combat (le bataillon est la plus petite unité modélisée) et leur mobilité."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class Camp(str, Enum):
    BLEU = "blue"
    ROUGE = "red"


class Mobilite(str, Enum):
    PIED = "pied"          # infanterie débarquée
    CHENILLES = "chenilles"
    ROUES = "roues"


@dataclass(frozen=True)
class ProfilMobilite:
    """Comment un type de véhicule subit le terrain.

    pente_max : au-delà, la cellule est infranchissable (°)
    k_pente   : pénalité par degré de pente (f(pente) = 1 + pente·k)
    k_trafic  : sensibilité à C_trafic (1 = coût du cours, < 1 = moins sensible)
    bonus_route : multiplicateur si la cellule contient une route principale/secondaire
    """
    pente_max: float
    k_pente: float
    k_trafic: float
    bonus_route: float
    eau_franchissable: bool = False


PROFILS: dict[Mobilite, ProfilMobilite] = {
    Mobilite.PIED: ProfilMobilite(pente_max=35.0, k_pente=1 / 30, k_trafic=0.7, bonus_route=0.9),
    Mobilite.CHENILLES: ProfilMobilite(pente_max=30.0, k_pente=1 / 25, k_trafic=0.9, bonus_route=0.75),
    Mobilite.ROUES: ProfilMobilite(pente_max=18.0, k_pente=1 / 15, k_trafic=1.2, bonus_route=0.55),
}

# Types repris des clés de WarGameQt (typeKey) -> mobilité.
TYPE_MOBILITE: dict[str, Mobilite] = {
    "infantry": Mobilite.PIED, "mech_infantry": Mobilite.ROUES, "tank": Mobilite.CHENILLES,
    "artillery": Mobilite.CHENILLES, "defense": Mobilite.ROUES, "ew": Mobilite.ROUES,
    "supply": Mobilite.ROUES, "observation": Mobilite.ROUES, "fort": Mobilite.PIED, "air": Mobilite.ROUES,
}


def cout_cellule(cell, mob: Mobilite) -> float:
    """Coût pour ENTRER dans la cellule : C_trafic × f(pente), ajusté au type d'unité. ∞ = infranchissable."""
    p = PROFILS[mob]
    pente = float(cell.get("slope_deg", 0.0) or 0.0)
    eau = float(cell.get("water_part", 0.0) or 0.0)
    if pente > p.pente_max or (eau > 0.5 and not p.eau_franchissable):
        return math.inf
    c = 2.0 + (float(cell.get("c_trafic", 2.0) or 2.0) - 2.0) * p.k_trafic
    c *= 1.0 + pente * p.k_pente
    routes = float(cell.get("route_principale_m", 0) or 0) + float(cell.get("route_secondaire_m", 0) or 0)
    if routes > 0:
        c *= p.bonus_route
    c += 3.0 * eau + (1.0 if float(cell.get("river_m", 0) or 0) > 0 else 0.0)
    return round(c, 3)


# Sous-systèmes suivis pour les unités motorisées (blindés, véhicules, systèmes d'armes).
SOUS_SYSTEMES_DEFAUT = {"chenilles": 100.0, "moteur": 100.0, "optique": 100.0, "armement": 100.0, "equipage": 100.0}
TYPES_MOTORISES = {"tank", "mech_infantry", "artillery", "defense", "ew", "supply", "observation", "air"}
SEUIL_PANNE = 50.0          # en-dessous de ce niveau, le sous-système est considéré « touché »

# Portée d'engagement direct par type (en nombre d'hexagones)
PORTEE_TIR_DEFAUT = {
    "infantry": 1,
    "mech_infantry": 2,
    "tank": 3,
    "artillery": 6,       # tir indirect
    "defense": 4,         # sol-air / appui longue portée
    "fort": 3,
    "air": 4,
    "observation": 1,
    "supply": 1,
    "ew": 1,
}


@dataclass
class Unite:
    id: str
    nom: str
    camp: Camp
    type: str
    hex_id: int
    points_mouvement: float = 10.0
    stats: dict = field(default_factory=lambda: {"Santé": 100, "Morale": 100, "Munitions": 100, "Carburant": 100})
    sous_systemes: dict = field(default_factory=lambda: dict(SOUS_SYSTEMES_DEFAUT))
    # Capacités issues du matériel réel (catalogue sourcé, `wargame.moteur.materiels`) ; vide = valeurs par type
    capacites: dict = field(default_factory=dict)

    @property
    def mobilite(self) -> Mobilite:
        if self.capacites.get("mobilite"):
            return Mobilite(self.capacites["mobilite"])          # matériel réel (sourcé)
        return TYPE_MOBILITE.get(self.type, Mobilite.PIED)

    @property
    def motorisee(self) -> bool:
        return self.type in TYPES_MOTORISES

    @property
    def portee_tir(self) -> int:
        return int(self.capacites.get("portee_tir", PORTEE_TIR_DEFAUT.get(self.type, 1)))

    @property
    def portee_tir_min(self) -> int:
        """Portée minimale (cellules), p. ex. lance-roquettes ; 0 si sans objet."""
        return int(self.capacites.get("portee_tir_min", 0))

    @property
    def endurance_max(self) -> int:
        """Endurance de vol d'un drone (tours) : matériel réel si renseigné, sinon 8."""
        return int(self.capacites.get("endurance_tours", 8))

    @property
    def points_mouvement_effectifs(self) -> float:
        """Points de mouvement : bloqués à 0 si panne sèche de carburant ou chenilles détruites ;
        divisés par 2 si chenilles endommagées (<50 %)."""
        if not self.motorisee:
            return self.points_mouvement
        if self.stats.get("Carburant", 100) <= 0:
            return 0.0
        ch = self.sous_systemes.get("chenilles", 100.0)
        if ch <= 0:
            return 0.0
        return self.points_mouvement / 2 if ch < SEUIL_PANNE else self.points_mouvement

    @property
    def facteur_consommation(self) -> float:
        """Moteur touché : surconsommation de carburant (+100 %)."""
        return 2.0 if self.motorisee and self.sous_systemes.get("moteur", 100.0) < SEUIL_PANNE else 1.0

    @property
    def facteur_detection(self) -> float:
        """Optique touchée : portée de détection réduite de moitié."""
        return 0.5 if self.motorisee and self.sous_systemes.get("optique", 100.0) < SEUIL_PANNE else 1.0

    @property
    def facteur_armement(self) -> float:
        """Armement touché : VPC (puissance de feu) réduit de 60 %."""
        return 0.4 if self.motorisee and self.sous_systemes.get("armement", 100.0) < SEUIL_PANNE else 1.0

    @property
    def malus_moral_equipage(self) -> float:
        """Équipage touché : malus critique de moral (-40 points)."""
        return 40.0 if self.motorisee and self.sous_systemes.get("equipage", 100.0) < SEUIL_PANNE else 0.0

    def stats_effectifs(self) -> dict:
        """Stats de combat, moral réduit si l'équipage est touché."""
        s = dict(self.stats)
        if self.malus_moral_equipage:
            s["Morale"] = max(0.0, float(s.get("Morale", 100)) - self.malus_moral_equipage)
        return s
