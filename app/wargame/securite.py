"""Sécurité et maîtrise des données — Cahier des Charges § 20.

- Séparation des rôles et droits d'accès : `ROLES` / `PERMISSIONS` (table RBAC, prête pour une future
  intégration IAM/RBAC — § 20, § 33) ; `peut(role, permission)`.
- Authentification des interfaces administratives (arbitrage) : `GestionnaireAcces`. Le mot de passe
  n'est jamais stocké en clair : empreinte PBKDF2-HMAC-SHA256 salée (200 000 itérations), comparaison à
  temps constant, verrouillage temporaire après 5 échecs.
- Journalisation des actions sensibles : `JournalAudit` (fichier JSON Lines horodaté, ajout seul).
- Protection des données de scénario : `empreinte_fichier` (SHA-256) consignée au chargement.
- Fonctionnement hors réseau opérationnel, sans dépendance à des données classifiées (aucun appel externe).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROLES = ("arbitre", "bleu", "rouge")
PERMISSIONS: dict[str, frozenset] = {
    "arbitre": frozenset({"voir_etat_reel", "voir_etat_percu", "modifier_etat", "declencher_evenement",
                          "changer_posture_roe", "parametrer_scenario", "donner_ordres", "valider_decision",
                          "exporter_rapport", "administrer_securite"}),
    "bleu": frozenset({"voir_etat_percu", "donner_ordres", "valider_decision", "exporter_rapport"}),
    "rouge": frozenset({"voir_etat_percu", "donner_ordres", "valider_decision", "exporter_rapport"}),
}
ACTIONS_SENSIBLES = ("modifier_etat", "declencher_evenement", "voir_etat_reel", "administrer_securite")

ITERATIONS = 200_000
LONGUEUR_MIN = 8
ECHECS_MAX = 5
BLOCAGE_S = 60.0


def peut(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def empreinte_mot_de_passe(mot_de_passe: str, sel: bytes, iterations: int = ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode("utf-8"), sel, iterations).hex()


def empreinte_fichier(chemin: Path | str) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(65536), b""):
            h.update(bloc)
    return h.hexdigest()


class AccesRefuse(PermissionError):
    pass


class GestionnaireAcces:
    """Mot de passe de l'arbitre et session d'arbitrage déverrouillée.

    Tant qu'aucun mot de passe n'est défini (`configure` faux), la protection est inactive : c'est le
    mode « poste unique de démonstration », signalé à l'utilisateur et consigné dans le journal d'audit."""

    def __init__(self, chemin: Path | str, horloge=time.monotonic):
        self.chemin = Path(chemin)
        self.horloge = horloge
        self.deverrouille = False
        self._echecs = 0
        self._bloque_jusqua = 0.0

    @property
    def configure(self) -> bool:
        return self.chemin.exists()

    def _lire(self) -> dict:
        return json.loads(self.chemin.read_text(encoding="utf-8"))

    def definir_mot_de_passe(self, nouveau: str, actuel: str | None = None) -> None:
        if len(nouveau) < LONGUEUR_MIN:
            raise ValueError(f"Le mot de passe doit comporter au moins {LONGUEUR_MIN} caractères.")
        if self.configure and not self.verifier(actuel or ""):
            raise AccesRefuse("Mot de passe actuel incorrect.")
        sel = os.urandom(16)
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.chemin.write_text(json.dumps({"version": 1, "algorithme": "pbkdf2_sha256", "iterations": ITERATIONS,
                                           "sel": sel.hex(), "empreinte": empreinte_mot_de_passe(nouveau, sel)},
                                          indent=1), encoding="utf-8")
        self.deverrouille = True

    def bloque(self) -> float:
        """Secondes de blocage restantes après trop d'échecs (0 si non bloqué)."""
        return max(0.0, self._bloque_jusqua - self.horloge())

    def verifier(self, mot_de_passe: str) -> bool:
        if not self.configure:
            return False
        d = self._lire()
        calc = empreinte_mot_de_passe(mot_de_passe, bytes.fromhex(d["sel"]), int(d["iterations"]))
        return hmac.compare_digest(calc, d["empreinte"])

    def deverrouiller(self, mot_de_passe: str) -> bool:
        if self.bloque() > 0:
            return False
        if self.verifier(mot_de_passe):
            self.deverrouille, self._echecs = True, 0
            return True
        self._echecs += 1
        if self._echecs >= ECHECS_MAX:
            self._bloque_jusqua, self._echecs = self.horloge() + BLOCAGE_S, 0
        return False

    def verrouiller(self) -> None:
        self.deverrouille = False

    def autorise(self) -> bool:
        """Vrai si l'action d'arbitrage peut s'exécuter sans nouvelle authentification."""
        return (not self.configure) or self.deverrouille


