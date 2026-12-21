"""Catalogue sonore unique de GeoWargame : annonces vocales (FRANÇAIS uniquement), alarme du chronomètre de
décision, priorités et résolution des fichiers (aucune lecture audio ici : module de données, testable sans
périphérique).

Provenance et remplacement des voix — ordre de recherche d'un fichier de voix :
  1. `assets/voix/fr/humain/<fichier>.wav`     enregistrement HUMAIN (à fournir ; prioritaire dès qu'il existe) ;
  2. `assets/voix/fr/provisoire/<fichier>.wav` SYNTHÈSE PROVISOIRE générée localement (scripts/generer_voix.py),
                                               exclue du dépôt : droits de redistribution NON établis ;
  3. rien : l'annonce est silencieuse (l'application fonctionne normalement).
Il n'existe AUCUN autre emplacement de voix : les anciennes annonces en arabe ont été retirées du projet, et aucun
chemin de repli ne peut en charger. Aucune ressource réseau n'est utilisée à l'exécution.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"
VOIX_HUMAINES = ASSETS / "voix" / "fr" / "humain"
VOIX_PROVISOIRES = ASSETS / "voix" / "fr" / "provisoire"
SONS_CHRONO = ASSETS / "sfx" / "chrono"

# Priorités (0 = la plus haute) : alerte critique / expiration du chrono > événement tactique majeur >
# transmission et résolution > briefing et informations ordinaires.
CRITIQUE, MAJEUR, TRANSMISSION, INFORMATION = 0, 1, 2, 3

# Registres vocaux
RADIO = "radio opérationnelle"
BRIEFING = "briefing du centre de commandement"
EVENEMENT = "annonce événementielle"

_PROVISOIRE = ("provisoire : synthèse vocale générée localement (voir scripts/generer_voix.py) ; à remplacer par un "
               "enregistrement humain")
_LICENCE_PROVISOIRE = "droits de redistribution NON établis — fichier exclu du dépôt, ne pas distribuer"


@dataclass(frozen=True)
class Annonce:
    cle: str
    texte: str
    contexte: str
    registre: str
    langue: str
    priorite: int
    provenance: str
    licence: str


def _a(cle: str, texte: str, contexte: str, registre: str, priorite: int) -> Annonce:
    return Annonce(cle, texte, contexte, registre, "fr-FR", priorite, _PROVISOIRE, _LICENCE_PROVISOIRE)


# ---------------------------------------------------------------- voix françaises (toutes provisoires)
ANNONCES_FR: dict[str, Annonce] = {a.cle: a for a in (
    # lot 1 (validé à l'écoute)
    _a("ordres_transmis", "Ordres transmis.", "Poste joueur : TRANSMETTRE MES ORDRES ; solo : validation des ordres "
       "de la phase d'ordres", RADIO, TRANSMISSION),
    _a("resolution_terminee", "Résolution terminée. Mise à jour de la situation opérationnelle.",
       "Nouveau tour après la résolution WEGO (événement « Tour N » visible du camp)", BRIEFING, TRANSMISSION),
    # lot 2 : annonces d'événements du journal (remplacent les anciennes annonces arabes)
    _a("ordre_mouvement", "Bien reçu. L'unité fait mouvement.", "Ordre de mouvement du camp", RADIO, TRANSMISSION),
    _a("ordre_attaque", "Bien reçu. Ouverture du feu sur l'objectif.", "Ordre de tir du camp", RADIO, TRANSMISSION),
    _a("ordre_veille", "Bien reçu. Unité en surveillance.", "Ordre de veille (overwatch) du camp", RADIO,
       TRANSMISSION),
    _a("contact", "Nouveau contact détecté.", "Nouvelle détection par les capteurs du camp", RADIO, MAJEUR),
    _a("engagement", "Engagement en cours.", "Engagement de combat impliquant le camp", RADIO, MAJEUR),
    _a("cible_detruite", "Objectif neutralisé.", "Unité adverse détruite (événement visible du camp)", RADIO, MAJEUR),
    _a("perte_amie", "Situation critique. Unité amie perdue.", "Unité du camp détruite", EVENEMENT, MAJEUR),
    _a("ravitaillement", "Ravitaillement effectué. Unité opérationnelle.", "Ravitaillement d'une unité du camp",
       RADIO, TRANSMISSION),
    _a("objectif_tenu", "Objectif sous contrôle.", "Objectif du scénario tenu par le camp", RADIO, TRANSMISSION),
    _a("roe_refus", "Tir refusé. Respectez les règles d'engagement.", "Ordre de tir refusé par les ROE", BRIEFING,
       MAJEUR),
    _a("roe_alerte", "Alerte opérationnelle. Autorisation du commandement requise.",
       "Alerte ROE 2 : confirmation du Commandement de Région Militaire requise", BRIEFING, MAJEUR),
    _a("roe_autorise", "Autorisation accordée. Exécutez le tir.", "Tir autorisé par le Commandement", BRIEFING,
       TRANSMISSION),
    _a("delai_depasse", "Délai de décision écoulé.", "Expiration du délai de décision du camp", BRIEFING, MAJEUR),
    _a("fin_mission", "L'opération est terminée.", "Fin de partie", EVENEMENT, MAJEUR),
)}

# Clé d'événement -> fichier de l'annonce (l'événement « Tour N » annonce la fin de la résolution)
FICHIERS_ANNONCE = {"nouveau_tour": "resolution_terminee"}

# ---------------------------------------------------------------- alarme du chronomètre de décision
# Seuils en secondes restantes (configuration centralisée). L'alarme originale est une création du projet
# (scripts/generer_sons.py) ; voir assets/LICENCES_AUDIO.md pour le son installé localement.
SEUILS_CHRONO: tuple[int, ...] = (30, 15, 10, 5, 0)
FICHIERS_CHRONO = {30: "chrono_30.wav", 15: "chrono_15.wav", 10: "chrono_10.wav", 5: "chrono_05.wav",
                   0: "chrono_00.wav"}
PRIORITE_CHRONO = {30: MAJEUR, 15: MAJEUR, 10: MAJEUR, 5: CRITIQUE, 0: CRITIQUE}
PROVENANCE_CHRONO = ("création originale du projet GeoWargame, synthèse procédurale (scripts/generer_sons.py) ; "
                     "inspirée de l'esthétique des comptes à rebours de jeux vidéo, sans reprise d'aucun son existant")
LICENCE_CHRONO = "œuvre originale du projet (même licence que le code de GeoWargame)"


def nom_fichier_voix(cle: str) -> str:
    return FICHIERS_ANNONCE.get(cle, cle)


def chemin_voix(cle: str) -> Path | None:
    """Fichier à jouer pour l'annonce `cle` : enregistrement humain > synthèse française provisoire > aucun."""
    nom = nom_fichier_voix(cle)
    for dossier in (VOIX_HUMAINES, VOIX_PROVISOIRES):
        f = dossier / f"{nom}.wav"
        if f.exists():
            return f
    return None


def origine_voix(cle: str) -> str:
    """« humain », « provisoire (synthèse) » ou « absent » — jamais « humain » pour une synthèse."""
    f = chemin_voix(cle)
    if f is None:
        return "absent"
    return "humain" if f.parent == VOIX_HUMAINES else "provisoire (synthèse)"


def chrono_original() -> Path:
    return SONS_CHRONO / "chrono_30_original.wav"


def chemin_chrono(seuil: int) -> Path | None:
    nom = FICHIERS_CHRONO.get(seuil)
    f = SONS_CHRONO / nom if nom else None
    return f if f is not None and f.exists() else None
