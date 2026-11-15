# Journal des modifications — SIAD, doctrine ANP et IHM C4ISR

## Doctrine opérationnelle ANP et règles d'engagement (ROE)

- **`wargame/moteur/roe.py`** (nouveau) : `PostureROE` (ROE 1 / 2 / 3), `LigneArretDefinie` (droite hexagonale
  `coord(axe) = valeur`, côté hostile `sens_hostile`), `confiance_iff`, `a_ouvert_le_feu`, `evaluer_roe`, `ViolationROE`.
  - Confiance IFF : contact précis 95 %, imprécis 70 %, −10 % par tour d'ancienneté ; seuil ROE 2 = 80 %.
  - Légitime défense : la cible a tiré sur nos forces au tour courant ou précédent (autorise la riposte en ROE 1 et 2).
- **`partie.py`** : `posture_roe` (défaut `ROE_2_RIPOSTE_GRADUEE`), `camp_roe` (camp soumis à la doctrine),
  `lad`, `Ordre.autorisation_commandement`, `changer_posture_roe()`. `donner_ordre` refuse les tirs non conformes
  (`ViolationROE`) et trace refus et dérogations au journal (visibles dans le REX).
  - Choix de conception : un scénario **sans bloc `doctrine`** n'impose aucune restriction au moteur (comportement
    historique, tests existants inchangés). L'IHM, elle, soumet toujours le camp Bleu (ANP) aux ROE.
  - L'IA et le serveur réseau ignorent un ordre refusé au lieu de planter.
- **`aide_decision.py`** : `evaluer_prediction_combat(..., partie=p)` ajoute `statut_roe`, `message_roe`,
  `posture_roe` et adapte la recommandation (« Déconseillé : risque de violation du cessez-le-feu / ROE 1 », etc.).
- **`scenarios/bouclier_anp2025.json`** (nouveau) : ordre de bataille ANP (T-90SA, BMP-2M Berezhok, BTR-80, PLZ-45,
  BM-30 Smerch, Pantsir-S1, CH-4B à 1500 m, Krasukha-4) face à une Force Hostile (FH) générique ; LAD `r = 19`
  passant par la cote 213 ; posture initiale ROE 2. Les lanceurs `.bat` utilisent désormais ce scénario.
- **IHM** : sélecteur « Posture ROE » dans la barre Situation ; calque LAD (pointillés or) sur la carte ;
  bandeau de conformité dans l'analyse pré-tir (vert / orange / rouge) ; en ROE 2, demande de confirmation
  au Commandement de Région Militaire avant de poser un tir bloqué.

## Panneau inférieur « style VS Code »

- **`wargame/ui/panneau_bas.py`** (nouveau) : en-tête à onglets JOURNAL / REJEU / DÉBRIEFING et contrôles
  — (réduire à 32 px, onglets seuls), □/❐ (agrandir à 60 % / restaurer 200 px), ✕ (masquer).
  `Ctrl+J` bascule l'affichage ; bouton « ⌸ Suivi (Ctrl+J) » dans la barre d'état.
- Console du journal colorée (délégué HTML) : horodatage gris monospace, tirs/pertes `#f87171`,
  détections/alertes `#fbbf24`, mouvements/ordres `#38bdf8`, ravitaillement/succès `#34d399`.
  Le texte brut reste accessible par `item.text()`.
- **`style.py`** : séparateurs `#1f2937` (bleus au survol), onglets VS Code (actif `#1e293b`/blanc/liseré
  `#3b82f6`, inactif `#0f172a`/`#94a3b8`).

## Refonte IHM « poste de commandement C4ISR »

- **En-tête** : emblème, titre BOUCLIER · SIAD, 6 espaces de travail (Alt+1…Alt+6) — Situation, Planification,
  Simulation, Décision, Analyse, Rapports —, statut de simulation, phase, heure de manœuvre et horloge réelle.
  Barre de commandement : vue, IA, rapport de force ANP/FH, posture ROE, validation des ordres.
- **Situation tactique (gauche)** : Forces en présence par catégorie d'armes (Blindés, Infanterie, Artillerie,
  Drones, Défense aérienne, Appui/GE/Soutien), potentiel restant, soutien logistique ; Alertes récentes horodatées.
- **Aide à la décision (droite)** : objectif stratégique et posture, options Alpha/Bravo, matrice multicritère
  (meilleure valeur en vert), encadré de recommandation, bouton « Valider la décision » (tracé au journal → REX).
- **Panneau bas** : onglet Tableau de bord (état des forces, courbe du potentiel de combat, contrôle des
  objectifs, pertes, tours restants, CDA, journal) ; frise chronologique cliquable dans le Rejeu.
- **Pages Analyse** (CDA(t), composantes, potentiel, indicateurs) et **Rapports** (REX HTML, JSON, chronologie
  des décisions, synthèse).
