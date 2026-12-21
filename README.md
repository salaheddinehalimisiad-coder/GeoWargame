# 🛡️ GeoWargame-SIAD | C4ISR Decision-Support Tactical Simulator

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg?logo=python)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20%2F%20Qt6-green.svg?logo=qt)](https://www.qt.io/)
[![GIS](https://img.shields.io/badge/GIS-GeoPandas%20%7C%20Rasterio-orange.svg)](https://geopandas.org/)
[![Tests](https://img.shields.io/badge/Tests-pytest-brightgreen.svg)](https://pytest.org/)
[![Doctrine](https://img.shields.io/badge/Doctrine-ANP%20%2F%20ROE-red.svg)]()
[![SIAD](https://img.shields.io/badge/SIAD-Saaty%20AHP%20%2F%20What--If-purple.svg)]()

> **Projet de Fin d'Études (PFE)** — Spécialité *Systèmes d'Information et d'Aide à la Décision (SIAD)*.  
> **Institutions** : École Militaire Polytechnique (EMP - Chahid Abderrahmane Taleb) & Centre National d'Exploitation des Satellites de Télédétection (CNEST).  
> **Encadrement** : Dr. AMARA Yacine & Dr. KHEMIS Salim.

---

## 🎯 Présentation Générale

**GeoWargame-SIAD** est une plateforme de simulation tactique et opérationnelle spatialisée, conçue pour l'entraînement à la prise de décision en environnement incertain. Inspirée des postes de commandement **C4ISR** modernes (*Command, Control, Communications, Computers, Intelligence, Surveillance & Reconnaissance*), la plateforme intègre :

1. Un **Moteur Géospatial Réel** (MNT, pente de Horn, géodésie UTM 31N / EPSG:32630).
2. Un **Système d'Aide à la Décision (SIAD)** multicritère (méthode AHP de Saaty, analyse prédictive What-If, métrique CDA).
3. La modélisation de la **Doctrine et des Règles d'Engagement (ROE)** de l'Armée Nationale Populaire (ANP).
4. Une architecture réseau **WEGO distribuée** (Serveur Arbitre "Vérité Terrain" vs Postes Joueurs Bleu/Rouge sous brouillard de guerre).
5. Une interface tactique haute performance sous **PySide6 / Qt6** avec ergonomie inspirée de VS Code (`Ctrl+J`, panneau rétractable).

---

## ✨ Fonctionnalités Majeures

### 🗺️ 1. Moteur Géospatial & Topographie Réelle
- **Grille hexagonale spatialisée** (1 275+ cellules, indexation axiale cubique $(q, r)$).
- **Statistiques zonales MNT** : Altitude réelle, calcul de pente par gradient de Horn, rugosité, hydrographie et occupation des sols (Corine / OSM).
- **Algorithme $A^*$ Risk-Aware** : Calcul d'itinéraires tactiques tenant compte du coût du terrain, de la pente et du champ de menace adverse.

### 🧠 2. Aide à la Décision (SIAD) & Métrique CDA
- **Comparateur de manœuvre Alpha vs Bravo** :
  - *Option Alpha* : Itinéraire direct, rapide mais exposé.
  - *Option Bravo* : Itinéraire masqué par le relief et le couvert, minimisant l'exposition hostile.
- **Modèle AHP de Saaty (Analytic Hierarchy Process)** : Pondération dynamique Sécurité / Vitesse / Carburant avec validation formelle du ratio de cohérence ($CR < 0.10$).
- **Analyse Pré-Tir « What-If »** : Simulation non destructive d'un engagement (probabilité de destruction, attrition prévisible, risque d'avarie collatérale).
- **Charge Décisionnelle Abstraite (CDA)** : Suivi en temps réel de la charge cognitive du commandant par tour de jeu.

### ⚖️ 3. Doctrine ANP & Règles d'Engagement (ROE)
Modélisation de 3 postures opérationnelles conformes à la doctrine de sanctuarisation territoriale :
- **ROE 1 (Surveillance frontalière)** : Tir offensif interdit. Sommation obligatoire. Riposte uniquement en légitime défense.
- **ROE 2 (Riposte graduée)** : Tir conditionné au franchissement de la Ligne d'Arrêt Définie (LAD) et certitude d'identification capteur $\ge 80\%$.
- **ROE 3 (Feu libre / Haute intensité)** : Engagement immédiat de tout vecteur hostile confirmé dans l'enveloppe de tir.

### 🛡️ 4. Ordre de Bataille Réel (ANP)
- **Chars de combat** : T-90SA avec système optronique *Shtora-1* et blindage réactif *Kontakt-5*.
- **Infanterie Mécanisée** : BMP-2M *Berezhok* avec missiles antichar quadruples *Kornet-EM*, BTR-80.
- **Défense Aérienne (DAT / DCA)** : Systèmes sol-air *Pantsir-S1*.
- **Artillerie lourde** : Obusiers automoteurs 155mm *PLZ-45* et lance-roquettes multiples *BM-30 Smerch*.
- **Reconnaissance & C4ISR** : Drones MALE *CH-4B* (plafond 1 500m ignorant les micro-obstacles terrestres).
- **Guerre Électronique (EW)** : Bulle de brouillage actif *Krasukha-4*.

### ⚙️ 5. Modélisation des 5 Sous-Systèmes Critiques
Chaque plateforme motorisée est décomposée en 5 sous-systèmes avec jauges lumineuses et avaries ciblées :
- `Chenilles / Mobilité` : Réduction de la vitesse et blocage.
- `Moteur` : Surconsommation de carburant et surchauffe.
- `Optique` : Perte de portée d'acquisition et de précision.
- `Armement` : Baisse de puissance de feu ou enrayement.
- `Équipage` : Baisse de moral et réactivité dégradée.

### 💻 6. IHM Tactique C4ISR & Panneau Rétractable (Style VS Code)
- Thème sombre militaire **Dark Glass** (`#0b0f19`, contours fins, contrastes étudiés pour salle d'opérations).
- Jauge bipolaire de **Rapport de Force** en temps réel.
- **Panneau inférieur réductible** :
  - Raccourci universel `Ctrl + J` pour masquer / afficher instantanément.
  - Boutons d'en-tête : Réduire (`—`), Agrandir (`□`), Fermer (`✕`).
  - Journal tactique avec horodatage monospace et coloration syntaxique (ordres, tirs, alertes capteurs).
- **Module REX (After Action Review)** : Rejeu de la partie avec superposition de la Vérité Terrain et export de rapport HTML/SVG autonome.

---

## 🏗️ Architecture du Code

```text
Waregame/
├── app/
│   ├── main.py                     # Point d'entrée de l'application
│   ├── scenarios/                  # Scénarios tactiques JSON (Mookow, etc.)
│   ├── wargame/
│   │   ├── moteur/                 # Moteur de simulation (Partie, Combat, A*, ROE, Bilan)
│   │   │   ├── aide_decision.py    # Algorithme AHP de Saaty et analyse What-If
│   │   │   ├── roe.py              # Gestion des postures ROE (Surveillance, Riposte, Feu libre)
│   │   │   ├── capteurs_overlay.py # Rayonnement capteurs, radar, drone, brouillage
│   │   │   ├── rapport_rex.py      # Générateur de rapport REX HTML / SVG
│   │   │   └── deplacement.py      # Pathfinding A* Risk-Aware
│   │   ├── reseau/                 # Architecture multi-postes WEGO (TCP Sockets / JSON)
│   │   ├── sig/                    # Traitements géospatiaux (MNT, pentes de Horn, GeoPackage)
│   │   └── ui/                     # Interface graphique PySide6 (C4ISR Dark Glass)
│   │       ├── main_window.py      # Fenêtre principale et gestion des docks
│   │       ├── aide_decision_widget.py # Cartes de décision Alpha/Bravo & Pré-tir
│   │       └── style.py            # Charte graphique et feuilles de style QSS
│   ├── tests/                      # Suite de validation automatisée (pytest)
│   ├── lancer_solo.bat             # Lanceur local 1-clic
│   ├── lancer_arbitre.bat          # Lanceur serveur Arbitre
│   ├── lancer_bleu.bat             # Lanceur poste de commandement Bleu
│   ├── lancer_rouge.bat            # Lanceur poste de commandement Rouge
│   └── launch_all_local.bat        # Lanceur réseau 3 fenêtres en local
└── README.md
```

---

## 🚀 Installation & Démarrage

### Prérequis
- Windows 10/11 ou Linux
- Python 3.10 ou supérieur

```bash
# 1. Cloner le dépôt
git clone https://github.com/salaheddinehalimisiad-coder/GeoWargame.git
cd GeoWargame/app

# 2. Installer les dépendances
pip install -r requirements.txt
```

### Lancement Rapide
- **Mode Solo (Entraînement / Arbitre)** : Double-cliquer sur `lancer_solo.bat` ou exécuter :
  ```bash
  python main.py --scenario scenarios/bouclier_anp2025.json   # --scenario sans --role = mode solo
  ```
- **Multi-postes (3 PC)** : `lancer_al_qarar.bat` sur le PC Arbitre ; comptes et mots de passe obligatoires ;
  échanges chiffrés (TLS sur le port 8765, page web des joueurs en HTTPS sur `https://IP-ARBITRE:8443`, après
  import du certificat de l'Arbitre depuis `http://IP-ARBITRE:8080` et vérification de son empreinte SHA-256)
  — voir `app/docs/GUIDE_RESEAU_3_PC.md`.
- **Démonstration réseau sur un seul PC** : `launch_all_local.bat` (mode historique, 127.0.0.1 uniquement).

---

## 🧪 Validation & Tests

La simulation, le SIAD, le réseau et la sécurité sont couverts par une suite pytest :

```bash
python -m pytest          # depuis la racine du dépôt (pytest.ini) ou depuis app/
```

Les tests qui nécessitent la carte `app/output/carte_wargame.gpkg` sont ignorés (« carte absente ») si elle
n'est pas présente.

---

## 👨‍💻 Auteur

- **Halimi Mohamed Salah Eddine** — Spécialité SIAD  
- GitHub : [@salaheddinehalimisiad-coder](https://github.com/salaheddinehalimisiad-coder)
