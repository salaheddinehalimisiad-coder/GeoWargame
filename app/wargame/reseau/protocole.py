"""Définition des messages JSON échangés entre l'Arbitre (serveur) et les clients Bleu/Rouge.

Transport : sockets TCP, un message = un objet JSON sur une seule ligne (terminée par ``\\n``).
On évite volontairement toute dépendance à websockets : des sockets brutes suffisent pour un
LAN/Wi-Fi local et restent faciles à auditer et à tester sans serveur HTTP.

Messages client -> serveur :
  HELLO           {"type": "hello", "role": "bleu" | "rouge"}
  SUBMIT_ORDERS   {"type": "submit_orders", "ordres": [{...}, ...]}

Messages serveur -> client :
  HELLO_OK        {"type": "hello_ok", "camp": "blue" | "red", "tour_max": int}
  HELLO_REFUS     {"type": "hello_refus", "raison": str}
  ORDERS_ACK      {"type": "orders_ack"}
  ORDRES_REFUSES  {"type": "ordres_refuses", "refus": [{"unite_id", "cible_hex", "statut", "message",
                   "requiert_autorisation"}], "en_attente": bool}   (ROE : refus ou alerte ROE 2)
  PERCEIVED_STATE {"type": "perceived_state", "tour": int, "phase": str, "heure": str,
                   "unites": [...], "contacts": [...], "cellules_vues": [...],
                   "journal": [...], "en_attente": bool, "termine": bool,
                   "roe": {"posture", "libelle", "soumis", "lad": [...]}}

Pour les unités ADVERSES, seul ce que le camp a détecté est transmis : position ESTIMÉE, type, précision
et ancienneté du contact — jamais la position réelle, la santé, les munitions ni les sous-systèmes.
  ERREUR          {"type": "erreur", "message": str}
"""
from __future__ import annotations

import json
from typing import Any

from wargame.moteur.partie import Ordre, Partie
from wargame.moteur.unites import Camp, Unite
from wargame.moteur.visibilite import EtatPercu

ENCODAGE = "utf-8"


def encoder(msg: dict[str, Any]) -> bytes:
    """Sérialise un message en une ligne JSON terminée par un saut de ligne (format fil)."""
    return (json.dumps(msg, ensure_ascii=False) + "\n").encode(ENCODAGE)


def decoder(ligne: str) -> dict[str, Any]:
    return json.loads(ligne)


# -------------------------------------------------------------------- unités / ordres <-> JSON
def unite_vers_dict(u: Unite) -> dict:
    return {"id": u.id, "nom": u.nom, "camp": u.camp.value, "type": u.type, "hex_id": u.hex_id,
            "points_mouvement": u.points_mouvement, "stats": dict(u.stats), "sous_systemes": dict(u.sous_systemes),
            "capacites": dict(u.capacites)}


def ordre_vers_dict(o: Ordre) -> dict:
    d = {"unite_id": o.unite_id, "type": o.type, "cible_hex": o.cible_hex, "cible_systeme": o.cible_systeme,
         "autorisation_commandement": bool(o.autorisation_commandement)}
    if o.itineraire:
        d["itineraire"] = [int(h) for h in o.itineraire]
    return d


def dict_vers_ordre(d: dict) -> Ordre:
    """Ordre reçu du fil. Lève ValueError si le message est mal formé (traité par le serveur)."""
    try:
        cible = d.get("cible_hex")
        return Ordre(unite_id=str(d["unite_id"]), type=str(d["type"]),
                     cible_hex=int(cible) if cible is not None else None,
                     cible_systeme=d.get("cible_systeme"),
                     itineraire=[int(h) for h in d["itineraire"]] if d.get("itineraire") else None,
                     autorisation_commandement=bool(d.get("autorisation_commandement", False)))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"ordre mal formé : {d!r}") from exc


def contact_vers_dict(c) -> dict:
    return {"unite_id": c.unite_id, "hex_estime": c.hex_estime, "tour_observation": c.tour_observation,
            "precision_cellules": c.precision_cellules, "confiance": getattr(c, "confiance", None)}


