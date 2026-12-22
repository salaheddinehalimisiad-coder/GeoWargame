"""Définition des messages JSON échangés entre l'Arbitre (serveur) et les clients Bleu/Rouge.

Transport : sockets TCP, un message = un objet JSON sur une seule ligne (terminée par ``\\n``).
On évite volontairement toute dépendance à websockets : des sockets brutes suffisent pour un
LAN/Wi-Fi local et restent faciles à auditer et à tester sans serveur HTTP.

Messages client -> serveur :
  AUTH            {"type": "auth", "identifiant", "mot_de_passe", "pc_nom"}   (flux officiel, lobby)
  REPRISE         {"type": "reprise", "jeton", "pc_nom"}   (reconnexion avec le jeton de session reçu)
  HELLO           {"type": "hello", "role": "bleu" | "rouge"}   (mode historique, poste local 127.0.0.1 seulement)
  SUBMIT_ORDERS   {"type": "submit_orders", "ordres": [{...}, ...]}

Messages serveur -> client :
  AUTH_OK         {"type": "auth_ok", "identifiant", "camp", "jeton"}   (jeton renouvelé à chaque reprise)
  HELLO_OK        {"type": "hello_ok", "camp": "blue" | "red", "tour_max": int}
  HELLO_REFUS     {"type": "hello_refus", "raison": str}
  ORDERS_ACK      {"type": "orders_ack"}
  ORDRES_REFUSES  {"type": "ordres_refuses", "refus": [{"unite_id", "cible_hex", "statut", "message",
                   "requiert_autorisation"}], "en_attente": bool}   (ROE : refus ou alerte ROE 2)
  PERCEIVED_STATE {"type": "perceived_state", "tour": int, "phase": str, "heure": str,
                   "unites": [...], "contacts": [...], "cellules_vues": [...],
                   "journal": [...], "en_attente": bool, "termine": bool,
                   "roe": {"posture", "libelle", "soumis", "lad": [...]},
                   "ordres_transmis": bool, "delai_restant_s": float | None, "delai_decision_s": float | None,
                   "briefing": {"mission", "scenario", "objectifs": [{"hex", "valeur", "description", "tours_requis"}]},
                   "demande_decision": {"id", "tour", "phase", "expiree", "expiree_a", "reconnue", "reconnue_a",
                                        "transmise"} | None}
                  (briefing : mission et objectifs du SEUL camp destinataire, jamais leur état de contrôle ;
                   demande_decision : demande de décision du SEUL camp destinataire pour la phase en cours — délai
                   expiré et reconnaissance de l'alerte, horodatés à l'heure du serveur ; champ optionnel)
  ACQUITTER_EXPIRATION (poste -> Arbitre) {"type": "acquitter_expiration"} : le décideur a pris connaissance de
                   l'alerte de délai expiré ; ce n'est PAS une décision (idempotent)
  PERCEIVED_STATE.resultat_final {"id", "variante": "victory_forfeit" | "defeat_forfeit" | "double_forfeit", "type",
                   "vainqueur", "forfaits", "compteurs", "motif", "fin_a", "tour", "phase", "reconnu", "reconnu_a"}
                   | None : fin de partie par forfait (3 expirations), prononcée une seule fois par l'Arbitre
  PERCEIVED_STATE.alerte_expiration : dernière expiration du camp non encore reconnue (alerte à afficher jusqu'à la
                   reconnaissance, même après la clôture automatique de la phase) | None
  ACQUITTER_RESULTAT (poste -> Arbitre) {"type": "acquitter_resultat"} : consultation du résultat final (idempotent,
                   ne modifie pas le résultat)

Pour les unités ADVERSES, seul ce que le camp a détecté est transmis, sous forme de PISTES : identifiant
pseudonyme stable (propre au camp et à la partie, jamais l'identifiant réel), position ESTIMÉE, précision,
confiance et ancienneté ; le type n'est révélé que si la piste est précise — jamais la position réelle, la
santé, les munitions ni les sous-systèmes. Le journal n'inclut que les événements visibles par le camp
(`journal.visible_par`), avec leur texte filtré (`journal.texte_pour`).
  ERREUR          {"type": "erreur", "message": str}
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

from wargame.moteur.journal import texte_pour, visible_par
from wargame.moteur.menace import type_percu
from wargame.moteur.partie import SOUS_SYSTEMES_CIBLABLES, Ordre, Partie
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
    if not isinstance(d, dict):
        raise ValueError("ordre mal formé : objet JSON attendu")
    systeme = d.get("cible_systeme")
    if systeme == "":
        systeme = None
    if systeme is not None and (not isinstance(systeme, str) or systeme not in SOUS_SYSTEMES_CIBLABLES):
        raise ValueError("ordre mal formé : sous-système visé invalide (chenilles, armement ou optique)")
    try:
        cible = d.get("cible_hex")
        if isinstance(cible, bool):
            raise TypeError("cible_hex booléen")
        return Ordre(unite_id=str(d["unite_id"]), type=str(d["type"]),
                     cible_hex=int(cible) if cible is not None else None,
                     cible_systeme=systeme,
                     itineraire=[int(h) for h in d["itineraire"]] if d.get("itineraire") else None,
                     autorisation_commandement=bool(d.get("autorisation_commandement", False)))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"ordre mal formé : {d!r}") from exc


def identifiant_piste(partie: Partie, camp: Camp, unite_id: str) -> str:
    """Pseudonyme stable d'une piste : HMAC de l'identifiant réel avec un sel aléatoire propre à la partie,
    distinct pour chaque camp. Le client peut suivre la piste d'un tour à l'autre sans connaître l'unité réelle."""
    sel = getattr(partie, "_sel_pistes", None)
    if sel is None:
        sel = os.urandom(16)
        partie._sel_pistes = sel
    return "piste-" + hmac.new(sel, f"{camp.value}:{unite_id}".encode("utf-8"), hashlib.sha256).hexdigest()[:10]


