"""Événements du scénario — Cahier des Charges § 8 (« événements planifiés ou conditionnels »),
§ 11 (l'arbitre « déclenche des événements »), § 13 (type Événement : déclenchement, condition
satisfaite, événement externe) et § 15 (« événements temporels » du scénario).

Un événement est décrit dans le scénario (bloc `evenements`) :

    {"id": "incursion", "nom": "Incursion constatée",
     "declencheur": {"lad_franchie_par": "red"},       # ou {"tour": 5}, {"manuel": true}, ...
     "effets": [{"message": "…", "camp": "blue"}, {"posture_roe": "ROE_3_FEU_LIBRE"}],
     "repetable": false}

Déclencheurs (un seul par événement) :
  - `tour` : n           — planifié : au début du tour n ;
  - `lad_franchie_par`   — conditionnel : une unité vivante du camp indiqué se trouve au-delà de la LAD ;
  - `unite_detruite`     — conditionnel : une unité du camp indiqué a été détruite ;
  - `objectif_tenu_par`  — conditionnel : un objectif est occupé par le camp indiqué ;
  - `manuel`             — externe : déclenché par l'arbitre.
Visibilité (lot P0) : `"visibilite": "public" | "blue" | "red" | "arbitre"` (défaut "arbitre"). L'en-tête
« Événement : … » suit cette visibilité ; un effet `message` est adressé à son `camp` s'il est renseigné,
sinon il suit la visibilité de l'événement. Un événement confidentiel n'est donc jamais montré à l'adversaire.
Effets :
  - `message` (+ `camp` destinataire) — inscrit au journal ;
  - `posture_roe`        — change la posture d'engagement (avec annulation des tirs devenus non conformes).
"""
from __future__ import annotations

from dataclasses import dataclass, field

DECLENCHEURS = ("tour", "lad_franchie_par", "unite_detruite", "objectif_tenu_par", "manuel")


@dataclass
class EvenementScenario:
    id: str
    nom: str
    declencheur: dict
    effets: list[dict] = field(default_factory=list)
    repetable: bool = False
    declenche_au_tour: int | None = None
    visibilite: str = "arbitre"

    @property
    def manuel(self) -> bool:
        return bool(self.declencheur.get("manuel"))

    @classmethod
    def depuis_dict(cls, d: dict) -> "EvenementScenario":
        decl = dict(d.get("declencheur") or {})
        inconnus = set(decl) - set(DECLENCHEURS)
        if len(decl) != 1 or inconnus:
            raise ValueError(f"Événement {d.get('id')} : un déclencheur parmi {DECLENCHEURS} est requis")
        vis = d.get("visibilite", "arbitre")
        if vis not in ("public", "blue", "red", "arbitre"):
            raise ValueError(f"Événement {d.get('id')} : visibilite doit valoir public, blue, red ou arbitre")
        return cls(str(d["id"]), str(d.get("nom", d["id"])), decl, list(d.get("effets", [])),
                   bool(d.get("repetable", False)), visibilite=vis)


def charger_evenements(liste: list[dict] | None) -> list[EvenementScenario]:
    return [EvenementScenario.depuis_dict(d) for d in (liste or [])]


def condition_satisfaite(partie, ev: EvenementScenario) -> bool:
    """Évalue le déclencheur d'un événement non manuel sur l'état réel (arbitre)."""
    (cle, val), = ev.declencheur.items()
    if cle == "tour":
        return partie.tour >= int(val) and partie.phase.value == "ordres"
    if cle == "lad_franchie_par":
        lad = getattr(partie, "lad", None)
        return lad is not None and any(lad.franchie_par(u.hex_id, partie.graphe)
                                       for u in partie.vivantes() if u.camp.value == val)
    if cle == "unite_detruite":
        return any(u.stats.get("Santé", 100) <= 0 for u in partie.unites.values() if u.camp.value == val)
    if cle == "objectif_tenu_par":
        return any(c == val for c in partie.controle_objectifs().values())
    return False
