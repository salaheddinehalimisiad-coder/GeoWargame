"""Construit la géographie réelle du scénario « Bouclier ANP 2025 » à partir des données SIG.

Reproductible : `python scripts/construire_bouclier_frontiere.py`

1. Territoire national : cellules dont le centre est dans le polygone national algérien
   (OpenStreetMap, extraction Geofabrik `algeria-260912-free.shp`, couche adminareas, fclass = national).
2. LAD = frontière réelle : cellules algériennes voisines d'une cellule hors territoire.
3. Objectif : Maghnia (localité frontalière réelle, couche OSM `places`).
4. Déploiement (hypothèse de scénario, documentée) :
   - ANP en territoire algérien, à une profondeur (en cellules depuis la frontière) dépendant de la
     fonction : manœuvre 1–2, appuis et défense sol-air 3–5, artillerie au-delà de sa portée minimale ;
   - Force hostile de l'autre côté de la frontière, à profondeur symétrique.
   Les unités sont placées au plus près de l'axe de Maghnia, sur des cellules praticables pour leur
   mobilité et distinctes.
"""
from __future__ import annotations

import json
import math
import sys
from collections import deque
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import geopandas as gpd  # noqa: E402

from wargame.config import OUTPUT_DIR  # noqa: E402
from wargame.moteur.deplacement import Graphe  # noqa: E402
from wargame.moteur.materiels import charger_catalogue  # noqa: E402
from wargame.moteur.unites import TYPE_MOBILITE, Mobilite, cout_cellule  # noqa: E402
from wargame.sig.carte import Carte  # noqa: E402

OSM = RACINE.parent / "data" / "algeria-260912-free.shp"
SCENARIO = RACINE / "scenarios" / "bouclier_anp2025.json"
SOURCE_OSM = {"ref": "OpenStreetMap, extraction Geofabrik « algeria-260912-free » (frontière nationale, localités)",
              "url": "https://download.geofabrik.de/africa/algeria.html"}

# profondeur cible (cellules depuis la frontière) par fonction — hypothèse de scénario
PROFONDEUR = {"tank": 2, "mech_infantry": 1, "infantry": 1, "artillery": 5, "defense": 4, "ew": 5, "air": 3,
              "supply": 4, "observation": 2, "fort": 1}


def main() -> None:
    carte = Carte.load(OUTPUT_DIR / "carte_wargame.gpkg")
    g = Graphe(carte.hex, carte.edges)
    hexs = carte.hex.set_index("id")
    crs = carte.hex.crs

    zones = gpd.read_file(OSM / "gis_osm_adminareas_a_free_1.shp", bbox=(-3.6, 34.0, 0.2, 35.4))
    dz = zones[zones.fclass == "national"].to_crs(crs).geometry.union_all()
    centres = carte.hex.set_index("id").geometry.centroid
    territoire = {int(h) for h, c in centres.items() if c.within(dz)}
    ligne = sorted(h for h in territoire if any(n not in territoire for n in g.voisins[h]))

    # profondeur (BFS) de chaque cellule depuis la frontière, de chaque côté
    def profondeurs(depart: set[int], dedans: set[int]) -> dict[int, int]:
        d = {h: 0 for h in depart}
        f = deque(depart)
        while f:
            h = f.popleft()
            for n in g.voisins[h]:
                if n in dedans and n not in d:
                    d[n] = d[h] + 1
                    f.append(n)
        return d

    etranger = set(g.cells) - territoire
    ligne_etr = {h for h in etranger if any(n in territoire for n in g.voisins[h])}
    prof_dz = profondeurs(set(ligne), territoire)
    prof_etr = profondeurs(ligne_etr, etranger)

    places = gpd.read_file(OSM / "gis_osm_places_free_1.shp", bbox=(-3.6, 34.0, 0.2, 35.4)).to_crs(crs)
    maghnia = places[places["name"].fillna("").str.contains("Maghnia|مغنية", regex=True)]
    if maghnia.empty:
        raise SystemExit("Maghnia introuvable dans la couche OSM places")
    pm = maghnia.geometry.iloc[0]
    obj = int(min(territoire, key=lambda h: centres[h].distance(pm)))

    sc = json.loads(SCENARIO.read_text(encoding="utf-8"))
    cat = charger_catalogue()
    occupees: set[int] = set()

    def placer(u: dict, prof: dict[int, int]) -> int:
        cible = PROFONDEUR.get(u["typeKey"], 2)
        m = cat.get(u.get("materiel") or "")
        if m and m.portee_tir_min_km:                          # artillerie à portée minimale : en arrière
            cible = max(cible, math.ceil(m.portee_tir_min_km / 5.0) + 1)
        mob = Mobilite(m.mobilite) if (m and m.mobilite) else TYPE_MOBILITE.get(u["typeKey"], Mobilite.PIED)
        candidats = [h for h, p in prof.items() if h not in occupees and not math.isinf(cout_cellule(g.cells[h], mob))
                     and float(g.cells[h].get("water_part", 0) or 0) <= 0.2]
        best = min(candidats, key=lambda h: (abs(prof[h] - cible), centres[h].distance(pm)))
        occupees.add(best)
        return best

    occupees.add(obj)
    for u in sc["units"]:
        u["hexId"] = placer(u, prof_dz if u["side"] == "blue" else prof_etr)

    sc["objectives"] = [{"hexId": obj, "value": 20, "camp": "blue",
                         "description": "Conserver Maghnia (localité frontalière, 2e Région militaire)",
                         "source": SOURCE_OSM}]
    sc["doctrine"]["lad"] = {
        "description": "Ligne d'Arrêt Définie sur la frontière internationale réelle (OpenStreetMap). "
                       "Toute unité de la FH entrant en territoire algérien a franchi la LAD.",
        "territoire": sorted(territoire), "ligne": ligne, "source": SOURCE_OSM}
    sc["description"] = ("Exercice de sanctuarisation frontalière dans le secteur de Maghnia (2e Région militaire, "
                         "Oran) : un groupement tactique interarmes de l'ANP tient la frontière face à une Force "
                         "Hostile (FH) générique déployée de l'autre côté. Frontière, territoire et localités : "
                         "OpenStreetMap. Matériels : catalogue sourcé scenarios/catalogue_materiels.json. "
                         "Positions de déploiement : hypothèse de scénario.")
    sc["deploiement"] = {"hypothese": "Positions de déploiement propres au scénario : profondeur depuis la frontière "
                                      "selon la fonction, au plus près de l'axe de Maghnia.",
                         "profondeurs_cellules": PROFONDEUR}
    SCENARIO.write_text(json.dumps(sc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"territoire national : {len(territoire)} cellules ; LAD : {len(ligne)} cellules ; objectif Maghnia : {obj}")


if __name__ == "__main__":
    main()
