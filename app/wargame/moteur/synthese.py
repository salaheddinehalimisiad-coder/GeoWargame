"""Synthèses de situation pour le tableau de bord C4ISR (sans effet de bord, testables).

Toutes les fonctions respectent le brouillard de guerre (Cahier des Charges) : pour une vue de camp
(`vue_camp` = "blue" | "red"), l'adversaire n'est connu qu'au travers des contacts détectés ; seule la vue
Arbitre (`vue_camp` = None) accède à la vérité terrain.
"""
from __future__ import annotations

from wargame.moteur import combat
from wargame.moteur.journal import TypeEvt, texte_pour, visible_par

# Catégories d'armes (terminologie ANP) — ordre d'affichage
CATEGORIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("blindes", "Blindés", ("tank",)),
    ("infanterie", "Infanterie", ("infantry", "mech_infantry", "fort")),
    ("artillerie", "Artillerie", ("artillery",)),
    ("aerien", "Drones / Aérien", ("air",)),
    ("dca", "Défense aérienne", ("defense",)),
    ("appui", "Appui · GE · Soutien", ("ew", "supply", "observation")),
]
CATEGORIE_DE = {t: cle for cle, _l, types in CATEGORIES for t in types}
NOMS_CAMP = {"blue": "Forces amies (ANP)", "red": "Force hostile (FH)"}


def heure_tour(partie, tour: int) -> str:
    m = (tour - 1) * partie.minutes_par_tour
    return f"{m % 1440 // 60:02d}h{m % 60:02d}"


def _vpc(u) -> float:
    return combat.vpc(u.type, u.stats_effectifs()) * u.facteur_armement


def _vpc_initial(u) -> float:
    return float(combat.POTENTIEL.get(u.type, 40))


def capacite_observation_pct(partie, camp: str) -> float:
    """Capacité d'observation (CdC § 10) : part de la zone de jeu vue par les capteurs du camp au dernier
    passage en phase capteurs (%)."""
    etat = next((e for c, e in partie.percu.items() if c.value == camp), None)
    total = len(partie.graphe.cells) or 1
    return round(100.0 * len(etat.cellules_vues) / total, 1) if etat else 0.0


def mobilite_relative_pct(partie, camp: str) -> float:
    """Mobilité relative (CdC § 10) : points de mouvement réellement disponibles (carburant, chenilles)
    rapportés aux points nominaux, moyenne sur les unités actives (%)."""
    us = [u for u in partie.vivantes() if u.camp.value == camp and u.points_mouvement > 0]
    if not us:
        return 0.0
    return round(100.0 * sum(u.points_mouvement_effectifs / u.points_mouvement for u in us) / len(us), 1)


def synthese_forces(partie, camp: str, vue_camp: str | None = None) -> dict:
    """Situation d'un camp telle que la voit `vue_camp`."""
    unites = [u for u in partie.unites.values() if u.camp.value == camp]
    estime = vue_camp is not None and vue_camp != camp
    vivantes = [u for u in unites if u.stats.get("Santé", 100) > 0]
    if estime:
        contacts = partie.percu[next(c for c in partie.percu if c.value == vue_camp)].contacts
        detectees = [u for u in vivantes if u.id in contacts]
        return {"camp": camp, "nom": NOMS_CAMP[camp], "estime": True, "contacts": len(detectees),
                "vpc": round(sum(_vpc(u) for u in detectees), 1), "vpc_initial": None, "potentiel_pct": None,
                "unites_vivantes": None, "unites_total": None, "categories": {}, "logistique_pct": None,
                "observation_pct": None, "mobilite_pct": None, "disponibilite_pct": None}
    cats = {}
    for cle, libelle, _types in CATEGORIES:
        membres = [u for u in unites if CATEGORIE_DE.get(u.type, "appui") == cle]
        if not membres:
            continue
        vv = [u for u in membres if u.stats.get("Santé", 100) > 0]
        cats[cle] = {"libelle": libelle, "vivantes": len(vv), "total": len(membres),
                     "sante": round(sum(float(u.stats.get("Santé", 100)) for u in vv) / len(vv), 1) if vv else 0.0}
    vpc = sum(_vpc(u) for u in vivantes)
    vpc0 = sum(_vpc_initial(u) for u in unites) or 1.0
    # potentiel restant (% initial) : Σ potentiel × santé — même définition que `serie_potentiel`
    pot = sum(_vpc_initial(u) * max(0.0, float(u.stats.get("Santé", 100))) / 100 for u in unites)
    logi = (sum((float(u.stats.get("Carburant", 100)) + float(u.stats.get("Munitions", 100))) / 2 for u in vivantes)
            / len(vivantes)) if vivantes else 0.0
    return {"camp": camp, "nom": NOMS_CAMP[camp], "estime": False, "contacts": None,
            "vpc": round(vpc, 1), "vpc_initial": round(vpc0, 1), "potentiel_pct": round(100 * pot / vpc0, 1),
            "unites_vivantes": len(vivantes), "unites_total": len(unites), "categories": cats,
            "logistique_pct": round(logi, 1),
            "observation_pct": capacite_observation_pct(partie, camp), "mobilite_pct": mobilite_relative_pct(partie, camp),
            "disponibilite_pct": round(100 * len(vivantes) / len(unites), 1) if unites else 0.0}


