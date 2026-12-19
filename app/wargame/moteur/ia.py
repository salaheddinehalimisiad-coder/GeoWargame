"""IA simple pour un camp : elle ne lit que l'état PERÇU de son camp, jamais l'état réel.

Améliorations par rapport à la version initiale :
- Vérification du carburant et des munitions avant d'attribuer un ordre de mouvement ou d'attaque.
- Utilisation de `a_etoile_risque` (alpha=1.5) pour le déplacement IA : l'IA cherche un équilibre
  entre rapidité et évitement des zones de menace (porté de `dijkstraRiskAware` du prototype C++).
- Skip des unités immobilisées (points de mouvement effectifs ≤ 0).
"""
from __future__ import annotations

from wargame.moteur.deplacement import calculer_carte_menace
from wargame.moteur.partie import Ordre, Partie, Phase
from wargame.moteur.roe import ViolationROE
from wargame.moteur.unites import Camp

# Poids de risque utilisé par l'IA pour son propre déplacement (compromis vitesse / sécurité)
ALPHA_IA = 1.5


def _cible_engageable(p: Partie, u, cibles: list[int]) -> int | None:
    """Première cible connue à portée de tir (et en ligne de vue pour les feux directs)."""
    est_artillerie = u.type in p.PORTEE_ARTILLERIE
    portee = u.capacites.get("portee_tir", p.PORTEE_ARTILLERIE[u.type]) if est_artillerie else u.portee_tir
    a_portee = []
    for h in cibles:
        d = p.terrain.distance(u.hex_id, h)
        if not (u.portee_tir_min <= d <= portee):
            continue
        if not est_artillerie and d > 1 and not p.terrain.ligne_de_vue(u.hex_id, h):
            continue
        a_portee.append((d, h))
    return min(a_portee)[1] if a_portee else None


def planifier(p: Partie, camp: Camp) -> list[Ordre]:
    """Produit les ordres automatiques pour le camp donné en phase ORDRES.

    L'IA engage un contact connu à portée (tir indirect pour l'artillerie, tir direct avec LoS
    sinon) si ses munitions le permettent ; à défaut elle manœuvre vers les cibles connues ou les
    objectifs non tenus via A* risk-aware (alpha=1.5). Les unités immobilisées ne manœuvrent pas.
    """
    if p.phase != Phase.ORDRES:
        return []
    etat = p.percu[camp]
    cibles = [c.hex_estime for c in etat.contacts.values()]
    objectifs = [h for h, ctrl in p.controle_objectifs().items() if ctrl != camp.value]

    # Camp adverse pour construire la carte de menace à partir des unités connues
    camp_adverse = Camp.ROUGE if camp == Camp.BLEU else Camp.BLEU
    # Seules les unités ennemies visibles (contacts) sont prises en compte
    connus_ids = {c.unite_id for c in etat.contacts.values()}
    ennemis_connus = [u for u in p.unites.values() if u.id in connus_ids]
    carte_menace = calculer_carte_menace(ennemis_connus, p.graphe, camp_adverse)

    soutiens = [u for u in p.vivantes(camp) if u.type == "supply"]
    ordres = []
    for u in p.vivantes(camp):
        if u.id in p.ordres:
            continue

        # Repli logistique si unité critique (santé < 25 % ou munitions épuisées) et un soutien existe
        en_detresse = u.stats.get("Santé", 100) < 25 or u.stats.get("Munitions", 0) <= 0
        if en_detresse and u.type != "supply" and soutiens and (not u.motorisee or u.points_mouvement_effectifs > 0):
            soutien = min(soutiens, key=lambda s: p.terrain.distance(u.hex_id, s.hex_id))
            if p.terrain.distance(u.hex_id, soutien.hex_id) > 1:
                it = p.graphe.a_etoile_risque(u.hex_id, soutien.hex_id, u.mobilite, carte_menace, alpha=ALPHA_IA)
                if it.trouve:
                    o = Ordre(u.id, "mouvement", soutien.hex_id, itineraire=list(it.cellules))
                    try:
                        p.donner_ordre(o)
                        ordres.append(o)
                    except ViolationROE:
                        pass
            continue

        cible_tir = _cible_engageable(p, u, cibles) if u.stats.get("Munitions", 0) > 10 else None
        if cible_tir is not None:
            o = Ordre(u.id, "attaque", cible_tir)
        else:
            if u.motorisee and u.points_mouvement_effectifs <= 0:
                continue
            if u.stats.get("Munitions", 0) <= 0 and u.type not in ("supply", "ew", "observation"):
                continue
            # Soutien : suit l'unité alliée ayant le moins de munitions/carburant
            if u.type == "supply":
                a_ravitailler = [a for a in p.vivantes(camp) if a.id != u.id
                                 and (a.stats.get("Munitions", 100) < 80 or a.stats.get("Carburant", 100) < 80)]
                buts = [a.hex_id for a in a_ravitailler] or objectifs
            else:
                buts = cibles + objectifs
            if not buts:
                continue
            but = min(buts, key=lambda h: p.terrain.distance(u.hex_id, h))
            if but == u.hex_id:
                continue
            # Itinéraire risk-aware : l'IA évite les zones couvertes par l'ennemi
            it = p.graphe.a_etoile_risque(u.hex_id, but, u.mobilite, carte_menace, alpha=ALPHA_IA)
            if not it.trouve:
                continue
            o = Ordre(u.id, "mouvement", but, itineraire=list(it.cellules))
        try:
            p.donner_ordre(o)
        except ViolationROE:
            continue                     # ordre non conforme aux ROE du camp : l'IA y renonce
        ordres.append(o)
    return ordres
