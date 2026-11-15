"""Chargement de la carte hexagonale produite par le pipeline (couches hex, edges, flows)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import pyogrio

from wargame.config import CRS_UTM

# Attributs montrés dans la fiche de cellule : (champ, libellé, unité, décimales)
FICHE: list[tuple[str, str, str, int]] = [
    ("id", "Identifiant", "", 0),
    ("q", "q (axial)", "", 0),
    ("r", "r (axial)", "", 0),
    ("terrain_type", "Terrain dominant", "", 0),
    ("z_mean", "Altitude moyenne", "m", 1),
    ("z_min", "Altitude min", "m", 1),
    ("z_max", "Altitude max", "m", 1),
    ("z_std", "Écart-type altitude", "m", 1),
    ("prominence", "Prominence", "m", 1),
    ("slope_deg", "Pente moyenne", "°", 1),
    ("slope_max", "Pente max", "°", 1),
    ("c_trafic", "C_trafic", "", 2),
    ("move_cost", "Coût de déplacement", "", 2),
    ("couvert", "Couvert (dissimulation)", "", 2),
    ("water_part", "Part d'eau", "", 2),
    ("river_m", "Cours d'eau", "m", 0),
    ("route_principale_m", "Routes principales", "m", 0),
    ("route_secondaire_m", "Routes secondaires", "m", 0),
    ("route_piste_m", "Pistes", "m", 0),
    ("obstacle_pct", "Obstacles", "%", 0),
    ("objective", "Valeur d'objectif", "", 0),
]


@dataclass
class Carte:
    path: Path
    hex: gpd.GeoDataFrame
    edges: gpd.GeoDataFrame
    flows: gpd.GeoDataFrame
    by_id: dict[int, int] = field(default_factory=dict)      # id -> index de ligne

    @classmethod
    def load(cls, path: Path | str) -> "Carte":
        path = Path(path)
        layers = {name for name, _ in pyogrio.list_layers(path)}
        if "hex" not in layers:
            raise ValueError(f"{path.name} ne contient pas de couche « hex ».")
        hx = gpd.read_file(path, layer="hex")
        if hx.crs is None or str(hx.crs) != CRS_UTM:
            raise ValueError(f"La couche hex doit être en {CRS_UTM} (trouvé {hx.crs}). "
                             "Les anciennes cartes WarGameQt sont en coordonnées d'écran : relancez le pipeline.")
        empty = gpd.GeoDataFrame(columns=["src_id", "dst_id", "weight", "geometry"], geometry="geometry", crs=CRS_UTM)
        ed = gpd.read_file(path, layer="edges") if "edges" in layers else empty
        fl = gpd.read_file(path, layer="flows") if "flows" in layers else empty
        c = cls(path, hx, ed, fl)
        c.by_id = {int(i): k for k, i in enumerate(hx["id"])}
        return c

    def row(self, hex_id: int):
        return self.hex.iloc[self.by_id[hex_id]]

    def neighbors(self, hex_id: int) -> list[int]:
        return [int(d) for d in self.edges.loc[self.edges["src_id"] == hex_id, "dst_id"]]
