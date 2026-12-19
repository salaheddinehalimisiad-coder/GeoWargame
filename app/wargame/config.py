"""Chemins et paramètres du projet. Tout chemin est relatif à la racine du dossier « Waregame »."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]          # .../Waregame/app
PROJECT_DIR = APP_DIR.parent                           # .../Waregame
DATA_DIR = PROJECT_DIR / "data"
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUT_DIR = APP_DIR / "output"
SCENARIO_DIR = APP_DIR / "scenarios"
CONFIG_DIR = APP_DIR / "config"          # sécurité locale (non versionnée)

# Identité du système
NOM_SYSTEME = "Al Qarar"
NOM_SYSTEME_AR = "القرار"
SOUS_TITRE = "Système tactique d'aide à la décision"
LOGO_DIR = APP_DIR / "wargame" / "assets" / "logo"
LOGO_PNG = LOGO_DIR / "al_qarar_256.png"
LOGO_ICO = LOGO_DIR / "al_qarar.ico"
INSIGNE_ANP = LOGO_DIR / "insigne_anp.png"   # en-tête du rapport REX

CRS_UTM = "EPSG:32630"   # WGS84 / UTM 30N, celui de toutes les données traitées


@dataclass(frozen=True)
class GridParams:
    """Grille hexagonale « pointe en haut », identique à celle de WarGameQt.

    - pas entre centres voisins (face à face) : ``spacing_m`` = √3·a
    - côté de l'hexagone : a = spacing_m / √3
    - origine : le centre de la cellule (q=5, r=20) est en (x0, y0) UTM
    """
    q_min: int = -15
    q_max: int = 35
    r_min: int = 8
    r_max: int = 32
    spacing_m: float = 5000.0
    x0: float = 595000.0
    y0: float = 3838000.0
    q_ref: int = 5
    r_ref: int = 20

    @property
    def side_m(self) -> float:
        return self.spacing_m / math.sqrt(3.0)


@dataclass(frozen=True)
class Sources:
    dem: Path = DATA_DIR / "dem_zone_utm.tif"
    slope: Path = PROCESSED_DIR / "slope_deg.tif"
    water: Path = PROCESSED_DIR / "water_mask.tif"
    roads: Path = PROCESSED_DIR / "reseau_zone_jeu.gpkg"
    landuse: Path = PROCESSED_DIR / "landuse_zone_jeu.gpkg"
    hydro: Path = PROCESSED_DIR / "hydro_zone_jeu.gpkg"
    mookow: Path = SCENARIO_DIR / "mookow2025_original.json"


# Coûts unitaires de traversée par classe d'occupation du sol (cours SIG, valeurs indicatives).
TERRAIN_COST: dict[str, float] = {
    "route": 1.0,
    "piste": 1.5,
    "plaine": 2.0,
    "agricole": 2.0,
    "steppe": 2.0,
    "militaire": 2.0,
    "foret": 3.5,
    "urbain": 4.0,
    "marecage": 6.0,
    "eau": math.inf,
}
DEFAULT_TERRAIN = "plaine"
