"""Génère les annonces radio en arabe (accent algérien) jouées par l'IHM.

Voix de synthèse neuronales Microsoft « ar-DZ » (arabe d'Algérie) via edge-tts — ce ne sont PAS des
enregistrements de vrais soldats. Chaque annonce reçoit un traitement « radio militaire » (bande
téléphonique 300–3400 Hz, compression, léger souffle, bip d'émission) puis est enregistrée en WAV PCM,
le format lu par QSoundEffect.

Usage :  python scripts/generer_voix.py            (nécessite Internet pour la synthèse, et ffmpeg)
Sortie : wargame/assets/voix/<cle>.wav
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import edge_tts

SORTIE = Path(__file__).resolve().parents[1] / "wargame" / "assets" / "voix"
SOLDAT = "ar-DZ-IsmaelNeural"        # unités sur le terrain
CENTRE = "ar-DZ-AminaNeural"         # centre d'opérations

# clé : (voix, texte, débit)
ANNONCES = {
    "ordre_mouvement": (SOLDAT, "مفهوم. الوحدة تتحرك نحو الهدف.", "+8%"),
    "ordre_attaque": (SOLDAT, "مفهوم! نفتحو النار على الهدف!", "+12%"),
    "ordre_veille": (SOLDAT, "مفهوم. راني في وضعية المراقبة.", "+5%"),
    "contact": (SOLDAT, "انتباه! رصدنا تحرك للعدو.", "+10%"),
    "engagement": (SOLDAT, "اشتباك مع العدو!", "+15%"),
    "cible_detruite": (SOLDAT, "تم تدمير الهدف.", "+5%"),
    "perte_amie": (SOLDAT, "فقدنا وحدة! نطلب الدعم فورا!", "+12%"),
    "ravitaillement": (SOLDAT, "تم التموين. الوحدة جاهزة.", "+5%"),
    "objectif_tenu": (SOLDAT, "الهدف تحت السيطرة.", "+5%"),
    "roe_refus": (CENTRE, "ممنوع إطلاق النار. احترموا قواعد الاشتباك.", "+0%"),
    "roe_alerte": (CENTRE, "في انتظار ترخيص قيادة الناحية العسكرية.", "+0%"),
    "roe_autorise": (CENTRE, "الترخيص وصل. نفذوا الرمي.", "+5%"),
    "nouveau_tour": (CENTRE, "دور جديد. في انتظار الأوامر.", "+0%"),
    "delai_depasse": (CENTRE, "انتباه! انتهى وقت القرار.", "+5%"),
    "fin_mission": (CENTRE, "انتهت المهمة.", "+0%"),
}

RADIO = ("highpass=f=300,lowpass=f=3400,acompressor=threshold=-18dB:ratio=4:attack=5:release=60,"
         "volume=1.6,aformat=sample_rates=44100:channel_layouts=mono")


async def synthese(voix: str, texte: str, debit: str, mp3: Path) -> None:
    await edge_tts.Communicate(texte, voix, rate=debit).save(str(mp3))


def radio(mp3: Path, wav: Path) -> None:
    """Bip d'émission (squelch) + voix filtrée + souffle radio discret, en WAV 16 bits mono."""
    filtre = (f"[1:a]{RADIO}[v];"
              "[0:a]aformat=sample_rates=44100:channel_layouts=mono,volume=0.25[bip];"
              "anoisesrc=color=pink:amplitude=0.025:sample_rate=44100,aformat=channel_layouts=mono[souffle];"
              "[bip][v]concat=n=2:v=0:a=1[parole];"
              "[parole][souffle]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
              "loudnorm=I=-16:TP=-1.5:LRA=7,apad=pad_dur=0.12[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y",
                    "-f", "lavfi", "-t", "0.09", "-i", "sine=frequency=1650:sample_rate=44100",
                    "-i", str(mp3), "-filter_complex", filtre, "-map", "[out]",
                    "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], check=True)


async def principal(cles: list[str]) -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg est requis (https://ffmpeg.org).")
    SORTIE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for cle in cles:
            voix, texte, debit = ANNONCES[cle]
            mp3 = Path(tmp) / f"{cle}.mp3"
            await synthese(voix, texte, debit, mp3)
            radio(mp3, SORTIE / f"{cle}.wav")
            print(f"{cle:16s} {voix:20s} {texte}")


if __name__ == "__main__":
    asyncio.run(principal(sys.argv[1:] or list(ANNONCES)))