def contact_vers_dict(c, ident: str | None = None) -> dict:
    return {"unite_id": ident or c.unite_id, "hex_estime": c.hex_estime, "tour_observation": c.tour_observation,
            "precision_cellules": c.precision_cellules, "confiance": getattr(c, "confiance", None)}


def contact_vers_unite(u: Unite, c, ident: str | None = None) -> dict:
    """Unité adverse telle que le camp la perçoit : piste pseudonyme, position estimée, type si la piste est
    précise ; aucun état interne."""
    return {"id": ident or u.id, "nom": "Contact adverse", "camp": u.camp.value,
            "type": type_percu(c.precision_cellules, u.type), "hex_id": c.hex_estime,
            "points_mouvement": 0, "stats": {}, "sous_systemes": {}, "capacites": {}, "contact": True,
            "precision_cellules": c.precision_cellules, "tour_observation": c.tour_observation,
            "confiance": getattr(c, "confiance", None)}


# -------------------------------------------------------------------- état perçu (brouillard de guerre)
def etat_percu_vers_message(partie: Partie, camp: Camp, n_evt_envoyes: int,
                            delai: tuple[float | None, float | None] | None = None,
                            ordres_transmis: bool = False, demande_decision: dict | None = None,
                            resultat_final: dict | None = None, alerte_expiration=...) -> dict:
    """Construit le message PERCEIVED_STATE pour `camp` : UNIQUEMENT ce que ce camp est censé savoir.

    Ne JAMAIS inclure les unités adverses non détectées : c'est la garantie « aucune triche côté
    client » exigée par la mission — le filtrage se fait ici, côté serveur, pas dans l'IHM cliente.
    """
    etat: EtatPercu = partie.percu[camp]
    pistes = {uid: identifiant_piste(partie, camp, uid) for uid in etat.contacts}
    unites_visibles = [unite_vers_dict(u) if u.camp == camp else contact_vers_unite(u, etat.contacts[u.id], pistes[u.id])
                       for u in partie.unites.values() if u.camp == camp or u.id in etat.contacts]
    evts = partie.journal.evenements
    journal = [{"tour": e.tour, "phase": e.phase, "type": e.type.value, "camp": e.camp,
                "message": texte_pour(e, camp.value, partie.tour_max)}
               for e in evts[n_evt_envoyes:] if visible_par(e, camp.value)]
    msg = {"type": "perceived_state", "tour": partie.tour, "tour_max": partie.tour_max,
            "phase": partie.phase.value, "heure": partie.heure,
            "unites": unites_visibles,
            "contacts": [contact_vers_dict(c, pistes[uid]) for uid, c in etat.contacts.items()],
            "cellules_vues": sorted(etat.cellules_vues), "journal": journal,
            "en_attente_ordres": partie.phase.value == "ordres" and not partie.terminee(),
            "termine": partie.terminee(), "roe": _roe_vers_dict(partie, camp),
            "ordres_transmis": bool(ordres_transmis),          # ce camp a déjà transmis ses ordres pour ce tour
            "delai_restant_s": _arrondi(delai[0]) if delai else None,
            "delai_decision_s": _arrondi(delai[1]) if delai else None,
            "briefing": _briefing(partie, camp),
            # demande de décision de CE camp (expiration du délai, reconnaissance) : jamais celle de l'adversaire
            "demande_decision": dict(demande_decision) if demande_decision else None,
            # résultat de fin de partie par forfait, vu par CE camp (variante victoire / défaite / double forfait)
            "resultat_final": dict(resultat_final) if resultat_final else None,
            }
    if alerte_expiration is not ...:
        # dernière expiration de CE camp dont l'alerte n'est pas reconnue (peut concerner une phase déjà close) ;
        # champ fourni par le serveur à chaque état (None = aucune alerte à afficher)
        msg["alerte_expiration"] = dict(alerte_expiration) if alerte_expiration else None
    return msg


def _briefing(partie: Partie, camp: Camp) -> dict:
    """Mission et objectifs autorisés pour `camp` (préparés par l'Arbitre au chargement du scénario,
    `main_window.briefings_par_camp`). Copie défensive : seuls les champs prévus sont transmis."""
    b = (getattr(partie, "briefings", None) or {}).get(camp.value) or {}
    return {"mission": str(b.get("mission", "")), "scenario": str(b.get("scenario", "")),
            "objectifs": [{"hex": int(o["hex"]), "valeur": int(o.get("valeur", 0)),
                           "description": str(o.get("description", "")),
                           "tours_requis": int(o.get("tours_requis", 0))} for o in b.get("objectifs", [])]}


def _arrondi(v):
    return None if v is None else round(float(v), 1)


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


def message_acquitter_expiration() -> dict:
    return {"type": "acquitter_expiration"}


def message_acquitter_resultat() -> dict:
    return {"type": "acquitter_resultat"}


def message_erreur(msg: str) -> dict:
    return {"type": "erreur", "message": msg}


def message_auth(identifiant: str, mot_de_passe: str, pc_nom: str = "") -> dict:
    return {"type": "auth", "identifiant": identifiant, "mot_de_passe": mot_de_passe, "pc_nom": pc_nom}


def message_auth_ok(identifiant: str, camp: str | None = None, jeton: str | None = None) -> dict:
    return {"type": "auth_ok", "identifiant": identifiant, "camp": camp, "jeton": jeton}


def message_reprise(jeton: str, pc_nom: str = "") -> dict:
    return {"type": "reprise", "jeton": jeton, "pc_nom": pc_nom}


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
