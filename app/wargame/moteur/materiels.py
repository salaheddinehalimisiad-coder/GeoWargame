"""Catalogue des matériels réels (caractéristiques publiques sourcées) et conversion vers le moteur.

Le catalogue (`scenarios/catalogue_materiels.json`) donne, par matériel, des grandeurs PHYSIQUES
publiées (km/h, km, heures), chacune rattachée à sa source. Ce module les convertit dans les unités
du moteur, de façon documentée :

- pas de la grille `pas_km` (distance entre centres de cellules voisines, 5 km sur la carte fournie) ;
- durée du tour `minutes_par_tour` (30 min par défaut).

Conversions (toutes déterministes, aucune constante inventée) :

- Portée de tir (cellules) = ⌊ portée_km / pas_km ⌋, au minimum 1 si la portée est > 0 ; une portée
  publiée nulle signifie « aucune capacité de tir sol-sol » (0 cellule).
- Portée minimale (cellules) = ⌈ portée_min_km / pas_km ⌉ (artillerie à roquettes).
- Portée de capteur (cellules) = ⌊ portée_capteur_km / pas_km ⌋.
- Points de mouvement par tour = (vitesse_route × durée_tour / pas_km) × coût d'une cellule routière
  plate pour la mobilité de l'unité. Ainsi l'unité parcourt exactement sa vitesse routière publiée sur
  route plate ; hors route, le surcoût du terrain du moteur (profils de mobilité) la ralentit. Pour un
  chenillé, le rapport route / tout-terrain du moteur (0,75) est cohérent avec les valeurs publiées
  du T-90 (60 et 45 km/h).
- Consommation (% de carburant par cellule, sur route plate) = 100 × pas_km / autonomie_km ; le moteur
  applique ensuite sa modulation existante par la pente et l'absence de route.
- Endurance d'un drone (tours) = endurance_h × 60 / minutes_par_tour.
- Rayon de brouillage (cellules) = ⌊ brouillage_km / pas_km ⌋, limité aux familles de capteurs ciblées.

Un champ absent (null) des sources laisse la valeur générique du moteur pour le type d'unité.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from wargame.moteur.unites import PROFILS

CATALOGUE_DEFAUT = Path(__file__).resolve().parents[2] / "scenarios" / "catalogue_materiels.json"
CHAMPS_TEXTE = ("mobilite",)               # "chenilles" | "roues" (si explicitement sourcé)
CHAMPS_NUMERIQUES = ("vitesse_route_kmh", "vitesse_tt_kmh", "autonomie_km", "portee_tir_km", "portee_tir_min_km",
                     "portee_capteur_km", "equipage", "masse_t", "endurance_h", "brouillage_km")


@dataclass(frozen=True)
class Materiel:
    nom: str
    type: str
    libelle: str
    utilisateurs: tuple[str, ...] = ()
    vitesse_route_kmh: float | None = None
    vitesse_tt_kmh: float | None = None
    autonomie_km: float | None = None
    portee_tir_km: float | None = None
    portee_tir_min_km: float | None = None
    portee_capteur_km: float | None = None
    equipage: int | None = None
    masse_t: float | None = None
    endurance_h: float | None = None
    brouillage_km: float | None = None
    mobilite: str | None = None
    cibles_brouillage: tuple[str, ...] = ()
    notes: str = ""
    sources: tuple[dict, ...] = field(default_factory=tuple)


def charger_catalogue(chemin: Path | str | None = None) -> dict[str, Materiel]:
    d = json.loads(Path(chemin or CATALOGUE_DEFAUT).read_text(encoding="utf-8"))
    out = {}
    for nom, m in d["materiels"].items():
        out[nom] = Materiel(
            nom=nom, type=m["type"], libelle=m.get("libelle", nom), utilisateurs=tuple(m.get("utilisateurs", [])),
            **{k: m.get(k) for k in CHAMPS_NUMERIQUES}, mobilite=m.get("mobilite"),
            cibles_brouillage=tuple(m.get("cibles_brouillage", [])), notes=m.get("notes", ""),
            sources=tuple(m.get("sources", [])))
    return out


def pas_km_de_graphe(graphe) -> float:
    """Distance (km) entre centres de deux cellules voisines, mesurée sur la carte."""
    for a, voisins in graphe.voisins.items():
        if not voisins:
            continue
        ca, cb = graphe.cells[a], graphe.cells[voisins[0]]
        if "cx" in ca and "cx" in cb:
            return round(math.hypot(float(ca["cx"]) - float(cb["cx"]), float(ca["cy"]) - float(cb["cy"])) / 1000, 3)
        break
    return 5.0


def capacites_moteur(m: Materiel, mobilite, pas_km: float, minutes_par_tour: int) -> dict:
    """Capacités dans les unités du moteur (seules les grandeurs sourcées sont renseignées)."""
    cap: dict = {"materiel": m.nom}
    if m.mobilite:
        cap["mobilite"] = m.mobilite
    if m.portee_tir_km is not None:
        cap["portee_tir"] = 0 if m.portee_tir_km <= 0 else max(1, math.floor(m.portee_tir_km / pas_km))
    if m.portee_tir_min_km:
        cap["portee_tir_min"] = math.ceil(m.portee_tir_min_km / pas_km)
    if m.portee_capteur_km:
        cap["portee_capteur"] = max(1, math.floor(m.portee_capteur_km / pas_km))
    if m.vitesse_route_kmh:
        p = PROFILS[mobilite]
        cout_route_plate = 2.0 * p.bonus_route
        cap["points_mouvement"] = round(m.vitesse_route_kmh * minutes_par_tour / 60 / pas_km * cout_route_plate, 2)
    if m.autonomie_km:
        cap["conso_pct_cellule"] = round(100.0 * pas_km / m.autonomie_km, 3)
    if m.endurance_h:
        cap["endurance_tours"] = int(m.endurance_h * 60 // minutes_par_tour)
    if m.brouillage_km:
        cap["brouillage"] = max(1, math.floor(m.brouillage_km / pas_km))
        cap["cibles_brouillage"] = list(m.cibles_brouillage)
    return cap


def appliquer_materiel(unite, m: Materiel, pas_km: float, minutes_par_tour: int) -> None:
    """Équipe une unité de son matériel réel : capacités physiques converties dans le moteur."""
    from wargame.moteur.unites import Mobilite
    mob = Mobilite(m.mobilite) if m.mobilite else unite.mobilite
    cap = capacites_moteur(m, mob, pas_km, minutes_par_tour)
    unite.capacites.update(cap)
    if "points_mouvement" in cap:
        unite.points_mouvement = cap["points_mouvement"]
    if "endurance_tours" in cap:
        unite.stats["Endurance"] = cap["endurance_tours"]
