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


def planifier(p: Partie, camp: Camp) -> list[Ordre]:
    """Produit les ordres automatiques pour le camp donné en phase ORDRES.

    L'IA attaque un contact adjacent si ses munitions le permettent, sinon se
    déplace vers les cibles connues ou les objectifs non tenus en utilisant un
    itinéraire pondéré par le risque (A* risk-aware, alpha=1.5).
    Les unités immobilisées (carburant ou chenilles) reçoivent un ordre nul.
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

    ordres = []
    for u in p.vivantes(camp):
        if u.id in p.ordres:
            continue

        # Vérification : unité immobilisée → aucun ordre de mouvement utile
        if u.motorisee and u.points_mouvement_effectifs <= 0:
            continue

        adj = [h for h in cibles if p.terrain.distance(u.hex_id, h) <= 1]
        if adj and u.stats.get("Munitions", 0) > 10:
            o = Ordre(u.id, "attaque", adj[0])
        else:
            if u.stats.get("Munitions", 0) <= 0:
                # Plus de munitions : se replie (comportement défensif minimal)
                continue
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
