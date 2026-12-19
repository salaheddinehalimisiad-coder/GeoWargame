@echo off
rem Al Qarar - poste commandant BLEU (client reseau)
rem Sans argument : la fenetre de connexion detecte automatiquement l'Arbitre sur le meme Wi-Fi.
rem Avec argument : lancer_bleu.bat 192.168.1.20  (adresse IP de l'Arbitre)
cd /d "%~dp0"
if "%~1"=="" (
    python main.py --role bleu
) else (
    python main.py --role bleu --connect %~1:8765
)
if errorlevel 1 pause
