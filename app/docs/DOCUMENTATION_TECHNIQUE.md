# Documentation technique — Al Qarar

## 1. Architecture

« Autonomous First — CommandView Ready » (CdC § 16) : application autonome Python / PySide6, moteur sans
dépendance à l'interface, échanges réseau JSON (TCP) préfigurant une intégration REST/WebSocket.

```
wargame/
├── sig/       carte hexagonale : pipeline SIG (MNT, pente, eau, routes, occupation du sol), grille, lecture
├── moteur/    simulation — aucune dépendance Qt, entièrement testé
├── reseau/    serveur arbitre / clients Bleu-Rouge (états perçus uniquement)
├── ui/        IHM PySide6 (poste de commandement C4ISR)
├── securite.py  RBAC, authentification arbitre, audit, intégrité
└── config.py
scenarios/     scénarios JSON, catalogue des matériels sourcé
scripts/       outils reproductibles (construction de la frontière réelle)
tests/         pytest (unitaires + intégration IHM hors écran)
```

### Modules du moteur

| Module | Rôle | CdC |
|---|---|---|
| `partie.py` | Tours, phases, ordres, mouvement, capteurs, combat, événements, historique | § 7 |
| `deplacement.py` | Graphe, A*, A* sensible au risque, carte de menace | § 7 |
| `visibilite.py` | Ligne de vue, capteurs, état perçu, observations (source, confiance) | § 6 |
| `combat.py` | VPC, rapport de forces, résolution | § 7 |
| `unites.py` | Unités (bataillon), mobilité, sous-systèmes, capacités | § 5.3 |
| `materiels.py` | Catalogue des matériels réels sourcés → capacités moteur | § 5.4 |
| `orbat.py` | Ordre de bataille, indicateurs agrégés | § 5.3, § 10 |
| `roe.py` | Règles d'engagement, LAD (frontière réelle), IFF | § 5.3 « règles applicables » |
| `aide_decision.py` | Options Alpha/Bravo (AHP), prédiction de combat | § 9 |
| `decisions.py` | Modèle de décision, résultat observé | § 9 |
| `bilan.py` | Indicateurs de débriefing, CDA paramétrable | § 9.1, § 10 |
| `synthese.py` | Tableau de bord (brouillard respecté) | § 10, § 12 |
| `temps.py` | Horloge configurable, délai de décision | § 8 |
| `evenements.py` | Événements planifiés / conditionnels / manuels | § 8, § 15 |
| `pedagogie.py` | Objectifs pédagogiques mesurés, analyse des écarts | § 14, § 15 |
| `journal.py` | Journal structuré, export JSON | § 13 |
| `rapport_rex.py` | Rapport de session HTML | § 14 |

## 2. Données

### Scénario (`scenarios/*.json`)

| Bloc | Contenu | CdC |
|---|---|---|
| `units` | `hexId`, `side`, `typeKey`, `name`, `materiel` | § 15 |
| `objectives` | objectifs terrain (valeur, camp, tenue) | § 15 |
| `doctrine` | camp soumis aux ROE, posture, LAD (`territoire`, `ligne`, `source`) | § 15 « règles » |
| `orbat` | arbre des formations (`source` ou `hypothese`) | § 5.3 |
| `temps` | `minutes_par_tour`, `heure_debut`, `delai_decision_s`, `expiration` | § 8 |
| `evenements` | `declencheur` (`tour`, `lad_franchie_par`, `unite_detruite`, `objectif_tenu_par`, `manuel`), `effets` | § 8, § 15 |
| `objectifs_pedagogiques` | `indicateur`, `comparateur`, `seuil`, `statut` | § 15 |
| `cda` | `poids`, `saturations` | § 9.1 |

### Journal (`TypeEvt`, CdC § 13)

`ORDRE`, `MOUVEMENT`, `DETECTION` (source, confiance, précision), `ENGAGEMENT`, `PERTE`, `SYSTEME`,
`DECISION` (situation perçue, informations, options, choix, heures), `EVENEMENT` (déclenchement, cause).

