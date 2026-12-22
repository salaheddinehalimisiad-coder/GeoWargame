"""Objectifs pédagogiques et analyse des écarts — Cahier des Charges § 14 (« analyse des écarts par
rapport aux objectifs pédagogiques ») et § 15 (« objectifs pédagogiques » et « indicateurs de
débriefing » du scénario).

Chaque objectif est MESURÉ à partir des traces de la session (journal, état final, indicateurs) —
aucune appréciation manuelle. Le scénario déclare (bloc `objectifs_pedagogiques`) :

    {"id": "roe", "intitule": "Respecter les règles d'engagement", "camp": "blue",
     "indicateur": "tentatives_violation_roe", "comparateur": "<=", "seuil": 0}

Indicateurs disponibles (`INDICATEURS`) : voir leur définition ci-dessous ; l'écart est exprimé
dans l'unité de l'indicateur, positif quand l'objectif est dépassé dans le bon sens.
"""
from __future__ import annotations

from dataclasses import dataclass

from wargame.moteur.journal import TypeEvt

COMPARATEURS = {"<=": lambda v, s: v <= s, ">=": lambda v, s: v >= s, "==": lambda v, s: v == s}


def _ordres(p, camp):
    return [e for e in p.journal.evenements if e.type == TypeEvt.ORDRE and e.camp == camp]


def _decisions(p, camp):
    return [e for e in p.journal.evenements if e.type == TypeEvt.DECISION and e.camp == camp]


def tentatives_violation_roe(p, camp) -> float:
    """Tentatives de tir non conformes aux ROE : refus en ROE 1, et alertes ROE 2 qui n'ont PAS été suivies
    de l'autorisation du Commandement de Région Militaire (une alerte suivie d'une autorisation est la
    procédure prévue, pas une violation)."""
    evts = p.journal.evenements
    n = 0
    for i, e in enumerate(evts):
        if e.camp != camp or not e.donnees.get("roe") or "refusé" not in e.message:
            continue
        if e.donnees["roe"] == "ALERTE_LAD" and any(
                "autorisé par le Commandement" in f.message and f.tour == e.tour
                and f.donnees.get("unite") == e.donnees.get("unite") and f.donnees.get("cible") == e.donnees.get("cible")
                for f in evts[i + 1:]):
            continue
        n += 1
    return float(n)


def tirs_sur_autorisation(p, camp) -> float:
    """Tirs engagés sur dérogation du Commandement de Région Militaire (ROE 2)."""
    return float(sum(1 for e in p.journal.evenements if e.camp == camp and "autorisé par le Commandement" in e.message))


def decisions_analysees_pct(p, camp) -> float | None:
    """Part des ordres de manœuvre ou de tir précédés d'une décision validée dans le SIAD (%).
    None (non évaluable) si le camp n'a posé aucun ordre de manœuvre ou de tir : 0 sur 0 n'est pas 0 %."""
    ordres = [e for e in _ordres(p, camp) if e.message.split(" : ", 1)[-1].startswith(("mouvement", "attaque"))]
    if not ordres:
        return None
    return round(min(100.0, 100.0 * len(_decisions(p, camp)) / len(ordres)), 1)


def delai_decision_moyen_s(p, camp) -> float | None:
    """Durée moyenne de réflexion des décisions validées (secondes, temps réel).
    None (non évaluable) si aucune décision n'a de durée mesurée : l'absence de mesure n'est pas un délai nul."""
    durees = [e.donnees["duree_reflexion_s"] for e in _decisions(p, camp)
              if e.donnees.get("duree_reflexion_s") is not None]
    return round(sum(durees) / len(durees), 1) if durees else None


def delais_depasses(p, camp) -> float | None:
    """Nombre de phases d'ordres où LE CAMP n'avait pas transmis ses ordres à l'expiration du délai de décision
    (les dépassements sont journalisés par camp en retard, voir `MainWindow._tic_delai`).
    Pendant la partie, 0 est une mesure réelle (un dépassement peut être journalisé dès la première phase : l'autre
    camp, à l'heure, compte 0). None (non évaluable) seulement si l'exercice s'est terminé sans aucune phase
    d'ordres écoulée ni aucun dépassement journalisé : aucune échéance n'a pu être mesurée."""
    n = float(sum(1 for e in p.journal.evenements if e.donnees.get("delai_depasse") and e.camp == camp))
    return None if n == 0 and phases_ordres_ecoulees(p) == 0 and p.terminee() else n


