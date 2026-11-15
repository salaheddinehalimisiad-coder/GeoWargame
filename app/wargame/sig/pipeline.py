"""Chaîne de traitements SIG : du terrain réel à la carte hexagonale (cours SIG, §10).

Acquisition → contrôle → (SCR commun : tout est déjà en UTM 30N) → maillage hex → voisinage
→ agrégation zonale → attributs dérivés → stockage GeoPackage.

Différences volontaires avec le pipeline C++/Python de WarGameQt :
- les hexagones sont stockés en vraies coordonnées UTM (l'ancien fichier rangeait des
  coordonnées d'écran sous l'étiquette EPSG:32630) ;
- l'altitude et la pente sont des statistiques zonales sur tous les pixels de la cellule
  (l'ancien code n'échantillonnait que 7 points) ;
- l'occupation du sol est une part de surface par classe (l'ancien code ne testait que le centre).

Chaque étape écrit un cache dans ``output/cache`` : on peut relancer étape par étape.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds
from shapely.geometry import LineString

from wargame.config import (CRS_UTM, DEFAULT_TERRAIN, OUTPUT_DIR, TERRAIN_COST, GridParams,
                            Sources)
from wargame.sig.hexgrid import AXIAL_DIRECTIONS, Axial, assign_ids, iter_cells, polygon_utm

log = logging.getLogger("wargame.pipeline")
CACHE = OUTPUT_DIR / "cache"
OUT_GPKG = OUTPUT_DIR / "carte_wargame.gpkg"
OBJECTIVE_HEX = 1742          # Cote 213 du scénario Mookow
PRIMARY_ROADS = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link"}
SECONDARY_ROADS = {"secondary", "secondary_link", "tertiary", "tertiary_link", "residential", "unclassified"}


# ---------------------------------------------------------------- 1. maillage
def load_fixed_ids(path: Path) -> dict[tuple[int, int], int]:
    """Identifiants imposés par le scénario Mookow (même logique que WarGameQt)."""
    fixed: dict[tuple[int, int], int] = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8", errors="ignore").replace("\x00", "")
        data = json.loads(raw, strict=False)
        for u in data.get("units", []):
            fixed[(int(u["q"]), int(u["r"]))] = int(u["hexId"])
        for side in ("red", "blue"):
            for u in data.get(side, []):
                if "q" in u and "r" in u:
                    fixed[(int(u["q"]), int(u["r"]))] = int(u.get("id", 0))
    fixed[(1, 19)] = OBJECTIVE_HEX
    return fixed


def build_grid(p: GridParams, src: Sources) -> gpd.GeoDataFrame:
    ids = assign_ids(p, load_fixed_ids(src.mookow))
    rows = [{"id": ids[c], "q": c.q, "r": c.r, "geometry": polygon_utm(c, p)} for c in iter_cells(p)]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS_UTM)


# ---------------------------------------------------------------- 2. raster
def zonal_stats(raster: Path, grid: gpd.GeoDataFrame, stats: tuple[str, ...], prefix: str,
                valid=lambda a: np.isfinite(a)) -> pd.DataFrame:
    """Statistiques zonales : pixels dont le centre est dans l'hexagone."""
    out = []
    with rasterio.open(raster) as ds:
        if str(ds.crs) != CRS_UTM:
            raise ValueError(f"{raster.name} n'est pas en {CRS_UTM} (trouvé {ds.crs})")
        nodata = ds.nodata
        for hid, geom in zip(grid["id"], grid.geometry):
            win = from_bounds(*geom.bounds, transform=ds.transform).round_offsets().round_lengths()
            arr = ds.read(1, window=win, boundless=True, fill_value=nodata if nodata is not None else 0)
            arr = arr.astype("float64")
            inside = ~geometry_mask([geom], out_shape=arr.shape, transform=ds.window_transform(win))
            ok = inside & valid(arr)
            if nodata is not None:
                ok &= arr != nodata
            v = arr[ok]
            rec = {"id": hid, f"{prefix}_n": int(v.size)}
            for s in stats:
                rec[f"{prefix}_{s}"] = float(getattr(np, s)(v)) if v.size else np.nan
            out.append(rec)
    return pd.DataFrame(out)


