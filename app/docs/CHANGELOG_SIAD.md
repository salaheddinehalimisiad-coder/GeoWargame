# Journal des modifications — SIAD, doctrine ANP et IHM C4ISR

## Expirations répétées, forfait, double expiration et écran final

- **Compteurs** : chaque camp a un compteur d'expirations pour toute la partie (une demande expirée = +1, une seule
  fois ; ni la reconnaissance de l'alerte, ni une reconnexion, ni F5 ne le modifient). Il est remis à zéro au lancement
  de chaque nouveau combat. Le camp voit son propre compteur, jamais celui de l'adversaire.
- **2e expiration** : avertissement renforcé au camp et notification Arbitre « AVERTISSEMENT — DEUXIÈME EXPIRATION ».
- **3e expiration** : forfait — victoire de l'adversaire, indépendante de la situation militaire. Si les deux camps
  atteignent le seuil à la MÊME phase : DOUBLE FORFAIT, aucun vainqueur (prioritaire). Le résultat est prononcé une
  seule fois par le serveur, transmis comme objet structuré (`resultat_final`, variantes `victory_forfeit`,
  `defeat_forfeit`, `double_forfeit`) et ne peut plus être remplacé (ni par un arrêt manuel, ni par une requête).
- **Double expiration** : si Bleu et Rouge expirent sans transmettre, la phase est clôturée automatiquement par le
  mécanisme WEGO normal (`_resoudre_tour`), sans aucun ordre et sans considérer un camp comme ayant transmis ;
  notification Arbitre « DOUBLE EXPIRATION DU DÉLAI ».
- **Écran final** : plein écran (Qt et Web, même composant que l'alerte) — vert (victoire), rouge (défaite), ambre
  (double forfait) ; bouton « J'AI PRIS CONNAISSANCE DU RÉSULTAT » (consultation horodatée, ne modifie rien). Aucune
  reprise possible ; le résultat reste dans l'en-tête, le débriefing, le journal et le REX (section « Délais de
  décision et forfait »).
- **Arbitre** : notifications non bloquantes et horodatées ; menu Arbitrage ▸ « Registre des délais de décision »
  (compteurs, heures d'expiration, transmission, reconnaissance, motif de fin).
- **Limite** : compteurs et résultat vivent en mémoire dans le processus Arbitre — ils survivent aux reconnexions et
  au F5, PAS à un redémarrage complet de l'Arbitre.

## Audio français uniquement et délai de décision expiré

- **Audio** : les 15 annonces historiques en arabe sont retirées (fichiers et références) ; toutes les annonces
  vocales sont en français. Les 16 voix françaises sont des voix PROVISOIRES de synthèse (`voix/fr/provisoire/`,
  hors dépôt, droits de redistribution non établis) remplaçables par des enregistrements humains
  (`voix/fr/humain/`). Aucun repli ne peut charger un autre fichier.
- **Expiration du délai** : à l'échéance du minuteur de l'Arbitre, la demande de décision des camps qui n'ont pas
  transmis est close UNE fois et horodatée à l'heure du serveur (`moteur/delai_decision.py`). Le poste concerné
  (Qt ou web) affiche l'alerte plein écran orange « ALERTE — DÉLAI DE DÉCISION EXPIRÉ », passe au statut
  « DÉLAI EXPIRÉ — DÉCISION NON TRANSMISE » et ses actions de décision sont désactivées.
- **Verrou serveur** : tout ordre reçu ensuite pour cette demande (Qt, web, appel direct à l'API, retransmission
  après alerte ROE 2, message retardé ou répété) est refusé par un message neutre ; un ordre accepté avant
  l'échéance garde son statut. Rien n'est jamais fabriqué : ni ordre, ni transmission, ni résolution automatique.
- **Reconnaissance** : « J'AI PRIS CONNAISSANCE » est journalisé une seule fois (visible du camp et de l'Arbitre),
  n'est pas une décision et ne lève pas le verrou. Après F5 ou reconnexion, l'état est reconstruit depuis
  l'Arbitre : verrou conservé, alerte reconnue non rejouée, chrono non relancé.
- **WEGO inchangé** : l'Arbitre n'est jamais bloqué et garde « FORCER LA RÉSOLUTION DU TOUR » ; le tour suivant
  ouvre une nouvelle demande. En solo, l'alerte couvre la zone de travail sans masquer la console d'arbitrage.
- **Limite** : l'état d'expiration vit en mémoire dans le processus de l'Arbitre. Il survit aux reconnexions des
  postes et au F5, PAS à un redémarrage complet de l'Arbitre (la partie réseau en cours ne survit pas non plus).

## Lot P0 — sécurité, fiabilité réseau, brouillard de guerre et SIAD réseau