def objectif_tenu(p, camp) -> float | None:
    """1 si le camp occupe au moins un objectif du scénario à l'instant de l'évaluation, sinon 0.
    None (non évaluable) si le scénario ne définit aucun objectif de terrain."""
    if not getattr(p, "objectifs", None):
        return None
    return 1.0 if any(c == camp for c in p.controle_objectifs().values()) else 0.0


# Raison affichée quand un indicateur ne peut pas être mesuré (fonction renvoyant None)
RAISONS_NON_EVALUABLE = {
    "decisions_analysees_pct": "aucun ordre de manœuvre ou de tir posé par le camp",
    "delai_decision_moyen_s": "aucune décision validée dans le SIAD (durée de réflexion non mesurée)",
    "delais_depasses": "aucune phase d'ordres écoulée",
    "objectif_tenu": "le scénario ne définit aucun objectif de terrain",
}


def potentiel_final_pct(p, camp) -> float:
    """Potentiel de combat restant (% de l'initial, Σ potentiel × santé)."""
    from wargame.moteur.synthese import synthese_forces
    return float(synthese_forces(p, camp)["potentiel_pct"])


def pertes_amies(p, camp) -> float:
    """Unités du camp détruites."""
    return float(sum(1 for u in p.unites.values() if u.camp.value == camp and u.stats.get("Santé", 100) <= 0))


def cda_moyenne(p, camp) -> float:
    """Charge Décisionnelle Abstraite moyenne de la session (0–100, CdC § 9.1)."""
    from wargame.moteur.bilan import indicateurs
    return float(indicateurs(p)[camp]["cda"])


INDICATEURS = {
    "tentatives_violation_roe": ("Tentatives de tir non conformes aux ROE", "", tentatives_violation_roe),
    "tirs_sur_autorisation": ("Tirs sur autorisation du commandement", "", tirs_sur_autorisation),
    "decisions_analysees_pct": ("Ordres précédés d'une décision analysée", "%", decisions_analysees_pct),
    "delai_decision_moyen_s": ("Délai moyen de décision", "s", delai_decision_moyen_s),
    "delais_depasses": ("Délais de décision dépassés", "", delais_depasses),
    "objectif_tenu": ("Objectif du scénario tenu", "", objectif_tenu),
    "potentiel_final_pct": ("Potentiel de combat conservé", "%", potentiel_final_pct),
    "pertes_amies": ("Unités amies détruites", "", pertes_amies),
    "cda_moyenne": ("Charge décisionnelle moyenne (CDA)", "/100", cda_moyenne),
}


# Période de validité de chaque indicateur (traçabilité : définition = docstring, unité = INDICATEURS, période ici) :
#   "fin"     évaluable seulement à la fin de l'exercice (état final) ;
#   "cumul"   compté depuis le début de la partie (monotone croissant) ;
#   "moyenne" moyenne sur la session écoulée.
PERIODES = {
    "tentatives_violation_roe": "cumul", "tirs_sur_autorisation": "cumul", "delais_depasses": "cumul",
    "pertes_amies": "cumul", "decisions_analysees_pct": "moyenne", "delai_decision_moyen_s": "moyenne",
    "cda_moyenne": "moyenne", "objectif_tenu": "fin", "potentiel_final_pct": "fin",
}
LIBELLES_PERIODE = {"fin": "état en fin d'exercice", "cumul": "cumul depuis le début de la partie",
                    "moyenne": "moyenne sur la session écoulée"}


def phases_ordres_ecoulees(p) -> int:
    """Phases d'ordres déjà résolues (tours joués), bornées au nombre de tours prévus."""
    return max(0, min(p.tour, p.tour_max + 1) - 1)


def _provisoire(partie, indicateur: str, comparateur: str, atteint: bool) -> bool:
    """Pendant la partie, un résultat n'est définitif que s'il ne peut plus changer : un cumul plafonné (« <= »)
    déjà dépassé est définitivement manqué ; tout le reste est provisoire jusqu'à la fin de l'exercice."""
    if partie.terminee():
        return False
    if PERIODES.get(indicateur) == "cumul" and comparateur == "<=" and not atteint:
        return False
    return True


