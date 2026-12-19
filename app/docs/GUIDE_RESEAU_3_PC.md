# Al Qarar — jouer sur 3 PC reliés au même Wi-Fi

Trois postes, une seule partie synchronisée :

| PC | Rôle | Lanceur | Voit |
|---|---|---|---|
| PC 1 | **Arbitre** (serveur) | `lancer_arbitre.bat` | l'état réel, contrôle la partie, force la résolution des tours |
| PC 2 | **Commandant Bleu** (ANP) | `lancer_bleu.bat` | ses unités + ses contacts (brouillard de guerre) |
| PC 3 | **Commandant Rouge** | `lancer_rouge.bat` | ses unités + ses contacts |

## Préparation (une seule fois)

1. Copier le dossier `app` (avec `output/carte_wargame.gpkg`) sur les 3 PC, avec Python et les dépendances
   (`pip install -r requirements.txt`).
2. Relier les 3 PC au **même point d'accès** (même Wi-Fi, ou partage de connexion d'un téléphone).
3. Sur **chaque** PC, lancer `autoriser_pare_feu.bat` (confirmer la demande administrateur) et vérifier
   que le Wi-Fi est en profil **« Privé »** (Paramètres ▸ Réseau et Internet ▸ Wi-Fi ▸ Profil réseau).

## Lancer une partie

1. **PC 1** : `lancer_arbitre.bat`. L'adresse à communiquer s'affiche dans la barre de titre
   (ex. `192.168.1.20:8765`).
2. **PC 2** : `lancer_bleu.bat` → la fenêtre de connexion **détecte automatiquement l'Arbitre** ;
   double-cliquer sur la ligne trouvée.
3. **PC 3** : `lancer_rouge.bat` → même chose.
4. La barre d'état de l'Arbitre indique « Bleu et Rouge connectés ».

## Déroulement synchronisé

- Chaque commandant prépare ses ordres puis clique **« TRANSMETTRE MES ORDRES »**.
- Quand les deux ont transmis, le tour est résolu (mouvement simultané WEGO) et **chaque poste reçoit
  aussitôt** sa situation mise à jour.
- L'Arbitre peut **forcer la résolution** (bouton ou Espace) si un poste tarde.
- Les actions d'arbitrage (changement de ROE, événement, neutralisation) sont diffusées en moins d'une seconde.
- Règles d'engagement : sur alerte ROE 2, le poste demande la confirmation du Commandement de Région
  Militaire, puis retransmet.
- Annonces radio en arabe (accent algérien) sur chaque poste, pour son propre camp uniquement.

## Si la connexion tombe

Le poste affiche « reconnexion automatique » et retente toutes les 3 secondes ; à la reconnexion il
récupère tout l'historique. La partie continue côté Arbitre.

## Dépannage

| Problème | Solution |
|---|---|
| « Aucun Arbitre détecté » | même Wi-Fi ? pare-feu autorisé ? Sinon saisir l'adresse affichée par l'Arbitre |
| Point d'accès public (hôtel, école) | l'« isolation des clients » bloque souvent les échanges : utiliser un routeur ou le partage de connexion d'un téléphone |
| PC sur des sites différents (vrai Internet) | passer par un réseau privé virtuel (ex. Tailscale, ZeroTier) : les 3 PC se voient alors comme sur un même réseau ; saisir l'adresse de l'Arbitre dans ce réseau |
