# Al Qarar — scénario de démonstration vidéo

Scénario : **`scenarios/bouclier_anp2025.json`** (« Bouclier ANP 2025 — défense de la frontière », 39 unités,
15 tours, départ J+0 06h00, posture ROE 2, LAD active). Durée visée : 12 à 15 minutes.

Ce parcours reprend les étapes vérifiées par `scripts/test_bout_en_bout.py` (pilotage réel de la fenêtre,
scénario ci-dessus : 18 étapes réussies, aucune anomalie). Les passages en réseau reposent sur les tests
automatisés ; ils n'ont pas été rejoués devant un écran sur trois PC.

## Préparation (la veille)

1. `pip install -r requirements.txt` ; vérifier que `output/carte_wargame.gpkg` est présent.
2. Lancer une première fois `lancer_al_qarar.bat` avec le compte `arbitre` (définition du mot de passe ; création
   de l'autorité de certification dans `config/tls/`). Définir les mots de passe de `joueur1` et `joueur2` (🔑).
3. Pour la partie réseau : installer le certificat de l'Arbitre sur chaque poste joueur et vérifier l'empreinte
   (voir `GUIDE_RESEAU_3_PC.md`, section « Chiffrement »).
4. Écran en 1920×1080 si possible. Fermer les notifications Windows.
5. Répétition complète une fois. La simulation est déterministe (graine fixe) : la même suite d'actions redonne la
   même situation.

## Partie A — SIAD en mode solo (cœur de la vidéo)

Lancer `lancer_solo.bat` (scénario déjà chargé, IA pour la Force hostile).

| # | Étape | Action | À montrer / dire |
|---|---|---|---|
| 1 | Lancement | `lancer_solo.bat` | Fenêtre maximisée, en-tête Al Qarar, « Tour 1/15 », « PHASE D'ORDRES », J+0 06h00 |
| 2 | Chargement du scénario | (automatique) | Barre d'état : « 39 unités placées sur 39 » ; la carte s'ouvre sur la zone d'opérations |
| 3 | Carte et couches SIG | Panneau gauche ▸ **Couches** ; bouton ⌖ (ou F) pour la carte entière | Relief, végétation, eau ; ligne LAD en pointillés or ; échelle 50 km |
| 4 | Unités et ORBAT | **Alt+2** (Planification) | Ordre de bataille ANP (T-90SA, BMP-2M, PLZ-45, Smerch, Pantsir…) face à la FH |
| 5 | Observation (brouillard) | Liste **VUE** ▸ « Bleu — état perçu » | Les unités adverses deviennent des **pistes** estimées ; cellules vues / anciennement vues / inconnues |
| 6 | Analyse | **Alt+1** (Situation) ; panneau « Forces en présence », « Indicateurs clés » | Rapport de force, contrôle des objectifs, charge décisionnelle |
| 7 | Simuler des options | Clic gauche sur un **T-90SA**, clic droit sur une cellule de destination | Le SIAD calcule **Option Alpha** (directe) et **Option Bravo** (abritée) ; les deux itinéraires sont superposés |
| 8 | Comparer | Panneau **Aide à la décision** | Nombre de cellules, exposition à la menace **perçue**, score AHP et poids (sécurité / rapidité…) ; option recommandée |
| 9 | Décider et justifier | **Valider la décision** | La décision est tracée (situation perçue, options, option retenue, heure) : elle sert au REX |
| 10 | Préparer d'autres ordres | Quelques mouvements supplémentaires | Les ordres apparaissent dans le journal |
| 11 | Transmettre | **VALIDER LES ORDRES** (ou Espace) | Passage en phase de résolution |
| 12 | Résolution WEGO | Espace jusqu'à l'incursion (tour 2 avec ce scénario) | Mouvement simultané, détection, événement « Incursion constatée au-delà de la LAD » |
| 13 | ROE 2 | En **vue Bleu**, sélectionner un tireur, **Ctrl + clic droit sur une piste** | Analyse pré-tir : portée, ligne de vue, prédiction ; bandeau « Alerte ROE 2 : validation Commandement requise » ; demande au Commandement de Région Militaire |
| 14 | Actualisation | Espace sur 2 ou 3 tours, ou **Auto** ×8 quelques secondes | Positions, contacts, pertes, courbe du potentiel de combat, contrôle des objectifs |
| 15 | Rejeu | **Alt+3** (Simulation) ▸ **▶ Lecture** | Rejeu des tours précédents |
| 16 | Analyse des résultats | **Alt+5** (Analyse) | Synthèse de l'exercice |
| 17 | Rapport REX | **Alt+6** (Rapports) ▸ **Générer le rapport REX / AAR (HTML)…** puis **Ouvrir le dernier rapport généré** | Objectifs pédagogiques (mesuré / attendu / écart), chronologie des décisions clés |
| 18 | Fin de partie | **⏹ Terminer** | Bilan final |

Conseils de prise de vue :
- viser les **pistes** en vue Bleu : en vue « Arbitre — état réel », une unité non détectée par le camp ne peut pas
  être prise pour cible (message « Tir impossible : cible non détectée par ce camp ») ;
- réduire le panneau du bas avec **—** (ou **Ctrl+J**) pendant les étapes carte et SIAD, puis le rouvrir pour le
  tableau de bord ;
- sous ROE 2, répondre « Oui » à la confirmation du Commandement pour montrer la dérogation tracée au journal.

## Partie B — démonstration réseau (optionnelle, 3 PC)

1. PC Arbitre : `lancer_al_qarar.bat` ▸ compte `arbitre` ▸ salle de préparation (lien HTTPS, page 8080,
   empreinte SHA-256 affichés).
2. PC Bleu et PC Rouge : navigateur sur `https://IP-ARBITRE:8443` (cadenas sans avertissement) ▸ `joueur1` / `joueur2`.
3. L'Arbitre affecte Bleu et Rouge, règle le délai de décision, puis **LANCER LE COMBAT**.
4. Montrer : chaque camp ne voit que ses unités et ses pistes ; le chrono ⏳ ; **TRANSMETTRE MES ORDRES** des deux
   côtés, puis la résolution simultanée ; F5 sur un navigateur (la session reprend sans mot de passe).
5. L'Arbitre termine la partie : les deux postes reçoivent le résultat.

Poste joueur Qt (client lourd) : montrer l'en-tête (camp, tour, phase, chrono, ROE, état des ordres, bouton
TRANSMETTRE), le panneau **Situation** (mission et objectifs du camp, contacts détectés avec leur qualité, état des
forces), le panneau **Commandement** (ordres du tour avec statut prêt / transmis / accepté / refusé, annulation ×
avant transmission, unité sélectionnée, SIAD Alpha / Bravo) et le panneau **Suivi** (journal du camp, tableau de bord).

Solution de repli sur un seul PC : `launch_all_local.bat` (Arbitre, Bleu et Rouge en fenêtres Qt reliées par
127.0.0.1, connexion chiffrée).

## Points à vérifier pendant la répétition (non validés sur écran par un humain)

- Lisibilité de la carte et des panneaux à la résolution réelle de l'enregistrement.
- Parcours réseau complet sur 3 PC, installation du certificat dans le navigateur.
- Ouverture du rapport REX HTML dans le navigateur par défaut.
- Son (alertes ROE, tirs) si la vidéo l'utilise.