@dataclass
class ObjectifPedagogique:
    id: str
    intitule: str
    indicateur: str
    comparateur: str
    seuil: float
    camp: str = "blue"
    statut: str = ""                       # p. ex. « proposition à valider par l'encadrement »

    @classmethod
    def depuis_dict(cls, d: dict) -> "ObjectifPedagogique":
        if d["indicateur"] not in INDICATEURS:
            raise ValueError(f"Indicateur inconnu : {d['indicateur']} (disponibles : {', '.join(INDICATEURS)})")
        if d.get("comparateur", "<=") not in COMPARATEURS:
            raise ValueError(f"Comparateur invalide : {d.get('comparateur')}")
        return cls(str(d["id"]), str(d["intitule"]), d["indicateur"], d.get("comparateur", "<="), float(d["seuil"]),
                   str(d.get("camp", "blue")), str(d.get("statut", "")))


def charger_objectifs(liste: list[dict] | None) -> list[ObjectifPedagogique]:
    return [ObjectifPedagogique.depuis_dict(d) for d in (liste or [])]


def analyser_ecarts(partie, objectifs: list[ObjectifPedagogique]) -> list[dict]:
    """Mesure chaque objectif sur la session et calcule l'écart (CdC § 14)."""
    out = []
    for o in objectifs:
        libelle, unite, f = INDICATEURS[o.indicateur]
        v = f(partie, o.camp)
        periode = PERIODES.get(o.indicateur, "cumul")
        base = {"id": o.id, "intitule": o.intitule, "camp": o.camp, "indicateur": o.indicateur,
                "libelle": libelle, "unite": unite, "comparateur": o.comparateur, "seuil": o.seuil,
                "statut": o.statut, "definition": (f.__doc__ or "").strip(), "periode": periode,
                "libelle_periode": LIBELLES_PERIODE.get(periode, "")}
        if v is None:
            # aucune donnée : ni atteint ni manqué, et jamais converti en zéro. Pendant la partie, la mesure peut
            # encore venir : résultat « en cours » (provisoire) ; en fin d'exercice : « non évaluable », avec la raison.
            raison = RAISONS_NON_EVALUABLE.get(o.indicateur, "aucune donnée mesurable")
            if not partie.terminee():
                contexte = (f"0 dépassement(s) sur {phases_ordres_ecoulees(partie)} phase(s) d'ordres écoulée(s)"
                            if o.indicateur == "delais_depasses" else f"Pas encore de mesure : {raison}")
                out.append({**base, "valeur": None, "atteint": False, "ecart": None, "non_evaluable": False,
                            "raison_non_evaluable": "", "contexte": contexte, "provisoire": True})
                continue
            out.append({**base, "valeur": None, "atteint": False, "ecart": None, "non_evaluable": True,
                        "raison_non_evaluable": raison, "contexte": f"Non évaluable : {raison}",
                        "provisoire": False})
            continue
        atteint = COMPARATEURS[o.comparateur](v, o.seuil)
        ecart = (o.seuil - v) if o.comparateur == "<=" else (v - o.seuil) if o.comparateur == ">=" else -abs(v - o.seuil)
        contexte = ""
        if o.indicateur == "delais_depasses":
            n = phases_ordres_ecoulees(partie)
            contexte = f"{int(v)} dépassement(s) sur {n} phase(s) d'ordres écoulée(s)"
        out.append({**base, "valeur": round(v, 1), "atteint": atteint, "ecart": round(ecart, 1),
                    "non_evaluable": False, "raison_non_evaluable": "", "contexte": contexte,
                    "provisoire": _provisoire(partie, o.indicateur, o.comparateur, atteint)})
    return out


def taux_atteinte(resultats: list[dict]) -> float:
    """Part des objectifs atteints DÉFINITIVEMENT parmi les objectifs ÉVALUABLES (un résultat provisoire n'est pas
    compté comme atteint ; un objectif non évaluable est exclu du dénominateur)."""
    evaluables = [r for r in resultats if not r.get("non_evaluable")]
    return round(100.0 * sum(r["atteint"] and not r.get("provisoire") for r in evaluables) / len(evaluables), 1) \
        if evaluables else 0.0