### Catalogue des matériels

`scenarios/catalogue_materiels.json` : valeurs publiques (vitesse, autonomie, portées, endurance, brouillage,
mobilité) ; chaque champ renseigné est rattaché à une source (URL) — vérifié par `tests/test_materiels.py`.
Conversions documentées dans `wargame/moteur/materiels.py` (pas de grille 5 km, tour de 30 min).

## 3. Formules

- **Rapport de forces** : R = VPC_att / (VPC_déf × bonus_terrain) ; P(succès) = clamp(50·R, 5, 95) %.
- **Options de déplacement** : A* (α = 0) et A* sensible au risque (α = 2,5) ; score AHP (sécurité, rapidité,
  économie ; ratio de cohérence de Saaty < 0,10).
- **CDA (§ 9.1)** : 100 · Σ wᵢ·cᵢ sur événements simultanés, volume d'informations, incertitude, nombre d'options,
  contrainte temporelle — poids et saturations paramétrables.
- **IFF** : contact précis 95 %, imprécis 70 %, −10 % par tour d'ancienneté ; ROE 2 exige ≥ 80 %.
- **Confiance d'observation** : probabilité de détection du meilleur capteur (§ 6).
- **Mobilité relative** : PM effectifs / PM nominaux ; **capacité d'observation** : cellules vues / zone (§ 10).

## 4. Sécurité (CdC § 20)

- RBAC : `wargame/securite.py` (`ROLES`, `PERMISSIONS`, `peut`) — Bleu/Rouge sans accès à l'état réel ni à l'arbitrage.
- Mot de passe arbitre : PBKDF2-HMAC-SHA256, sel 16 octets, 200 000 itérations, comparaison à temps constant,
  blocage 60 s après 5 échecs ; fichier `config/securite.json` (non versionné).
- Audit : `output/audit_arbitre.jsonl` (horodatage UTC, rôle, action, résultat).
- Intégrité : empreinte SHA-256 du scénario consignée au chargement et reprise dans le REX.
- Comptes du lobby (`GestionnaireComptes`) : aucun mot de passe dans le code ; mot de passe défini sur le poste
  Arbitre (premier lancement, bouton 🔑 pour les joueurs) ; un fichier antérieur est migré (sauvegarde
  `comptes.json.avant_v2`) et chaque compte doit être redéfini ; verrouillage 60 s après 5 échecs, par compte et
  par IP ; journal `config/audit_securite.jsonl` sans secret.
- Connexions (`reseau/serveur.py`) : mode lobby entièrement authentifié ; `hello` sans authentification réservé
  à la boucle locale (mode historique) ; jeton de session par connexion, renouvelé à chaque reprise, révoqué si
  le même compte se reconnecte, expiré après 15 min d'inactivité ou 12 h ; chaque message est vérifié contre la
  session et la connexion courantes (une connexion remplacée ou révoquée ne peut plus ordonner).
- Web (`reseau/web_joueur.py`) : jeton dans l'en-tête `X-Session` (jamais dans l'URL), `sessionStorage` côté
  navigateur, reprise après actualisation (`/api/resume`), entrées validées (types, bornes, taille), erreurs
  génériques.
- Réseau et brouillard : le serveur n'envoie à chaque camp que son état perçu ; un camp ne peut ordonner qu'à ses
  unités. Les unités adverses sont des pistes pseudonymes (HMAC, sel propre à la partie), type révélé seulement si
  la piste est précise. Le journal a une visibilité (`public`, `blue`, `red`, `arbitre`) et un texte propre au camp
  (`journal.visible_par`, `journal.texte_pour`) ; les refus ROE envoyés aux joueurs n'utilisent que l'état perçu
  (`EvaluationROE.message_joueur`).
- Menace perçue (`moteur/menace.py`) : même calcul en solo (vue filtrée) et sur les postes réseau, à partir des
  seules pistes (position estimée, type si identifié, précision, confiance).
