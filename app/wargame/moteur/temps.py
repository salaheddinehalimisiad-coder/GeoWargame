"""Gestion du temps — Cahier des Charges § 8 : horloge configurable, délais de décision configurables,
échéances et contraintes temporelles.

Le scénario peut fournir un bloc `temps` :

    {"minutes_par_tour": 30, "heure_debut": "06:00",
     "delai_decision_s": 180, "expiration": "alerte"}      # ou "validation_auto"

- `heure_debut` : heure simulée du premier tour ;
- `delai_decision_s` : temps réel (secondes) laissé au décideur pendant la phase d'ordres ;
- `expiration` : « alerte » (le dépassement est signalé et journalisé) ou « validation_auto » (les
  ordres donnés sont validés et le tour se poursuit — contrainte temporelle stricte).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

EXPIRATIONS = ("alerte", "validation_auto")


def minutes_depuis_hhmm(texte: str | None) -> int:
    if not texte:
        return 0
    h, _, m = str(texte).partition(":")
    return int(h) * 60 + int(m or 0)


@dataclass
class ParametresTemps:
    minutes_par_tour: int = 30
    heure_debut_min: int = 0
    delai_decision_s: float | None = None
    expiration: str = "alerte"

    @classmethod
    def depuis_dict(cls, d: dict | None) -> "ParametresTemps":
        d = d or {}
        exp = d.get("expiration", "alerte")
        if exp not in EXPIRATIONS:
            raise ValueError(f"expiration doit valoir {EXPIRATIONS}")
        delai = d.get("delai_decision_s")
        return cls(int(d.get("minutes_par_tour", 30)), minutes_depuis_hhmm(d.get("heure_debut")),
                   float(delai) if delai else None, exp)


@dataclass
class MinuteurDecision:
    """Compte à rebours du délai de décision (temps réel). `horloge` est injectable pour les tests."""
    delai_s: float | None
    horloge: callable = field(default=time.monotonic)
    _debut: float | None = None
    _signale: bool = False

    @property
    def actif(self) -> bool:
        return self.delai_s is not None and self._debut is not None

    def demarrer(self) -> None:
        if self.delai_s is not None:
            self._debut = self.horloge()
            self._signale = False

    def arreter(self) -> None:
        self._debut = None

    def restant(self) -> float | None:
        if not self.actif:
            return None
        return max(0.0, self.delai_s - (self.horloge() - self._debut))

    def expire(self) -> bool:
        r = self.restant()
        return r is not None and r <= 0

    def premiere_expiration(self) -> bool:
        """Vrai une seule fois, au moment où le délai est dépassé."""
        if self.expire() and not self._signale:
            self._signale = True
            return True
        return False

    @staticmethod
    def format(restant: float | None) -> str:
        if restant is None:
            return ""
        s = int(round(restant))
        return f"{s // 60:02d}:{s % 60:02d}"
