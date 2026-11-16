# Audit de l'application — Wargame SIAD (ANP)

**Date :** 16/11/2026 · **Périmètre :** `wargame/` (moteur, réseau, IHM), `main.py`, scénarios, lanceurs
**Méthode :** analyse statique (pyflakes), relecture ligne à ligne des modules critiques, puis **sondes
dynamiques** (scripts exécutés en mode `offscreen` et sur sockets réelles `127.0.0.1`). **Aucun défaut
n'est listé ici sans avoir été reproduit**, sauf ceux explicitement classés « risque non reproduit ».
**État de départ :** 196 tests unitaires verts ; aucun de ces tests ne couvre les défauts ci-dessous.

## Synthèse

| Gravité | Nombre | Thèmes |
|---|---|---|
| 🔴 Critique | 4 | ROE contournables, brouillard de guerre percé, mode Arbitre réseau désynchronisé |
| 🟠 Majeure | 4 | sauvegarde inutilisable, ROE 2 impossible en réseau, robustesse du serveur |
| 🟡 Mineure | 6 | fin de partie, IA, journal, validation des ordres, scénario vide, code mort |
| ⚪ Risques non reproduits | 4 | concurrence, ordre de résolution WEGO, overwatch multiple, reconnexion |

Les quatre défauts critiques touchent directement les exigences centrales du cahier des charges :
**ROE / doctrine ANP**, **brouillard de guerre**, **mode multi-postes Arbitre / Bleu / Rouge**.

---

## 🔴 Critiques

### C1 — Le tir combiné ignore totalement les ROE, la phase, la portée et la ligne de vue
- **Où :** `wargame/moteur/partie.py:406` (`attaque_combinee`), appelé par `wargame/ui/main_window.py:1239` (`_on_right`).
- **Reproduction (sonde P5) :** camp Bleu en **ROE 1**, phase **capteurs**, cible à **5 cellules** (portée
  du char : 3). `attaque_combinee(["b1","b2"], "r1")` → tir exécuté, touché, **0 refus ROE journalisé**.
- **Impact :** n'importe quel joueur contourne la posture ROE 1/2 et la LAD avec Ctrl+clic droit après une
  sélection multiple. L'indicateur pédagogique « tentatives de violation ROE » reste à 0.
- **Correction :** dans `attaque_combinee`, exiger `phase == ORDRES` (ou en faire un ordre résolu en phase
  combat), filtrer les attaquants par portée et LoS, et appeler `evaluer_roe` pour chaque tireur
  (lever `ViolationROE` comme `donner_ordre`). Côté IHM, passer par `_donner_ordre_tir` pour obtenir la
  demande d'autorisation du Commandement de Région Militaire.

