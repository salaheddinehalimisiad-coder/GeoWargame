"""Demandes de décision et expiration du délai de décision — source de vérité tenue par l'Arbitre (serveur).

Une DEMANDE DE DÉCISION est ouverte pour chaque camp décideur à chaque phase d'ordres ; son identifiant est
« T<tour>-<phase>-<camp> » (la partie est implicite : une instance par partie). Trois faits strictement séparés,
chacun horodaté à l'heure du serveur :
- TRANSMISSION : le camp a transmis ses ordres dans le délai (seule une transmission réelle la produit) ;
- EXPIRATION   : le délai est écoulé sans transmission — la demande est close, plus aucun ordre n'est accepté ;
- RECONNAISSANCE : le décideur a pris connaissance de l'alerte. Ce n'est PAS une décision : aucun ordre n'est créé,
                   le statut de transmission n'est pas modifié.
Toutes les opérations sont idempotentes (messages réseau répétés, double clic, reconnexion). La règle WEGO n'est pas
modifiée : un camp expiré n'a simplement pas d'ordre ; l'Arbitre résout le tour (forçage existant).

COMPTEURS ET FORFAIT : chaque camp a un compteur d'expirations pour TOUTE la partie (une demande expirée = +1, une
seule fois). 2 expirations : avertissement renforcé. 3 expirations : forfait — victoire de l'adversaire, ou DOUBLE
FORFAIT (aucun vainqueur) si les deux camps atteignent le seuil lors de la même phase de décision. Le résultat est
prononcé UNE seule fois et ne change plus ; il ne dépend jamais du rapport de force. Une instance par partie (le
serveur en recrée une au lancement de chaque combat).

Persistance : en mémoire dans le processus Arbitre — l'état survit aux reconnexions et actualisations des postes,
PAS à un redémarrage de l'Arbitre (comme le reste de la partie).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

SEUIL_AVERTISSEMENT = 2           # deuxième expiration : avertissement renforcé
SEUIL_FORFAIT = 3                 # troisième expiration : forfait
NOMS = {"blue": "Bleu", "red": "Rouge"}


def heure_serveur() -> str:
    """Horodatage du serveur, ISO 8601 à la seconde, avec le décalage horaire local."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class DemandeDecision:
    tour: int
    phase: str
    camp: str
    ouverte_a: str
    transmise_a: str | None = None
    expiree_a: str | None = None
    reconnue_a: str | None = None
    transmission_a_expiration: str | None = None   # « non transmis » | « autorisation ROE 2 en attente »

    @property
    def id(self) -> str:
        return f"T{self.tour}-{self.phase}-{self.camp}"

    @property
    def expiree(self) -> bool:
        return self.expiree_a is not None

    def pour_le_camp(self) -> dict:
        """État transmis au SEUL camp concerné (jamais à l'adversaire)."""
        return {"id": self.id, "tour": self.tour, "phase": self.phase, "expiree": self.expiree,
                "expiree_a": self.expiree_a, "reconnue": self.reconnue_a is not None, "reconnue_a": self.reconnue_a,
                "transmise": self.transmise_a is not None}