- **Comptes** : plus aucun mot de passe dans le code ; définition sur le poste Arbitre (premier lancement,
  bouton 🔑 pour les joueurs) ; migration de l'ancien `config/comptes.json` (sauvegarde `.avant_v2`, changement
  obligatoire) ; verrouillage par compte et par IP ; journal de sécurité sans secret.
- **Connexions** : sessions à jeton (expiration, révocation, renouvellement), remplacement propre d'une connexion
  du même compte, refus des connexions périmées, `hello` réservé à 127.0.0.1 et refusé en mode lobby ;
  reconnexion du client Qt par jeton ; reprise web après F5 (`/api/resume`, `sessionStorage`), jeton dans
  l'en-tête `X-Session` ; validation stricte des paramètres HTTP ; bandeau de perte de liaison côté web.
- **Brouillard de guerre** : pistes pseudonymes, type révélé seulement si la piste est précise ; visibilité des
  événements du journal (public / camp / arbitre) et texte propre au camp ; message ROE neutre pour le joueur.
- **SIAD réseau** : carte de menace perçue commune au solo et aux postes réseau (`moteur/menace.py`) ;
  aperçu d'attaque web réparé (contrat `cell_def`, champs de pertes) avec faisabilité (portée, ligne de vue).
- **Corrections** : client Qt qui ne s'ouvrait plus (signal `itineraireApplique`) ; `_recevoir_ordres` sans partie ;
  chrono de décision relancé à chaque résolution réseau et transmis aux joueurs ; `--scenario` seul = mode solo ;
  script `test_bout_en_bout.py` sans exécution à l'import ; `pytest.ini` à la racine.

- **Chiffrement (Q8)** : TLS obligatoire sur le TCP 8765 et HTTPS sur 8443 pour la page web des joueurs ;
  autorité de certification locale créée par l'Arbitre (`config/tls/`, hors dépôt) ; page d'amorçage HTTP 8080
  limitée au certificat public et à son empreinte ; import vérifié par empreinte dans le client Qt ; validation
  des certificats jamais désactivée. Pare-feu : règles 8765 / 8443 / 8080 limitées au profil privé.
- **Règle de tir (brouillard de guerre)** : un ordre de tir direct exige une piste du camp sur la cellule visée ;
  le refus est identique que la cellule soit vide ou occupée.
- **Chrono** : relancé une seule fois par résolution (plus de relance par diffusion), état « ordres transmis »
  conservé après reconnexion, dépassements attribués au seul camp en retard.
- **Plantage Qt** : la recherche Wi-Fi de la page de connexion ne touche plus l'interface depuis un fil.

## Préparation de la démonstration (phase 2)

- **P0-1** : un sous-système visé mal formé (`cible_systeme`) est refusé dans `protocole.dict_vers_ordre` et dans
  `Partie.donner_ordre` ; il faisait échouer la résolution du tour (tour à moitié joué).
- **P1-1** : sous ROE 2 (et pour la légitime défense), l'issue d'un ordre de tir — accepté ou alerte — se fonde sur
  la piste du camp tireur, plus sur la position réelle de l'unité adverse ; elle ne révèle donc plus si une unité
  se trouve réellement derrière une piste imprécise.
- Documentation TLS et procédure 3 PC mises à jour (`GUIDE_RESEAU_3_PC.md`, `DOCUMENTATION_TECHNIQUE.md`).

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

## Temps, événements et lecture du rejeu (CdC § 8, § 11, § 13, § 14, § 15)

- **Horloge configurable** (`wargame/moteur/temps.py`, bloc `temps` du scénario) : heure de début, durée du tour.
- **Délai de décision configurable** : compte à rebours dans l'en-tête pendant la phase d'ordres (rouge sous 30 s) ;
  à l'expiration, alerte journalisée ou validation automatique des ordres (`expiration`).
- **Mode pas-à-pas et accéléré** : bouton « Auto » (×1 à ×8) qui enchaîne les phases ; Espace = pas-à-pas.
- **Événements planifiés ou conditionnels** (`wargame/moteur/evenements.py`, bloc `evenements`) : déclencheurs
  `tour`, `lad_franchie_par`, `unite_detruite`, `objectif_tenu_par`, `manuel` ; effets `message`, `posture_roe` ;
  nouveau type de journal `EVENEMENT`. L'arbitre déclenche les événements manuels (menu Arbitrage).
- Scénario Bouclier : début 06h00, 3 min de décision ; ordre d'opération (T1), alerte d'incursion (LAD franchie),
  première perte, passage ROE 3 et retour ROE 2 sur décision de l'arbitre — hypothèses de scénario.
- **Rejeu** : lecture / pause, vitesse ×0,5 à ×4 ; frise avec lignes Décisions et Événements.

## Objectifs pédagogiques et analyse des écarts (CdC § 14, § 15)

