"""Lecture des scénarios WarGameQt (format mookow2025.json)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# Les fichiers hérités de WarGameQt contiennent des caractères déjà perdus avant nous :
# un caractère non-ASCII y a été remplacé par U+FFFD suivi d'un « ? » par octet manquant
# (« cons<U+FFFD>?cutifs », « Mookow <U+FFFD>?? 18 novembre »). Le caractère d'origine n'est
# pas récupérable par programme ; on retire la séquence abîmée plutôt que d'en inventer une,
# pour qu'aucun mojibake n'atteigne l'écran. Les fichiers eux-mêmes ont été corrigés à la main.
_ABIME = re.compile("�\\?*")


def _propre(v: str) -> str:
    """Retire les séquences de caractères perdus et normalise les espaces."""
    return re.sub(r"\s{2,}", " ", _ABIME.sub("", str(v))).strip()


@dataclass
class Scenario:
    name: str
    turn_limit: int
    units: list[dict]          # {hexId, side, type, name, country, stats}
    objectives: list[dict]
    doctrine: dict = field(default_factory=dict)   # {"camp", "roe", "lad": {axe, valeur, sens_hostile}}
    description: str = ""                          # mission / intention du commandement
    cda: dict = field(default_factory=dict)        # paramètres de la CDA (CdC § 9.1)
    orbat: dict = field(default_factory=dict)      # ordre de bataille par camp (CdC § 5.3, § 15)
    temps: dict = field(default_factory=dict)      # horloge, délai de décision (CdC § 8)
    evenements: list = field(default_factory=list) # événements planifiés / conditionnels (CdC § 8, § 15)
    objectifs_pedagogiques: list = field(default_factory=list)  # CdC § 14, § 15

    @classmethod
    def load(cls, path: Path | str) -> "Scenario":
        raw = Path(path).read_text(encoding="utf-8", errors="ignore").replace("\x00", "")
        d = json.loads(raw, strict=False)
        units: list[dict] = []
        if d.get("units"):
            for u in d["units"]:
                units.append({"hexId": int(u["hexId"]), "side": str(u.get("side", "blue")).lower(),
                              "type": u.get("typeKey", "infantry"), "name": _propre(u.get("name", "")),
                              "country": _propre(u.get("country", "")), "stats": u.get("stats", {}),
                              "materiel": u.get("materiel"), "sous_systemes": u.get("sous_systemes")})
        else:
            for side in ("blue", "red"):
                for u in d.get(side, []):
                    units.append({"hexId": int(u["id"]), "side": side, "type": u.get("type", "infantry"),
                                  "name": _propre(u.get("name", "")), "country": _propre(u.get("country", "")),
                                  "stats": u.get("stats", {})})
        return cls(_propre(d.get("name", Path(path).stem)), int(d.get("turnLimit", 15)), units,
                   cls._objectifs(d), dict(d.get("doctrine") or {}), _propre(d.get("description", "")),
                   dict(d.get("cda") or {}), dict(d.get("orbat") or {}),
                   dict(d.get("temps") or {}), list(d.get("evenements") or []),
                   list(d.get("objectifs_pedagogiques") or []))

    @staticmethod
    def _objectifs(d: dict) -> list[dict]:
        """Lit les objectifs au format liste ("objectives") ou au format par camp hérité
        de WarGameQt ("blueObjective" / "redObjective"), qui ne porte qu'un seul objectif
        par camp avec un nombre de tours consécutifs requis pour le tenir."""
        if d.get("objectives"):
            return [o for o in d["objectives"] if "hexId" in o]
        objs: list[dict] = []
        for cle, camp in (("blueObjective", "blue"), ("redObjective", "red")):
            o = d.get(cle)
            if not o or "objectiveHexId" not in o:
                continue
            objs.append({"hexId": int(o["objectiveHexId"]), "value": int(o.get("value", 10)), "camp": camp,
                         "tours_requis": int(o.get("requiredConsecutiveTurns", 0)),
                         "description": _propre(o.get("description", ""))})
        return objs


def sauvegarder_scenario(partie, chemin: Path | str, source: Path | str | None = None,
                         source_unites: dict | None = None, nom_scenario: str = "Scénario") -> None:
    """Exporte l'état courant d'une partie en scénario JSON rechargeable par `Scenario.load`,
    en conservant doctrine, ORBAT, temps, événements et objectifs du fichier source."""
    try:
        data = json.loads(Path(source).read_text(encoding="utf-8")) if source else {}
    except (OSError, ValueError):
        data = {}
    for cle in ("blue", "red", "unites", "nom"):
        data.pop(cle, None)
    sources = source_unites or {}
    unites = []
    for u in partie.unites.values():
        if u.stats.get("Santé", 0) <= 0:
            continue
        s0 = sources.get(u.id, {})
        d = {"hexId": u.hex_id, "side": u.camp.value, "typeKey": u.type, "name": u.nom,
             "country": s0.get("country", ""), "stats": dict(u.stats)}
        if s0.get("materiel"):
            d["materiel"] = s0["materiel"]
        if u.motorisee:
            d["sous_systemes"] = dict(u.sous_systemes)
        unites.append(d)
    data["units"] = unites
    data["name"] = f"{nom_scenario} — sauvegarde au tour {partie.tour}"
    data["turnLimit"] = max(1, partie.tour_max - partie.tour + 1)
    doctrine = dict(data.get("doctrine") or {})
    if partie.camp_roe is not None:
        doctrine["camp"] = partie.camp_roe.value
        doctrine["roe"] = partie.posture_roe.value
        data["doctrine"] = doctrine
    m = partie.heure_debut_min + (partie.tour - 1) * partie.minutes_par_tour
    temps = dict(data.get("temps") or {})
    temps["heure_debut"] = f"{m % 1440 // 60:02d}:{m % 60:02d}"
    temps["minutes_par_tour"] = partie.minutes_par_tour
    data["temps"] = temps
    Path(chemin).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