RASTERS = {
    "z": (lambda s: s.dem, ("mean", "min", "max", "std"), lambda a: np.isfinite(a) & (a > -500) & (a < 9000)),
    "slope": (lambda s: s.slope, ("mean", "max"), lambda a: np.isfinite(a) & (a >= 0) & (a < 90)),
    "water": (lambda s: s.water, ("mean",), lambda a: np.isfinite(a)),
}


def raster_stage(grid: gpd.GeoDataFrame, src: Sources, cache: Path | None = None,
                 budget_s: float | None = None) -> pd.DataFrame | None:
    """Statistiques zonales des trois rasters. Reprend là où elle s'est arrêtée si ``budget_s`` est atteint
    (utile quand les rasters sont lus lentement, par exemple sur un dossier réseau)."""
    t0 = time.time()
    parts = []
    for prefix, (path_of, stats, valid) in RASTERS.items():
        f = (cache or Path(".")) / f"raster_{prefix}.csv"
        done = pd.read_csv(f) if cache and f.exists() else pd.DataFrame(columns=["id"])
        todo = grid[~grid["id"].isin(done["id"])]
        step = 100
        for k in range(0, len(todo), step):
            if budget_s is not None and time.time() - t0 > budget_s:
                log.info("budget atteint : relancez l'étape raster pour continuer")
                return None
            chunk = zonal_stats(path_of(src), todo.iloc[k:k + step], stats, prefix, valid)
            done = pd.concat([done, chunk], ignore_index=True)
            if cache:
                done.to_csv(f, index=False)
        parts.append(done)
    out = parts[0].merge(parts[1], on="id").merge(parts[2][["id", "water_mean"]], on="id")
    return out


# ---------------------------------------------------------------- 3. vecteur
def _read(path: Path, layer: str, grid: gpd.GeoDataFrame, columns: list[str]) -> gpd.GeoDataFrame:
    gdf = pyogrio.read_dataframe(path, layer=layer, bbox=tuple(grid.total_bounds), columns=columns)
    return gdf.to_crs(CRS_UTM) if gdf.crs and str(gdf.crs) != CRS_UTM else gdf


def landuse_stage(grid: gpd.GeoDataFrame, src: Sources) -> pd.DataFrame:
    """Part de surface de chaque classe de terrain dans chaque cellule (agrégation surfacique)."""
    lu = _read(src.landuse, "occupation_sol", grid, ["terrain", "couvert"])
    lu = lu[lu.geometry.is_valid | lu.geometry.buffer(0).is_valid]
    lu["geometry"] = lu.geometry.buffer(0)
    lu = lu.dissolve(by="terrain", aggfunc={"couvert": "mean"}).reset_index()   # supprime les doublons algérie/maroc
    inter = gpd.overlay(grid[["id", "geometry"]], lu, how="intersection", keep_geom_type=True)
    cell_area = grid.set_index("id").geometry.area
    inter["part"] = inter.geometry.area / inter["id"].map(cell_area)
    parts = inter.pivot_table(index="id", columns="terrain", values="part", aggfunc="sum").fillna(0.0)
    parts.columns = [f"part_{c}" for c in parts.columns]
    cover = (inter.assign(w=inter["part"] * inter["couvert"]).groupby("id")["w"].sum()).rename("couvert_lu")
    return parts.join(cover, how="outer").reset_index()


def _length_by(lines: gpd.GeoDataFrame, grid: gpd.GeoDataFrame, key: str | None, prefix: str) -> pd.DataFrame:
    if lines.empty:
        return pd.DataFrame({"id": grid["id"]})
    inter = gpd.overlay(lines, grid[["id", "geometry"]], how="intersection", keep_geom_type=True)
    inter["len"] = inter.geometry.length
    if key is None:
        return inter.groupby("id")["len"].sum().rename(f"{prefix}_m").reset_index()
    t = inter.pivot_table(index="id", columns=key, values="len", aggfunc="sum").fillna(0.0)
    t.columns = [f"{prefix}_{c}_m" for c in t.columns]
    return t.reset_index()


def hydro_stage(grid: gpd.GeoDataFrame, src: Sources) -> pd.DataFrame:
    rivers = _read(src.hydro, "cours_eau", grid, ["fclass"])
    bodies = _read(src.hydro, "plans_eau", grid, ["fclass"])
    out = _length_by(rivers, grid, None, "river")
    if not bodies.empty:
        bodies["geometry"] = bodies.geometry.buffer(0)
        inter = gpd.overlay(grid[["id", "geometry"]], bodies, how="intersection", keep_geom_type=True)
        area = inter.assign(a=inter.geometry.area).groupby("id")["a"].sum()
        part = (area / grid.set_index("id").geometry.area).rename("part_plan_eau").reset_index()
        out = out.merge(part, on="id", how="outer")
    return out