@dataclass
class ResultatFinal:
    """Résultat de fin de partie par forfait, prononcé par l'Arbitre (autorité) — immuable une fois prononcé."""
    type: str                       # « forfait » | « double_forfait »
    vainqueur: str | None           # camp vainqueur ; None pour un double forfait
    forfaits: list                  # camp(s) déclaré(s) forfait
    compteurs: dict                 # expirations de chaque camp au moment du prononcé
    tour: int
    phase: str
    prononce_a: str
    reconnu_a: dict = None          # camp -> heure de consultation du résultat

    def __post_init__(self):
        self.reconnu_a = dict(self.reconnu_a or {})

    @property
    def id(self) -> str:
        return f"R-T{self.tour}-{self.phase}-{self.type}"

    @property
    def motif(self) -> str:
        if self.type == "double_forfait":
            return (f"Double forfait : les deux camps ont atteint {SEUIL_FORFAIT} expirations du délai de décision "
                    "pendant la même phase de décision")
        f = self.forfaits[0]
        return f"Forfait du camp {NOMS.get(f, f)} : {self.compteurs.get(f, SEUIL_FORFAIT)} expirations du délai de décision"

    def variante(self, camp) -> str:
        """« victory_forfeit » | « defeat_forfeit » | « double_forfeit » ; Arbitre (camp None) : « arbitre_forfeit »."""
        camp = getattr(camp, "value", camp)
        if self.type == "double_forfait":
            return "double_forfeit"
        if camp is None:
            return "arbitre_forfeit"
        return "victory_forfeit" if camp == self.vainqueur else "defeat_forfeit"

    def pour_le_camp(self, camp) -> dict:
        """Objet de résultat structuré et autoritaire transmis à un poste (camp None : Arbitre)."""
        c = getattr(camp, "value", camp)
        return {"id": self.id, "variante": self.variante(c), "type": self.type, "vainqueur": self.vainqueur,
                "forfaits": list(self.forfaits), "compteurs": dict(self.compteurs), "motif": self.motif,
                "fin_a": self.prononce_a, "tour": self.tour, "phase": self.phase,
                "reconnu": c in self.reconnu_a, "reconnu_a": self.reconnu_a.get(c)}


def decider_issue(compteurs: dict, camps_de_la_phase, seuil: int = SEUIL_FORFAIT) -> tuple | None:
    """Issue après les expirations d'UNE phase (fonction pure). `camps_de_la_phase` : camps expirés à cette phase.
    Évalue les deux compteurs ensemble : les deux au seuil -> double forfait (prioritaire) ; un seul -> forfait de ce
    camp, victoire de l'adversaire ; sinon None."""
    expires = {getattr(c, "value", c) for c in camps_de_la_phase}
    au_seuil = sorted(c for c in ("blue", "red") if compteurs.get(c, 0) >= seuil and c in expires)
    if not au_seuil:
        return None
    if len(au_seuil) == 2:
        return "double_forfait", None, au_seuil
    perdant = au_seuil[0]
    return "forfait", ("red" if perdant == "blue" else "blue"), au_seuil


