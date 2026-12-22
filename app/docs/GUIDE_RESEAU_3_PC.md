# Al Qarar — jouer sur 3 PC reliés au même Wi-Fi

Trois postes, une seule partie synchronisée. **Toute connexion entre PC est authentifiée** (identifiant + mot
de passe) : le mode historique sans mot de passe (`lancer_bleu.bat` / `lancer_rouge.bat`) est réservé à une
démonstration sur un seul PC (`launch_all_local.bat`, adresse 127.0.0.1).

| PC | Rôle | Lancement | Voit |
|---|---|---|---|
| PC 1 | **Arbitre** (serveur) | `lancer_al_qarar.bat`, compte `arbitre` | l'état réel, contrôle la partie, force la résolution des tours |
| PC 2 | **Commandant Bleu** (ANP) | navigateur sur le lien affiché par l'Arbitre (ou `lancer_al_qarar.bat`), compte joueur | ses unités + ses pistes (brouillard de guerre) |
| PC 3 | **Commandant Rouge** | idem, autre compte joueur | ses unités + ses pistes |

## Préparation (une seule fois)

1. **PC Arbitre** : dossier `app` complet (avec `output/carte_wargame.gpkg`), Python et les dépendances
   (`pip install -r requirements.txt`). Les postes joueurs n'ont besoin que d'un **navigateur** ; le client Qt
   (`lancer_al_qarar.bat` sur le poste joueur) demande en plus le dossier `app` et la carte.
2. Relier les 3 PC au **même point d'accès** (même Wi-Fi, ou partage de connexion d'un téléphone).
3. Sur le PC Arbitre (et sur les postes utilisant le client Qt), lancer `autoriser_pare_feu.bat` (confirmer la
   demande administrateur) et vérifier que le Wi-Fi est en profil **« Privé »** : les règles ouvrent les ports
   8765, 8443 et 8080 sur le profil privé uniquement.
4. **Avant la séance**, lancer une première fois l'Arbitre (`lancer_al_qarar.bat`) : il crée l'autorité de
   certification locale et le certificat du serveur (voir « Chiffrement » ci-dessous).

## Chiffrement des échanges (TLS)

Toutes les communications de jeu sont chiffrées ; aucun échange de partie ne circule en clair.

| Port | Protocole | Rôle |
|---|---|---|
| **8765** | TCP + TLS | client Qt ↔ serveur Arbitre (ordres, état perçu) |
| **8443** | **HTTPS** | page web des joueurs (`https://IP-ARBITRE:8443`) |
| **8080** | HTTP (non chiffré) | **uniquement** la page d'import du certificat public de l'Arbitre et son empreinte : aucune session, aucun identifiant, aucune donnée de partie |

**Ce que crée l'Arbitre** (dossier `config/tls/`, exclu du dépôt Git) :
- `ca.crt` / `ca.key` : autorité de certification locale, propre à ce PC (valable 10 ans) ;
- `serveur.crt` / `serveur.key` : certificat du serveur, signé par cette autorité et couvrant les adresses IP
  et le nom du PC ; il est régénéré automatiquement si l'adresse IP change ou s'il expire dans moins de 30 jours.

**Protection des clés privées** : `ca.key` et `serveur.key` ne doivent jamais quitter le PC Arbitre (ni clé USB,
ni messagerie, ni dépôt). Ils sont écrits avec des droits restreints mais **non chiffrés sur le disque** : protéger
la session Windows de l'Arbitre. En cas de doute (PC prêté, fichier copié), supprimer le dossier `config/tls/` :
une nouvelle autorité est créée au lancement suivant, et chaque poste joueur doit alors réimporter le certificat.
Seul `ca.crt` (certificat **public**) est distribué aux joueurs.

**Installer le certificat sur un poste joueur (une fois par poste)**

*Navigateur* :
1. Ouvrir `http://IP-ARBITRE:8080` (adresse affichée dans la salle de préparation de l'Arbitre).
2. Télécharger le certificat, puis **comparer son empreinte SHA-256** avec celle affichée sur l'écran Arbitre
   (ligne « Empreinte SHA-256 à faire vérifier par les joueurs »). Si elle diffère, **ne rien installer** et
   prévenir l'Arbitre : la page 8080 n'étant pas chiffrée, cette comparaison de vive voix est la seule garantie.
3. Windows (Edge, Chrome) : ouvrir le fichier ▸ « Installer le certificat… » ▸ « Utilisateur actuel » ▸
   « Autorités de certification racines de confiance ». Firefox : Paramètres ▸ Vie privée et sécurité ▸
   Certificats ▸ Afficher les certificats ▸ Autorités ▸ Importer.
4. Ouvrir `https://IP-ARBITRE:8443` : le cadenas doit apparaître **sans avertissement**. Si le navigateur signale
   un certificat non valide, **ne pas forcer l'accès** : reprendre l'étape 2.

*Client Qt* (`lancer_al_qarar.bat` sur le poste joueur) : bouton **« 🔐 Importer le certificat de l'Arbitre »** de
la page de connexion ; le logiciel télécharge le certificat, affiche son empreinte et demande de confirmer qu'elle
est identique à celle de l'écran Arbitre. Le certificat est ensuite conservé dans `config/tls/ca_arbitre.crt`.

La validation des certificats n'est jamais désactivée : un poste sans le bon certificat est refusé (message
« certificat non reconnu ») plutôt que connecté sans chiffrement.

