"""Calque SIG : portées des capteurs (observation, radar sol-air, guerre électronique, UAV).

Analyse spatiale simple mais utile en évaluation SIG : pour chaque unité « capteur dédié »
(observation / défense sol-air / guerre électronique / aérien — cf. `TYPE_CAPTEUR`), on calcule
l'ensemble des cellules dans sa portée de détection (distance hexagonale, cf. cours SIG §12) avec
une intensité dégressive du centre vers le bord, destinée à être affichée en halo semi-transparent.

Volontairement distinct de `visibilite.mettre_a_jour` (qui calcule l'état *perçu*, avec ligne de
vue et probabilité, pour la résolution du jeu) : ce module sert uniquement le rendu visuel de
« zone de couverture », une analyse spatiale statique, pas la mécanique de détection elle-même.
"""
from __future__ import annotations

from wargame.moteur.unites import Camp, Unite
from wargame.moteur.visibilite import TYPE_CAPTEUR, Terrain, capteur_de

# Types d'unités considérés comme plateformes « capteur dédié » pour le calque (pas les unités
# de combat ordinaires, qui n'ont qu'un capteur « defaut » de courte portée).
TYPES_CAPTEUR_DEDIE = set(TYPE_CAPTEUR)


def halos_camp(unites: list[Unite], terrain: Terrain, camp: Camp) -> dict[int, float]:
    """Intensité de couverture capteur (0..1, 1 = au centre de l'unité) pour les plateformes
    dédiées du camp donné. Les intensités de plusieurs unités se cumulent par maximum."""
    halo: dict[int, float] = {}
    for u in unites:
        if u.camp != camp or u.type not in TYPES_CAPTEUR_DEDIE or u.stats.get("Santé", 100) <= 0:
            continue
        cap = capteur_de(u)
        if cap.portee_cellules <= 0:
            continue
        for hid in terrain.cells:
            d = terrain.distance(u.hex_id, hid)
            # Le halo représente la *zone de couverture potentielle* (SIG), pas la détection
            # instantanée : il est volontairement omnidirectionnel même pour un radar sectoriel.
            # Le filtre sectoriel s'applique dans visibilite.mettre_a_jour(), pas ici.
            if d > cap.portee_cellules:
                continue
            intensite = 1.0 - d / (cap.portee_cellules + 1)
            if intensite > halo.get(hid, 0.0):
                halo[hid] = intensite
    return halo