class GestionnaireDelais:
    """Registre des demandes de décision d'une partie (et de son éventuel résultat par forfait)."""

    def __init__(self, horloge: Callable[[], str] = heure_serveur):
        self._horloge = horloge
        self._demandes: dict[tuple[int, str, str], DemandeDecision] = {}
        self.resultat: ResultatFinal | None = None

    @staticmethod
    def _cle(tour: int, phase: str, camp) -> tuple[int, str, str]:
        return int(tour), str(phase), getattr(camp, "value", camp)

    def demande(self, tour: int, phase: str, camp) -> DemandeDecision:
        """Demande du camp pour (tour, phase), ouverte à la première consultation."""
        cle = self._cle(tour, phase, camp)
        if cle not in self._demandes:
            self._demandes[cle] = DemandeDecision(cle[0], cle[1], cle[2], self._horloge())
        return self._demandes[cle]

    def existante(self, tour: int, phase: str, camp) -> DemandeDecision | None:
        return self._demandes.get(self._cle(tour, phase, camp))

    def est_expiree(self, tour: int, phase: str, camp) -> bool:
        d = self.existante(tour, phase, camp)
        return d is not None and d.expiree

    def marquer_transmise(self, tour: int, phase: str, camp) -> bool:
        """Transmission réelle des ordres. Refusée (False) si la demande est déjà expirée."""
        d = self.demande(tour, phase, camp)
        if d.expiree:
            return False
        if d.transmise_a is None:
            d.transmise_a = self._horloge()
        return True

    def expirer(self, tour: int, phase: str, camps, motifs: dict | None = None) -> list[DemandeDecision]:
        """Expiration du délai pour les camps qui n'avaient pas transmis. Renvoie les demandes NOUVELLEMENT expirées
        (une seule fois par demande, quel que soit le nombre d'appels)."""
        nouvelles = []
        for camp in camps:
            d = self.demande(tour, phase, camp)
            if d.transmise_a is not None or d.expiree:
                continue
            d.expiree_a = self._horloge()
            d.transmission_a_expiration = (motifs or {}).get(d.camp, "non transmis")
            nouvelles.append(d)
        return nouvelles

    def reconnaitre(self, tour: int, phase: str, camp) -> str:
        """Reconnaissance de l'alerte : « nouvelle » (première fois), « deja » (répétition) ou « sans_objet »
        (aucune expiration à reconnaître pour cette demande)."""
        d = self.existante(tour, phase, camp)
        if d is None or not d.expiree:
            return "sans_objet"
        if d.reconnue_a is not None:
            return "deja"
        d.reconnue_a = self._horloge()
        return "nouvelle"

    def etat_pour(self, tour: int, phase: str, camp) -> dict | None:
        d = self.existante(tour, phase, camp)
        if d is None:
            return None
        return {**d.pour_le_camp(), "expirations": self.compteur(camp), "seuil_forfait": SEUIL_FORFAIT}

    def alerte_non_reconnue(self, camp) -> DemandeDecision | None:
        """Dernière expiration du camp dont l'alerte n'a pas encore été reconnue (quelle que soit la phase) : l'alerte
        reste affichée jusqu'à la reconnaissance, même si la phase a été clôturée entre-temps (double expiration)."""
        c = getattr(camp, "value", camp)
        ds = [d for d in self._demandes.values() if d.camp == c and d.expiree and d.reconnue_a is None]
        return ds[-1] if ds else None

    def derniere_expiree(self, camp) -> DemandeDecision | None:
        c = getattr(camp, "value", camp)
        ds = [d for d in self._demandes.values() if d.camp == c and d.expiree]
        return ds[-1] if ds else None

    # ------------------------------------------------------------ compteurs et forfait
    def compteur(self, camp) -> int:
        """Nombre d'expirations du camp sur toute la partie (chaque demande expirée compte une seule fois)."""
        c = getattr(camp, "value", camp)
        return sum(1 for d in self._demandes.values() if d.camp == c and d.expiree)

    def compteurs(self) -> dict:
        return {"blue": self.compteur("blue"), "red": self.compteur("red")}

    def phase_doublement_expiree(self, tour: int, phase: str) -> bool:
        """Vrai si, pour cette phase, Bleu ET Rouge ont expiré sans qu'aucun n'ait transmis."""
        ds = [self.existante(tour, phase, c) for c in ("blue", "red")]
        return all(d is not None and d.expiree and d.transmise_a is None for d in ds)

    def prononcer(self, tour: int, phase: str, camps_de_la_phase) -> ResultatFinal | None:
        """Prononce le forfait si un seuil est atteint. Une seule fois par partie : ensuite renvoie None."""
        if self.resultat is not None:
            return None
        issue = decider_issue(self.compteurs(), camps_de_la_phase)
        if issue is None:
            return None
        type_, vainqueur, forfaits = issue
        self.resultat = ResultatFinal(type_, vainqueur, forfaits, self.compteurs(), int(tour), str(phase),
                                      self._horloge())
        return self.resultat

    def reconnaitre_resultat(self, camp) -> str:
        """Consultation du résultat par un poste : « nouvelle », « deja » ou « sans_objet ». Ne modifie pas le
        résultat, ne relance rien, ne remet aucun compteur à zéro."""
        if self.resultat is None:
            return "sans_objet"
        c = getattr(camp, "value", camp)
        if c in self.resultat.reconnu_a:
            return "deja"
        self.resultat.reconnu_a[c] = self._horloge()
        return "nouvelle"

    def toutes(self) -> list[DemandeDecision]:
        """Vue complète (Arbitre)."""
        return list(self._demandes.values())


