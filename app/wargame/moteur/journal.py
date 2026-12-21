"""Journal structuré des événements : base du rejeu et du débriefing."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path


class TypeEvt(str, Enum):
    ORDRE = "ordre"
    MOUVEMENT = "mouvement"
    DETECTION = "detection"
    ENGAGEMENT = "engagement"
    PERTE = "perte"
    SYSTEME = "systeme"
    DECISION = "decision"        # CdC § 13 : options, choix, heure, résultat
    EVENEMENT = "evenement"      # CdC § 13 : déclenchement, condition satisfaite, événement externe


# Visibilité d'un événement (lot P0, A3b) :
#   None      : rétrocompatible — camp renseigné = ce camp seulement ; camp absent = public ;
#   "public"  : les deux camps ; "blue" / "red" : ce camp ; "arbitre" : vue Arbitre uniquement.
VISIBILITES = ("public", "blue", "red", "arbitre")


@dataclass
class Evenement:
    tour: int
    phase: str
    type: TypeEvt
    camp: str | None
    message: str
    donnees: dict = field(default_factory=dict)
    visibilite: str | None = None
    message_camp: str | None = None      # texte montré au camp (sans détail de vérité terrain) ; Arbitre : `message`


def visible_par(e: Evenement, camp: str | None) -> bool:
    """L'événement peut-il être montré à `camp` ("blue" | "red") ? `camp=None` désigne l'Arbitre (tout voit)."""
    if camp is None:
        return True
    if e.visibilite == "arbitre":
        return False
    if e.visibilite == "public":
        return True
    if e.visibilite in ("blue", "red"):
        return e.visibilite == camp
    return e.camp in (None, camp)


def apres_la_fin(e: Evenement, tour_max: int | None) -> bool:
    """Événement journalisé après le dernier tour (le moteur ouvre un tour N+1 en concluant le tour N)."""
    return bool(tour_max) and e.tour > tour_max


def etiquette_tour(e: Evenement, tour_max: int | None = None) -> str:
    """« T07 », ou « FIN » pour un événement postérieur au dernier tour (affichage seulement)."""
    return "FIN" if apres_la_fin(e, tour_max) else f"T{e.tour:02d}"


def texte_pour(e: Evenement, camp: str | None, tour_max: int | None = None) -> str:
    """Texte de l'événement pour `camp` : version filtrée si elle existe, sinon le message complet.
    Avec `tour_max`, l'ouverture d'un tour au-delà du dernier (« Tour 16 » d'une partie de 15 tours) est présentée
    comme la fin de l'exercice ; le numéro de tour interne du moteur n'est pas modifié."""
    message = e.message_camp if (camp is not None and e.message_camp) else e.message
    if apres_la_fin(e, tour_max) and e.type == TypeEvt.SYSTEME and message.startswith(f"Tour {e.tour} ("):
        return f"Fin de l'exercice : {tour_max} tours joués {message[len(f'Tour {e.tour} '):]}"
    return message


class Journal:
    def __init__(self):
        self.evenements: list[Evenement] = []

    def ajouter(self, *a, **k) -> Evenement:
        e = Evenement(*a, **k)
        self.evenements.append(e)
        return e

    def filtrer(self, type: TypeEvt | None = None, camp: str | None = None, tour: int | None = None):
        return [e for e in self.evenements if (type is None or e.type == type)
                and (camp is None or e.camp in (camp, None)) and (tour is None or e.tour == tour)]

    def exporter(self, path: Path) -> None:
        path.write_text(json.dumps([asdict(e) | {"type": e.type.value} for e in self.evenements],
                                   ensure_ascii=False, indent=1), encoding="utf-8")

    @classmethod
    def importer(cls, path: Path) -> "Journal":
        j = cls()
        for d in json.loads(path.read_text(encoding="utf-8")):
            d["type"] = TypeEvt(d["type"])
            j.evenements.append(Evenement(**d))
        return j
