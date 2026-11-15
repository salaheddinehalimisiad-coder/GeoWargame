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
  PERCEIVED_STATE {"type": "perceived_state", "tour": int, "phase": str, "heure": str,
                   "unites": [...], "contacts": [...], "cellules_vues": [...],
                   "journal": [...], "en_attente": bool, "termine": bool}
  ERREUR          {"type": "erreur", "message": str}
"""
from __future__ import annotations

import json
from dataclasses import asdict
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
    d = {"unite_id": o.unite_id, "type": o.type, "cible_hex": o.cible_hex, "cible_systeme": o.cible_systeme}
    if o.itineraire:
        d["itineraire"] = [int(h) for h in o.itineraire]
    return d


def dict_vers_ordre(d: dict) -> Ordre:
    return Ordre(unite_id=d["unite_id"], type=d["type"], cible_hex=int(d["cible_hex"]),
                cible_systeme=d.get("cible_systeme"),
                itineraire=[int(h) for h in d["itineraire"]] if d.get("itineraire") else None)


def contact_vers_dict(c) -> dict:
    return {"unite_id": c.unite_id, "hex_estime": c.hex_estime, "tour_observation": c.tour_observation,
            "precision_cellules": c.precision_cellules}


# -------------------------------------------------------------------- état perçu (brouillard de guerre)
def etat_percu_vers_message(partie: Partie, camp: Camp, n_evt_envoyes: int) -> dict:
    """Construit le message PERCEIVED_STATE pour `camp` : UNIQUEMENT ce que ce camp est censé savoir.

    Ne JAMAIS inclure les unités adverses non détectées : c'est la garantie « aucune triche côté
    client » exigée par la mission — le filtrage se fait ici, côté serveur, pas dans l'IHM cliente.
    """
    etat: EtatPercu = partie.percu[camp]
    unites_visibles = [unite_vers_dict(u) for u in partie.unites.values()
                       if u.camp == camp or u.id in etat.contacts]
    evts = partie.journal.evenements
    journal = [{"tour": e.tour, "phase": e.phase, "type": e.type.value, "camp": e.camp, "message": e.message}
              for e in evts[n_evt_envoyes:] if e.camp in (None, camp.value)]
    return {"type": "perceived_state", "tour": partie.tour, "tour_max": partie.tour_max,
            "phase": partie.phase.value, "heure": partie.heure,
            "unites": unites_visibles, "contacts": [contact_vers_dict(c) for c in etat.contacts.values()],
            "cellules_vues": sorted(etat.cellules_vues), "journal": journal,
            "en_attente_ordres": partie.phase.value == "ordres", "termine": partie.terminee()}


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
