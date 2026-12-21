"""Règles d'Engagement (ROE — قواعد الاشتباك) : posture de feu du camp soumis à la doctrine.

Hiérarchie des postures :
- ROE 1 — Surveillance & sanctuarisation : tir offensif interdit ; riposte autorisée uniquement en
  légitime défense (la cible a déjà ouvert le feu sur nos forces, au tour courant ou précédent).
- ROE 2 — Riposte graduée & interdiction de zone : tir autorisé si la cible a franchi la Ligne
  d'Arrêt Définie (LAD) ET si son identification capteur (IFF) est formelle (confiance ≥ 80 %).
  Sinon, le SIAD bloque le tir et exige la confirmation du Commandement de Région Militaire
  (`Ordre.autorisation_commandement = True`).
- ROE 3 — Feu libre / défense de zone haute intensité : tout contact hostile à portée est engageable.

Les ROE s'appliquent au seul camp déclaré par la doctrine du scénario (`Partie.camp_roe`) ;
un scénario sans doctrine n'impose aucune restriction (comportement historique du moteur).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from types import SimpleNamespace

from wargame.moteur.journal import TypeEvt

SEUIL_IFF = 80.0              # confiance minimale d'identification pour un tir en ROE 2 (%)
TYPES_TIR = ("attaque", "tir_cible")


class PostureROE(str, Enum):
    ROE_1_SURVEILLANCE = "ROE_1_SURVEILLANCE"        # Défensif strict, sommation, tir interdit
    ROE_2_RIPOSTE_GRADUEE = "ROE_2_RIPOSTE_GRADUEE"  # Tir conditionné à la LAD et certitude IFF >= 80%
    ROE_3_FEU_LIBRE = "ROE_3_FEU_LIBRE"              # Destruction immédiate de toute cible hostile


LIBELLES_ROE = {
    PostureROE.ROE_1_SURVEILLANCE: "ROE 1 (Surveillance)",
    PostureROE.ROE_2_RIPOSTE_GRADUEE: "ROE 2 (Riposte Graduée)",
    PostureROE.ROE_3_FEU_LIBRE: "ROE 3 (Feu Libre)",
}

# Statuts de conformité renvoyés par le SIAD
AUTORISE = "AUTORISÉ"
ALERTE_LAD = "ALERTE_LAD"
RESTRICTION_ROE_1 = "RESTRICTION_ROE_1"


@dataclass(frozen=True)
class LigneArretDefinie:
    """Ligne d'Arrêt Définie (LAD), sous l'une de deux formes :

    1. **Frontière réelle** (`territoire` renseigné) : ensemble des cellules du territoire national ;
       une unité « a franchi la LAD » dès qu'elle se trouve sur une cellule de ce territoire.
       `ligne` liste les cellules frontalières (affichage). Construite depuis des données SIG sourcées.
    2. **Droite hexagonale** `coord(axe) = valeur` en coordonnées axiales (q, r, s=-q-r) ;
       `sens_hostile` = +1 si le côté hostile est celui des coordonnées croissantes, -1 sinon.
    """
    axe: str = "r"
    valeur: int = 0
    sens_hostile: int = -1
    description: str = ""
    territoire: frozenset = frozenset()
    ligne: tuple = ()
    source: dict | None = None

    @property
    def est_frontiere(self) -> bool:
        return bool(self.territoire)

    def coord(self, q: int, r: int) -> int:
        return {"q": q, "r": r, "s": -q - r}[self.axe]

    def a_franchi(self, q: int, r: int) -> bool:
        return (self.coord(q, r) - self.valeur) * self.sens_hostile <= 0

    def franchie_par(self, hex_id: int, graphe) -> bool | None:
        """La cellule `hex_id` est-elle au-delà de la LAD, côté national ?"""
        if self.est_frontiere:
            return int(hex_id) in self.territoire
        q_r = graphe.qr.get(hex_id)
        return None if q_r is None else self.a_franchi(*q_r)

    def cellules(self, graphe) -> list[int]:
        """Cellules matérialisant la LAD (pour l'affichage)."""
        if self.est_frontiere:
            return [h for h in self.ligne if h in graphe.cells]
        return [hid for hid, (q, r) in graphe.qr.items() if self.coord(q, r) == self.valeur]

    @classmethod
    def depuis_dict(cls, d: dict | None) -> "LigneArretDefinie | None":
        if not d:
            return None
        if d.get("territoire"):
            return cls(description=str(d.get("description", "")),
                       territoire=frozenset(int(h) for h in d["territoire"]),
                       ligne=tuple(int(h) for h in d.get("ligne", [])), source=d.get("source"))
        return cls(str(d.get("axe", "r")), int(d["valeur"]), int(d.get("sens_hostile", -1)),
                   str(d.get("description", "")))


@dataclass
class EvaluationROE:
    statut: str                         # AUTORISÉ | ALERTE_LAD | RESTRICTION_ROE_1
    message: str
    posture: PostureROE | None = None
    confiance_iff: float = 0.0
    lad_franchie: bool | None = None
    legitime_defense: bool = False
    cible_id: str | None = None
    details: list[str] = field(default_factory=list)
    # Message destiné au joueur (lot P0, A3c) : construit UNIQUEMENT à partir de ce que le camp tireur perçoit
    # (ses contacts). `message` garde l'explication complète (vérité terrain) pour l'Arbitre et le REX.
    message_joueur: str = ""

    @property
    def autorise(self) -> bool:
        return self.statut == AUTORISE

    @property
    def requiert_autorisation(self) -> bool:
        return self.statut == ALERTE_LAD


class ViolationROE(RuntimeError):
    """Ordre de tir refusé par le SIAD au titre des règles d'engagement."""

    def __init__(self, evaluation: EvaluationROE):
        super().__init__(evaluation.message)
        self.evaluation = evaluation


def confiance_iff(partie, camp, cible) -> float:
    """Confiance d'identification (%) d'une cible pour un camp, tirée de son état perçu :
    contact précis (position exacte) = 95 %, contact imprécis = 70 %, −10 % par tour d'ancienneté ;
    0 % si la cible n'est pas un contact du camp."""
    if cible is None:
        return 0.0
    c = partie.percu[camp].contacts.get(cible.id)
    if c is None:
        return 0.0
    base = 95.0 if c.precision_cellules == 0 else 70.0
    return max(0.0, base - 10.0 * max(0, partie.tour - c.tour_observation))


def a_ouvert_le_feu(partie, cible_id: str, camp) -> bool:
    """La cible a-t-elle tiré sur une unité du camp au tour courant ou précédent ? (légitime défense)"""
    camp_v = camp.value if hasattr(camp, "value") else camp
    for e in partie.journal.evenements:
        if e.type != TypeEvt.ENGAGEMENT or e.tour < partie.tour - 1:
            continue
        d = e.donnees
        tireurs = [d.get("attaquant")] + list(d.get("attaquants") or [])
        if cible_id not in tireurs:
            continue
        vise = partie.unites.get(d.get("defenseur"))
        if vise is not None and vise.camp.value == camp_v:
            return True
    return False


def _message_joueur_roe2(partie, camp, cible_hex: int) -> str:
    """Alerte ROE 2 formulée sans vérité terrain : identique qu'une unité non détectée occupe la cellule ou non."""
    contacts = getattr(partie, "percu", {}).get(camp)
    c = next((k for k in contacts.contacts.values() if k.hex_estime == cible_hex), None) if contacts else None
    if c is None:
        constat = "aucun contact identifié par vos capteurs sur cette cellule"
    else:
        base = 95.0 if c.precision_cellules == 0 else 70.0
        iff = max(0.0, base - 10.0 * max(0, partie.tour - c.tour_observation))
        constat = f"identification de votre contact : {iff:.0f} % (seuil {SEUIL_IFF:.0f} %)"
    return ("Alerte ROE 2 : tir bloqué — conditions d'engagement non établies (identification formelle et "
            f"franchissement de la LAD requis) ; {constat}. Confirmation du Commandement de Région Militaire requise.")


def _cible_percue(partie, camp, cible_hex: int):
    """Piste du camp située sur `cible_hex` (la plus précise, puis la plus récente), ou None."""
    etat = getattr(partie, "percu", {}).get(camp)
    if etat is None:
        return None
    pistes = [c for c in etat.contacts.values() if c.hex_estime == cible_hex]
    if not pistes:
        return None
    c = min(pistes, key=lambda k: (k.precision_cellules, -k.tour_observation))
    return SimpleNamespace(id=c.unite_id, hex_id=cible_hex)


def evaluer_roe(partie, tireur, cible_hex: int, cible=None) -> EvaluationROE:
    """Conformité doctrinale d'un tir de `tireur` sur la cellule `cible_hex` (sans effet de bord).
    `message` détaille l'évaluation (vérité terrain, pour l'Arbitre) ; `message_joueur` n'utilise que l'état perçu."""
    ev = _evaluer_roe(partie, tireur, cible_hex, cible)
    if ev.statut == ALERTE_LAD:
        ev.message_joueur = _message_joueur_roe2(partie, tireur.camp, cible_hex)
    else:
        ev.message_joueur = ev.message          # ROE 1 / 3 / autorisé : aucun détail dépendant de la vérité terrain
    return ev


def _evaluer_roe(partie, tireur, cible_hex: int, cible=None) -> EvaluationROE:
    posture = getattr(partie, "posture_roe", None)
    camp_roe = getattr(partie, "camp_roe", None)
    if posture is None or camp_roe is None or tireur.camp != camp_roe:
        return EvaluationROE(AUTORISE, "Camp non soumis aux règles d'engagement de la doctrine.", posture)
    if cible is None:
        # Ordre d'un commandant (P1-1) : la cible est la PISTE que son camp situe sur cette cellule, jamais l'unité
        # réelle qui l'occuperait. Sinon l'issue (accepté / alerte) révélerait la présence ou l'absence réelle
        # d'une unité, y compris derrière une piste imprécise. Position, IFF et LAD sont évaluées sur la piste.
        cible = _cible_percue(partie, tireur.camp, cible_hex)
    cid = cible.id if cible is not None else None
    legit = cible is not None and a_ouvert_le_feu(partie, cible.id, tireur.camp)
    iff = confiance_iff(partie, tireur.camp, cible)
    lad = getattr(partie, "lad", None)
    franchie = lad.franchie_par(cible.hex_id, partie.graphe) if (lad is not None and cible is not None) else None
    ev = EvaluationROE(AUTORISE, "", posture, iff, franchie, legit, cid)

    if posture == PostureROE.ROE_3_FEU_LIBRE:
        ev.message = "ROE 3 — Feu libre : engagement de toute force hostile à portée autorisé."
        return ev
    if legit:
        ev.message = "Légitime défense avérée : la cible a ouvert le feu sur nos forces — riposte autorisée."
        return ev
    if posture == PostureROE.ROE_1_SURVEILLANCE:
        ev.statut = RESTRICTION_ROE_1
        ev.message = ("Violation ROE 1 : Tir offensif non autorisé (surveillance frontalière) — "
                      "riposte uniquement en légitime défense.")
        return ev
    # ROE 2 — riposte graduée
    if cible is None:
        ev.details.append("aucune cible identifiée sur la cellule")
    if lad is None:
        ev.details.append("aucune LAD définie : franchissement non vérifiable")
    elif franchie is False:
        ev.details.append("la cible n'a pas franchi la Ligne d'Arrêt Définie")
    if iff < SEUIL_IFF:
        ev.details.append(f"identification IFF insuffisante ({iff:.0f} % < {SEUIL_IFF:.0f} %)")
    if ev.details:
        ev.statut = ALERTE_LAD
        ev.message = ("Alerte ROE 2 : tir bloqué — " + " ; ".join(ev.details)
                      + ". Confirmation du Commandement de Région Militaire requise.")
    else:
        ev.message = (f"ROE 2 — Riposte graduée : cible au-delà de la LAD, identification formelle "
                      f"({iff:.0f} %) — tir autorisé.")
    return ev