- Chiffrement (Q8, `reseau/tls.py`) : TCP 8765 en TLS, page web des joueurs en HTTPS (8443) ; TLS ≥ 1.2,
  validation obligatoire du certificat côté client (`CERT_REQUIRED`, vérification du nom d'hôte). Autorité de
  certification locale EC P-256 créée par l'Arbitre dans `config/tls/` (hors dépôt) ; certificat serveur
  régénéré si l'IP change ou à moins de 30 jours de l'expiration. Le serveur HTTP 8080 (`ServeurAmorce`) ne
  sert que le certificat public et son empreinte SHA-256, à vérifier hors bande. Voir `GUIDE_RESEAU_3_PC.md`.
- Validation stricte des ordres reçus (`protocole.dict_vers_ordre`, `Partie.donner_ordre`) : sous-système visé
  limité à `chenilles` / `armement` / `optique`, ordre non objet refusé.
- ROE à l'ordre (`roe._cible_percue`) : la cible d'un ordre est la piste du camp sur la cellule visée ; statut,
  IFF, LAD et légitime défense en découlent, sans lecture de la position réelle de l'adversaire.
- Fonctionnement hors réseau ; aucune donnée classifiée.

## 5. Reproductibilité et qualité (CdC § 24)

- Simulation déterministe à graine fixe (`Partie.graine`) : mêmes paramètres → mêmes transitions.
- Géographie du scénario : `python scripts/construire_bouclier_frontiere.py`.
- Tests : `python -m pytest` depuis la racine (`pytest.ini`) ou depuis `app/` (`app/pytest.ini`) — moteur,
  scénarios, réseau, sécurité, IHM hors écran `QT_QPA_PLATFORM=offscreen`. `app/scripts/test_bout_en_bout.py`
  est un script à exécution directe (écran réel), jamais collecté par pytest.
- Intégration continue : `.github/workflows/tests.yml`.

## 6. Matrice de conformité au cahier des charges

| § | Exigence | Réalisation |
|---|---|---|
| 5.1–5.2 | SIG, MNT, grille hexagonale | `sig/pipeline.py`, carte 1 275 cellules (pas 5 km) |
| 5.3–5.4 | Unités, organisation, équipements abstraits | `unites.py`, `orbat.py`, `materiels.py` |
| 6 | État réel / perçu, observations (position estimée, précision, confiance, horodatage, source) | `visibilite.py` |
| 7 | Moteur, rejeu reproductible | `partie.py`, historique, graine |
| 8 | Horloge, pas-à-pas / accéléré, événements, délais | `temps.py`, `evenements.py`, IHM |
| 9, 9.1 | Modèle de décision, CDA | `decisions.py`, `bilan.py` |
| 10 | Potentiel, disponibilité, observation, mobilité, rapport de forces, évolution | `synthese.py`, `bilan.py` |
| 11 | Rôles Bleu / Rouge / Arbitre | vues, réseau, `securite.py` |
| 12 | COP : carte, symboles, alertes, chronologie, vue arbitre | IHM C4ISR |
| 13 | Journal structuré | `journal.py` |
| 14 | Rejeu (lecture, vitesse, réel/perçu), débriefing, écarts, rapport | rejeu, `pedagogie.py`, `rapport_rex.py` |
| 15 | Scénario complet | `bouclier_anp2025.json` |
| 20 | Sécurité | `securite.py` |
| 21 | Fonctionnalités minimales | toutes couvertes |
| 24 | Qualité : versionné, documenté, testé | git, docs, pytest, CI |

Écart assumé : § 16 indique C++/React/PostGIS « à titre indicatif » ; le prototype est en Python/PySide6
(choix confirmé au titre du § 17 : maintenabilité, rapidité de développement, écosystème SIG GeoPandas/GDAL).
Choix assumé : matériels réels de l'ANP et règles d'engagement (le moteur reste fondé sur des capacités abstraites).