- **Carte** : recadrage automatique, boutons flottants (zoom, recentrer, calques), flèche du nord, échelle.
- **Brouillard de guerre** : en vue Bleu/Rouge, la force adverse n'est qu'estimée (contacts), sa composition,
  son état et sa courbe ne sont jamais affichés ; pertes adverses = destructions constatées.
- Module **`wargame/moteur/synthese.py`** (données du tableau de bord, testées) et **`wargame/ui/tableau_bord.py`**
  (graphiques et composants QPainter, sans dépendance externe).

## Mise en conformité avec le cahier des charges officiel

- **CDA (§ 9.1)** : formule refaite selon le cahier — événements simultanés, volume d'informations, incertitude,
  nombre d'options, contrainte temporelle ; poids et saturations paramétrables par scénario (bloc `cda`),
  formule documentée dans `bilan.py` et affichée dans le REX. (La version précédente — ordres, incertitude,
  menace, friction logistique — ne correspondait pas au cahier.)
- **Décision (§ 9, § 13)** : nouveau type de journal `DECISION` ; chaque décision validée enregistre la situation
  perçue, les informations disponibles (contacts, précision, confiance), les options envisagées (scores),
  l'option retenue, l'heure de début, l'heure de validation et la durée de réflexion ; le résultat observé est
  reconstruit après résolution (`wargame/moteur/decisions.py`).
- **Débriefing (§ 14)** : section « Décisions principales » dans le REX (informations disponibles au moment de
  la décision, options, choix, résultat).

## Matériels réels (catalogue sourcé)

- **`scenarios/catalogue_materiels.json`** : 13 matériels — ANP (T-90SA, BMP-2M Berezhok, BTR-80, PLZ-45, BM-30 Smerch,
  Pantsir-S1, CH-4B, Krasukha-4) et force hostile (T-90M, BMP-3, 2S19 Msta-S, Tor-M2, Orlan-10). Chaque valeur publiée
  (vitesse, autonomie, portées, endurance, brouillage, mobilité) est rattachée à sa source (URL) ; un champ non sourcé
  reste vide et le moteur garde sa valeur par type. Les drones Lancet restent génériques (aucune donnée consultée).
- **`wargame/moteur/materiels.py`** : conversions documentées (pas de grille 5 km, tour de 30 min) — portée en
  cellules, portée minimale (Smerch 20 km), points de mouvement calés sur la vitesse routière publiée, consommation
  = 100·pas/autonomie, endurance des drones en tours, brouillage limité aux radars et capteurs aéroportés.
- Moteur : portée minimale de l'artillerie, unités sans tir sol-sol (Tor-M2), consommation et endurance réelles,
  mobilité réelle (Smerch à roues, BMP-2M chenillé…). IHM : fiche matériel de l'unité sélectionnée avec ses sources.
- Scénario Bouclier ANP 2025 : chaque unité porte son matériel ; BMP-3 de la FH corrigés en infanterie mécanisée.

## Ordre de bataille (CdC § 5.3, § 10, § 15)

- **`wargame/moteur/orbat.py`** : arbre des formations (armée → région militaire → groupement → sous-groupement →
  bataillons), contrôle de cohérence (unité absente, doublon, mauvais camp), indicateurs agrégés par formation
  (potentiel, disponibilité, logistique, Σ VPC).
- Scénario Bouclier : faits publics sourcés (2e Région militaire d'Oran ; 8e Division blindée stationnée à Ras El Ma,
  2e RM — Wikipedia « Algerian Land Forces ») ; les rattachements du groupement sont marqués « hypothèse de scénario ».
- IHM : section « Ordre de bataille » (arbre, potentiel agrégé, sources et hypothèses en info-bulle, clic = sélection
  du bataillon) ; en vue de camp, seul l'ORBAT ami est affiché.

## Géographie réelle : frontière, LAD et déploiement

- Constat : dans le scénario hérité de Mookow, les 17 unités ANP étaient en territoire marocain et 7 unités FH en
  Algérie (vérifié avec la frontière OSM). Corrigé.
- **`scripts/construire_bouclier_frontiere.py`** (reproductible) : territoire national cellule par cellule
  (OSM Geofabrik, polygone national), **LAD = frontière réelle** (32 cellules), objectif **Maghnia** (couche OSM
  places), ANP redéployée en territoire algérien et FH de l'autre côté, selon une profondeur par fonction
  (hypothèse de scénario documentée dans le fichier).
- Moteur ROE : LAD sous forme de territoire national (`LigneArretDefinie.territoire`) en plus de la droite axiale.

## Tests

- `tests/test_roe.py` (19 tests), `tests/test_panneau_bas.py` (3 tests) ; `test_ui_siad.py` passe en ROE 3
  avant son tir (sinon la confirmation ROE 2 ouvrirait un dialogue modal).
- `tests/test_tableau_bord.py` (10 tests : synthèses, brouillard, espaces de travail, validation, recadrage).
- `tests/test_materiels.py` (12 tests : traçabilité des sources, conversions, effets moteur).
- `tests/test_orbat.py` (5 tests).
- Suite complète : **168 tests, 100 % verts**.
