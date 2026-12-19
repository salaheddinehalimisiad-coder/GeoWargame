@echo off
rem Al Qarar - poste ARBITRE (serveur). L'adresse IP a communiquer s'affiche dans la barre de titre.
cd /d "%~dp0"
echo Demarrage de l'Arbitre sur le port 8765...
python main.py --role arbitre --scenario scenarios\bouclier_anp2025.json
if errorlevel 1 pause
