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
import shutil
import threading
import time
from dataclasses import dataclass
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


# Comptes du lobby multi-postes (identité et rôle uniquement). AUCUN mot de passe n'est écrit dans le code :
# chaque mot de passe est défini sur le poste Arbitre au premier lancement (ou après migration d'un ancien
# fichier), puis seule son empreinte PBKDF2 salée est conservée dans `config/comptes.json` (non versionné).
COMPTES_INITIAUX: dict[str, tuple[str, str]] = {
    "arbitre": ("arbitre", "Arbitre"),
    "joueur1": ("joueur", "Joueur 1"),
    "joueur2": ("joueur", "Joueur 2"),
}
VERSION_COMPTES = 2
ALGORITHME = "pbkdf2_sha256"     # PBKDF2-HMAC-SHA256, `ITERATIONS` itérations, sel aléatoire de 16 octets par mot de passe
ETAT_A_DEFINIR = "a_definir"     # aucun mot de passe : connexion impossible tant que l'Arbitre ne l'a pas défini
ETAT_A_CHANGER = "a_changer"     # mot de passe initial ou hérité : changement obligatoire avant usage en réseau
ETAT_ACTIF = "actif"
RAISON_INVALIDE = "invalide"
RAISON_BLOQUE = "bloque"


@dataclass
class ResultatAuth:
    """Issue d'une authentification. `raison` : "ok", "invalide", "bloque", "a_definir" ou "a_changer"."""
    ok: bool
    raison: str
    compte: dict | None = None
    attente_s: float = 0.0

    @property
    def message(self) -> str:
        if self.ok:
            return ""
        if self.raison == RAISON_BLOQUE:
            return (f"Trop de tentatives : accès temporairement bloqué "
                    f"(réessayez dans {max(1, int(round(self.attente_s)))} s).")
        if self.raison == ETAT_A_DEFINIR:
            return "Compte non initialisé : l'Arbitre doit d'abord définir son mot de passe sur le poste Arbitre."
        if self.raison == ETAT_A_CHANGER:
            return ("Mot de passe initial à remplacer : l'Arbitre doit définir un nouveau mot de passe pour ce "
                    "compte sur le poste Arbitre.")
        return "Identifiant ou mot de passe incorrect."