# ---------------------------------------------------------------- journalisation partagée (réseau et solo)
def _heure_courte(iso: str | None) -> str:
    return iso[11:19] if iso and len(iso) >= 19 else (iso or "")


def journaliser_expirations(partie, registre: GestionnaireDelais, demandes, delai_s: float | None,
                            suite: str = "alerte au décideur") -> None:
    """Journalise les demandes NOUVELLEMENT expirées : événement du camp (visible de lui et de l'Arbitre), compteur,
    avertissement renforcé à la deuxième expiration, notification Arbitre de double expiration."""
    from wargame.moteur.journal import TypeEvt
    from wargame.moteur.unites import Camp
    d_txt = f"{delai_s:.0f} s" if delai_s else "délai"
    for d in demandes:
        n = registre.compteur(d.camp)
        partie._log(TypeEvt.SYSTEME, Camp(d.camp), f"Délai de décision dépassé ({d_txt}) — {suite}",
                    delai_depasse=True, camp_en_retard=d.camp, demande=d.id, expiree_a=d.expiree_a,
                    transmission=d.transmission_a_expiration, expirations=n)
        if n == SEUIL_AVERTISSEMENT:
            nom = NOMS.get(d.camp, d.camp).upper()
            partie._log(TypeEvt.SYSTEME, Camp(d.camp),
                        f"AVERTISSEMENT — DEUXIÈME EXPIRATION ({_heure_courte(d.expiree_a)}) : le camp {nom} a déjà "
                        "laissé expirer deux délais de décision pendant cette partie. Une nouvelle expiration "
                        "entraînera un forfait.",
                        message_camp="AVERTISSEMENT — DEUXIÈME EXPIRATION : votre camp a laissé expirer deux délais "
                                     "de décision. Une nouvelle expiration entraînera un forfait.",
                        avertissement_expiration=True, expirations=n, demande=d.id)
    if demandes:
        t0 = demandes[0]
        if registre.phase_doublement_expiree(t0.tour, t0.phase) and registre.resultat is None:
            partie._log(TypeEvt.SYSTEME, None,
                        f"DOUBLE EXPIRATION DU DÉLAI ({_heure_courte(t0.expiree_a)}) : les deux camps n'ont transmis "
                        "aucune décision dans le délai imparti. La phase de décision est automatiquement clôturée. "
                        "Aucun ordre n'a été enregistré pour les deux camps.",
                        visibilite="arbitre", double_expiration=True, tour_concerne=t0.tour, phase_concernee=t0.phase)


def appliquer_resultat(partie, resultat: ResultatFinal) -> None:
    """Fin de partie par forfait : partie arrêtée, résultat attaché, événement public (motif, heure)."""
    from wargame.moteur.journal import TypeEvt
    partie.force_terminee = True
    partie.resultat_final = resultat
    if resultat.type == "double_forfait":
        msg = ("FIN DE PARTIE — DOUBLE FORFAIT — AUCUN VAINQUEUR : les deux camps ont atteint le seuil de trois "
               "expirations pendant la même phase de décision. La partie est terminée sans attribution de victoire.")
    else:
        f, v = resultat.forfaits[0], resultat.vainqueur
        msg = (f"FIN DE PARTIE — VICTOIRE {NOMS.get(v, v).upper()} PAR FORFAIT : le camp {NOMS.get(f, f)} a atteint "
               f"{resultat.compteurs.get(f, SEUIL_FORFAIT)} expirations du délai de décision.")
    partie._log(TypeEvt.SYSTEME, None, f"{msg} ({_heure_courte(resultat.prononce_a)})", resultat_final=True,
                type_resultat=resultat.type, vainqueur=resultat.vainqueur, forfaits=list(resultat.forfaits),
                compteurs=dict(resultat.compteurs), fin_a=resultat.prononce_a)
