"""Indicateurs de débriefing calculés depuis le journal et l'état final.

Charge Décisionnelle Abstraite (CDA) — Cahier des Charges § 9.1 : « une métrique expérimentale pourra
combiner, selon une formule documentée et paramétrable, le nombre d'événements simultanés, le volume
d'informations, l'incertitude, le nombre d'options et la contrainte temporelle ». Formule retenue :

    CDA(t) = 100 · [ w_E·E(t) + w_I·I(t) + w_U·U(t) + w_O·O(t) + w_T·T(t) ]

avec, pour un camp et un tour t, chaque composante normalisée sur [0, 1] :
  E  événements simultanés : événements du tour concernant le camp (détections, engagements, pertes,
     décisions, alertes du système) / S_E ;
  I  volume d'informations : contacts détenus + détections nouvelles du tour / (S_I × nb d'unités adverses) ;
  U  incertitude : moyenne sur les unités adverses (inconnue = 1 ; contact = (précision + ancienneté) / S_U) ;
  O  nombre d'options : options envisagées dans les décisions du tour (+ 1 par ordre sans analyse)
     / (S_O × nb d'unités amies) ;
  T  contrainte temporelle : part du temps de l'exercice écoulée, (t − 1) / (durée − 1).

Poids w et saturations S sont paramétrables par scénario (bloc « cda » : {"poids": {...},
"saturations": {...}}). Il s'agit d'un indicateur de simulation, et non d'une mesure clinique ou
psychologique (§ 9.1).
"""
from __future__ import annotations

from collections import Counter, defaultdict

from wargame.moteur.journal import TypeEvt
from wargame.moteur.partie import Partie
from wargame.moteur.unites import Camp
from wargame.moteur.synthese import capacite_observation_pct, mobilite_relative_pct

COMPOSANTES_CDA = ("evenements", "informations", "incertitude", "options", "temps")
LIBELLES_CDA = {"evenements": "Événements simultanés", "informations": "Volume d'informations",
                "incertitude": "Incertitude", "options": "Nombre d'options", "temps": "Contrainte temporelle"}
# Paramètres par défaut (pondération égale, documentée) — surchargeables par le scénario
POIDS_CDA = {k: 0.2 for k in COMPOSANTES_CDA}
SATURATIONS_CDA = {"evenements": 10.0, "informations": 2.0, "incertitude": 4.0, "options": 2.0}
TYPES_EVENEMENTS = (TypeEvt.DETECTION, TypeEvt.ENGAGEMENT, TypeEvt.PERTE, TypeEvt.DECISION, TypeEvt.SYSTEME)


def parametres_cda(p: Partie) -> tuple[dict, dict]:
    """Poids et saturations effectifs (valeurs du scénario, sinon valeurs par défaut)."""
    cfg = getattr(p, "parametres_cda", None) or {}
    poids = dict(POIDS_CDA) | {k: float(v) for k, v in (cfg.get("poids") or {}).items() if k in POIDS_CDA}
    sat = dict(SATURATIONS_CDA) | {k: float(v) for k, v in (cfg.get("saturations") or {}).items()
                                   if k in SATURATIONS_CDA}
    total = sum(poids.values()) or 1.0
    return {k: v / total for k, v in poids.items()}, sat


def _evts_tour(p: Partie, camp: str, t: int) -> list:
    return [e for e in p.journal.evenements if e.tour == t and e.camp in (camp, None)]


def _composantes_cda(p: Partie, camp: str, snap: dict, evts: list, sat: dict) -> dict[str, float]:
    """Composantes normalisées de la CDA pour un camp au tour de l'instantané `snap`."""
    t = snap["tour"]
    pos = snap["unites"]
    vivants = {uid for uid, (_h, s) in pos.items() if s > 0}
    amis = [uid for uid in vivants if p.unites[uid].camp.value == camp]
    ennemis = [uid for uid in vivants if p.unites[uid].camp.value != camp]
    contacts = snap.get("contacts", {}).get(camp, {})

    # E — événements simultanés (hors simple changement de tour)
    nb_evt = sum(1 for e in evts if e.type in TYPES_EVENEMENTS
                 and not (e.type == TypeEvt.SYSTEME and e.message.startswith("Tour ")))
    c_e = min(1.0, nb_evt / sat["evenements"])

    # I — volume d'informations disponibles
    nb_info = len(contacts) + sum(1 for e in evts if e.type == TypeEvt.DETECTION and e.camp == camp)
    c_i = min(1.0, nb_info / (sat["informations"] * max(1, len(ennemis)))) if ennemis else 0.0

    # U — incertitude sur la situation adverse
    if ennemis:
        inc = 0.0
        for uid in ennemis:
            if uid in contacts:
                _hx, t_obs, prec = contacts[uid]
                inc += min(1.0, (prec + max(0, t - t_obs)) / sat["incertitude"])
            else:
                inc += 1.0
        c_u = inc / len(ennemis)
    else:
        c_u = 0.0

    # O — nombre d'options envisagées
    decisions = [e for e in evts if e.type == TypeEvt.DECISION and e.camp == camp]
    unites_decidees = {e.donnees.get("unite") for e in decisions}
    nb_opt = sum(max(1, len(e.donnees.get("options") or [])) for e in decisions)
    nb_opt += sum(1 for e in evts if e.type == TypeEvt.ORDRE and e.camp == camp
                  and e.donnees.get("unite") not in unites_decidees)
    c_o = min(1.0, nb_opt / (sat["options"] * max(1, len(amis))))

    # T — contrainte temporelle (part de la durée de l'exercice écoulée)
    c_t = min(1.0, max(0.0, (t - 1) / max(1, p.tour_max - 1)))
    return {"evenements": round(c_e, 3), "informations": round(c_i, 3), "incertitude": round(c_u, 3),
            "options": round(c_o, 3), "temps": round(c_t, 3)}


