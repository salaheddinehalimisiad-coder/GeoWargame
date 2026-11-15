"""Ordre de bataille (ORBAT) : hiérarchie des formations et indicateurs agrégés.

Cahier des Charges : § 5.3 « type et niveau d'organisation » des unités (le bataillon est le plus petit
échelon modélisé), § 10 « potentiel agrégé d'une force » et « disponibilité relative », § 15 « forces
Blue et Red » du scénario.

L'ORBAT est décrit dans le scénario (bloc `orbat`) : un arbre de formations, chacune avec un nom, un
échelon, éventuellement une source publique (fait réel : région militaire, division) ou la mention
`hypothese` (rattachement propre au scénario, non tiré d'une source), et la liste des unités
(bataillons) qui lui sont rattachées, désignées par leur nom.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from wargame.moteur import combat

ECHELONS = ("armee", "region", "division", "groupement", "brigade", "sous_groupement", "bataillon")
LIBELLES_ECHELON = {"armee": "Armée", "region": "Région militaire", "division": "Division",
                    "groupement": "Groupement", "brigade": "Brigade", "sous_groupement": "Sous-groupement",
                    "bataillon": "Bataillon"}


@dataclass
class Formation:
    id: str
    nom: str
    echelon: str
    camp: str
    source: dict | None = None             # {"ref", "url"} : fait public
    hypothese: str = ""                    # rattachement propre au scénario
    unites: list[str] = field(default_factory=list)      # noms des unités (bataillons)
    enfants: list["Formation"] = field(default_factory=list)
    parent: "Formation | None" = None

    def toutes_unites(self) -> list[str]:
        out = list(self.unites)
        for e in self.enfants:
            out.extend(e.toutes_unites())
        return out

    def chemin(self) -> list["Formation"]:
        f, ch = self, []
        while f is not None:
            ch.append(f)
            f = f.parent
        return ch[::-1]


def _construire(d: dict, camp: str, parent: Formation | None) -> Formation:
    f = Formation(id=d["id"], nom=d["nom"], echelon=d.get("echelon", "groupement"), camp=camp,
                  source=d.get("source"), hypothese=d.get("hypothese", ""), unites=list(d.get("unites", [])),
                  parent=parent)
    f.enfants = [_construire(e, camp, f) for e in d.get("enfants", [])]
    return f


def charger_orbat(bloc: dict | None) -> dict[str, Formation]:
    """{camp: formation racine} depuis le bloc `orbat` d'un scénario."""
    return {camp: _construire(racine, camp, None) for camp, racine in (bloc or {}).items()}


def iter_formations(racine: Formation):
    yield racine
    for e in racine.enfants:
        yield from iter_formations(e)


def formation_de(orbat: dict[str, Formation], nom_unite: str) -> Formation | None:
    for racine in orbat.values():
        for f in iter_formations(racine):
            if nom_unite in f.unites:
                return f
    return None


def verifier(orbat: dict[str, Formation], unites) -> list[str]:
    """Incohérences : unité absente de l'ORBAT, rattachée deux fois, ou rattachée au mauvais camp."""
    erreurs = []
    vues: dict[str, str] = {}
    par_nom = {u.nom: u for u in unites}
    for camp, racine in orbat.items():
        for f in iter_formations(racine):
            for nom in f.unites:
                if nom in vues:
                    erreurs.append(f"{nom} rattachée deux fois ({vues[nom]} et {f.id})")
                vues[nom] = f.id
                u = par_nom.get(nom)
                if u is None:
                    erreurs.append(f"{nom} ({f.id}) absente du scénario")
                elif u.camp.value != camp:
                    erreurs.append(f"{nom} rattachée au camp {camp} mais appartient au camp {u.camp.value}")
    for u in unites:
        if u.camp.value in orbat and u.nom not in vues:
            erreurs.append(f"{u.nom} sans formation de rattachement")
    return erreurs


def indicateurs_formation(f: Formation, unites_par_nom: dict) -> dict:
    """Indicateurs agrégés (§ 10) d'une formation : effectif, disponibilité, potentiel, logistique."""
    membres = [unites_par_nom[n] for n in f.toutes_unites() if n in unites_par_nom]
    if not membres:
        return {"total": 0, "actives": 0, "disponibilite_pct": 0.0, "potentiel_pct": 0.0, "vpc": 0.0,
                "logistique_pct": 0.0}
    actives = [u for u in membres if u.stats.get("Santé", 100) > 0]
    pot0 = sum(float(combat.POTENTIEL.get(u.type, 40)) for u in membres) or 1.0
    pot = sum(float(combat.POTENTIEL.get(u.type, 40)) * max(0.0, float(u.stats.get("Santé", 100))) / 100
              for u in membres)
    vpc = sum(combat.vpc(u.type, u.stats_effectifs()) * u.facteur_armement for u in actives)
    logi = (sum((float(u.stats.get("Carburant", 100)) + float(u.stats.get("Munitions", 100))) / 2 for u in actives)
            / len(actives)) if actives else 0.0
    return {"total": len(membres), "actives": len(actives),
            "disponibilite_pct": round(100 * len(actives) / len(membres), 1),
            "potentiel_pct": round(100 * pot / pot0, 1), "vpc": round(vpc, 1), "logistique_pct": round(logi, 1)}