def roads_stage(grid: gpd.GeoDataFrame, src: Sources) -> pd.DataFrame:
    roads = _read(src.roads, "troncons", grid, ["fclass"])
    roads["classe"] = np.where(roads["fclass"].isin(PRIMARY_ROADS), "principale",
                       np.where(roads["fclass"].isin(SECONDARY_ROADS), "secondaire", "piste"))
    return _length_by(roads[["classe", "geometry"]], grid, "classe", "route")


# ---------------------------------------------------------------- 4. attributs dérivés
def slope_factor(slope_deg: float) -> float:
    """f(pente) : même pondération que WarGameQt (1 + pente/25)."""
    return 1.0 + max(0.0, slope_deg) / 25.0


def derive(grid: gpd.GeoDataFrame, tables: list[pd.DataFrame]) -> gpd.GeoDataFrame:
    g = grid.copy()
    for t in tables:
        g = g.merge(t, on="id", how="left")
    part_cols = [c for c in g.columns if c.startswith("part_") and c != "part_plan_eau"]
    g[part_cols] = g[part_cols].fillna(0.0)
    for c in ("river_m", "part_plan_eau", "route_principale_m", "route_secondaire_m", "route_piste_m"):
        if c not in g:
            g[c] = 0.0
        g[c] = g[c].fillna(0.0)

    # Le reste de la cellule, non couvert par l'occupation du sol, est du terrain découvert.
    covered = g[part_cols].sum(axis=1).clip(upper=1.0)
    g[f"part_{DEFAULT_TERRAIN}"] = g.get(f"part_{DEFAULT_TERRAIN}", 0.0) + (1.0 - covered)
    part_cols = sorted({*part_cols, f"part_{DEFAULT_TERRAIN}"})

    def c_trafic(row) -> float:
        total = 0.0
        for c in part_cols:
            terrain = c[5:]
            cost = TERRAIN_COST.get(terrain, TERRAIN_COST[DEFAULT_TERRAIN])
            total += row[c] * (6.0 if math.isinf(cost) else cost)
        return total

    g["water_part"] = np.maximum(g["water_mean"].fillna(0.0), g["part_plan_eau"])
    g["slope_deg"] = g["slope_mean"].fillna(0.0)
    g["c_trafic"] = g.apply(c_trafic, axis=1).round(3)
    road_km = (g["route_principale_m"] + g["route_secondaire_m"]) / 1000.0
    g["road_bonus"] = (road_km > 0).astype(float)
    g["move_cost"] = (g["c_trafic"] * g["slope_deg"].map(slope_factor)
                      * np.where(g["route_principale_m"] > 0, 0.65, np.where(g["route_secondaire_m"] > 0, 0.8, 1.0))
                      + 3.5 * g["water_part"]).round(3)
    g["obstacle_pct"] = (100 * np.clip(g["water_part"] + (g["river_m"] > 0) * 0.25
                                       + (g["slope_deg"] > 25) * 0.5, 0, 1)).round(1)
    g["terrain_type"] = g[part_cols].idxmax(axis=1).str[5:]
    g.loc[g["slope_deg"] > 8, "terrain_type"] = "colline"
    g.loc[g["slope_deg"] > 15, "terrain_type"] = "montagne"
    g.loc[g["water_part"] > 0.5, "terrain_type"] = "eau"
    g["couvert"] = g.get("couvert_lu", pd.Series(0.0, index=g.index)).fillna(0.0).round(3)
    g["objective"] = np.where(g["id"] == OBJECTIVE_HEX, 20, 0)

    # Prominence = altitude - moyenne des 6 voisins (point haut d'observation).
    z = {(q, r): v for q, r, v in zip(g["q"], g["r"], g["z_mean"])}
    def prominence(q, r):
        nb = [z.get((q + dq, r + dr)) for dq, dr in AXIAL_DIRECTIONS]
        nb = [v for v in nb if v is not None and not np.isnan(v)]
        return z[(q, r)] - float(np.mean(nb)) if nb and not np.isnan(z[(q, r)]) else 0.0
    g["prominence"] = [round(prominence(q, r), 1) for q, r in zip(g["q"], g["r"])]
    # Compatibilité avec les noms de champs de WarGameQt.
    g["z_mean"] = g["z_mean"].round(1)
    g["cx"], g["cy"] = g.geometry.centroid.x.round(1), g.geometry.centroid.y.round(1)
    return g


