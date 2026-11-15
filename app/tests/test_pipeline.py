"""Pipeline sur des données synthétiques : on connaît le résultat attendu."""
import json

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import LineString, box

from wargame.config import CRS_UTM, GridParams, Sources
from wargame.sig import pipeline
from wargame.sig.carte import Carte

P = GridParams(q_min=0, q_max=3, r_min=0, r_max=2, spacing_m=1000.0, x0=500000.0, y0=4000000.0, q_ref=0, r_ref=0)


def _raster(path, fn, dtype="float32", nodata=-9999):
    tr = from_origin(498000, 4004000, 30, 30)
    h, w = 300, 300
    yy, xx = np.mgrid[0:h, 0:w]
    with rasterio.open(path, "w", driver="GTiff", height=h, width=w, count=1, dtype=dtype, crs=CRS_UTM,
                       transform=tr, nodata=nodata) as ds:
        ds.write(fn(xx, yy).astype(dtype), 1)


def _sources(tmp):
    _raster(tmp / "dem.tif", lambda x, y: np.full(x.shape, 300.0))
    _raster(tmp / "slope.tif", lambda x, y: np.full(x.shape, 5.0))
    _raster(tmp / "water.tif", lambda x, y: np.zeros(x.shape), "uint8", 255)
    grid = pipeline.build_grid(P, Sources(mookow=tmp / "absent.json"))
    g0 = grid.geometry.iloc[0]
    lu = gpd.GeoDataFrame({"terrain": ["foret"], "couvert": [0.9]}, geometry=[g0], crs=CRS_UTM)
    lu.to_file(tmp / "lu.gpkg", layer="occupation_sol")
    c = g0.centroid
    rd = gpd.GeoDataFrame({"fclass": ["primary"]}, geometry=[LineString([(c.x - 2000, c.y), (c.x + 2000, c.y)])], crs=CRS_UTM)
    rd.to_file(tmp / "roads.gpkg", layer="troncons")
    hy = gpd.GeoDataFrame({"fclass": ["river"]}, geometry=[LineString([(c.x, c.y - 100), (c.x, c.y + 100)])], crs=CRS_UTM)
    hy.to_file(tmp / "hydro.gpkg", layer="cours_eau")
    gpd.GeoDataFrame({"fclass": ["lake"]}, geometry=[box(0, 0, 1, 1)], crs=CRS_UTM).to_file(tmp / "hydro.gpkg", layer="plans_eau")
    return Sources(dem=tmp / "dem.tif", slope=tmp / "slope.tif", water=tmp / "water.tif", roads=tmp / "roads.gpkg",
                   landuse=tmp / "lu.gpkg", hydro=tmp / "hydro.gpkg", mookow=tmp / "absent.json")


def test_pipeline_complet(tmp_path):
    src = _sources(tmp_path)
    out = pipeline.run(p=P, src=src, cache=tmp_path / "cache", out=tmp_path / "carte.gpkg")
    carte = Carte.load(out)
    h = carte.hex.set_index("id")
    first = carte.hex.iloc[0]
    assert len(carte.hex) == 12
    assert np.allclose(carte.hex["z_mean"], 300.0)                       # statistique zonale exacte
    assert np.allclose(carte.hex["slope_deg"], 5.0)
    assert abs(first["part_foret"] - 1.0) < 1e-6                         # agrégation surfacique
    assert abs(first["c_trafic"] - 3.5) < 1e-6                           # Σ part × coût
    assert first["route_principale_m"] > 0
    assert first["river_m"] > 199                                        # 200 m de cours d'eau
    others = carte.hex.iloc[1:]
    assert np.allclose(others["c_trafic"], 2.0)                          # reste = terrain découvert
    deg = carte.edges.groupby("src_id").size()
    assert deg.max() == 6 and deg.min() >= 2
    assert json.loads((tmp_path / "journal_pipeline.json").read_text(encoding="utf-8"))["cellules"] == 12