class GestionnaireComptes:
    """Authentification sur les comptes pré-existants (aucune inscription libre).

    - Empreintes PBKDF2-HMAC-SHA256 salées, comparaison à temps constant ; un identifiant inconnu coûte le
      même calcul qu'un identifiant connu (pas d'oracle temporel sur l'existence des comptes).
    - Verrouillage temporaire de `BLOCAGE_S` secondes après `ECHECS_MAX` échecs consécutifs, compté
      séparément par compte ET par adresse IP (mêmes paramètres que `GestionnaireAcces`).
    - Journal de sécurité (`JournalAudit`) : tentative, résultat, compte, IP — jamais le mot de passe.
    - Migration : un fichier antérieur (version 1, créé avec des mots de passe initiaux publiés dans l'historique
      du dépôt) passe chaque compte à l'état « à changer » ; un poste distant ne peut plus l'utiliser.
    """

    def __init__(self, chemin: Path | str, journal: "JournalAudit | None" = None, horloge=time.monotonic):
        self.chemin = Path(chemin)
        self.journal = journal if journal is not None else JournalAudit(self.chemin.with_name("audit_securite.jsonl"))
        self.horloge = horloge
        self._verrou = threading.RLock()
        self._echecs: dict[str, int] = {}
        self._bloque_jusqua: dict[str, float] = {}
        self._sel_factice = os.urandom(16)
        if not self.chemin.exists():
            self._ecrire({ident: self._entree_vide(role, nom) for ident, (role, nom) in COMPTES_INITIAUX.items()})
        else:
            self._migrer()

    # ------------------------------------------------------------ stockage
    @staticmethod
    def _entree_vide(role: str, nom: str) -> dict:
        return {"role": role, "nom": nom, "algorithme": ALGORITHME, "iterations": ITERATIONS, "sel": None,
                "empreinte": None,
                "doit_changer": True}

    def _ecrire(self, comptes: dict) -> None:
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.chemin.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": VERSION_COMPTES, "comptes": comptes}, indent=2, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, self.chemin)

    def _lire(self) -> dict:
        return json.loads(self.chemin.read_text(encoding="utf-8")).get("comptes", {})

    def _migrer(self) -> None:
        try:
            data = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Fichier de comptes illisible ({self.chemin.name}) : corrigez-le ou restaurez une "
                             "sauvegarde — il n'est jamais écrasé automatiquement.") from exc
        comptes = data.get("comptes", {})
        modifie = data.get("version") != VERSION_COMPTES
        for c in comptes.values():
            if modifie or "doit_changer" not in c:
                c["doit_changer"] = True                 # ancien format : mots de passe initiaux publiés
                modifie = True
        for ident, (role, nom) in COMPTES_INITIAUX.items():
            if ident not in comptes:
                comptes[ident] = self._entree_vide(role, nom)
                modifie = True
        if modifie:
            sauvegarde = self.chemin.with_name(self.chemin.name + f".avant_v{VERSION_COMPTES}")
            if data.get("version") != VERSION_COMPTES and not sauvegarde.exists():
                shutil.copy2(self.chemin, sauvegarde)     # l'ancien fichier est conservé tel quel
            self._ecrire(comptes)
            self.journal.consigner("securite", "migration_comptes", "a_changer", comptes=sorted(comptes))

    # ------------------------------------------------------------ état et administration
    def etat(self, identifiant: str) -> str | None:
        c = self._lire().get((identifiant or "").strip().lower())
        if c is None:
            return None
        if not c.get("empreinte"):
            return ETAT_A_DEFINIR
        return ETAT_A_CHANGER if c.get("doit_changer") else ETAT_ACTIF

    def definir_mot_de_passe(self, identifiant: str, nouveau: str, par: str = "arbitre") -> None:
        """Définit le mot de passe d'un compte (action réservée au poste Arbitre)."""
        cle = (identifiant or "").strip().lower()
        with self._verrou:
            comptes = self._lire()
            if cle not in comptes:
                raise ValueError(f"Compte inconnu : {cle}")
            if len(nouveau or "") < LONGUEUR_MIN:
                raise ValueError(f"Le mot de passe doit comporter au moins {LONGUEUR_MIN} caractères.")
            if cle in nouveau.lower():
                raise ValueError("Le mot de passe ne doit pas contenir l'identifiant.")
            sel = os.urandom(16)
            comptes[cle].update({"algorithme": ALGORITHME, "iterations": ITERATIONS, "sel": sel.hex(),
                                 "empreinte": empreinte_mot_de_passe(nouveau, sel, ITERATIONS),
                                 "doit_changer": False})
            self._ecrire(comptes)
            self._echecs.pop("c:" + cle, None)
            self._bloque_jusqua.pop("c:" + cle, None)
        self.journal.consigner(par, "definir_mot_de_passe", "ok", identifiant=cle)

    # ------------------------------------------------------------ authentification
    def _correspond(self, c: dict | None, mot_de_passe: str) -> bool:
        if not c or not c.get("empreinte") or c.get("algorithme", ALGORITHME) != ALGORITHME:
            empreinte_mot_de_passe(mot_de_passe or "", self._sel_factice, ITERATIONS)   # coût constant
            return False
        calc = empreinte_mot_de_passe(mot_de_passe or "", bytes.fromhex(c["sel"]), int(c["iterations"]))
        return hmac.compare_digest(calc, c["empreinte"])

    def bloque(self, identifiant: str | None = None, ip: str | None = None) -> float:
        """Secondes de blocage restantes pour ce compte ou cette IP (0 si non bloqué)."""
        maintenant = self.horloge()
        cles = [k for k in (f"c:{(identifiant or '').strip().lower()}" if identifiant else None,
                            f"ip:{ip}" if ip else None) if k]
        return max([0.0] + [self._bloque_jusqua.get(k, 0.0) - maintenant for k in cles])

    def _echec(self, cles: list[str]) -> None:
        for k in cles:
            self._echecs[k] = self._echecs.get(k, 0) + 1
            if self._echecs[k] >= ECHECS_MAX:
                self._bloque_jusqua[k] = self.horloge() + BLOCAGE_S
                self._echecs[k] = 0

    def authentifier(self, identifiant: str, mot_de_passe: str, ip: str | None = None,
                     distant: bool = True) -> ResultatAuth:
        """Authentifie un compte. `distant=True` (poste joueur sur le réseau) refuse un compte dont le mot de
        passe n'a pas été défini ou doit être changé ; `distant=False` (poste Arbitre) l'accepte avec
        `compte["doit_changer"]` vrai pour imposer le changement immédiat."""
        cle = (identifiant or "").strip().lower()
        cles = [f"c:{cle}"] + ([f"ip:{ip}"] if ip else [])
        with self._verrou:
            attente = self.bloque(cle, ip)
            if attente > 0:
                self.journal.consigner("securite", "auth", RAISON_BLOQUE, identifiant=cle, ip=ip or "")
                return ResultatAuth(False, RAISON_BLOQUE, attente_s=attente)
            c = self._lire().get(cle)
            if c is not None and not c.get("empreinte"):
                self.journal.consigner("securite", "auth", ETAT_A_DEFINIR, identifiant=cle, ip=ip or "")
                return ResultatAuth(False, ETAT_A_DEFINIR)
            if not self._correspond(c, mot_de_passe):
                self._echec(cles)
                self.journal.consigner("securite", "auth", RAISON_INVALIDE, identifiant=cle, ip=ip or "")
                return ResultatAuth(False, RAISON_INVALIDE)
            for k in cles:
                self._echecs.pop(k, None)
            if distant and c.get("doit_changer"):
                self.journal.consigner("securite", "auth", ETAT_A_CHANGER, identifiant=cle, ip=ip or "")
                return ResultatAuth(False, ETAT_A_CHANGER)
            self.journal.consigner("securite", "auth", "ok", identifiant=cle, ip=ip or "")
            return ResultatAuth(True, "ok", {"identifiant": cle, "role": c["role"], "nom": c.get("nom", cle),
                                             "doit_changer": bool(c.get("doit_changer"))})

    def verifier(self, identifiant: str, mot_de_passe: str) -> dict | None:
        """Vérification locale des identifiants (compatibilité) : soumise au verrouillage, refuse un compte
        sans mot de passe ; ne fait PAS respecter l'obligation de changement (usage poste Arbitre)."""
        res = self.authentifier(identifiant, mot_de_passe, ip=None, distant=False)
        return res.compte if res.ok else None
