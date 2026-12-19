"""Ligne de vue et détection sur la grille hexagonale (cours SIG §12-13 : visibilité, incertitude).

La ligne de vue suit la « ligne hexagonale » entre deux cellules (interpolation en coordonnées
cubiques, puis arrondi). Un obstacle masque la cible si son altitude dépasse la droite qui va
de l'œil de l'observateur au sommet de la cible.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from wargame.moteur.unites import Camp, Unite


def _cube_round(x: float, y: float, z: float) -> tuple[int, int]:
    rx, ry, rz = round(x), round(y), round(z)
    dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
    if dx > dy and dx > dz:
        rx = -ry - rz
    elif dy > dz:
        ry = -rx - rz
    return rx, rz          # (q, r) ; y = -q - r


def hex_line(a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    (q1, r1), (q2, r2) = a, b
    n = max(abs(q1 - q2), abs(r1 - r2), abs(q1 + r1 - q2 - r2))
    if n == 0:
        return [a]
    eps = 1e-6                                   # évite les égalités sur les arêtes
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + eps
        z = r1 + (r2 - r1) * t + eps
        out.append(_cube_round(x, -x - z, z))
    return out


@dataclass(frozen=True)
class Capteur:
    portee_cellules: int
    hauteur_m: float          # hauteur de l'œil / du mât au-dessus du sol
    proba_base: float         # probabilité de détecter une cible à découvert, à courte distance
    azimut_deg: float | None = None   # orientation centrale du faisceau (None = omnidirectionnel 360°)
    ouverture_deg: float = 360.0      # largeur angulaire du secteur surveillé en degrés (FOV)


CAPTEURS: dict[str, Capteur] = {
    "defaut": Capteur(2, 3.0, 0.8),
    "observation": Capteur(4, 10.0, 0.9),
    "radar": Capteur(7, 15.0, 0.85),       # défense sol-air : radar de veille, portée étendue
    "ew": Capteur(8, 8.0, 0.75),           # guerre électronique : détection d'émissions omnidirectionnelle
    "uav": Capteur(5, 1500.0, 0.75),       # drone : vole haut, ignore le relief mineur
}
# Type d'unité -> capteur associé (les types sans entrée utilisent le capteur « defaut »).
TYPE_CAPTEUR: dict[str, str] = {"observation": "observation", "defense": "radar", "ew": "ew", "air": "uav"}
HAUTEUR_CIBLE_M = 3.0


class Terrain:
    def __init__(self, cells: dict[int, dict]):
        self.cells = cells
        self.id_by_qr = {(int(c["q"]), int(c["r"])): i for i, c in cells.items()}

    def qr(self, hid: int) -> tuple[int, int]:
        c = self.cells[hid]
        return int(c["q"]), int(c["r"])

    def z(self, hid: int) -> float:
        v = self.cells[hid].get("z_mean", 0.0)
        return 0.0 if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)

    def distance(self, a: int, b: int) -> int:
        (q1, r1), (q2, r2) = self.qr(a), self.qr(b)
        return max(abs(q1 - q2), abs(r1 - r2), abs(q1 + r1 - q2 - r2))

    def azimut(self, a: int, b: int) -> float:
        """Gisement / azimut en degrés (0° = Nord, 90° = Est) depuis la cellule a vers b."""
        (q1, r1), (q2, r2) = self.qr(a), self.qr(b)
        dx = math.sqrt(3) * ((q2 - q1) + (r2 - r1) / 2.0)
        dy = 1.5 * (r2 - r1)
        angle = math.degrees(math.atan2(dx, dy))
        return (angle + 360.0) % 360.0

    def dans_secteur(self, obs: int, cible: int, capteur: Capteur) -> bool:
        """Vérifie si la cellule cible se trouve dans le secteur angulaire surveillé par le capteur."""
        if capteur.azimut_deg is None or capteur.ouverture_deg >= 360.0 or obs == cible:
            return True
        az = self.azimut(obs, cible)
        delta = abs(az - capteur.azimut_deg) % 360.0
        diff = min(delta, 360.0 - delta)
        return diff <= (capteur.ouverture_deg / 2.0)

    def ligne_de_vue(self, obs: int, cible: int, h_obs: float = 3.0, h_cible: float = HAUTEUR_CIBLE_M) -> bool:
        line = hex_line(self.qr(obs), self.qr(cible))
        n = len(line) - 1
        if n <= 1:
            return True
        z0 = self.z(obs) + h_obs
        z1 = self.z(cible) + h_cible
        for i, qr in enumerate(line[1:-1], start=1):
            hid = self.id_by_qr.get(qr)
            if hid is None:
                continue
            z_base = self.z(hid)
            # Masque vertical apporté par la végétation ou le bâti (porté de WarGameQt)
            cell = self.cells.get(hid, {})
            h_masque = 0.0
            couvert = float(cell.get("couvert", 0.0) or 0.0)
            urbain = float(cell.get("part_urbain", 0.0) or 0.0)
            if couvert > 0:
                h_masque = max(h_masque, 12.0 * couvert)
            if urbain > 0:
                h_masque = max(h_masque, 8.0 * urbain)
            z_obstacle = z_base + h_masque
            if z_obstacle > z0 + (z1 - z0) * i / n:
                return False
        return True

    def proba_detection(self, obs: int, cible: int, capteur: Capteur) -> float:
        if not self.dans_secteur(obs, cible, capteur):
            return 0.0
        d = self.distance(obs, cible)
        if d > capteur.portee_cellules or not self.ligne_de_vue(obs, cible, capteur.hauteur_m):
            return 0.0
        couvert = float(self.cells[cible].get("couvert", 0.0) or 0.0)
        p = capteur.proba_base * (1 - 0.6 * couvert) * (1 - 0.5 * d / max(1, capteur.portee_cellules))
        return max(0.0, min(1.0, p))


@dataclass
class Contact:
    """Ce qu'un camp croit savoir d'une unité adverse : position estimée, pas la vraie."""
    unite_id: str
    hex_estime: int
    tour_observation: int
    precision_cellules: int     # 0 = position exacte
    # CdC § 6 : une observation comprend aussi une source et un niveau de confiance
    source: str | None = None           # identifiant de l'unité dont le capteur a produit l'observation
    capteur: str | None = None          # famille de capteur (defaut, observation, radar, ew, uav)
    confiance: float | None = None      # confiance de l'observation (%) = probabilité de détection du capteur


@dataclass
class EtatPercu:
    camp: Camp
    cellules_vues: set[int] = field(default_factory=set)
    contacts: dict[str, Contact] = field(default_factory=dict)
    # FOW persistant : hex → tour auquel la cellule a été vue pour la dernière fois
    # (porté de m_lastSeenTurnRed / m_fowPersistenceTurns du prototype C++ WarGameQt).
    # Utilisé par l'UI pour afficher 3 niveaux d'opacité :
    #   visible (ce tour)  → opacité 1.0
    #   récemment vue      → opacité 0.65  (tour actuel - FOW_PERSISTANCE_TOURS ≤ tour < actuel)
    #   inconnue           → opacité 0.2
    dernier_vu: dict[int, int] = field(default_factory=dict)


# Rayon d'action du brouillage électromagnétique actif des unités de guerre électronique (EW)
RAYON_BROUILLAGE_EW = 4


def est_brouille(u: Unite, ennemis: list[Unite], terrain: Terrain) -> bool:
    """Indique si l'unité subit un brouillage actif de guerre électronique (EW)
    émis par une unité adverse à portée de brouillage (porté de WarGameQt)."""
    famille = TYPE_CAPTEUR.get(u.type, "defaut")
    for e in ennemis:
        if e.type == "ew" and e.stats.get("Santé", 0) > 0:
            cap = getattr(e, "capacites", {}) or {}
            cibles = cap.get("cibles_brouillage")
            if cibles and famille not in cibles:
                continue          # brouilleur spécialisé (ex. radars) : sans effet sur ce capteur
            if terrain.distance(u.hex_id, e.hex_id) <= cap.get("brouillage", RAYON_BROUILLAGE_EW):
                return True
    return False


def capteur_de(u: Unite, brouille: bool = False, tour: int = 1) -> Capteur:
    base = CAPTEURS.get(TYPE_CAPTEUR.get(u.type, ""), CAPTEURS["defaut"])
    fd = getattr(u, "facteur_detection", 1.0)      # optique endommagée : portée réduite
    portee = int((getattr(u, "capacites", {}) or {}).get("portee_capteur", base.portee_cellules))
    proba = base.proba_base
    azimut = base.azimut_deg
    ouverture = base.ouverture_deg

    # Pour les unités de défense (radar sol-air) : radar sectoriel rotatif
    # (porté de RadarView de WarGameQt : secteur 120°, rotation de 60° par tour)
    if u.type == "defense":
        azimut = float(u.stats.get("AzimutRadar", ((tour - 1) * 60) % 360))
        ouverture = float(u.stats.get("FovRadar", 120.0))

    if u.type == "air":
        endurance = u.stats.get("Endurance", 8)
        if endurance <= 0:
            portee = 1
            proba = 0.4
    if fd < 1.0:
        portee = max(1, round(portee * fd))
    if brouille:
        # Brouillage EW actif adverse : portée divisée par 2, probabilité réduite de moitié
        portee = max(1, portee // 2)
        proba = max(0.1, proba * 0.5)
    return Capteur(portee, base.hauteur_m, proba, azimut_deg=azimut, ouverture_deg=ouverture)


def mettre_a_jour(etat: EtatPercu, terrain: Terrain, unites: list[Unite], tour: int,
                  rng: random.Random, oubli_tours: int = 3) -> EtatPercu:
    """Phase capteurs : l'état perçu d'un camp. Seul l'arbitre connaît l'état réel.

    Mise à jour du FOW persistant : chaque cellule vue ce tour est horodatée dans
    `etat.dernier_vu` pour permettre à l'UI d'afficher 3 niveaux d'opacité.
    Guerre électronique : les capteurs amis sous brouillage EW ennemi voient leur portée
    et leur probabilité de détection diminuées de moitié.
    Radar sectoriel rotatif : les radars sol-air ne voient que dans leur cône de balayage actuel.
    """
    amis = [u for u in unites if u.camp == etat.camp]
    ennemis = [u for u in unites if u.camp != etat.camp]
    brouillage_ami = {a.id: est_brouille(a, ennemis, terrain) for a in amis}
    etat.cellules_vues = set()
    for a in amis:
        cap = capteur_de(a, brouille=brouillage_ami[a.id], tour=tour)
        q0, r0 = terrain.qr(a.hex_id)
        R = cap.portee_cellules
        for dq in range(-R, R + 1):
            for dr in range(max(-R, -dq - R), min(R, -dq + R) + 1):
                hid = terrain.id_by_qr.get((q0 + dq, r0 + dr))
                if hid is None or hid in etat.cellules_vues:
                    continue
                if terrain.dans_secteur(a.hex_id, hid, cap) \
                        and terrain.ligne_de_vue(a.hex_id, hid, cap.hauteur_m):
                    etat.cellules_vues.add(hid)
    # Mise à jour de la mémoire FOW persistante
    for hid in etat.cellules_vues:
        etat.dernier_vu[hid] = tour
    for e in ennemis:
        meilleur, p = None, 0.0
        for a in amis:
            pa = terrain.proba_detection(a.hex_id, e.hex_id, capteur_de(a, brouille=brouillage_ami[a.id], tour=tour))
            if pa > p:
                meilleur, p = a, pa
        if p > 0 and rng.random() < p:
            precision = 0 if p > 0.6 else 1
            hx = e.hex_id
            if precision:
                q, r = terrain.qr(e.hex_id)
                choix = [terrain.id_by_qr[(q + dq, r + dr)] for dq, dr in
                         ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, -1), (-1, 1)) if (q + dq, r + dr) in terrain.id_by_qr]
                hx = rng.choice(choix)
            etat.contacts[e.id] = Contact(e.id, hx, tour, precision, source=meilleur.id,
                                          capteur=TYPE_CAPTEUR.get(meilleur.type, "defaut"),
                                          confiance=round(100.0 * p, 1))
    for uid in [k for k, c in etat.contacts.items() if tour - c.tour_observation > oubli_tours]:
        del etat.contacts[uid]           # une piste trop ancienne est abandonnée
    return etat


# Nombre de tours pendant lesquels une cellule reste "récemment vue" (semi-opaque) avant de
# passer complètement dans le noir (porté de m_fowPersistenceTurns du prototype C++ WarGameQt).
FOW_PERSISTANCE_TOURS = 2


def etats_fow(etat: EtatPercu, tour: int) -> dict[int, str]:
    """Retourne pour chaque cellule connue du camp son état FOW :
      - ``"visible"``       → cellule visible ce tour (opacité 1.0)
      - ``"recente"``       → vue dans les FOW_PERSISTANCE_TOURS derniers tours (opacité 0.65)
      - (absent du dict)    → jamais vue ou trop ancienne (opacité 0.2)
    """
    out: dict[int, str] = {}
    for hid in etat.cellules_vues:
        out[hid] = "visible"
    for hid, t in etat.dernier_vu.items():
        if hid in out:
            continue
        age = tour - t
        if 1 <= age <= FOW_PERSISTANCE_TOURS:
            out[hid] = "recente"
    return out