- **`wargame/moteur/pedagogie.py`** : 9 indicateurs mesurés sur les traces de la session (tentatives de tir non
  conformes aux ROE, tirs sur autorisation, part des ordres précédés d'une décision analysée, délai moyen de décision,
  délais dépassés, objectif tenu, potentiel conservé, pertes amies, CDA moyenne) ; chaque objectif du scénario
  (bloc `objectifs_pedagogiques`) est comparé à son seuil, écart signé et taux d'atteinte.
- Scénario Bouclier : 6 objectifs ; **les seuils sont des propositions à valider par l'encadrement**.
- REX : section « Analyse des écarts par rapport aux objectifs pédagogiques » ; page Rapports : tableau des écarts
  (✔ / ✘, définition de l'indicateur en info-bulle) ; bouton « Ouvrir le dernier rapport généré » activé.

## Compléments du cahier des charges (§ 6, § 10, § 20, § 22, § 24)

- **§ 6** : chaque observation porte sa **source** (unité et famille de capteur) et sa **confiance** (probabilité de
  détection) ; journalisée à la détection et à chaque précision de la piste ; affichée sur la carte.
- **§ 10** : indicateurs de **capacité d'observation** (part de la zone vue), **mobilité relative** (PM disponibles /
  nominaux) et **disponibilité relative** — tableau de bord, débriefing, cartes des forces.
- **§ 20** : `wargame/securite.py` — RBAC (rôles Arbitre/Bleu/Rouge), mot de passe arbitre (PBKDF2-SHA256 salé,
  blocage après 5 échecs) protégeant l'arbitrage et la vue Arbitre, **journal d'audit** des actions sensibles,
  **empreinte SHA-256** du scénario consignée au chargement et dans le REX.
- **§ 22** : `docs/GUIDE_UTILISATEUR.md`, `docs/DOCUMENTATION_TECHNIQUE.md` (architecture, formules, données,
  matrice de conformité au cahier des charges).
- **§ 24** : dépôt git, `.gitignore`, intégration continue GitHub Actions (`.github/workflows/tests.yml`) ;
  test de reproductibilité à paramètres identiques.

## Test de bout en bout sur l'écran réel

- **`scripts/test_bout_en_bout.py`** : pilote l'application sur l'écran réel par de vrais événements souris /
  clavier (18 étapes : scénario, ORBAT, sélection, mouvement + aide à la décision, validation, tours, incursion,
  tir sous ROE 2, mode Auto, rejeu, analyse, rapports, REX, vue Bleu, Ctrl+J) et photographie chaque écran.
- Anomalies trouvées et corrigées :
  - **Espace ne faisait plus avancer la phase** : `setText()` du bouton effaçait son raccourci à chaque changement
    de libellé — remplacé par un raccourci de fenêtre (test de non-régression ajouté) ;
  - **indicateur « tentatives de tir non conformes »** : une alerte ROE 2 suivie de l'autorisation du Commandement
    était comptée comme violation — c'est la procédure prévue (test de non-régression ajouté) ;
  - en-tête trop large à 1536 px : sous-titre en info-bulle, horloge réelle déplacée dans la barre d'état ;
    objectif stratégique tronqué (texte complet en info-bulle).

## Tests

- `tests/test_roe.py` (19 tests), `tests/test_panneau_bas.py` (3 tests) ; `test_ui_siad.py` passe en ROE 3
  avant son tir (sinon la confirmation ROE 2 ouvrirait un dialogue modal).
- `tests/test_tableau_bord.py` (10 tests : synthèses, brouillard, espaces de travail, validation, recadrage).
- `tests/test_materiels.py` (12 tests : traçabilité des sources, conversions, effets moteur).
- `tests/test_orbat.py` (5 tests).
- `tests/test_temps_evenements.py` (11 tests).
- `tests/test_pedagogie.py` (6 tests).
- `tests/test_securite_observations.py` (9 tests : observations, indicateurs, sécurité, reproductibilité).
- Suite complète : **196 tests, 100 % verts** ; test de bout en bout : 18/18 étapes.

## Corrections de l'audit (16/11/2026) — voir `docs/AUDIT.md`
- ROE : tir combiné et tir d'opportunité (Overwatch) désormais soumis aux règles d'engagement.
- Brouillard de guerre : ciblage limité aux contacts en vue filtrée ; protocole réseau sans position réelle ni état des unités adverses.
- Multi-postes : Arbitre = « Forcer la résolution du tour », diffusion des actions d'arbitrage, exécution dans le thread Qt, changement de scénario propagé ; ROE 2 avec confirmation du Commandement sur les postes Bleu / Rouge.
- Robustesse : validation des ordres, serveur tolérant aux messages fautifs, arrêt en fin de partie.
- Sauvegarde de scénario rechargeable (doctrine, ORBAT, matériels conservés).
- WEGO : combat direct simultané, ordre des mouvements tiré au sort (graine).
- Tests : `tests/test_audit.py` (20 tests) — 216 tests verts.