def build_edges(g: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    by_qr = {(q, r): i for i, (q, r) in enumerate(zip(g["q"], g["r"]))}
    edges, flows = [], []
    for i, (q, r) in enumerate(zip(g["q"], g["r"])):
        for dq, dr in AXIAL_DIRECTIONS:
            j = by_qr.get((q + dq, r + dr))
            if j is None:
                continue
            a, b = g.iloc[i], g.iloc[j]
            line = LineString([(a.cx, a.cy), (b.cx, b.cy)])
            edges.append({"src_id": a.id, "dst_id": b.id, "weight": b.move_cost, "geometry": line})
            if a.road_bonus > 0 and b.road_bonus > 0:
                flows.append({"src_id": a.id, "dst_id": b.id, "weight": 0.5, "geometry": line})
    mk = lambda rows: gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS_UTM) if rows else \
        gpd.GeoDataFrame(columns=["src_id", "dst_id", "weight", "geometry"], geometry="geometry", crs=CRS_UTM)
    return mk(edges), mk(flows)


# ---------------------------------------------------------------- écriture
def write_gpkg(path: Path, layers: dict[str, gpd.GeoDataFrame]) -> None:
    """Écrit d'abord dans un dossier temporaire local, puis copie.

    SQLite (donc GeoPackage) échoue sur certains dossiers partagés ou synchronisés
    (« no such table: gpkg_contents ») : on évite d'écrire directement dessus.
    """
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / path.name
        for name, gdf in layers.items():
            gdf.to_file(tmp, layer=name, driver="GPKG")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp, path)


# ---------------------------------------------------------------- orchestration
STAGES = ("grid", "raster", "landuse", "hydro", "roads", "assemble")


def run(stages: tuple[str, ...] = STAGES, p: GridParams = GridParams(), src: Sources = Sources(),
        cache: Path = CACHE, out: Path = OUT_GPKG, force: bool = False,
        budget_s: float | None = None) -> Path | None:
    cache.mkdir(parents=True, exist_ok=True)
    grid_path = cache / "grid.geojson"
    if "grid" in stages and (force or not grid_path.exists()):
        build_grid(p, src).to_file(grid_path, driver="GeoJSON")
        log.info("maillage : %s", grid_path)
    grid = gpd.read_file(grid_path).set_crs(CRS_UTM, allow_override=True)
    steps = {"raster": raster_stage, "landuse": landuse_stage, "hydro": hydro_stage, "roads": roads_stage}
    for name, fn in steps.items():
        f = cache / f"{name}.csv"
        if name in stages and (force or not f.exists()):
            t = time.time()
            res = fn(grid, src, cache, budget_s) if name == "raster" else fn(grid, src)
            if res is None:
                return None
            res.to_csv(f, index=False)
            log.info("%s : %.1f s", name, time.time() - t)
    if "assemble" not in stages:
        return None
    missing = [n for n in steps if not (cache / f"{n}.csv").exists()]
    if missing:
        raise RuntimeError(f"Étapes manquantes avant l'assemblage : {missing}")
    g = derive(grid, [pd.read_csv(cache / f"{n}.csv") for n in steps])
    edges, flows = build_edges(g)
    write_gpkg(out, {"hex": g, "edges": edges, "flows": flows})
    (out.parent / "journal_pipeline.json").write_text(json.dumps({
        "cellules": len(g), "aretes": len(edges), "flux": len(flows),
        "cote_m": p.side_m, "pas_m": p.spacing_m, "crs": CRS_UTM,
        "cellules_sans_mnt": int((g["z_n"] == 0).sum()),
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("carte : %s (%d cellules, %d arêtes)", out, len(g), len(edges))
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser(description="Construit la carte hexagonale du wargame.")
    ap.add_argument("stages", nargs="*", default=list(STAGES), choices=STAGES)
    ap.add_argument("--force", action="store_true", help="recalcule même si le cache existe")
    ap.add_argument("--budget", type=float, default=None, help="secondes max pour l'étape raster (reprise possible)")
    a = ap.parse_args()
    run(tuple(a.stages), force=a.force, budget_s=a.budget)


if __name__ == "__main__":
    main()
