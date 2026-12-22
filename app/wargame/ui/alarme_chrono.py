"""Logique de l'alarme du chronomètre de décision — indépendante de toute lecture audio (aucun import Qt) et
testable sans périphérique sonore.

Le temps restant reçu de l'autorité (minuteur de l'Arbitre, transmis aux postes dans chaque état perçu) est la
référence : à chaque réception, l'échéance locale est RECALÉE (`synchroniser`) ; entre deux réceptions, l'horloge
monotone locale ne sert qu'à faire avancer le compte jusqu'à la prochaine mise à jour.

Anti-duplication : chaque seuil est identifié par (clé de phase, seuil), la clé de phase valant
(partie, tour, phase, camp). Un seuil joué ou déjà dépassé n'est jamais rejoué ; à la première synchronisation d'une
phase (début de phase, reconnexion), les seuils déjà dépassés sont marqués « passés » SANS être joués.
Annulation : phase terminée, ordres transmis, résolution, fin de partie (`synchroniser(..., actif=False)` ou
`annuler`). Plusieurs seuils échus en même temps (pause, retard) : seul le plus urgent est joué.
"""
from __future__ import annotations

import time
from typing import Callable, Hashable

from wargame.ui.catalogue_sonore import SEUILS_CHRONO


class AlarmeChrono:
    def __init__(self, seuils: tuple[int, ...] = SEUILS_CHRONO, horloge: Callable[[], float] = time.monotonic):
        self.seuils = tuple(sorted(set(int(s) for s in seuils), reverse=True))
        self._horloge = horloge
        self._cle: Hashable | None = None          # phase actuellement suivie
        self._echeance: float | None = None        # instant local (horloge monotone) où le délai expire
        self._traites: set[tuple[Hashable, int]] = set()   # (clé de phase, seuil) joués OU passés sans être joués
        self._cles_closes: set[Hashable] = set()   # phases annulées (transmission, résolution…) : plus aucune alerte

    # ------------------------------------------------------------ entrées
    def synchroniser(self, cle: Hashable, restant: float | None, actif: bool = True) -> None:
        """Nouvelle valeur du temps restant reçue pour la phase `cle` (ou fin de l'attente si `actif` est faux)."""
        if not actif or restant is None:
            if cle is not None and cle == self._cle:
                self._cles_closes.add(cle)
            self._cle, self._echeance = None, None
            return
        if cle in self._cles_closes:                # phase déjà close : une mise à jour tardive ne la rouvre pas
            return
        restant = max(0.0, float(restant))
        if cle != self._cle:
            # début de phase ou reconnexion en cours de phase : les seuils déjà dépassés ne sont PAS rejoués
            for s in self.seuils:
                if s > restant:
                    self._traites.add((cle, s))
            if self._cle is not None:
                self._cles_closes.add(self._cle)    # l'ancienne phase ne déclenchera plus rien
        self._cle = cle
        self._echeance = self._horloge() + restant

    def annuler(self) -> None:
        """Ordres transmis, résolution, fin de partie : plus aucune alerte pour la phase en cours."""
        self.synchroniser(self._cle, None, actif=False)

    # ------------------------------------------------------------ sortie
    @property
    def restant(self) -> float | None:
        return None if self._echeance is None else max(0.0, self._echeance - self._horloge())

    @property
    def cle(self) -> Hashable | None:
        return self._cle

    def seuil_a_jouer(self) -> int | None:
        """À appeler périodiquement : le seuil à jouer MAINTENANT (au plus un), ou None."""
        r = self.restant
        if r is None:
            return None
        echus = [s for s in self.seuils if r <= s and (self._cle, s) not in self._traites]
        if not echus:
            return None
        for s in echus:                             # les seuils plus anciens, sautés, ne seront jamais joués
            self._traites.add((self._cle, s))
        seuil = min(echus)
        if seuil == 0:                              # expiration : signal final puis plus rien pour cette phase
            self._cles_closes.add(self._cle)
            self._cle, self._echeance = None, None
        return seuil


class SessionsPartie:
    """Identifiant de partie compatible avec le protocole actuel (qui n'en transporte pas) : une nouvelle partie est
    reconnue quand le numéro de tour recule, ou après une fin de partie. Suffit à séparer deux parties successives
    sur un même poste sans modifier le protocole."""

    def __init__(self) -> None:
        self.numero = 0
        self._dernier_tour: int | None = None
        self._terminee = False

    def observer(self, tour: int, termine: bool) -> int:
        if self._dernier_tour is not None and (tour < self._dernier_tour or (self._terminee and not termine)):
            self.numero += 1
        self._dernier_tour, self._terminee = tour, bool(termine)
        return self.numero