def cda(composantes: dict[str, float], poids: dict[str, float] = POIDS_CDA) -> float:
    """CDA = 100 · Σ wᵢ·composanteᵢ (poids normalisés), sur 0–100."""
    total = sum(poids.values()) or 1.0
    return round(100.0 * sum(poids[k] / total * composantes.get(k, 0.0) for k in poids), 1)


def serie_cda(p: Partie, camp: str) -> list[dict]:
    """Courbe CDA(t) : un point par tour (situation au début du tour + événements du tour)."""
    poids, sat = parametres_cda(p)
    par_tour: dict[int, dict] = {}
    for snap in p.historique:
        par_tour.setdefault(snap["tour"], snap)
    nb_par_tour = Counter(e.tour for e in p.journal.evenements)
    cache = p.__dict__.setdefault("_cache_cda", {})       # instantanés immuables : calcul mémorisé
    cle_param = (tuple(sorted(poids.items())), tuple(sorted(sat.items())))
    serie = []
    for t in sorted(par_tour):
        cle = (camp, id(par_tour[t]), nb_par_tour.get(t, 0), cle_param)
        if cle not in cache:
            cache[cle] = _composantes_cda(p, camp, par_tour[t], _evts_tour(p, camp, t), sat)
        comp = cache[cle]
        serie.append({"tour": t, "cda": cda(comp, poids), **comp})
    return serie


def indicateurs(p: Partie) -> dict:
    j = p.journal.evenements
    ordres = Counter(e.camp for e in j if e.type == TypeEvt.ORDRE)
    tours = max(1, p.tour - 1 if p.phase.value == "ordres" else p.tour)
    deplac = defaultdict(int)
    for e in j:
        if e.type == TypeEvt.MOUVEMENT and "parcours" in e.donnees:
            deplac[e.camp] += len(e.donnees["parcours"]) - 1
    out = {}
    for camp in ("blue", "red"):
        unites = [u for u in p.unites.values() if u.camp.value == camp]
        serie = serie_cda(p, camp)
        out[camp] = {
            "unites_initiales": len(unites),
            "unites_detruites": sum(1 for u in unites if u.stats.get("Santé", 100) <= 0),
            "sante_moyenne": round(sum(u.stats.get("Santé", 100) for u in unites) / max(1, len(unites)), 1),
            "ordres": ordres.get(camp, 0),
            "ordres_par_tour": round(ordres.get(camp, 0) / tours, 2),     # charge décisionnelle (brute)
            "cellules_parcourues": deplac.get(camp, 0),
            "detections": sum(1 for e in j if e.type == TypeEvt.DETECTION and e.camp == camp),
            "engagements": sum(1 for e in j if e.type == TypeEvt.ENGAGEMENT and e.camp == camp),
            "objectifs_tenus": sum(v for h, v in p.objectifs.items() if p.controle_objectifs()[h] == camp),
            # CdC § 10 : disponibilité relative, capacité d'observation, mobilité relative
            "disponibilite_pct": round(100 * sum(1 for u in unites if u.stats.get("Santé", 100) > 0)
                                       / max(1, len(unites)), 1),
            "observation_pct": capacite_observation_pct(p, camp),
            "mobilite_pct": mobilite_relative_pct(p, camp),
            # Charge Décisionnelle Abstraite (§ 9.1) : moyenne, pic et courbe par tour
            "cda": round(sum(s["cda"] for s in serie) / len(serie), 1) if serie else 0.0,
            "cda_max": max((s["cda"] for s in serie), default=0.0),
            "cda_serie": serie,
        }
    return out


def rapport_de_force(p: Partie) -> dict[str, float]:
    """Cumul des VPC des unités actives par camp (jauge « Balance of Power »)."""
    from wargame.moteur import combat
    tot = {"blue": 0.0, "red": 0.0}
    for u in p.vivantes():
        tot[u.camp.value] += combat.vpc(u.type, u.stats_effectifs()) * u.facteur_armement
    return {k: round(v, 1) for k, v in tot.items()}


__all__ = ["indicateurs", "serie_cda", "cda", "POIDS_CDA", "rapport_de_force", "Camp"]
