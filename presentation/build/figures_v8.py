"""Figures de la présentation v8, calculées sur les données RÉELLES du projet (GeoPackage, MNT, OSM)
et avec les fonctions du moteur (cout_cellule, catalogue des matériels…).
Usage : python presentation/build/figures_v8.py  (depuis Waregame/)"""
import json, sys
from collections import Counter
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, ListedColormap
from matplotlib.patches import Patch

RACINE = Path(__file__).resolve().parents[2]
APP = RACINE / "app"
sys.path.insert(0, str(APP))
OUT = RACINE / "presentation" / "figures_v8"
OUT.mkdir(exist_ok=True)

import geopandas as gpd
import rasterio
from rasterio.enums import Resampling
from wargame.moteur.unites import Mobilite, cout_cellule, PROFILS

TXT, GRIS, OR, VERT, BLEU, ROUGE = "#DCE3EC", "#8A9BB2", "#C9A24B", "#2FBF71", "#4C9AFF", "#EF4B4B"
plt.rcParams.update({"font.family": "Segoe UI", "text.color": TXT, "axes.labelcolor": TXT, "xtick.color": GRIS,
                     "ytick.color": GRIS, "axes.edgecolor": "#33465F", "font.size": 13})


def sauver(fig, nom):
    fig.savefig(OUT / nom, dpi=200, transparent=True, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print("figure", nom)


gpkg = APP / "output" / "carte_wargame.gpkg"
hexs = gpd.read_file(gpkg, layer="hex")
xmin, ymin, xmax, ymax = hexs.total_bounds
scen = json.loads((APP / "scenarios" / "bouclier_anp2025.json").read_text(encoding="utf-8"))
territoire = set(scen["doctrine"]["lad"]["territoire"])

# ------------------------------------------------------------------ 1. MNT (ombrage) sur la zone de jeu
with rasterio.open(RACINE / "data" / "dem_zone_utm.tif") as ds:
    win = rasterio.windows.from_bounds(xmin, ymin, xmax, ymax, ds.transform)
    f = 6
    z = ds.read(1, window=win, out_shape=(int(win.height / f), int(win.width / f)), resampling=Resampling.average,
                boundless=True, fill_value=ds.nodata or 0).astype(float)
    if ds.nodata is not None:
        z[z == ds.nodata] = np.nan
z[(z < -500) | (z > 9000)] = np.nan
ls = LightSource(azdeg=315, altdeg=40)
cm = plt.get_cmap("gist_earth")
zn = np.nan_to_num(z, nan=np.nanmin(z))
rgb = ls.shade(zn, cmap=cm, vert_exag=3, blend_mode="overlay", vmin=0, vmax=1600)
fig, ax = plt.subplots(figsize=(8, 4.6))
ax.imshow(rgb, extent=(xmin, xmax, ymin, ymax), origin="upper")
hexs.boundary.plot(ax=ax, color="white", linewidth=0.15, alpha=0.35)
ax.set_axis_off()
sm = plt.cm.ScalarMappable(cmap=cm, norm=plt.Normalize(0, 1600))
cb = fig.colorbar(sm, ax=ax, fraction=0.025, pad=0.01); cb.set_label("Altitude (m)"); cb.outline.set_visible(False)
sauver(fig, "mnt.png")

# ------------------------------------------------------------------ 2. couches vectorielles OSM
P = RACINE / "data" / "processed"
bbox = (xmin, ymin, xmax, ymax)
import pyogrio
lu = pyogrio.read_dataframe(P / "landuse_zone_jeu.gpkg", layer="occupation_sol", bbox=bbox, columns=["terrain"])
rv = pyogrio.read_dataframe(P / "hydro_zone_jeu.gpkg", layer="cours_eau", bbox=bbox, columns=["fclass"])
rd = pyogrio.read_dataframe(P / "reseau_zone_jeu.gpkg", layer="troncons", bbox=bbox, columns=["fclass"])
coul_lu = {"foret": "#2E7D4F", "agricole": "#B9A35A", "urbain": "#C0504D", "verger": "#7FA34A", "prairie": "#8FB96B",
           "broussaille": "#6E8B4E", "militaire": "#7A6A8A", "carriere": "#9C8C7A", "parc": "#4FA06F"}
fig, ax = plt.subplots(figsize=(8, 4.6))
ax.set_facecolor("#0B121D")
for t, c in coul_lu.items():
    s = lu[lu["terrain"] == t]
    if len(s):
        s.plot(ax=ax, color=c, linewidth=0, alpha=0.9)
rv.plot(ax=ax, color="#4FA3FF", linewidth=0.5)
prim = rd["fclass"].isin({"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"})
rd[~prim].plot(ax=ax, color="#9AA7B8", linewidth=0.25, alpha=0.7)
rd[prim].plot(ax=ax, color="#F2C14E", linewidth=0.9)
pts = hexs[hexs["objective"] > 0].geometry.centroid
ax.scatter(pts.x, pts.y, s=60, color=ROUGE, zorder=5, edgecolor="white", linewidth=0.8)
ax.set_xlim(xmin, xmax); ax.set_ylim(ymin, ymax); ax.set_axis_off()
ax.legend(handles=[Patch(color="#2E7D4F", label="Polygones : forêt"), Patch(color="#B9A35A", label="Polygones : agricole"),
                   Patch(color="#C0504D", label="Polygones : urbain"),
                   plt.Line2D([], [], color="#F2C14E", lw=2, label="Polylignes : routes principales"),
                   plt.Line2D([], [], color="#4FA3FF", lw=2, label="Polylignes : cours d'eau"),
                   plt.Line2D([], [], marker="o", color=ROUGE, lw=0, label="Point : objectif (cellule 1742)")],
          loc="lower left", fontsize=8.5, framealpha=0.85, facecolor="#0B121D", edgecolor="#33465F", labelcolor=TXT)
sauver(fig, "vecteurs.png")
print("objets OSM :", len(lu), "polygones,", len(rv), "cours d'eau,", len(rd), "tronçons")

# ------------------------------------------------------------------ 3. carte des types de terrain + LAD
coul_t = {"plaine": "#D9C79A", "agricole": "#B9A35A", "colline": "#A07A4E", "montagne": "#6B4E34", "foret": "#2E7D4F",
          "eau": "#3F7FD9", "verger": "#7FA34A", "broussaille": "#6E8B4E", "urbain": "#C0504D", "autre": "#888888"}
fig, ax = plt.subplots(figsize=(8, 4.6))
hexs.plot(ax=ax, color=[coul_t.get(t, "#888") for t in hexs["terrain_type"]], edgecolor="#0B121D", linewidth=0.3)
lad = hexs[hexs["id"].isin(scen["doctrine"]["lad"]["ligne"])]
lad.boundary.plot(ax=ax, color=ROUGE, linewidth=1.2)
ax.set_axis_off()
cnt = hexs["terrain_type"].value_counts()
ax.legend(handles=[Patch(color=coul_t[k], label=f"{k} ({cnt[k]})") for k in cnt.index[:8]] +
          [plt.Line2D([], [], color=ROUGE, lw=2, label="LAD (frontière OSM)")],
          loc="upper center", bbox_to_anchor=(0.5, -0.01), fontsize=9, ncol=5, framealpha=0.85, facecolor="#0B121D", edgecolor="#33465F", labelcolor=TXT)
sauver(fig, "terrain.png")

# ------------------------------------------------------------------ 4. carte du coût de mouvement
fig, ax = plt.subplots(figsize=(8, 4.6))
hexs.plot(ax=ax, column="move_cost", cmap="RdYlGn_r", vmin=1.3, vmax=4.5, edgecolor="#0B121D", linewidth=0.3)
o = hexs[hexs["id"] == 1742]
o.boundary.plot(ax=ax, color="white", linewidth=2.2)
c = o.geometry.centroid.iloc[0]
ax.annotate("cellule 1742\nC_dépl = 1,44", (c.x, c.y), xytext=(c.x - 20000, c.y - 75000), color="white", fontsize=10,
            bbox=dict(boxstyle="round,pad=0.3", fc="#0B121D", ec="white", lw=0.8),
            arrowprops=dict(arrowstyle="-", color="white", lw=1))
ax.set_axis_off()
sm = plt.cm.ScalarMappable(cmap="RdYlGn_r", norm=plt.Normalize(1.3, 4.5))
cb = fig.colorbar(sm, ax=ax, fraction=0.025, pad=0.01); cb.set_label("Coût de déplacement"); cb.outline.set_visible(False)
sauver(fig, "cout.png")

# ------------------------------------------------------------------ 5. coût selon la pente et la mobilité (fonction du moteur)
pentes = np.linspace(0, 35, 141)
fig, ax = plt.subplots(figsize=(7.2, 4.2))
for mob, col, lab in ((Mobilite.PIED, VERT, "À pied (infanterie)"), (Mobilite.CHENILLES, OR, "Chenilles (blindés, artillerie)"),
                      (Mobilite.ROUES, BLEU, "Roues (mécanisés, soutien)")):
    v = [cout_cellule({"c_trafic": 2.0, "slope_deg": s}, mob) for s in pentes]
    v = [np.nan if np.isinf(x) else x for x in v]
    ax.plot(pentes, v, color=col, lw=3, label=lab)
    pm = PROFILS[mob].pente_max
    ax.axvline(pm, color=col, lw=1, ls="--", alpha=0.7)
    ax.text(pm + 0.3, 6.1, f"{pm:.0f}°", color=col, fontsize=10)
ax.set_xlabel("Pente moyenne de la cellule (°)"); ax.set_ylabel("Coût pour entrer dans la cellule")
ax.set_ylim(1.5, 6.5); ax.set_xlim(0, 37)
ax.grid(color="#22324A", lw=0.6); ax.legend(frameon=False, fontsize=11, loc="upper left")
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
sauver(fig, "mobilite.png")

# ------------------------------------------------------------------ 6. cellule 1742 : composition
r = hexs[hexs["id"] == 1742].iloc[0]
parts = {"Agricole": r["part_agricole"], "Plaine (découvert)": r["part_plaine"],
         "Autres": 1 - r["part_agricole"] - r["part_plaine"]}
fig, ax = plt.subplots(figsize=(4.2, 4.2))
w, _ = ax.pie(list(parts.values()), colors=["#B9A35A", "#D9C79A", "#5B6B80"], startangle=90, counterclock=False,
              wedgeprops=dict(width=0.32, edgecolor="#0B121D", linewidth=2))
ax.text(0, 0.08, "71 %", ha="center", va="center", fontsize=30, color=OR, fontweight="bold")
ax.text(0, -0.22, "agricole", ha="center", va="center", fontsize=13, color=TXT)
sauver(fig, "cellule_1742.png")

# ------------------------------------------------------------------ 7. composition du scénario
cnt = Counter((u["side"], u["typeKey"]) for u in scen["units"])
types = [("tank", "Blindés"), ("mech_infantry", "Infanterie méca."), ("artillery", "Artillerie"),
         ("defense", "Défense sol-air"), ("air", "Drones"), ("ew", "Guerre élec.")]
fig, ax = plt.subplots(figsize=(7.2, 3.9))
y = np.arange(len(types))
b = [cnt.get(("blue", t), 0) for t, _ in types]; rr = [cnt.get(("red", t), 0) for t, _ in types]
ax.barh(y - 0.2, b, 0.38, color=BLEU, label=f"ANP (Bleu) — {sum(b)} bataillons")
ax.barh(y + 0.2, rr, 0.38, color=ROUGE, label=f"Force hostile (Rouge) — {sum(rr)} bataillons")
for i, (vb, vr) in enumerate(zip(b, rr)):
    ax.text(vb + 0.1, i - 0.2, str(vb), va="center", fontsize=11, color=TXT)
    ax.text(vr + 0.1, i + 0.2, str(vr), va="center", fontsize=11, color=TXT)
ax.set_yticks(y, [l for _, l in types]); ax.invert_yaxis()
ax.set_xticks([]); ax.legend(frameon=False, fontsize=11, loc="lower right")
for s in ("top", "right", "bottom"):
    ax.spines[s].set_visible(False)
sauver(fig, "scenario.png")
