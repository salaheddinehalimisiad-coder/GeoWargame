"""Modèle de décision (Cahier des Charges § 9) et repérage des décisions pour le débriefing (§ 14).

Une décision tracée comprend : acteur, situation perçue, informations disponibles, options envisagées,
option sélectionnée, heure de début, heure de validation et résultat observé. Le modèle décrit le
processus observable sans prétendre représenter la psychologie du décideur (§ 9).

Le résultat observé n'est pas connu au moment de la validation : il est reconstruit depuis le journal
(mouvements et engagements de l'unité pendant le tour de la décision).
"""
from __future__ import annotations

from wargame.moteur.journal import TypeEvt


def resultat_decision(partie, evt) -> str:
    """Résultat observé d'une décision, d'après les événements du même tour concernant l'acteur."""
    d = evt.donnees
    uid = d.get("unite")
    suite = [e for e in partie.journal.evenements if e.tour == evt.tour and e is not evt
             and partie.journal.evenements.index(e) > partie.journal.evenements.index(evt)]
    if partie.tour == evt.tour and partie.phase.value == "ordres":
        return "en attente de résolution du tour"
    if d.get("type_ordre") == "mouvement" or d.get("option") in ("alpha", "bravo"):
        for e in suite:
            if e.type == TypeEvt.MOUVEMENT and e.donnees.get("unite") == uid:
                arrivee = e.donnees.get("parcours", [None])[-1]
                cible = d.get("cible")
                if arrivee is not None and cible is not None:
                    return (f"destination {cible} atteinte" if arrivee == cible
                            else f"progression arrêtée en {arrivee} (destination {cible})")
                return e.message
        return "aucun mouvement constaté"
    if d.get("type_ordre") == "attaque":
        engs = [e for e in suite if e.type == TypeEvt.ENGAGEMENT and e.donnees.get("attaquant") == uid]
        if not engs:
            return "aucun tir constaté"
        e = engs[0]
        if "pertes_def" in e.donnees:
            return f"tir exécuté : {e.donnees['pertes_def']} % de pertes infligées" + (
                f", {e.donnees['pertes_att']} % subies" if e.donnees.get("pertes_att") else "")
        return e.message
    return "—"


def liste_decisions(partie, camp: str | None = None) -> list[dict]:
    """Décisions principales de la session (filtrées par camp si demandé), avec résultat observé."""
    out = []
    for e in partie.journal.evenements:
        if e.type != TypeEvt.DECISION or (camp is not None and e.camp != camp):
            continue
        d = e.donnees
        out.append({
            "tour": e.tour, "camp": e.camp, "message": e.message, "acteur": d.get("unite"),
            "heure_debut": d.get("heure_debut", "—"), "heure_validation": d.get("heure_validation", "—"),
            "duree_s": d.get("duree_reflexion_s"),
            "options": d.get("options", []), "choix": d.get("choix"),
            "situation": d.get("situation_percue", {}), "informations": d.get("informations", []),
            "resultat": resultat_decision(partie, e),
        })
    return out