def contact_vers_unite(u: Unite, c) -> dict:
    """Unité adverse telle que le camp la perçoit : position estimée, type ; aucun état interne."""
    return {"id": u.id, "nom": "Contact adverse", "camp": u.camp.value, "type": u.type, "hex_id": c.hex_estime,
            "points_mouvement": 0, "stats": {}, "sous_systemes": {}, "capacites": {}, "contact": True,
            "precision_cellules": c.precision_cellules, "tour_observation": c.tour_observation}


# -------------------------------------------------------------------- état perçu (brouillard de guerre)
def etat_percu_vers_message(partie: Partie, camp: Camp, n_evt_envoyes: int) -> dict:
    """Construit le message PERCEIVED_STATE pour `camp` : UNIQUEMENT ce que ce camp est censé savoir.

    Ne JAMAIS inclure les unités adverses non détectées : c'est la garantie « aucune triche côté
    client » exigée par la mission — le filtrage se fait ici, côté serveur, pas dans l'IHM cliente.
    """
    etat: EtatPercu = partie.percu[camp]
    unites_visibles = [unite_vers_dict(u) if u.camp == camp else contact_vers_unite(u, etat.contacts[u.id])
                       for u in partie.unites.values() if u.camp == camp or u.id in etat.contacts]
    evts = partie.journal.evenements
    journal = [{"tour": e.tour, "phase": e.phase, "type": e.type.value, "camp": e.camp, "message": e.message}
              for e in evts[n_evt_envoyes:] if e.camp in (None, camp.value)]
    return {"type": "perceived_state", "tour": partie.tour, "tour_max": partie.tour_max,
            "phase": partie.phase.value, "heure": partie.heure,
            "unites": unites_visibles, "contacts": [contact_vers_dict(c) for c in etat.contacts.values()],
            "cellules_vues": sorted(etat.cellules_vues), "journal": journal,
            "en_attente_ordres": partie.phase.value == "ordres" and not partie.terminee(),
            "termine": partie.terminee(), "roe": _roe_vers_dict(partie, camp)}


def _roe_vers_dict(partie: Partie, camp: Camp) -> dict:
    from wargame.moteur.roe import LIBELLES_ROE
    soumis = partie.camp_roe == camp
    lad = partie.lad.cellules(partie.graphe) if (soumis and partie.lad is not None) else []
    return {"soumis": soumis, "posture": partie.posture_roe.value if soumis else None,
            "libelle": LIBELLES_ROE.get(partie.posture_roe, "") if soumis else "", "lad": lad}


def message_ordres_refuses(refus: list[dict], en_attente: bool) -> dict:
    return {"type": "ordres_refuses", "refus": refus, "en_attente": en_attente}


def message_hello(role: str) -> dict:
    return {"type": "hello", "role": role}


def message_hello_ok(camp: str, tour_max: int) -> dict:
    return {"type": "hello_ok", "camp": camp, "tour_max": tour_max}


def message_hello_refus(raison: str) -> dict:
    return {"type": "hello_refus", "raison": raison}


def message_submit_orders(ordres: list[Ordre]) -> dict:
    return {"type": "submit_orders", "ordres": [ordre_vers_dict(o) for o in ordres]}


def message_orders_ack() -> dict:
    return {"type": "orders_ack"}


def message_erreur(msg: str) -> dict:
    return {"type": "erreur", "message": msg}


def message_auth(identifiant: str, mot_de_passe: str, pc_nom: str = "") -> dict:
    return {"type": "auth", "identifiant": identifiant, "mot_de_passe": mot_de_passe, "pc_nom": pc_nom}


def message_auth_ok(identifiant: str, camp: str | None = None) -> dict:
    return {"type": "auth_ok", "identifiant": identifiant, "camp": camp}


def message_auth_refus(raison: str) -> dict:
    return {"type": "auth_refus", "raison": raison}


def message_lobby_status(message: str, camp: str | None = None) -> dict:
    return {"type": "lobby_status", "message": message, "camp": camp}


def message_match_start(camp: str, tour_max: int, scenario: str = "") -> dict:
    return {"type": "match_start", "camp": camp, "tour_max": tour_max, "scenario": scenario}


def message_match_terminated(raison: str, score_bleu: float, score_rouge: float,
                             vainqueur: str | None = None) -> dict:
    return {"type": "match_terminated", "raison": raison, "score_bleu": score_bleu,
            "score_rouge": score_rouge, "vainqueur": vainqueur}
