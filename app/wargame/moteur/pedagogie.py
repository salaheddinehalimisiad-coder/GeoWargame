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


def decisions_analysees_pct(p, camp) -> float:
    """Part des ordres de manœuvre ou de tir précédés d'une décision validée dans le SIAD (%)."""
    ordres = [e for e in _ordres(p, camp) if e.message.split(" : ", 1)[-1].startswith(("mouvement", "attaque"))]
    if not ordres:
        return 0.0
    return round(min(100.0, 100.0 * len(_decisions(p, camp)) / len(ordres)), 1)


def delai_decision_moyen_s(p, camp) -> float:
    """Durée moyenne de réflexion des décisions validées (secondes, temps réel)."""
    durees = [e.donnees["duree_reflexion_s"] for e in _decisions(p, camp)
              if e.donnees.get("duree_reflexion_s") is not None]
    return round(sum(durees) / len(durees), 1) if durees else 0.0


def delais_depasses(p, camp) -> float:
    """Nombre de phases d'ordres où le délai de décision configuré a été dépassé."""
    return float(sum(1 for e in p.journal.evenements if e.donnees.get("delai_depasse")))


def objectif_tenu(p, camp) -> float:
    """1 si le camp occupe au moins un objectif du scénario à l'instant de l'évaluation, sinon 0."""
    return 1.0 if any(c == camp for c in p.controle_objectifs().values()) else 0.0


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
        atteint = COMPARATEURS[o.comparateur](v, o.seuil)
        ecart = (o.seuil - v) if o.comparateur == "<=" else (v - o.seuil) if o.comparateur == ">=" else -abs(v - o.seuil)
        out.append({"id": o.id, "intitule": o.intitule, "camp": o.camp, "indicateur": o.indicateur,
                    "libelle": libelle, "unite": unite, "valeur": round(v, 1), "comparateur": o.comparateur,
                    "seuil": o.seuil, "atteint": atteint, "ecart": round(ecart, 1), "statut": o.statut,
                    "definition": (f.__doc__ or "").strip()})
    return out


def taux_atteinte(resultats: list[dict]) -> float:
    return round(100.0 * sum(r["atteint"] for r in resultats) / len(resultats), 1) if resultats else 0.0