### C2 — La posture « veille » (Overwatch) tire sans contrôle ROE
- **Où :** `wargame/moteur/roe.py:23` (`TYPES_TIR = ("attaque", "tir_cible")`) et `partie.py` `_mouvement`
  (tir d'opportunité).
- **Reproduction (sonde P4) :** Bleu en **ROE 1**, `b1` en veille, `r1` se déplace à portée → **1 tir
  d'opportunité bleu** journalisé, sans légitime défense et sans franchissement de LAD.
- **Impact :** contournement des ROE par simple bouton « Passer en veille ».
- **Correction :** au moment du tir d'opportunité, appeler `evaluer_roe(self, v, hid, cible=u)` et ne
  tirer que si `autorise` (journaliser « tir d'opportunité retenu — ROE » sinon). Ajouter `"veille"` à
  l'évaluation, sans le mettre dans `TYPES_TIR` (l'ordre lui-même n'est pas un tir).

### C3 — Le brouillard de guerre est percé en vue Bleu / Rouge (IHM autonome)
- **Où :** `wargame/ui/main_window.py:1239-1262` (`_on_right`) et `_selection_combinee_camp` / tir combiné.
- **Reproduction (sondes U1, U4, scénario `bouclier_anp2025.json`, vue Bleu) :**
  - Ctrl+clic droit sur la cellule d'une unité rouge **non détectée** (« FH Char 1 ») → l'analyse pré-tir
    affiche son **nom**, son rapport de forces et P(succès) ; la boîte « sous-système » révèle qu'elle
    est motorisée.
  - Tir combiné sur cette même unité non détectée → **exécuté** (munitions 100 → 85).
- **Cause :** la cible est cherchée dans `p.unites` (vérité terrain) au lieu des contacts du camp.
- **Correction :** en vue filtrée, ne retenir comme cible que `u.id in p.percu[camp].contacts` et
  utiliser `hex_estime` ; sinon afficher « aucune cible identifiée ».

### C4 — Mode Arbitre en réseau : la fenêtre Arbitre et le serveur se désynchronisent
- **Où :** `main.py:52-88` (`_lancer_arbitre`), `wargame/reseau/serveur.py`, `main_window.py:219`.
- **Reproduction (sonde A2/A4) :**
  1. L'Arbitre appuie sur **Espace** (ou mode Auto) → la partie passe au **tour 2**, mais le client Bleu
     **ne reçoit aucun nouvel état** (il reste au tour 1, bouton « Transmettre » bloqué) : la diffusion
     n'a lieu que dans `ServeurArbitre._resoudre_tour`.
  2. « IA Force hostile » est **cochée par défaut** dans la fenêtre Arbitre : l'IA donne des ordres au
     camp Rouge alors que Rouge est un joueur humain.
  3. **Fichier ▸ Ouvrir un scénario** dans la fenêtre Arbitre → `serveur.partie is w.partie` = **False** :
     les clients continuent de jouer une partie fantôme.
  4. Aucun moyen dans l'IHM d'appeler `forcer_resolution()` si un commandant ne transmet pas.
- **Correction :** en rôle arbitre, désactiver Espace/Auto/IA Rouge et l'ouverture de scénario, ajouter une
  action « Forcer la résolution du tour » qui appelle `serveur.forcer_resolution()`, et rediffuser l'état
  après toute action d'arbitrage (posture ROE, événement, neutralisation…).

---

## 🟠 Majeures

### M1 — « Enregistrer le scénario sous… » produit un fichier inutilisable
- **Où :** `main_window.py:519` (`_enregistrer_scenario`) vs `wargame/scenario.py` (`Scenario.load`).
- **Reproduction (sonde P6) :** fichier sauvegardé rechargé → **0 unité sur 1**. La sauvegarde écrit
  `"unites"`/`"nom"`/`"type"` alors que le chargeur lit `"units"`/`"name"`/`"typeKey"`.
- **En plus :** la sauvegarde perd `materiel`, `doctrine` (ROE, LAD), `orbat`, `temps`, `evenements`,
  `objectifs`, `objectifs_pedagogiques`, `cda`, `turnLimit`.
- **Correction :** écrire au format de `Scenario.load` (`units`, `name`, `typeKey`, `side`, `hexId`, …) en
  repartant du JSON source et en ne mettant à jour que positions et états ; ajouter un test aller-retour.

### M2 — ROE 2 inapplicable en réseau : l'autorisation du Commandement est perdue
- **Où :** `wargame/reseau/protocole.py:49` et `:56` ; `wargame/ui/client_window.py:214`.
- **Reproduction (sondes P3, P2c) :** `ordre_vers_dict` / `dict_vers_ordre` n'acheminent pas
  `autorisation_commandement` ; un ordre envoyé avec ce champ est **refusé** par le serveur.
- **Impact :** en multi-postes, tout tir sous alerte ROE 2 est refusé silencieusement (le refus n'apparaît
  qu'au tour suivant dans le journal) ; le poste client n'affiche ni posture ROE, ni LAD, ni la boîte de
  confirmation du Commandement de Région Militaire.
- **Correction :** transporter le champ ; renvoyer un message `ordre_refuse` (statut ROE + message) pour
  que le client propose la confirmation, comme `_donner_ordre_tir` en mode autonome ; diffuser
  `posture_roe` et la LAD dans `perceived_state`.

### M3 — Le protocole transmet la position réelle et l'état des unités adverses détectées
- **Où :** `wargame/reseau/protocole.py:75` (`unites_visibles`).
- **Reproduction (sonde U2, tour 2) :** contact « FH Char 6 » estimé en 2751 (précision 1 cellule) mais
  le message contient `hex_id` **réel 2799** et ses stats (santé, moral, munitions). Les contacts anciens
  (non revus) transmettent aussi la position réelle **actuelle** à chaque tour.
- **Impact :** contredit la garantie « aucune triche côté client » écrite en tête du module ; un client
  modifié voit la vérité terrain.
- **Correction :** pour les unités adverses, n'envoyer que `id`, `type` (si identifié), `hex_estime`,
  `precision_cellules`, `tour_observation` — jamais `hex_id` ni `stats`/`sous_systemes`.

### M4 — Le serveur ne résiste pas à un ordre mal formé
- **Où :** `protocole.py:56` (`int(d["cible_hex"])`), `serveur.py:112` (n'attrape que `OSError, ValueError`),
  `partie.py:110` (aucune validation de `cible_hex`).
- **Reproduction :**
  - (P2) ordre `veille` (cible `None`) → `TypeError` → **session du client fermée**, aucune réponse ;
  - (P2b) `cible_hex` non numérique → session fermée ;
  - (P12, sonde de blocage) `cible_hex` hors carte → `KeyError` pendant `jouer_tour` dans le thread
    réseau : la partie reste **bloquée en phase « mouvement »** et le second client est déconnecté
    (seul `forcer_resolution()`, inaccessible depuis l'IHM — voir C4, débloque).
- **Correction :** `cible_hex=int(v) if v is not None else None` ; dans `donner_ordre`, refuser une
  `cible_hex` absente de `graphe.cells` (sauf `veille`) et une unité détruite ; côté serveur, attraper
  toute exception par ordre et répondre `erreur`.

---

## 🟡 Mineures

| # | Défaut | Où | Reproduction | Correction |
|---|---|---|---|---|
| m1 | La partie continue après sa fin (`jouer_tour`, serveur) | `partie.py:193`, `serveur.py` `_resoudre_tour` | P11 : `terminee()=True` puis tour 3 > `tour_max`=1 ; P11b : serveur au tour 4. Les clients ré-affichent « Partie terminée » à chaque diffusion. | garde `if self.terminee(): return` dans `jouer_tour` et `_resoudre_tour` |
| m2 | L'IA calcule un itinéraire « risk-aware » puis le jette | `ia.py:64-67` | P7 : `itineraire=None` sur tous les ordres → A* standard utilisé, contrairement à la docstring | `Ordre(..., itineraire=it.cellules)` |
| m3 | Unité détruite par l'Overwatch : « arrive en … » journalisé et carburant consommé après sa destruction | `partie.py:265` | P8 : « Bataillon rouge : 1 cellules, arrive en 4 » après « détruite pendant sa manœuvre » ; carburant 100 → 98,4 | `continue` après destruction |
| m4 | Ordre accepté pour une unité détruite | `partie.py:110` | P13 | refuser si `Santé <= 0` |
| m5 | `demo_scenario.json` ne contient aucune unité : la partie est « terminée » dès l'ouverture, sans avertissement | `scenarios/demo_scenario.json`, `open_scenario` | U3 : 0 unité, tour 1, terminée | retirer le fichier ou avertir « scénario vide » |
| m6 | Code mort signalé par pyflakes | `carte_view.py:346` (`angle_fin`), `scripts/construire_bouclier_frontiere.py:48` (`hexs`), 7 imports inutilisés | pyflakes | supprimer |

---

## ⚪ Risques identifiés, non reproduits (à surveiller)

1. **Concurrence serveur / IHM :** `ServeurArbitre._resoudre_tour` modifie `partie` dans un thread réseau
   pendant que le thread Qt la lit (`_rafraichir` toutes les 300 ms, `main.py:73`) — aucun verrou partagé.
   Risque de `RuntimeError: dictionary changed size during iteration` ou d'affichage incohérent.
2. **WEGO non strictement simultané :** mouvements et combats sont résolus dans l'ordre d'insertion du
   dictionnaire `ordres` ; l'unité dont l'ordre a été posé en premier occupe la cellule ou tire d'abord.
   C'est un choix de conception à documenter, ou à corriger par une résolution en deux passes.
3. **Overwatch multiple :** un même veilleur peut tirer à **chaque** cellule traversée (−15 % de munitions
   par tir), soit plusieurs tirs par tour contre la même unité.
4. **Reconnexion d'un client :** `_n_evt_envoyes` n'est pas remis à zéro, donc un poste reconnecté ne
   reçoit pas l'historique du journal ; `_ordres_recus` du camp reste positionné.

---

## Ce qui a été vérifié et fonctionne

- Les scénarios `bouclier_anp2025.json` (39 unités), `mookow2025.json` (38) et `mookow2025_original.json`
  (38) se chargent et se jouent jusqu'à la fin en IA contre IA via `_phase`, puis les pages Analyse et
  Rapports s'ouvrent, **sans exception**.
- Le refus ROE 1 et l'alerte ROE 2, suivie de l'autorisation, fonctionnent par la voie normale
  `donner_ordre` / `_donner_ordre_tir`.
- La boucle de phases, l'horloge, les événements, l'indicateur ROE pédagogique et l'export/import du
  journal fonctionnent (196 tests).
- Côté réseau, le serveur refuse bien les ordres donnés à une unité de l'autre camp.

## Ordre de correction recommandé

1. **C1 + C2** (ROE) → 2. **C3 + M3** (brouillard) → 3. **C4 + M4 + m1** (mode réseau fiable)
→ 4. **M2** (ROE 2 en réseau) → 5. **M1** (sauvegarde) → 6. mineures.
Chaque correction devra être accompagnée d'un test de non-régression reprenant la sonde correspondante.

---

## Statut des corrections (16/11/2026)

Tous les défauts ci-dessus sont **corrigés** ; chacun est couvert par un test de non-régression dans
`tests/test_audit.py` (20 tests). Suite complète : **216 tests verts**.

| # | Correction | Fichiers |
|---|---|---|
| C1 | Tir combiné : phase « ordres », cible identifiée par le camp, portée + LoS de chaque tireur, contrôle ROE (refus journalisé, dérogation ROE 2 sur confirmation du Commandement), un seul tir combiné par unité et par tour | `partie.py`, `main_window.py` |
| C2 | Tir d'opportunité soumis aux ROE (retenu et journalisé sinon) ; un seul tir par veilleur et par cible et par tour | `partie.py` |
| C3 | Ciblage limité aux contacts du camp (position estimée) en vue Bleu / Rouge : analyse pré-tir et tir combiné ne percent plus le brouillard | `main_window.py` (`_cible_connue`) |
| C4 | Arbitre réseau : Espace / bouton = « Forcer la résolution du tour » diffusée aux postes ; IA Rouge et mode Auto désactivés ; réouverture de scénario → `changer_partie` ; actions d'arbitrage rediffusées (`diffuser_si_nouveau`) ; toute action réseau exécutée dans le thread Qt (relais `_RelaisQt`) — supprime aussi le risque de concurrence n° 1 | `main.py`, `serveur.py`, `main_window.py` |
| M1 | Sauvegarde au format `Scenario.load`, à partir du fichier source (doctrine, LAD, ORBAT, temps, événements, objectifs conservés ; matériel, sous-systèmes, posture ROE, heure et tours restants mis à jour) | `main_window.py`, `scenario.py` |
| M2 | `autorisation_commandement` transmis ; message `ordres_refuses` ; le poste client demande la confirmation du Commandement de Région Militaire et retransmet ; posture ROE et LAD affichées sur le poste | `protocole.py`, `serveur.py`, `client.py`, `client_window.py` |
| M3 | Unités adverses transmises comme contacts : position estimée, type, précision — ni position réelle, ni état | `protocole.py` |
| M4 | Ordres validés par le moteur (unité, type, cellule) ; message fautif → réponse `erreur`, session conservée ; JSON invalide toléré | `partie.py`, `protocole.py`, `serveur.py` |
| m1 | `jouer_tour`, le serveur et `donner_ordre` s'arrêtent à la fin de partie ; le poste client n'annonce la fin qu'une fois | `partie.py`, `serveur.py`, `client_window.py` |
| m2 | L'IA transmet son itinéraire pondéré par le risque | `ia.py` |
| m3 | Unité détruite en manœuvre : ni « arrivée », ni consommation | `partie.py` |
| m4 | Ordre refusé pour une unité détruite | `partie.py` |
| m5 | Avertissement si un scénario ne place aucune unité | `main_window.py` |
| m6 | Code mort et imports inutilisés supprimés (pyflakes propre hors tests IHM) | divers |
| Risque 2 | Combat direct simultané (calculé sur l'état de début de phase, puis appliqué) ; ordre des mouvements tiré au sort avec la graine de la partie (reproductible) | `partie.py` |
| Risque 4 | Reconnexion d'un poste : historique du journal renvoyé, état « prêt » réinitialisé | `serveur.py` |

Correction annexe découverte pendant les tests : `ClientCommandant.fermer()` pouvait s'interbloquer avec
le thread d'écoute ; fermeture désormais par `shutdown` de la socket.
