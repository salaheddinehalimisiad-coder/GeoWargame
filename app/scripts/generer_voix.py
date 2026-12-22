"""Génère les annonces vocales FRANÇAISES PROVISOIRES jouées par l'IHM (aucune autre langue).

Ce sont des SYNTHÈSES vocales, pas des enregistrements humains. Droits de redistribution NON établis : les fichiers
produits sont exclus du dépôt (`wargame/assets/voix/fr/provisoire/.gitignore`), régénérés localement, et ne doivent
pas être distribués. Dès qu'un enregistrement humain `wargame/assets/voix/fr/humain/<fichier>.wav` existe, il est joué
à la place (voir wargame/ui/catalogue_sonore.py). L'application n'a jamais besoin d'Internet pour JOUER les sons.

Textes, registres et clés : `wargame/ui/catalogue_sonore.ANNONCES_FR` (source unique).
Registres :
- radio opérationnelle          : voix masculine, traitement radio (bande 300–3400 Hz, compression, souffle, bip) ;
- briefing du centre            : voix féminine posée, traitement « salle » (sans bande radio) ;
- annonce événementielle        : voix masculine posée, traitement « salle ».
Moteurs :
- « edge » (défaut) : voix neuronales Microsoft fr-FR via edge-tts (Internet À LA GÉNÉRATION seulement) ;
- « sapi » : voix Windows installées (hors ligne, timbre plus synthétique).

Usage :  python scripts/generer_voix.py [--moteur edge|sapi] [--tout] [cle ...]
         (sans clé : génère les annonces dont le fichier provisoire est absent ; --tout : les régénère toutes)
Sortie : wargame/assets/voix/fr/provisoire/<fichier>.wav (WAV PCM 16 bits mono 44,1 kHz, lu par QSoundEffect)
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from wargame.ui import catalogue_sonore as cat  # noqa: E402

SORTIE_FR = cat.VOIX_PROVISOIRES
VOIX = {cat.RADIO: ("fr-FR-HenriNeural", "+4%"),          # opérateur radio (voix masculine)
        cat.BRIEFING: ("fr-FR-DeniseNeural", "-4%"),      # centre de commandement (voix féminine) : voix mixtes
        cat.EVENEMENT: ("fr-FR-HenriNeural", "-6%")}      # annonces solennelles, sans effet théâtral
SAPI_FR = "Microsoft Hortense Desktop"                    # repli hors ligne

RADIO = ("highpass=f=300,lowpass=f=3400,acompressor=threshold=-18dB:ratio=4:attack=5:release=60,"
         "volume=1.6,aformat=sample_rates=44100:channel_layouts=mono")
SALLE = ("highpass=f=90,equalizer=f=3000:t=q:w=1.2:g=2,"
         "acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120,"
         "aecho=0.8:0.5:22|37:0.12|0.08,aformat=sample_rates=44100:channel_layouts=mono")


async def synthese(voix: str, texte: str, debit: str, mp3: Path) -> None:
    import edge_tts
    await edge_tts.Communicate(texte, voix, rate=debit).save(str(mp3))


def synthese_sapi(texte: str, wav: Path) -> None:
    """Voix Windows installée (System.Speech), hors ligne."""
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SelectVoice('{SAPI_FR}'); $s.Rate = 0; $s.SetOutputToWaveFile('{wav}'); "
              f"$s.Speak('{texte.replace(chr(39), chr(39) * 2)}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


def radio(source: Path, wav: Path) -> None:
    """Bip d'émission (squelch) + voix filtrée + souffle radio discret, en WAV 16 bits mono."""
    filtre = (f"[1:a]{RADIO}[v];"
              "[0:a]aformat=sample_rates=44100:channel_layouts=mono,volume=0.25[bip];"
              "anoisesrc=color=pink:amplitude=0.025:sample_rate=44100,aformat=channel_layouts=mono[souffle];"
              "[bip][v]concat=n=2:v=0:a=1[parole];"
              "[parole][souffle]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
              "loudnorm=I=-16:TP=-1.5:LRA=7,apad=pad_dur=0.12[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-t", "0.09", "-i", "sine=frequency=1650:sample_rate=44100",
                    "-i", str(source), "-filter_complex", filtre, "-map", "[out]",
                    "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], check=True)


def salle(source: Path, wav: Path) -> None:
    """Voix posée (briefing, annonces événementielles) : sans bande radio."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-af",
                    SALLE + ",loudnorm=I=-17:TP=-1.5:LRA=7,apad=pad_dur=0.15",
                    "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], check=True)


async def principal(cles: list[str], moteur: str) -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg est requis (https://ffmpeg.org).")
    SORTIE_FR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for cle in cles:
            a = cat.ANNONCES_FR[cle]
            voix, debit = VOIX[a.registre]
            if moteur == "sapi":
                source = Path(tmp) / f"{cle}_sapi.wav"
                synthese_sapi(a.texte, source)
                voix = SAPI_FR
            else:
                source = Path(tmp) / f"{cle}.mp3"
                await synthese(voix, a.texte, debit, source)
            (radio if a.registre == cat.RADIO else salle)(source, SORTIE_FR / f"{cle}.wav")
            print(f"{cle:20s} {a.registre:36s} {voix:26s} {a.texte}  [SYNTHÈSE PROVISOIRE]")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):        # console Windows : textes accentués
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:]
    moteur = "edge"
    if "--moteur" in args:
        i = args.index("--moteur")
        moteur = args[i + 1]
        del args[i:i + 2]
    tout = "--tout" in args
    args = [a for a in args if a != "--tout"]
    inconnues = [a for a in args if a not in cat.ANNONCES_FR]
    if inconnues:
        sys.exit(f"clés inconnues : {inconnues} (voir catalogue_sonore.ANNONCES_FR)")
    cles = args or [c for c in cat.ANNONCES_FR if tout or not (SORTIE_FR / f"{c}.wav").exists()]
    asyncio.run(principal(cles, moteur))
