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


@dataclass
class Evenement:
    tour: int
    phase: str
    type: TypeEvt
    camp: str | None
    message: str
    donnees: dict = field(default_factory=dict)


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
