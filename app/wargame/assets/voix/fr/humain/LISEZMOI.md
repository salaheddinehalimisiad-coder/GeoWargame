# Enregistrements humains des annonces vocales

Un fichier `<fichier>.wav` déposé dans ce dossier est joué **à la place** de la voix de synthèse provisoire
(`../provisoire/`), sans modification du code (voir `wargame/ui/catalogue_sonore.py`, fonction `chemin_voix`).
Les annonces sont uniquement en français.

## Annonces à enregistrer (nom du fichier = clé du catalogue)

| Fichier | Texte à dire | Registre |
|---|---|---|
| `ordres_transmis.wav` | « Ordres transmis. » | radio opérationnelle |
| `resolution_terminee.wav` | « Résolution terminée. Mise à jour de la situation opérationnelle. » | briefing |
| `ordre_mouvement.wav` | « Bien reçu. L'unité fait mouvement. » | radio opérationnelle |
| `ordre_attaque.wav` | « Bien reçu. Ouverture du feu sur l'objectif. » | radio opérationnelle |
| `ordre_veille.wav` | « Bien reçu. Unité en surveillance. » | radio opérationnelle |
| `contact.wav` | « Nouveau contact détecté. » | radio opérationnelle |
| `engagement.wav` | « Engagement en cours. » | radio opérationnelle |
| `cible_detruite.wav` | « Objectif neutralisé. » | radio opérationnelle |
| `perte_amie.wav` | « Situation critique. Unité amie perdue. » | annonce événementielle |
| `ravitaillement.wav` | « Ravitaillement effectué. Unité opérationnelle. » | radio opérationnelle |
| `objectif_tenu.wav` | « Objectif sous contrôle. » | radio opérationnelle |
| `roe_refus.wav` | « Tir refusé. Respectez les règles d'engagement. » | briefing |
| `roe_alerte.wav` | « Alerte opérationnelle. Autorisation du commandement requise. » | briefing |
| `roe_autorise.wav` | « Autorisation accordée. Exécutez le tir. » | briefing |
| `delai_depasse.wav` | « Délai de décision écoulé. » | briefing |
| `fin_mission.wav` | « L'opération est terminée. » | annonce événementielle |

Registres : *radio opérationnelle* — ton bref, posé, professionnel ; *briefing* — voix posée du centre de
commandement, rythme mesuré ; *annonce événementielle* — solennelle, sans effet théâtral.

## Format attendu

- WAV PCM 16 bits, mono, 44,1 kHz (format lu par `QSoundEffect`) ;
- silence de début et de fin inférieur à 0,2 s ; aucun bruit de fond ;
- niveau homogène entre les annonces (environ −16 LUFS, crête ≤ −1,5 dBFS).

Une prise brute peut être passée par la même chaîne que les voix provisoires (traitement radio ou « salle ») —
voir `scripts/generer_voix.py`, fonctions `radio` et `salle`.

## Droits

Avant tout dépôt, obtenir l'**accord écrit** de chaque personne enregistrée pour l'utilisation de sa voix dans
GeoWargame, et l'indiquer dans `wargame/assets/LICENCES_AUDIO.md` (nom ou pseudonyme, date, usage autorisé).
