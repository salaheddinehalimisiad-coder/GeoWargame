"""Génère les sons ORIGINAUX de l'alarme du chronomètre de décision (synthèse procédurale, hors ligne).

Création du projet GeoWargame : aucun son, échantillon ni mélodie d'un jeu existant n'est copié, extrait ni
reproduit. L'esthétique visée — une horloge de compte à rebours de jeu vidéo, sobre et militaire — est obtenue par
synthèse : « tic » d'horloge (clic boisé filtré) puis carillon court de timbre métallique (partiels inharmoniques à
décroissance exponentielle), volume modéré pour ne pas couvrir les communications vocales.

Lot 1 (en validation) : seuil de 30 s uniquement. Les seuils 15, 10, 5 et 0 s seront produits après validation.

Usage :  python scripts/generer_sons.py            (numpy ; aucune connexion réseau)
Sortie : wargame/assets/sfx/chrono/chrono_30.wav   (WAV PCM 16 bits mono 44,1 kHz, lu par QSoundEffect)
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SORTIE = Path(__file__).resolve().parents[1] / "wargame" / "assets" / "sfx" / "chrono"
FE = 44_100
CRETE = 0.5                                   # ≈ −6 dBFS : alarme présente mais discrète


def _temps(duree_s: float) -> np.ndarray:
    return np.arange(int(FE * duree_s)) / FE


def tic(duree_s: float = 0.045, freq: float = 2300.0, graine: int = 7) -> np.ndarray:
    """Clic d'horloge : bruit très bref filtré autour de `freq`, plus une courte résonance boisée."""
    t = _temps(duree_s)
    bruit = np.random.default_rng(graine).standard_normal(t.size)
    # filtre résonant simple (deux pôles) autour de freq
    r, w = 0.985, 2 * np.pi * freq / FE
    a1, a2 = -2 * r * np.cos(w), r * r
    y = np.zeros_like(bruit)
    for i in range(t.size):
        y[i] = bruit[i] - a1 * (y[i - 1] if i else 0.0) - a2 * (y[i - 2] if i > 1 else 0.0)
    y /= np.max(np.abs(y)) or 1.0
    bois = np.sin(2 * np.pi * 1150 * t) * np.exp(-t / 0.012)
    return (0.6 * y + 0.4 * bois) * np.exp(-t / 0.010)


def note_carillon(freq: float, duree_s: float, decroissance_s: float) -> np.ndarray:
    """Note de carillon : fondamentale + partiels inharmoniques (timbre métallique), attaque franche."""
    t = _temps(duree_s)
    partiels = [(1.0, 1.0), (2.76, 0.42), (5.40, 0.20), (8.93, 0.08)]
    s = sum(a * np.sin(2 * np.pi * freq * k * t) * np.exp(-t * k ** 0.5 / decroissance_s) for k, a in partiels)
    attaque = np.minimum(1.0, t / 0.004)
    return s * attaque


def assembler(morceaux: list[tuple[float, np.ndarray]], duree_s: float) -> np.ndarray:
    sortie = np.zeros(int(FE * duree_s))
    for debut, m in morceaux:
        i = int(FE * debut)
        n = min(m.size, sortie.size - i)
        sortie[i:i + n] += m[:n]
    return sortie


def normaliser(x: np.ndarray, crete: float = CRETE) -> np.ndarray:
    x = x - np.mean(x)
    fin = np.linspace(1.0, 0.0, int(FE * 0.03))       # pas de clic en fin de fichier
    x[-fin.size:] *= fin
    return x * (crete / (np.max(np.abs(x)) or 1.0))


def chrono_30() -> np.ndarray:
    """30 s : « tic-tac » d'horloge puis trois notes montantes (fa, si bémol, do) — signal d'attention, sans urgence."""
    morceaux = [(0.00, 1.9 * tic(freq=2300)), (0.16, 1.9 * tic(freq=1900, graine=8)),
                (0.34, 0.55 * note_carillon(698.46, 0.45, 0.22)),     # fa5
                (0.50, 0.60 * note_carillon(932.33, 0.45, 0.22)),     # si bémol 5
                (0.66, 0.70 * note_carillon(1046.50, 0.60, 0.30))]    # do6
    return normaliser(assembler(morceaux, 1.25))


def ecrire(nom: str, x: np.ndarray) -> Path:
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / nom
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return chemin


SONS = {"chrono_30.wav": chrono_30}

if __name__ == "__main__":
    for nom, fabrique in SONS.items():
        print(ecrire(nom, fabrique()))
