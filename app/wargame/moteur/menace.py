"""Menace PERÇUE : projection de la menace adverse à partir des seules pistes (contacts) d'un camp.

Pourquoi ce module (lot P0, anomalie A2) : la carte de menace était calculée à partir d'objets `Unite`
complets. Côté réseau, les contacts arrivent sans état interne (`stats: {}`) et étaient tous ignorés
(menace nulle, options Alpha et Bravo identiques) ; côté IA et solo, la vérité terrain (position réelle, santé,
munitions) pouvait au contraire être lue. Ici, la même fonction sert au solo (vue filtrée) et aux clients
réseau : à perception identique, résultat identique, et indépendant de la vérité terrain.

Une piste ne contient que ce que le camp sait :
- `hex` : position estimée (contact imprécis : centre de la zone d'incertitude) ;
- `type` : type d'unité s'il est identifié (contact précis), sinon None ;
- `precision_cellules` : rayon d'incertitude de position (0 = position exacte au moment de l'observation) ;
- `confiance` : probabilité de détection du capteur source (%), None si inconnue.

Modèle (mêmes constantes que `deplacement.calculer_carte_menace`, aucun coefficient nouveau) :
    menace(c) += 10 × puissance × p × (1 − d / (R + 1))   pour d = distance(piste, c) ≤ R
avec R = portée par type (`PORTEE_TIR_DEFAUT`, 1 cellule si le type n'est pas identifié, valeur par défaut du
moteur) + rayon d'incertitude ; puissance = 1,5 pour un char identifié, 1 sinon, l'état réel étant inconnu
(hypothèse prudente : potentiel nominal) ; p = confiance / 100 (1 si inconnue) — espérance de menace d'une
observation qui n'est vraie qu'avec la probabilité p.
"""
from __future__ import annotations

from dataclasses import dataclass

from wargame.moteur.unites import PORTEE_TIR_DEFAUT

TYPE_INCONNU = "inconnu"


@dataclass(frozen=True)
class Piste:
    hex: int
    type: str | None
    precision_cellules: int
    confiance: float | None = None


def type_percu(precision_cellules: int, type_reel: str) -> str:
    """Type transmis au camp : identifié seulement si la position du contact est précise (Q2)."""
    return type_reel if int(precision_cellules or 0) == 0 else TYPE_INCONNU


def pistes_du_camp(partie, camp) -> list[Piste]:
    """Pistes d'un camp en solo (vue filtrée / IA) : contacts de `partie.percu[camp]` uniquement."""
    pistes = []
    for uid, c in partie.percu[camp].contacts.items():
        u = partie.unites.get(uid)
        t = type_percu(c.precision_cellules, u.type) if u is not None else TYPE_INCONNU
        pistes.append(Piste(int(c.hex_estime), None if t == TYPE_INCONNU else t, int(c.precision_cellules or 0),
                            c.confiance))
    return pistes


def pistes_depuis_unites_message(unites: list[dict], camp_ami: str) -> list[Piste]:
    """Pistes d'un poste réseau, depuis la liste `unites` du message `perceived_state` (contacts adverses)."""
    pistes = []
    for u in unites or []:
        if not u.get("contact") or u.get("camp") == camp_ami:
            continue
        t = u.get("type")
        conf = u.get("confiance")
        pistes.append(Piste(int(u["hex_id"]), None if t in (None, TYPE_INCONNU) else str(t),
                            int(u.get("precision_cellules") or 0), None if conf is None else float(conf)))
    return pistes


def carte_menace_estimee(pistes: list[Piste], graphe) -> dict[int, float]:
    """Carte de menace (hex -> valeur ≥ 0) projetée par les pistes adverses connues du camp."""
    menace: dict[int, float] = {hid: 0.0 for hid in graphe.cells}
    for p in pistes:
        if p.hex not in graphe.cells:
            continue
        portee = PORTEE_TIR_DEFAUT.get(p.type, 1) if p.type else 1
        rayon = portee + max(0, int(p.precision_cellules))
        puissance = 1.5 if p.type == "tank" else 1.0
        proba = 1.0 if p.confiance is None else max(0.0, min(1.0, float(p.confiance) / 100.0))
        for hid in graphe.cells:
            d = graphe.distance(p.hex, hid)
            if d <= rayon:
                menace[hid] += round(puissance * proba * (1.0 - d / (rayon + 1)) * 10.0, 2)
    return menace


def force_estimee(pistes: list[Piste]) -> float:
    """Force adverse ESTIMÉE (Σ VPC) à partir des seules pistes : potentiel NOMINAL du type perçu (état réel
    inconnu : santé, moral, munitions et sous-systèmes supposés pleins), potentiel par défaut du moteur si le type
    n'est pas identifié. À pistes identiques, résultat identique, quel que soit l'état réel des unités."""
    from wargame.moteur.combat import vpc
    return round(sum(vpc(p.type or TYPE_INCONNU, {}) for p in pistes), 2)