def serie_potentiel(partie, vue_camp: str | None = None) -> dict[str, list[tuple[int, float]]]:
    """Potentiel de combat par tour (Σ potentiel × santé, en % de l'initial) pour chaque camp.
    En vue de camp, la courbe adverse n'est pas disponible (brouillard de guerre)."""
    par_tour: dict[int, dict] = {}
    for snap in partie.historique:
        par_tour.setdefault(snap["tour"], snap)
    par_tour[partie.tour] = partie.historique[-1] if partie.historique else None
    out = {}
    for camp in ("blue", "red"):
        if vue_camp is not None and camp != vue_camp:
            continue
        ids = [u.id for u in partie.unites.values() if u.camp.value == camp]
        total = sum(_vpc_initial(partie.unites[i]) for i in ids) or 1.0
        pts = []
        for t in sorted(par_tour):
            snap = par_tour[t]
            if snap is None:
                continue
            val = sum(_vpc_initial(partie.unites[i]) * max(0.0, float(snap["unites"][i][1])) / 100
                      for i in ids if i in snap["unites"])
            pts.append((t, round(100 * val / total, 1)))
        out[camp] = pts
    return out


def controle_objectifs(partie, camp: str) -> float:
    """Part (%) de la valeur des objectifs tenue par le camp."""
    total = sum(partie.objectifs.values())
    if not total:
        return 0.0
    ctrl = partie.controle_objectifs()
    return round(100 * sum(v for h, v in partie.objectifs.items() if ctrl.get(h) == camp) / total, 1)


def pertes(partie, camp: str, vue_camp: str | None = None) -> int | None:
    """Unités détruites d'un camp ; pour l'adversaire en vue filtrée : destructions constatées
    (évaluation des dommages au combat, BDA), c.-à-d. les pertes adverses annoncées au journal."""
    if vue_camp is None or vue_camp == camp:
        return sum(1 for u in partie.unites.values() if u.camp.value == camp and u.stats.get("Santé", 100) <= 0)
    return len({e.donnees.get("unite") for e in partie.journal.evenements
                if e.type == TypeEvt.PERTE and e.camp == camp and e.donnees.get("unite")})


NIVEAUX = ("critique", "alerte", "info", "succes")


def _niveau(e) -> str:
    m = e.message
    if e.type == TypeEvt.PERTE:
        return "critique"
    if "ROE" in m and ("refusé" in m or "Alerte" in m):
        return "critique"
    if e.type in (TypeEvt.DETECTION, TypeEvt.ENGAGEMENT, TypeEvt.EVENEMENT) or "ROE" in m or "Overwatch" in m:
        return "alerte"
    if e.type == TypeEvt.DECISION or "Ravitaillement" in m or "tenu" in m:
        return "succes"
    return "info"


def alertes(partie, vue_camp: str | None = None, n: int = 6) -> list[dict]:
    """Dernières alertes significatives visibles par la vue (détections, tirs, pertes, ROE, objectifs)."""
    out = []
    for e in reversed(partie.journal.evenements):
        if not visible_par(e, vue_camp):
            continue
        if e.type in (TypeEvt.ORDRE, TypeEvt.MOUVEMENT):
            continue
        if e.type == TypeEvt.SYSTEME and not any(k in e.message for k in ("ROE", "Objectif", "Arbitre", "Décision",
                                                                         "Posture", "Ravitaillement")):
            continue
        message = texte_pour(e, vue_camp, partie.tour_max)
        titre, _, detail = message.partition(" : ")
        out.append({"heure": heure_tour(partie, e.tour), "tour": e.tour, "niveau": _niveau(e),
                    "titre": titre if detail else message, "detail": detail, "type": e.type.value})
        if len(out) >= n:
            break
    return out
