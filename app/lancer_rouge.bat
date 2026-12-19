@echo off
rem Al Qarar - poste commandant ROUGE (client reseau)
rem Sans argument : la fenetre de connexion detecte automatiquement l'Arbitre sur le meme Wi-Fi.
rem Avec argument : lancer_rouge.bat 192.168.1.20  (adresse IP de l'Arbitre)
cd /d "%~dp0"
if "%~1"=="" (
    python main.py --role rouge
) else (
    python main.py --role rouge --connect %~1:8765
)
if errorlevel 1 pause