## Comptes et mots de passe

Aucun mot de passe n'est livré avec le logiciel.

- **Premier lancement** de `lancer_al_qarar.bat` : saisir l'identifiant `arbitre` ; une fenêtre demande de
  **définir** le mot de passe Arbitre (au moins 8 caractères, sans l'identifiant).
- Dans la **salle de préparation**, bouton **🔑 Mots de passe des joueurs** : définir le mot de passe de
  `joueur1` et `joueur2`, puis les communiquer de vive voix. Un compte « non défini » ou « à changer » ne peut
  pas se connecter depuis un autre poste (un bandeau orange le signale dans la salle de préparation).
- **Mise à jour depuis une version antérieure** : les mots de passe initiaux de l'ancienne version étaient
  publiés dans le dépôt. Au premier lancement, `config/comptes.json` est migré (copie de l'ancien fichier
  dans `config/comptes.json.avant_v2`) et **chaque compte doit recevoir un nouveau mot de passe**.
- Après 5 échecs consécutifs, un compte (et l'adresse IP d'origine) est bloqué 60 s. Les tentatives sont
  consignées dans `config/audit_securite.jsonl` (sans aucun mot de passe).

## Lancer une partie

1. **PC 1** : `lancer_al_qarar.bat`, compte `arbitre`. La salle de préparation affiche le **lien web** des joueurs
   (ex. `https://192.168.1.20:8443`), la page d'import du certificat (`http://192.168.1.20:8080`) et
   l'**empreinte SHA-256** à faire vérifier.
2. **PC 2 et PC 3** : si ce n'est pas déjà fait, installer le certificat (section « Chiffrement »), puis ouvrir
   le lien HTTPS dans un navigateur et se connecter avec `joueur1` / `joueur2`.
3. L'Arbitre désigne **1 Bleu et 1 Rouge**, règle scénario, tours, délai de décision et posture ROE, puis
   **LANCER LE COMBAT**.

## Déroulement synchronisé

- Chaque commandant prépare ses ordres puis clique **« TRANSMETTRE MES ORDRES »**.
- Quand les deux ont transmis, le tour est résolu (mouvement simultané WEGO) et **chaque poste reçoit
  aussitôt** sa situation mise à jour. L'Arbitre peut **forcer la résolution** (bouton ou Espace).
- **Délai de décision** : s'il est réglé, un chrono ⏳ s'affiche sur chaque poste (orange sous 30 s) ; il est
  relancé à chaque tour.
- Règles d'engagement : sur alerte ROE 2, le poste demande la confirmation du Commandement de Région
  Militaire, puis retransmet. Le message reçu par le joueur ne s'appuie que sur ce que son camp a détecté.
- Les unités adverses apparaissent comme des **pistes** (identifiant pseudonyme, position estimée ; type affiché
  seulement si la piste est précise, « ? » sinon).

## Si la connexion tombe ou si la page est actualisée

- **Navigateur** : un bandeau rouge apparaît après deux échecs consécutifs et la transmission est suspendue ;
  il disparaît dès que l'Arbitre répond à nouveau. Une **actualisation (F5)** reprend la session sans ressaisir
  le mot de passe (même onglet). Une session sans activité pendant 15 min expire : se reconnecter.
- **Client Qt** : reconnexion automatique toutes les 3 s avec le jeton de session (camp et historique restaurés).
- Une nouvelle connexion du **même compte** (autre PC, autre navigateur) remplace la précédente, qui perd tout
  droit d'envoyer des ordres.

## Dépannage

| Problème | Solution |
|---|---|
| « Compte non initialisé » / « Mot de passe initial à remplacer » | l'Arbitre définit le mot de passe (bouton 🔑) |
| « Trop de tentatives » | attendre 60 s |
| Lien web injoignable | même Wi-Fi ? `autoriser_pare_feu.bat` lancé sur le PC Arbitre (ports 8443 et 8080) ? profil réseau « Privé » ? |
| « Certificat non valide » / avertissement du navigateur | certificat de l'Arbitre non installé, ou autorité régénérée : réimporter depuis `http://IP-ARBITRE:8080` en vérifiant l'empreinte ; ne jamais forcer l'accès |
| L'empreinte affichée diffère de celle de l'Arbitre | ne rien installer : vérifier l'adresse IP saisie et le réseau |
| Client Qt : « certificat non reconnu » | bouton « 🔐 Importer le certificat de l'Arbitre » de la page de connexion |
| L'adresse IP de l'Arbitre a changé | relancer l'Arbitre : le certificat serveur est régénéré ; les postes gardent l'autorité déjà installée |
| Point d'accès public (hôtel, école) | l'« isolation des clients » bloque souvent les échanges : utiliser un routeur ou le partage de connexion d'un téléphone |
| PC sur des sites différents | passer par un réseau privé virtuel (ex. Tailscale, ZeroTier) |

## Limites connues

- La page d'amorçage (port 8080) n'est pas chiffrée par construction : la vérification de l'empreinte par
  l'utilisateur est indispensable.
- Les clés privées TLS sont stockées sans chiffrement dans `config/tls/` sur le PC Arbitre.
- Ces procédures ont été vérifiées sur un seul poste (127.0.0.1, tests automatisés et navigateur pour la page
  d'amorçage) ; l'installation du certificat dans un navigateur et un essai sur 3 PC réels restent à mener.
