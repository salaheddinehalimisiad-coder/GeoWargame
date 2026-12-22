# Provenance et licences des sons de GeoWargame

Catalogue de référence : `wargame/ui/catalogue_sonore.py`. Aucun son n'exige de connexion réseau à l'exécution.

| Fichiers | Nature | Provenance | Droits |
|---|---|---|---|
| `sfx/chrono/chrono_30_original.wav` | Alarme originale du chronomètre (seuil 30 s) | **Création originale du projet**, synthèse procédurale par `scripts/generer_sons.py` (aucun échantillon, aucun son ni mélodie d'un jeu existant) | Œuvre originale du projet, même licence que le code. Pour la rétablir : la copier sous le nom `chrono_30.wav`. |
| `sfx/chrono/chrono_30.wav` (poste local) | Compte à rebours des 30 dernières secondes : un bip par seconde (31 bips, 31 s) | **Fourni par l'utilisateur** : un cycle d'un bip extrait d'une vidéo en ligne (`videoplayback.mp4`, référence à un compte à rebours de jeu vidéo), bouclé à la seconde par ffmpeg | **Droits NON détenus** (son protégé d'un tiers) : usage local uniquement, **exclu du dépôt** (`sfx/chrono/.gitignore`), à ne pas distribuer ni diffuser. À remplacer par un son original ou sous licence avant toute diffusion. |
| `voix/fr/provisoire/*.wav` (16 fichiers) | Toutes les annonces vocales (français uniquement) | **Synthèse vocale** (Microsoft fr-FR « Henri » et « Denise » via edge-tts, Internet requis à la génération seulement ; ou voix Windows installées, hors ligne), générée localement par `scripts/generer_voix.py` ; textes : `catalogue_sonore.ANNONCES_FR` | **Droits de redistribution NON établis** : ces fichiers ne sont pas versionnés (voir `voix/fr/provisoire/.gitignore`) et ne doivent pas être distribués. Ce ne sont **pas** des enregistrements humains. |
| `voix/fr/humain/*.wav` | Enregistrements humains (à venir) | Personnes enregistrées pour le projet | À documenter ici pour chaque voix : accord écrit, date, usage autorisé |
| ~~`voix/*.wav`~~ (15 fichiers, arabe) | **Retirés du projet** (identité sonore francophone) | Anciennes synthèses Microsoft ar-DZ | Plus aucun chemin du code ne charge de voix arabe ; ils restent dans l'historique Git (commit `177e908`) |
| `sfx/*.wav` (tirs, explosion) | Effets sonores | Repris du prototype C++ (`D:\WarGameQt`) | Provenance d'origine non documentée — à vérifier |
