# Guide utilisateur — Al Qarar

Wargame géospatial d'aide à la décision (PFE EMP / CNEST — option SIAD).

## 1. Lancement

| Fichier | Usage |
|---|---|
| `lancer_solo.bat` | Un poste : arbitre + camp Bleu (ANP), Force hostile pilotée par l'IA |
| `lancer_al_qarar.bat` | Page de connexion : compte `arbitre` (salle de préparation multi-postes) ou compte joueur — voir [GUIDE_RESEAU_3_PC.md](GUIDE_RESEAU_3_PC.md) |
| `lancer_arbitre.bat` | Poste arbitre en mode historique : postes Bleu/Rouge **sur le même PC uniquement** |
| `lancer_bleu.bat` / `lancer_rouge.bat` | Postes du mode historique, **sur le poste Arbitre uniquement** (127.0.0.1) |
| `launch_all_local.bat` | Arbitre, Bleu et Rouge sur le même PC (démonstration réseau) |

`python main.py --scenario fichier.json` ouvre directement ce scénario en mode solo ; sans argument, la page
de connexion s'ouvre.

Scénario par défaut : `scenarios/bouclier_anp2025.json` (secteur de Maghnia, 2e Région militaire).

## 2. L'écran

- **En-tête** : espaces de travail (Alt+1 à Alt+6), statut, phase, heure de manœuvre, délai de décision (⏳), heure réelle.
- **Barre de commandement** : vue (Arbitre / Bleu / Rouge), IA, rapport de force ANP/FH, posture ROE, mode
  automatique (▶ Auto ×1…×8), bouton de validation des ordres (Espace).
- **Situation tactique (gauche)** : forces en présence, alertes, ordre de bataille, thème et couches de la carte.
- **Aide à la décision (droite)** : objectif, options, matrice multicritère, analyse pré-tir, unité sélectionnée.
- **Panneau bas (Ctrl+J)** : tableau de bord, journal, rejeu, débriefing — réductible (—), agrandissable (□).

| Espace | Contenu |
|---|---|
| Situation | Vue d'ensemble de la situation |
| Planification | Ordre de bataille, couches de la carte, liste des unités |
| Simulation | Rejeu avec frise chronologique et lecture |
| Décision | Aide à la décision au premier plan |
| Analyse | Courbes CDA, potentiel, indicateurs de débriefing |
| Rapports | Rapport REX, objectifs pédagogiques, chronologie des décisions |

## 3. Conduire la manœuvre (phase d'ordres)

1. **Sélection** : clic gauche sur une unité (ou dans l'ordre de bataille). Sa fiche matériel (valeurs publiques
   sourcées) s'affiche à droite.
2. **Mouvement** : clic droit sur la destination. Le SIAD compare l'**Option Alpha** (rapide) et l'**Option Bravo**
   (sécurisée) ; l'ordre est posé sur l'option recommandée, « Appliquer » permet de choisir l'autre.
3. **Tir** : Ctrl+clic droit sur la cible. L'**analyse pré-tir** affiche la probabilité de succès, les pertes
   attendues et le **bandeau ROE** :
   - vert : tir conforme ;
   - orange (ROE 2) : cible non identifiée ou en deçà de la LAD → confirmation du Commandement de Région Militaire ;
   - rouge (ROE 1) : tir offensif interdit hors légitime défense.
4. **Valider la décision** : trace la décision complète (situation perçue, options, choix, heures) pour le REX.
5. **Valider les ordres** (Espace) : le tour se résout (mouvement, capteurs, combat, fin de tour).

Autres ordres : Maj+clic pour une attaque combinée, bouton « Passer en veille » (tir d'opportunité).

## 4. Règles d'engagement et LAD

- La **LAD** suit la frontière réelle (OpenStreetMap). Une unité hostile qui entre en territoire national l'a franchie.
- **ROE 1** : surveillance, tir uniquement en légitime défense.
- **ROE 2** (défaut) : tir si la cible a franchi la LAD **et** est identifiée (IFF ≥ 80 %).
- **ROE 3** : feu libre.
- Changer de posture : liste « Posture ROE », ou événement de l'arbitre.

## 5. Arbitrage (rôle Arbitre)

Menu **Arbitrage** : neutraliser, réapprovisionner ou repositionner une unité ; carte de menace ; déclencher un
événement du scénario (ex. passage en ROE 3) ; **définir le mot de passe de l'arbitre** ; verrouiller (Ctrl+L).

Dès qu'un mot de passe est défini, les actions d'arbitrage et le retour à la vue Arbitre (état réel) exigent
l'authentification. Toutes les actions sensibles sont consignées dans `output/audit_arbitre.jsonl`.

## 6. Temps

- **Pas-à-pas** : Espace. **Accéléré** : ▶ Auto (×1 à ×8).
- **Délai de décision** : compte à rebours ⏳ pendant la phase d'ordres (rouge sous 30 s) ; le dépassement est
  journalisé et compte dans les objectifs pédagogiques.

## 7. Rejeu et débriefing

- **Rejeu** (Alt+3) : curseur, ▶ Lecture (×0,5 à ×4), frise cliquable ; en vue Bleu, « Superposer Vérité Terrain »
  compare la situation perçue à la situation réelle.
- **Rapports** (Alt+6) : objectifs pédagogiques (✔ / ✘, écart), chronologie des décisions, synthèse ;
  **Générer le rapport REX** produit un HTML imprimable (pertes, objectifs, CDA, décisions, écarts, chronologie).

## 8. Raccourcis

| Touche | Action |
|---|---|
| Espace | Phase suivante / valider les ordres |
| Alt+1…6 | Espaces de travail |
| Ctrl+J | Afficher / masquer le panneau bas |
| F | Recadrer la carte |
| Ctrl+L | Verrouiller l'arbitrage |
| Ctrl+1/2/3 | Afficher les panneaux |
