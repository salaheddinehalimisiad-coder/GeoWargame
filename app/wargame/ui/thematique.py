"""Cartes thématiques : couleur d'une cellule selon un attribut (port de HexAttributesHelper::get*Color)."""
from __future__ import annotations

import math

from PySide6.QtGui import QColor

TERRAIN_COLORS = {
    "plaine": "#d9cf9c", "steppe": "#d9cf9c", "agricole": "#b9cf7a", "foret": "#4e7d4a",
    "urbain": "#8d8d96", "militaire": "#a77b5a", "marecage": "#6e9a8f", "eau": "#3f7fbf",
    "colline": "#c49a62", "montagne": "#8a6040",
}

# mode -> (libellé, champ, bornes ou None, rampe)
MODES = {
    "relief": ("Altitude", "z_mean", None, ["#5e8c61", "#d9cf9c", "#c49a62", "#8a6040", "#f2efe8"]),
    "pente": ("Pente", "slope_deg", (0.0, 25.0), ["#e8f1e1", "#f2d27a", "#e0883e", "#a3322a"]),
    "cout": ("Coût de déplacement", "move_cost", None, ["#2e8b57", "#f2d27a", "#e0883e", "#8b1e1e"]),
    "couvert": ("Couvert", "couvert", (0.0, 1.0), ["#f4f1de", "#9fc08a", "#2f5d34"]),
    "eau": ("Eau et obstacles", "obstacle_pct", (0.0, 100.0), ["#f4f1de", "#8fbbe0", "#1f4e8c"]),
    "prominence": ("Prominence", "prominence", None, ["#2a4d7a", "#f4f1de", "#b5483e"]),
    "terrain": ("Terrain dominant", "terrain_type", None, None),
}


def _lerp(c1: QColor, c2: QColor, t: float) -> QColor:
    return QColor(round(c1.red() + (c2.red() - c1.red()) * t),
                  round(c1.green() + (c2.green() - c1.green()) * t),
                  round(c1.blue() + (c2.blue() - c1.blue()) * t))


def ramp(value: float, lo: float, hi: float, stops: list[str]) -> QColor:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return QColor("#3a3f4b")
    t = 0.0 if hi <= lo else min(1.0, max(0.0, (value - lo) / (hi - lo)))
    seg = t * (len(stops) - 1)
    i = min(int(seg), len(stops) - 2)
    return _lerp(QColor(stops[i]), QColor(stops[i + 1]), seg - i)


def bounds(values, mode: str) -> tuple[float, float]:
    fixed = MODES[mode][2]
    if fixed:
        return fixed
    v = [x for x in values if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if not v:
        return 0.0, 1.0
    v = sorted(v)
    return v[int(0.02 * (len(v) - 1))], v[int(0.98 * (len(v) - 1))]   # robuste aux valeurs extrêmes


def color(value, mode: str, lo: float, hi: float) -> QColor:
    if mode == "terrain":
        return QColor(TERRAIN_COLORS.get(str(value), "#d9cf9c"))
    return ramp(float(value) if value is not None else math.nan, lo, hi, MODES[mode][3])
