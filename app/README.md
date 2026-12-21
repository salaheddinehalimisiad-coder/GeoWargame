# Al Qarar (القرار) — Wargame géospatial d'aide à la décision (Python)

PFE EMP / CNEST, option SIAD — encadrement Dr AMARA Yacine, Dr KHEMIS Salim.

- **Démarrage rapide** : `lancer_solo.bat` (scénario `scenarios/bouclier_anp2025.json`).
- **Guide utilisateur** : [docs/GUIDE_UTILISATEUR.md](docs/GUIDE_UTILISATEUR.md)
- **Documentation technique et conformité au cahier des charges** : [docs/DOCUMENTATION_TECHNIQUE.md](docs/DOCUMENTATION_TECHNIQUE.md)
- **Historique des évolutions** : [docs/CHANGELOG_SIAD.md](docs/CHANGELOG_SIAD.md)

Réécriture Python de WarGameQt (C++/Qt). Même grille (1 275 cellules, mêmes identifiants, objectif 1742),
mêmes données, architecture découpée en modules testés.

## Installation (Windows)
```
pip install -r requirements.txt
```
PySide6 6.12 plante avec Python 3.10 : la version est bornée à < 6.12.

## 1. Construire la carte (une fois, plusieurs minutes)
```
python -m wargame.sig.pipeline            # toutes les étapes
python -m wargame.sig.pipeline raster     # une seule étape (cache dans output/cache)
```
Lit `..\data` (MNT, pente, eau, routes, occupation du sol, hydrographie) et écrit `output\carte_wargame.gpkg`
(couches `hex`, `edges`, `flows`, en UTM 30N) et `output\journal_pipeline.json`.

## 2. Lancer l'application
```
python main.py --scenario scenarios/bouclier_anp2025.json      # mode solo (--scenario sans --role)
python main.py                                                   # page de connexion (multi-postes)
```
Multi-postes : voir [docs/GUIDE_RESEAU_3_PC.md](docs/GUIDE_RESEAU_3_PC.md) (comptes et mots de passe obligatoires).
- Thème (barre d'outils) : altitude, pente, coût, couvert, eau, prominence, terrain.
- Clic sur une cellule : sa fiche d'attributs.
- Artillerie : Ctrl+clic droit sur un contact connu, à portée (6 cellules), sans ligne de vue.
- Panneau « Rejeu et débriefing » : curseur sur les instantanés, indicateurs par camp, export du journal.
- Panneau « Conduite de la partie » : vue Arbitre / Bleu / Rouge (brouillard), choix d'une unité
  (zone atteignable en cyan), clic droit = ordre de mouvement (itinéraire A* en or), Ctrl+clic droit = attaque,
  bouton de phase, journal.

## Tests
```
python -m pytest
```

## Organisation
| Module | Rôle | Repris de (C++) |
|---|---|---|
| `wargame/sig/hexgrid.py` | Géométrie axiale, identifiants | `HexItem`, script de génération |
| `wargame/sig/pipeline.py` | Chaîne SIG, statistiques zonales, graphe | `build_full_wargame_map.py`, `GpkgLoader` |
| `wargame/sig/carte.py` | Lecture de la carte | `openDataset` |
| `wargame/moteur/unites.py` | Unités, mobilité, coût par type | `HexAttributesHelper::getMoveCost` |
| `wargame/moteur/deplacement.py` | A*, portée | `PathFinder` |
| `wargame/moteur/visibilite.py` | Ligne de vue, détection, état perçu | `hasLineOfSight`, `FogOfWar`, capteurs |
| `wargame/moteur/combat.py` | VPC, rapport de forces | `resolveCombat` |
| `wargame/moteur/partie.py` | Tours, phases, ordres | `GameController`, `resolveTurn` |
| `wargame/moteur/journal.py` | Journal, export JSON | `addCombatLog`, replay |
| `wargame/ui/*` | Interface PySide6 | `MainWindow` |

## Corrections et Améliorations par rapport à WarGameQt
- Hexagones enregistrés en vraies coordonnées UTM (l'ancien fichier contenait des coordonnées d'écran étiquetées EPSG:32630).
- Altitude et pente calculées sur tous les pixels de la cellule (et non sur 7 points).
- Occupation du sol en parts de surface (et non au seul point central).
- Nord en haut (l'ancienne carte était inversée verticalement).
- **Intégrité Tactique & Logistique (Novembre 2026)** :
  - Portée d'engagement direct réaliste (chars 3 hex, défenses 4 hex, etc.) avec vérification stricte de la ligne de vue.
  - Masque vertical d'obstruction (couvert végétal +12m, urbain +8m) dans le calcul 3D de la ligne de vue.
  - Blocage strict des tirs lorsque les munitions sont épuisées.
  - Immobilisation réelle en cas de panne sèche de carburant (`Carburant <= 0`).
  - Consommation de carburant calculée selon la pente du relief et le réseau routier.
  - Interdiction de l'empilement/superposition d'unités alliées sur la même cellule.
  - Ravitaillement logistique automatique par les unités de soutien (`supply`) à portée tactique (Mun, Carb, recharge UAV).
  - Brouillard de guerre (FOW) persistant à 3 états : visible (1.0), récemment exploré (0.65), inconnu (0.2).
  - Évolution dynamique de la morale : malus sur terrain marécageux et forte pente, bonus (+5) pour les vainqueurs, malus (-10) pour les vaincus.
  - Aide à la décision tactique : proposition simultanée de 3 routes (Rapide / Équilibré / Sécurisé via A* Risk-Aware) et affichage de la portée de tir.
  - Planificateur IA intelligent : respecte les contraintes de carburant et utilise A* Risk-Aware pour contourner les menaces ennemies.
  - Guerre électronique (EW) : bulle de brouillage actif réduisant de moitié la portée et la précision des capteurs adverses.
  - Endurance opérationnelle des drones (UAV) : batterie/autonomie décomptée par tour en vol, rechargée par la logistique.
  - Outils d'arbitre & Bac à sable : neutralisation, réapprovisionnement, repositionnement forcé d'unités et enregistrement direct du scénario (JSON).
  - Suite de tests : 77 tests automatisés validés à 100 %.

## Prochains chantiers
- Rendu 3D complet sous Qt3D ou PyVista (actuellement rendu 2.5D biseauté).
- Radar à balayage conique orientable et endurance dynamique des drones.
- Bilinguisme natif avec orientation RTL pour la langue arabe.