class JournalAudit:
    """Journal d'audit des actions sensibles (JSON Lines, ajout seul)."""

    def __init__(self, chemin: Path | str):
        self.chemin = Path(chemin)

    def consigner(self, role: str, action: str, resultat: str, **details) -> dict:
        entree = {"horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"), "role": role,
                  "action": action, "resultat": resultat, **details}
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        with open(self.chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(entree, ensure_ascii=False) + "\n")
        return entree

    def lire(self) -> list[dict]:
        if not self.chemin.exists():
            return []
        return [json.loads(l) for l in self.chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


COMPTES_DEFAUT: dict[str, tuple[str, str, str]] = {
    "arbitre": ("arbitre", "Arbitre", "Arbitre@2026"),
    "joueur1": ("joueur",  "Joueur 1", "Joueur1@2026"),
    "joueur2": ("joueur",  "Joueur 2", "Joueur2@2026"),
}


class GestionnaireComptes:
    """Authentification sur les 3 comptes pré-existants (aucune inscription libre)."""

    def __init__(self, chemin: Path | str):
        self.chemin = Path(chemin)
        if not self.chemin.exists():
            self._initialiser_defaut()
        else:
            self._assurer_comptes_defaut()

    def _creer_entree(self, role: str, nom: str, mdp: str) -> dict:
        sel = os.urandom(16)
        return {
            "role": role,
            "nom": nom,
            "iterations": ITERATIONS,
            "sel": sel.hex(),
            "empreinte": empreinte_mot_de_passe(mdp, sel, ITERATIONS),
        }

    def _initialiser_defaut(self) -> None:
        comptes = {ident: self._creer_entree(role, nom, mdp)
                   for ident, (role, nom, mdp) in COMPTES_DEFAUT.items()}
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.chemin.write_text(json.dumps({"version": 1, "comptes": comptes}, indent=2, ensure_ascii=False),
                               encoding="utf-8")

    def _assurer_comptes_defaut(self) -> None:
        try:
            data = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._initialiser_defaut()
            return
        comptes = data.get("comptes", {})
        modifie = False
        for ident, (role, nom, mdp) in COMPTES_DEFAUT.items():
            if ident not in comptes:
                comptes[ident] = self._creer_entree(role, nom, mdp)
                modifie = True
        if modifie:
            data["comptes"] = comptes
            self.chemin.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _lire(self) -> dict:
        return json.loads(self.chemin.read_text(encoding="utf-8")).get("comptes", {})

    def verifier(self, identifiant: str, mot_de_passe: str) -> dict | None:
        """Retourne les métadonnées du compte (`identifiant`, `role`, `nom`) si valide, sinon None."""
        cle = (identifiant or "").strip().lower()
        c = self._lire().get(cle)
        if not c:
            return None
        calc = empreinte_mot_de_passe(mot_de_passe or "", bytes.fromhex(c["sel"]), int(c["iterations"]))
        if not hmac.compare_digest(calc, c["empreinte"]):
            return None
        return {"identifiant": cle, "role": c["role"], "nom": c.get("nom", cle)}
